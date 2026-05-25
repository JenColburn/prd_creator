"""
Web research gatherer — uses Anthropic's server-side `web_search_20250305`
tool to query industry publications (SHRM, HR Brew, HR Executive, Workology),
G2/Capterra review pages, and general web sources for the problem area.

The web_search tool is fully server-managed: Claude decides when to search
based on the problem area + plan source hints, then calls a separate
`finalize_findings` tool with the structured output. We bound cost with
`max_uses` on web_search and `max_tokens` on the message.

GRACEFUL DEGRADATION (research-brief risk #2 mitigation):
- Per-source gaps go into Evidence.gaps; never silent.
- G2/Capterra are known to block automated access. If Claude's web_search
  surfaces nothing from them, the finalize tool records that as a named gap.
- Forum/Reddit content is flagged confidence=think per the anecdotal rule.
"""

import anthropic

from config import ANTHROPIC_API_KEY, CLAUDE_MODEL
from evidence_gatherers import Evidence, Finding


client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


# Cap web_search invocations per call. Each search is metered cost.
# 4 is sized to cover: 1-2 industry-pub queries + 1 G2/Capterra attempt +
# 1 buffer for plan-named source URLs.
MAX_WEB_SEARCHES = 4


# Server-managed web search tool — Anthropic executes the search and feeds
# results back to Claude in the same response stream. No client fulfillment.
WEB_SEARCH_TOOL = {
    "type": "web_search_20250305",
    "name": "web_search",
    "max_uses": MAX_WEB_SEARCHES,
}


FINALIZE_TOOL = {
    "name": "finalize_web_findings",
    "description": (
        "Once you have gathered enough from web_search, call this to record "
        "structured findings and any per-source gaps."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "findings": {
                "type": "array",
                "minItems": 0,
                "maxItems": 8,
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {
                            "type": "string",
                            "description": (
                                "1-2 short sentences. Plain English, active voice. "
                                "Name source publication / company concretely."
                            ),
                        },
                        "citation": {
                            "type": "string",
                            "description": (
                                "URL of the source page web_search returned. "
                                "Must be a real URL from the search results — do not invent."
                            ),
                        },
                        "confidence": {
                            "type": "string",
                            "enum": ["confident", "believe", "think", "verify_required"],
                            "description": (
                                "confident = mainstream industry pub (SHRM, HR Brew, vendor "
                                "official page) with explicit factual claim; "
                                "believe = clear claim from a known but smaller publication; "
                                "think = forum/Reddit/blog (anecdotal — per Jennifer's standing rule); "
                                "verify_required = ambiguous source or single passing mention."
                            ),
                        },
                        "raw_excerpt": {
                            "type": "string",
                            "description": "Verbatim text from the source, max ~40 words.",
                        },
                    },
                    "required": ["claim", "citation", "confidence", "raw_excerpt"],
                },
            },
            "gaps": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Per-source failure notes. Always name G2/Capterra explicitly "
                    "if they returned no useful content — they actively block "
                    "automated access, manual review may be needed."
                ),
            },
        },
        "required": ["findings", "gaps"],
    },
}


def _build_user_prompt(problem_area: str, source_hints: list[dict]) -> str:
    parts = [f"PROBLEM AREA: {problem_area}", ""]
    if source_hints:
        parts.append("PLAN-NAMED SOURCE HINTS (from the research plan — consider these):")
        for s in source_hints:
            name = s.get("name", "")
            query = s.get("query", "")
            rationale = s.get("rationale", "")
            parts.append(f"  - {name}")
            parts.append(f"    query/url: {query}")
            parts.append(f"    why: {rationale}")
        parts.append("")
    parts.append(
        "Use web_search to find industry-publication takes (SHRM, HR Brew, HR Executive, "
        "Workology), G2/Capterra review angles where reachable, and other public sources "
        "that touch the problem area. Then call finalize_web_findings with structured "
        "findings (citation = real URL from your search results, never invented) and "
        "named gaps for any source you tried but couldn't get useful content from."
    )
    return "\n".join(parts)


def _extract_finalize_input(response) -> dict:
    """Pull the finalize_web_findings tool_use block out of the response. If
    Claude exhausted searches without finalizing, raise — caller turns it into a gap."""
    for block in response.content:
        if getattr(block, "type", None) == "tool_use" and block.name == "finalize_web_findings":
            return block.input
    raise RuntimeError(
        "Web research call returned no finalize_web_findings tool_use — "
        "Claude may have hit max_uses without converging. Raw stop_reason: "
        f"{getattr(response, 'stop_reason', '?')}"
    )


def gather_web(problem_area: str, source_hints: list[dict] | None = None) -> Evidence:
    """Run Anthropic web_search + finalize, return Evidence.

    Args:
        problem_area: free-text scope from the research plan.
        source_hints: optional list of {name, query, rationale} from plan.sources
            so Claude knows what the planner thought to look at.
    """
    source_label = "Web research (Anthropic web_search)"

    system = (
        "You are doing web research for Jennifer Colburn (Sr PM, Auris.io). "
        "She's writing a Discovery & Research page for a PRD. Find industry-pub "
        "perspectives, competitor public statements, and analyst takes on the "
        "problem area. Be conservative: only record findings backed by real "
        "search results, never invented. Forum/Reddit content gets confidence "
        "'think' (anecdotal). Call finalize_web_findings once you've done "
        "1-4 searches and have enough."
    )

    user = _build_user_prompt(problem_area, source_hints or [])

    try:
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=4096,
            system=system,
            tools=[WEB_SEARCH_TOOL, FINALIZE_TOOL],
            messages=[{"role": "user", "content": user}],
        )
    except anthropic.APIError as e:
        return Evidence(
            source=source_label,
            found=False,
            gaps=[f"Anthropic API error during web_research: {e}"],
        )

    try:
        finalized = _extract_finalize_input(response)
    except RuntimeError as e:
        return Evidence(source=source_label, found=False, gaps=[str(e)])

    findings = [
        Finding(
            claim=f["claim"],
            citation=f["citation"],
            confidence=f["confidence"],
            raw_excerpt=f.get("raw_excerpt", ""),
        )
        for f in finalized.get("findings", [])
    ]

    return Evidence(
        source=source_label,
        found=bool(findings) or bool(finalized.get("gaps")),
        findings=findings,
        gaps=finalized.get("gaps", []),
    )
