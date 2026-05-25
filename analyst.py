"""
PMDataAnalyst CLI — entry point.

Phase 3 milestone: PRD → research plan → plan approval → internal gather
pipeline (Confluence prior-work + Feedback Processing + Jira ON board) →
print combined evidence. Still preview-only. No synthesis, no Confluence writes.

Usage:
    python analyst.py --prd <confluence-page-id>
    python analyst.py --prd 925892662 --publish        # Phase 5+
    python analyst.py --prd 925892662 --auto-approve   # testing only
"""

import argparse
import sys

from prd_reader import fetch_prd_by_id
from plan_generator import generate_plan, format_plan
from evidence_gatherers import format_evidence
from evidence_gatherers.confluence_prior_work import search_prior_work, format_prior_work
from evidence_gatherers.feedback_reader import gather_feedback
from evidence_gatherers.jira_searcher import search_jira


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
    return parser.parse_args(argv)


def _confirm_plan(auto_approve: bool) -> bool:
    if auto_approve:
        print("[--auto-approve] Skipping plan approval prompt.")
        return True
    answer = input("\nApprove this plan? [y/N] ").strip().lower()
    return answer in ("y", "yes")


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

    print("\nSearching Confluence for prior work...")
    prior_work = search_prior_work(plan.scope)
    print(format_prior_work(prior_work))

    print("\nGathering Feedback Processing evidence...")
    feedback_evidence = gather_feedback(plan.scope)
    print(format_evidence(feedback_evidence))

    print("\nSearching Jira ON board...")
    jira_evidence = search_jira(plan.scope)
    print(format_evidence(jira_evidence))

    return 0


if __name__ == "__main__":
    sys.exit(main())
