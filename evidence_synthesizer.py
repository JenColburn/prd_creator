"""
Evidence synthesizer — combines gathered Evidence into a structured
Discovery & Research draft via Claude tool-use.

Schema enforces citation + confidence per finding. The synthesizer system
prompt (prompts/synthesizer_template.txt) embeds two of Jennifer's prior
pages as voice few-shots — voice match is the metric that fails first
without them.

Output shape matches the section structure of Jennifer's prior Discovery
pages (page 917012488 is the strongest reference):
  - market_context (narrative)
  - competitive_landscape (table rows)
  - data_findings (table rows)
  - user_research_findings (anecdotal-flagged feedback / forum signal)
  - key_takeaways (3-5 bullets)
  - prd_section_proposals (Problem / Objective / Success Metrics — for chat output, not the draft page)
"""

from dataclasses import dataclass, field

import anthropic

from config import ANTHROPIC_API_KEY, CLAUDE_MODEL, PROMPTS_DIR
from evidence_gatherers import Evidence


client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


# Schema is deliberately strict — citation and confidence are REQUIRED on
# every claim-bearing item. Missing either is a schema violation, not a
# tone failure. The synthesizer cannot produce uncited claims.
SYNTHESIZE_TOOL = {
    "name": "synthesize_discovery_and_research",
    "description": (
        "Produce a structured Discovery & Research draft from gathered evidence. "
        "Every claim-bearing field requires a citation (URL or file path) and a "
        "calibrated confidence label. Voice should match the system-prompt few-shots."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "market_context": {
                "type": "string",
                "description": (
                    "Narrative section: 3-6 short paragraphs naming the problem area, "
                    "industry framing, and what the evidence collectively shows. Inline "
                    "citations in parens — e.g. '(HR Morning, hrmorning.com/articles/hris-vendor-questions)'. "
                    "Plain English, active voice, Jennifer's conversational PM voice. "
                    "Hedge honestly when signal is directional only."
                ),
            },
            "competitive_landscape": {
                "type": "array",
                "minItems": 0,
                "maxItems": 6,
                "items": {
                    "type": "object",
                    "properties": {
                        "competitor": {"type": "string", "description": "Company name."},
                        "what_they_do": {
                            "type": "string",
                            "description": "What they offer in this problem area. Plain English, concrete.",
                        },
                        "our_gap_or_opportunity": {
                            "type": "string",
                            "description": "Honest read of where Auris stands vs. them.",
                        },
                        "citation": {
                            "type": "string",
                            "description": "URL or source name from the evidence — never invented.",
                        },
                        "confidence": {
                            "type": "string",
                            "enum": ["confident", "believe", "think", "verify_required"],
                        },
                    },
                    "required": [
                        "competitor", "what_they_do", "our_gap_or_opportunity",
                        "citation", "confidence",
                    ],
                },
            },
            "data_findings": {
                "type": "array",
                "minItems": 0,
                "maxItems": 8,
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {
                            "type": "string",
                            "description": (
                                "One quantitative or factual claim. Name the number / fact "
                                "concretely. Hedge with 'reportedly' / 'directionally' when "
                                "the underlying source is vendor-cited or unverified."
                            ),
                        },
                        "citation": {"type": "string", "description": "Source URL or file path."},
                        "confidence": {
                            "type": "string",
                            "enum": ["confident", "believe", "think", "verify_required"],
                        },
                        "verify_note": {
                            "type": "string",
                            "description": (
                                "Optional — if confidence < confident, name what would need "
                                "to be checked before publishing this claim."
                            ),
                        },
                    },
                    "required": ["claim", "citation", "confidence"],
                },
            },
            "user_research_findings": {
                "type": "array",
                "minItems": 0,
                "maxItems": 6,
                "items": {
                    "type": "object",
                    "properties": {
                        "theme": {
                            "type": "string",
                            "description": "Short theme name (e.g., 'Mobile applicants drop off on long forms').",
                        },
                        "claim": {
                            "type": "string",
                            "description": "1-2 sentences naming what users are signaling.",
                        },
                        "citation": {
                            "type": "string",
                            "description": (
                                "Source — Feedback Processing entry IDs, Jira ticket keys, or "
                                "forum URLs. Forum/Reddit signal must carry confidence='think'."
                            ),
                        },
                        "confidence": {
                            "type": "string",
                            "enum": ["confident", "believe", "think", "verify_required"],
                        },
                    },
                    "required": ["theme", "claim", "citation", "confidence"],
                },
            },
            "key_takeaways": {
                "type": "array",
                "minItems": 3,
                "maxItems": 5,
                "items": {"type": "string"},
                "description": (
                    "3-5 plain-English takeaways the PRD reader should leave with. "
                    "Each is a claim, not a category — name what we know and what's still "
                    "open. Voice: Jennifer's conversational PM voice."
                ),
            },
            "prd_section_proposals": {
                "type": "object",
                "description": (
                    "Three short proposals for the PRD body itself. These are printed to chat "
                    "for Jennifer to manually copy into the PRD; they DO NOT auto-write."
                ),
                "properties": {
                    "problem": {"type": "string", "description": "2-4 sentences naming the problem in user terms."},
                    "objective": {"type": "string", "description": "1-3 sentences naming what success means."},
                    "success_metrics": {
                        "type": "array",
                        "minItems": 2,
                        "maxItems": 5,
                        "items": {"type": "string"},
                        "description": "Concrete metrics — quantitative where possible, named binary outcomes otherwise.",
                    },
                },
                "required": ["problem", "objective", "success_metrics"],
            },
        },
        "required": [
            "market_context", "competitive_landscape", "data_findings",
            "user_research_findings", "key_takeaways", "prd_section_proposals",
        ],
    },
}


@dataclass
class SynthesisOutput:
    market_context: str
    competitive_landscape: list[dict]
    data_findings: list[dict]
    user_research_findings: list[dict]
    key_takeaways: list[str]
    prd_section_proposals: dict


def _load_system_prompt() -> str:
    return (PROMPTS_DIR / "synthesizer_template.txt").read_text()


def _format_evidence_for_synthesizer(evidence_list: list[Evidence]) -> str:
    """Flatten the gathered Evidence into a structured input block."""
    parts = []
    for e in evidence_list:
        parts.append(f"=== SOURCE: {e.source} ===")
        parts.append(f"found: {e.found}")
        if e.findings:
            for i, f in enumerate(e.findings, 1):
                parts.append(
                    f"  [{i}] ({f.confidence}) {f.claim}\n"
                    f"      cite: {f.citation}\n"
                    f"      excerpt: {f.raw_excerpt}"
                )
        else:
            parts.append("  (no findings)")
        if e.gaps:
            parts.append("  gaps:")
            for g in e.gaps:
                parts.append(f"    - {g}")
        parts.append("")
    return "\n".join(parts)


def synthesize(
    evidence_list: list[Evidence],
    prd_problem: str,
    methodology_gaps: list[str],
) -> SynthesisOutput:
    """Call Claude with all gathered evidence; return structured synthesis."""
    system = _load_system_prompt()

    user = (
        f"PRD PROBLEM AREA:\n{prd_problem}\n\n"
        f"GATHERED EVIDENCE:\n\n{_format_evidence_for_synthesizer(evidence_list)}\n"
        f"METHODOLOGY GAPS (already surfaced by gatherers):\n"
        + "\n".join(f"  - {g}" for g in methodology_gaps)
        + "\n\n"
        "Synthesize. Every claim must carry a citation that exists in the evidence above — "
        "do NOT invent sources. If the evidence doesn't support a section, return that "
        "section's list empty rather than padding."
    )

    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=8192,
        system=system,
        tools=[SYNTHESIZE_TOOL],
        tool_choice={"type": "tool", "name": "synthesize_discovery_and_research"},
        messages=[{"role": "user", "content": user}],
    )

    tool_use_block = next(b for b in response.content if b.type == "tool_use")
    payload = tool_use_block.input

    required = (
        "market_context", "competitive_landscape", "data_findings",
        "user_research_findings", "key_takeaways", "prd_section_proposals",
    )
    missing = [k for k in required if k not in payload]
    if missing:
        print(f"  [warn] synthesizer: schema-required fields missing from Claude response: {missing}")

    return SynthesisOutput(
        market_context=payload.get("market_context", ""),
        competitive_landscape=payload.get("competitive_landscape", []),
        data_findings=payload.get("data_findings", []),
        user_research_findings=payload.get("user_research_findings", []),
        key_takeaways=payload.get("key_takeaways", []),
        prd_section_proposals=payload.get("prd_section_proposals", {}),
    )
