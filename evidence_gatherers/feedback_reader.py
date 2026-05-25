"""
Feedback Processing gatherer — reads the Aha! ideas CSVs in
FeedbackProcessing/, filters to entries that mention the problem-area
keywords, then asks Claude (tool-use) to cluster matched entries into
3-5 themes with calibrated confidence.

Citation shape: "<csv_filename>#<Idea reference>" — preserves file + row
provenance without dumping the whole CSV row into the synthesizer later.

Failure modes (all return Evidence(found=False, gaps=[...]) or
Evidence(found=True, findings=[], gaps=[...]) — never silent):
- FEEDBACK_PROCESSING_PATH missing
- No aha_list_ideas_*.csv in path
- Zero rows matched the keywords
"""

import csv
import glob
from dataclasses import asdict

import anthropic

from config import ANTHROPIC_API_KEY, CLAUDE_MODEL, FEEDBACK_PROCESSING_PATH
from evidence_gatherers import Evidence, Finding
from evidence_gatherers._keywords import extract_keywords, stem


client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


CSV_GLOB = "aha_list_ideas_*.csv"
MAX_ROWS_TO_CLUSTER = 60  # cap context for the clustering call


THEME_CLUSTER_TOOL = {
    "name": "cluster_feedback_themes",
    "description": (
        "Group the matched feedback entries into 3-5 themes. Each theme is a "
        "claim about what the feedback signals, with a confidence label and a "
        "list of supporting Idea reference IDs."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "themes": {
                "type": "array",
                "minItems": 1,
                "maxItems": 5,
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {
                            "type": "string",
                            "description": (
                                "1-2 short sentences naming the theme as a "
                                "claim. Plain English, active voice, Jennifer's voice."
                            ),
                        },
                        "confidence": {
                            "type": "string",
                            "enum": ["confident", "believe", "think", "verify_required"],
                            "description": (
                                "confident = 5+ supporting entries with consistent signal; "
                                "believe = 3-4 with consistent signal; "
                                "think = 2 with directional signal; "
                                "verify_required = 1 or contradictory entries."
                            ),
                        },
                        "supporting_idea_refs": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                            "description": "Idea reference IDs (e.g. 'ON-I-7', 'TA-I-251').",
                        },
                        "raw_excerpt": {
                            "type": "string",
                            "description": (
                                "One representative quote from one supporting entry — "
                                "verbatim, used by the synthesizer for citation."
                            ),
                        },
                    },
                    "required": ["claim", "confidence", "supporting_idea_refs", "raw_excerpt"],
                },
            },
        },
        "required": ["themes"],
    },
}


def _find_latest_csv() -> str | None:
    """Return path to the newest aha_list_ideas CSV, or None if none exist."""
    if not FEEDBACK_PROCESSING_PATH.exists():
        return None
    matches = sorted(glob.glob(str(FEEDBACK_PROCESSING_PATH / CSV_GLOB)))
    return matches[-1] if matches else None


def _row_matches(row: dict, keywords: list[str]) -> bool:
    """True if any keyword stem appears in the idea name or categories."""
    haystack = " ".join([
        row.get("Idea name", ""),
        row.get("Idea categories", ""),
    ]).lower()
    return any(stem(kw) in haystack for kw in keywords)


def _read_matched_rows(csv_path: str, keywords: list[str]) -> list[dict]:
    matched: list[dict] = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if _row_matches(row, keywords):
                matched.append(row)
    return matched


def _format_rows_for_claude(rows: list[dict]) -> str:
    lines = []
    for row in rows[:MAX_ROWS_TO_CLUSTER]:
        ref = row.get("Idea reference", "")
        name = row.get("Idea name", "")
        status = row.get("Idea status", "")
        votes = row.get("Idea votes", "")
        lines.append(f"[{ref}] ({status}, votes={votes}) {name}")
    return "\n".join(lines)


def _cluster_themes(rows: list[dict], problem_area: str) -> list[dict]:
    """Ask Claude to cluster matched rows into 3-5 themes via tool-use."""
    system = (
        "You are analyzing client feedback for Jennifer Colburn (Sr PM, Auris.io). "
        "The entries below are Aha! ideas that matched the problem area's keywords. "
        "Cluster them into 3-5 themes that describe what clients are actually asking for. "
        "Each theme is a CLAIM, not a category — say what the feedback signals, with the "
        "confidence label calibrated to entry count and signal consistency. "
        "Reference IDs (e.g. 'TA-I-251') are the citation — every theme must list which "
        "IDs support it. Plain English, active voice, no buzzwords."
    )
    user = (
        f"PROBLEM AREA: {problem_area}\n\n"
        f"MATCHED FEEDBACK ENTRIES ({len(rows)} total, showing up to {MAX_ROWS_TO_CLUSTER}):\n\n"
        f"{_format_rows_for_claude(rows)}"
    )

    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=2048,
        system=system,
        tools=[THEME_CLUSTER_TOOL],
        tool_choice={"type": "tool", "name": "cluster_feedback_themes"},
        messages=[{"role": "user", "content": user}],
    )
    tool_use_block = next(b for b in response.content if b.type == "tool_use")
    return tool_use_block.input["themes"]


def gather_feedback(problem_area: str) -> Evidence:
    """Read Feedback Processing CSVs and cluster matching entries into themes."""
    source_label = "Feedback Processing (aha_list_ideas)"

    csv_path = _find_latest_csv()
    if csv_path is None:
        return Evidence(
            source=source_label,
            found=False,
            gaps=[
                f"Feedback Processing data not accessible at expected path "
                f"({FEEDBACK_PROCESSING_PATH}). No aha_list_ideas CSV found."
            ],
        )

    keywords = extract_keywords(problem_area)
    if not keywords:
        return Evidence(
            source=source_label,
            found=True,
            gaps=["Problem area produced no usable keywords; feedback filter not run."],
        )

    rows = _read_matched_rows(csv_path, keywords)
    if not rows:
        return Evidence(
            source=source_label,
            found=True,
            gaps=[
                f"No feedback entries in {csv_path.split('/')[-1]} matched keywords "
                f"{keywords}. Source was reachable; signal is genuinely absent."
            ],
        )

    themes = _cluster_themes(rows, problem_area)
    csv_name = csv_path.split("/")[-1]

    findings = [
        Finding(
            claim=t["claim"],
            citation=f"{csv_name}#{','.join(t['supporting_idea_refs'])}",
            confidence=t["confidence"],
            raw_excerpt=t.get("raw_excerpt", ""),
        )
        for t in themes
    ]

    return Evidence(source=source_label, found=True, findings=findings, gaps=[])
