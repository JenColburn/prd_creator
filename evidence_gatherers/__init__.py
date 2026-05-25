"""
evidence_gatherers — one module per source. Every gatherer returns the
canonical Evidence shape below so the synthesizer can combine outputs uniformly.

CONFIDENCE SCALE (Jennifer's calibrated language — see
feedback_confidence_language.md in memory):
    confident          90%+      strong signal, multiple corroborating sources
    believe            70-89%    likely true; one source or partial corroboration
    think              55-69%    plausible; directional signal only
    verify_required    <55%      flagged for manual confirmation

A gatherer that can't reach its source returns Evidence(found=False, gaps=[...])
with a named reason. Never silent failure — gaps surface in the methodology
appendix in Phase 5.
"""

from dataclasses import dataclass, field
from typing import Literal


Confidence = Literal["confident", "believe", "think", "verify_required"]


@dataclass
class Finding:
    """One discrete claim from a gathered source. Schema enforcement happens
    upstream in Claude tool-use calls; this is the canonical Python shape."""
    claim: str
    citation: str           # URL, file path + row/entry ID, or Jira ticket key
    confidence: Confidence
    raw_excerpt: str = ""   # verbatim text the claim was extracted from


@dataclass
class Evidence:
    """Contract every gatherer returns. The synthesizer (Phase 5) combines
    these across all sources; the methodology appendix reads `gaps`."""
    source: str             # human-readable source name, e.g. "Feedback Processing (aha_list_ideas)"
    findings: list[Finding] = field(default_factory=list)
    found: bool = True      # False if the source was unreachable
    gaps: list[str] = field(default_factory=list)


def format_evidence(evidence: Evidence) -> str:
    """Pretty-print one Evidence for chat preview."""
    header = f"═══ {evidence.source} ═══"
    status = "FOUND" if evidence.found else "NOT FOUND"
    lines = [header, f"  status: {status}"]

    if evidence.findings:
        lines.append(f"  findings ({len(evidence.findings)}):")
        for i, f in enumerate(evidence.findings, 1):
            lines.append(f"    {i}. [{f.confidence}] {f.claim}")
            lines.append(f"       cite: {f.citation}")
    else:
        lines.append("  findings: (none)")

    if evidence.gaps:
        lines.append(f"  gaps ({len(evidence.gaps)}):")
        for g in evidence.gaps:
            lines.append(f"    - {g}")

    return "\n".join(lines)
