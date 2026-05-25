"""
PMDataAnalyst CLI — entry point.

Phase 5 milestone: end-to-end pipeline. PRD → plan → approval → gather
(5 sources) → synthesize → methodology appendix → (if --publish) Discovery
& Research draft published to Confluence as child of PRD + optional
persona evidence append. PRD section proposals print to chat for manual
copy into the PRD body.

Usage:
    python analyst.py --prd <confluence-page-id>
    python analyst.py --prd 925892662 --publish
    python analyst.py --prd 925892662 --auto-approve              # testing only
    python analyst.py --prd 925892662 --publish --persona 12345   # append to a Persona page
"""

import argparse
import sys

from prd_reader import fetch_prd_by_id
from plan_generator import generate_plan, format_plan
from evidence_gatherers import format_evidence, Evidence, Finding
from evidence_gatherers.confluence_prior_work import (
    PriorWorkResult, search_prior_work, format_prior_work,
)
from evidence_gatherers.feedback_reader import gather_feedback
from evidence_gatherers.jira_searcher import search_jira
from evidence_gatherers.competitor_scraper import scrape_competitors
from evidence_gatherers.web_research import gather_web
from evidence_synthesizer import synthesize, SynthesisOutput
from methodology_appendix import build_appendix
from persona_appender import append_persona_evidence
from confluence_publisher import create_child_page, _paragraph_block


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="analyst",
        description="PM Data Analyst — gather evidence and draft Confluence research pages from a PRD.",
    )
    parser.add_argument(
        "--prd",
        required=True,
        help="Confluence page ID for the PRD to research (e.g., 925892662).",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        default=False,
        help="Publish drafts to Confluence. Default is preview-only (no Confluence writes).",
    )
    parser.add_argument(
        "--auto-approve",
        action="store_true",
        default=False,
        help="Skip the plan-approval pause. Testing only — bypasses the human-in-the-loop checkpoint.",
    )
    parser.add_argument(
        "--persona",
        default=None,
        help="Optional Confluence page ID of a canonical Persona page to append user-research findings to.",
    )
    return parser.parse_args(argv)


def _confirm_plan(auto_approve: bool) -> bool:
    if auto_approve:
        print("[--auto-approve] Skipping plan approval prompt.")
        return True
    answer = input("\nApprove this plan? [y/N] ").strip().lower()
    return answer in ("y", "yes")


def _prior_work_as_evidence(results: list[PriorWorkResult]) -> Evidence:
    """Wrap prior_work search results as canonical Evidence so the synthesizer
    can treat them like any other source. Each page becomes one Finding;
    the page's relevance_confidence carries through as the finding confidence."""
    findings = [
        Finding(
            claim=f"Prior Confluence page: {r.title}",
            citation=r.url,
            confidence=r.relevance_confidence,
            raw_excerpt=r.snippet,
        )
        for r in results
    ]
    return Evidence(
        source="Confluence prior work",
        found=bool(results),
        findings=findings,
        gaps=[] if results else ["Prior-work search returned no related pages."],
    )


def _build_discovery_body(synth: SynthesisOutput, appendix_html: str) -> str:
    """Assemble the synthesis output + methodology appendix as a single
    Confluence storage-format string."""
    parts = ["<h2>🌍 Market context</h2>"]
    parts.append(_paragraph_block(synth.market_context))

    parts.append("<h2>🏆 Competitive landscape</h2>")
    if synth.competitive_landscape:
        rows = "".join(
            f"<tr>"
            f"<td>{r['competitor']}</td>"
            f"<td>{r['what_they_do']}</td>"
            f"<td>{r['our_gap_or_opportunity']}</td>"
            f"<td>{r['confidence']}</td>"
            f"<td><code>{r['citation']}</code></td>"
            f"</tr>"
            for r in synth.competitive_landscape
        )
        parts.append(
            "<table><thead><tr>"
            "<th>Competitor</th><th>What they do</th><th>Our gap / opportunity</th>"
            "<th>Confidence</th><th>Citation</th>"
            "</tr></thead>"
            f"<tbody>{rows}</tbody></table>"
        )
    else:
        parts.append("<p><em>No competitive evidence usable from this run — see methodology appendix.</em></p>")

    parts.append("<h2>📈 Data findings</h2>")
    if synth.data_findings:
        rows = "".join(
            f"<tr>"
            f"<td>{f['claim']}</td>"
            f"<td>{f['confidence']}</td>"
            f"<td><code>{f['citation']}</code></td>"
            f"<td>{f.get('verify_note', '')}</td>"
            f"</tr>"
            for f in synth.data_findings
        )
        parts.append(
            "<table><thead><tr>"
            "<th>Finding</th><th>Confidence</th><th>Citation</th><th>Verify note</th>"
            "</tr></thead>"
            f"<tbody>{rows}</tbody></table>"
        )
    else:
        parts.append("<p><em>No data findings supported by this run.</em></p>")

    parts.append("<h2>👤 User research findings</h2>")
    if synth.user_research_findings:
        rows = "".join(
            f"<tr>"
            f"<td><strong>{f['theme']}</strong></td>"
            f"<td>{f['claim']}</td>"
            f"<td>{f['confidence']}</td>"
            f"<td><code>{f['citation']}</code></td>"
            f"</tr>"
            for f in synth.user_research_findings
        )
        parts.append(
            "<table><thead><tr>"
            "<th>Theme</th><th>What we heard</th><th>Confidence</th><th>Citation</th>"
            "</tr></thead>"
            f"<tbody>{rows}</tbody></table>"
        )
    else:
        parts.append("<p><em>No user-research signal in this run.</em></p>")

    parts.append("<h2>🔎 Key takeaways</h2>")
    parts.append("<ul>" + "".join(f"<li>{k}</li>" for k in synth.key_takeaways) + "</ul>")

    parts.append(appendix_html)
    return "".join(parts)


def _print_prd_proposals(proposals: dict) -> None:
    print("\n═══ PRD SECTION PROPOSALS (for you to paste into the PRD body) ═══")
    print(f"\nPROBLEM:\n  {proposals.get('problem', '')}")
    print(f"\nOBJECTIVE:\n  {proposals.get('objective', '')}")
    print("\nSUCCESS METRICS:")
    for m in proposals.get("success_metrics", []):
        print(f"  - {m}")
    print()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    prd = fetch_prd_by_id(args.prd)
    print(f"PRD: {prd['title']}")
    print(f"Space: {prd['space_key']}\n")

    print("Generating research plan...")
    plan = generate_plan(prd["content"], prd_title=prd["title"])
    print(format_plan(plan))

    if not _confirm_plan(args.auto_approve):
        print("Plan rejected. Exiting.")
        return 1

    methodology_gaps: list[str] = []

    print("\nSearching Confluence for prior work...")
    prior_work = search_prior_work(plan.scope)
    print(format_prior_work(prior_work))

    print("\nGathering Feedback Processing evidence...")
    feedback_evidence = gather_feedback(plan.scope)
    print(format_evidence(feedback_evidence))
    methodology_gaps.extend(feedback_evidence.gaps)

    print("\nSearching Jira ON board...")
    jira_evidence = search_jira(plan.scope)
    print(format_evidence(jira_evidence))
    methodology_gaps.extend(jira_evidence.gaps)

    competitor_names = [c["name"] for c in plan.competitors]
    print(f"\nScraping competitor pages ({len(competitor_names)} competitors)...")
    competitor_evidence = scrape_competitors(competitor_names, plan.scope)
    print(format_evidence(competitor_evidence))
    methodology_gaps.extend(competitor_evidence.gaps)

    print("\nRunning web research (Anthropic web_search)...")
    web_evidence = gather_web(plan.scope, source_hints=plan.sources)
    print(format_evidence(web_evidence))
    methodology_gaps.extend(web_evidence.gaps)

    if methodology_gaps:
        print(f"\n═══ METHODOLOGY GAPS ({len(methodology_gaps)} total) ═══")
        for i, g in enumerate(methodology_gaps, 1):
            print(f"  {i}. {g}")

    print("\nSynthesizing Discovery & Research draft...")
    evidence_list = [
        _prior_work_as_evidence(prior_work),
        feedback_evidence,
        jira_evidence,
        competitor_evidence,
        web_evidence,
    ]
    synth = synthesize(evidence_list, prd_problem=plan.scope, methodology_gaps=methodology_gaps)
    print(f"  market_context: {len(synth.market_context)} chars")
    print(f"  competitive_landscape rows: {len(synth.competitive_landscape)}")
    print(f"  data_findings rows: {len(synth.data_findings)}")
    print(f"  user_research_findings rows: {len(synth.user_research_findings)}")
    print(f"  key_takeaways: {len(synth.key_takeaways)}")

    appendix = build_appendix(
        plan=plan,
        gathered_sources=[e.source for e in evidence_list],
        gaps=methodology_gaps,
    )
    body = _build_discovery_body(synth, appendix)

    _print_prd_proposals(synth.prd_section_proposals)

    if args.publish:
        title = f"DRAFT — Discovery & Research — {prd['title']}"
        print(f"\nPublishing draft to Confluence as child of PRD {args.prd}...")
        result = create_child_page(
            parent_id=prd["id"],
            space_key=prd["space_key"],
            title=title,
            body=body,
        )
        print(f"  Created: {result['url']}")

        if args.persona:
            print(f"\nAppending user-research findings to Persona page {args.persona}...")
            persona_result = append_persona_evidence(
                persona_page_id=args.persona,
                findings=synth.user_research_findings,
                source_prd_id=prd["id"],
                source_prd_title=prd["title"],
            )
            print(f"  Updated to version {persona_result.get('version', {}).get('number', '?')}")
    else:
        print("\n[preview mode] Discovery & Research body assembled but NOT published.")
        print("Run with --publish to create the draft Confluence page.")
        print(f"  Body size: {len(body)} chars")

    return 0


if __name__ == "__main__":
    sys.exit(main())
