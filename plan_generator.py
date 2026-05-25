"""
Plan generator — given a PRD's text, produce a research plan via Claude tool-use.

The plan is what PMDataAnalyst executes in the gather phase. It names sources
to query, competitors to consider, and expected gaps. Jennifer approves or
rejects the plan in chat before any gathering runs.

Tool-use enforces the schema: every field below is required. If Claude
returns a malformed response, the SDK raises before we get here.
"""

from dataclasses import dataclass

import anthropic

from config import ANTHROPIC_API_KEY, CLAUDE_MODEL, PROMPTS_DIR


client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


PLAN_TOOL = {
    "name": "generate_research_plan",
    "description": (
        "Produce a structured research plan for a PRD. Names the problem scope, "
        "the sources to query (internal + external), the competitors to consider, "
        "and the expected gaps. The plan is reviewed by the PM before execution."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "scope": {
                "type": "string",
                "description": (
                    "1-2 sentences naming the problem area in plain English and the "
                    "boundaries of what we are researching."
                ),
            },
            "sources": {
                "type": "array",
                "minItems": 4,
                "maxItems": 8,
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": (
                                "Specific source name (e.g. 'Feedback Processing intake notes', "
                                "'Jira ON board — bug patterns', 'Confluence ATSOnboard space — "
                                "prior PRDs'). Not a generic category."
                            ),
                        },
                        "query": {
                            "type": "string",
                            "description": (
                                "The actual search string, JQL, CQL, file path, or URL the "
                                "gatherer should use."
                            ),
                        },
                        "rationale": {
                            "type": "string",
                            "description": (
                                "Why this source for this problem. What we expect to find."
                            ),
                        },
                    },
                    "required": ["name", "query", "rationale"],
                },
            },
            "competitors": {
                "type": "array",
                "minItems": 2,
                "maxItems": 4,
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Company name (e.g. 'BambooHR', 'Rippling').",
                        },
                        "why_relevant": {
                            "type": "string",
                            "description": (
                                "What product surface or behavior makes this competitor "
                                "relevant to the PRD's problem area."
                            ),
                        },
                    },
                    "required": ["name", "why_relevant"],
                },
            },
            "expected_gaps": {
                "type": "array",
                "minItems": 3,
                "maxItems": 5,
                "items": {"type": "string"},
                "description": (
                    "Plain-English statements about what we likely will NOT find and why. "
                    "Seeds the methodology appendix later."
                ),
            },
        },
        "required": ["scope", "sources", "competitors", "expected_gaps"],
    },
}


@dataclass
class ResearchPlan:
    scope: str
    sources: list[dict]
    competitors: list[dict]
    expected_gaps: list[str]


def _load_system_prompt() -> str:
    return (PROMPTS_DIR / "plan_template.txt").read_text()


def generate_plan(prd_text: str, prd_title: str = "") -> ResearchPlan:
    """Generate a research plan from PRD page text via Claude tool-use."""
    system = _load_system_prompt()

    user_content = (
        f"PRD TITLE: {prd_title}\n\n"
        f"PRD CONTENT:\n{prd_text}"
        if prd_title
        else prd_text
    )

    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=2048,
        system=system,
        tools=[PLAN_TOOL],
        tool_choice={"type": "tool", "name": "generate_research_plan"},
        messages=[{"role": "user", "content": user_content}],
    )

    tool_use_block = next(b for b in response.content if b.type == "tool_use")
    payload = tool_use_block.input

    # Defensive: Anthropic's tool-use schema enforcement is best-effort, not
    # guaranteed. Surface a warning when a required field is missing rather
    # than crashing — but log it so Phase 6 validation can see it.
    missing = [k for k in ("scope", "sources", "competitors", "expected_gaps") if k not in payload]
    if missing:
        print(f"  [warn] plan_generator: schema-required fields missing from Claude response: {missing}")

    return ResearchPlan(
        scope=payload.get("scope", ""),
        sources=payload.get("sources", []),
        competitors=payload.get("competitors", []),
        expected_gaps=payload.get("expected_gaps", []),
    )


def format_plan(plan: ResearchPlan) -> str:
    """Pretty-print the plan for chat display."""
    lines = ["═══ RESEARCH PLAN ═══", "", f"SCOPE: {plan.scope}", ""]

    lines.append(f"SOURCES ({len(plan.sources)}):")
    for i, src in enumerate(plan.sources, 1):
        lines.append(f"  {i}. {src['name']}")
        lines.append(f"     query: {src['query']}")
        lines.append(f"     why:   {src['rationale']}")
    lines.append("")

    lines.append(f"COMPETITORS ({len(plan.competitors)}):")
    for i, comp in enumerate(plan.competitors, 1):
        lines.append(f"  {i}. {comp['name']} — {comp['why_relevant']}")
    lines.append("")

    lines.append(f"EXPECTED GAPS ({len(plan.expected_gaps)}):")
    for i, gap in enumerate(plan.expected_gaps, 1):
        lines.append(f"  {i}. {gap}")
    lines.append("")

    return "\n".join(lines)
