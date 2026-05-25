"""
Shape-correctness smoke tests for the internal evidence gatherers.

These verify the contract (Evidence dataclass shape, citation/confidence
presence, graceful gap-surfacing) — NOT the accuracy of findings, which is
non-deterministic Claude output.

Run from PMDataAnalyst/:  pytest tests/test_internal_gatherers.py -v
"""

import os
import sys

# Make PMDataAnalyst/ importable when pytest is invoked from inside tests/.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from evidence_gatherers import Evidence, Finding
from evidence_gatherers.feedback_reader import gather_feedback
from evidence_gatherers.jira_searcher import search_jira


PROBLEM_AREA = (
    "Resume parsing accuracy for applicants applying to hourly roles "
    "via the Auris ATS — parsing speed, field coverage, error handling."
)


def _assert_evidence_shape(evidence: Evidence) -> None:
    """Every gatherer must return this contract regardless of source state."""
    assert isinstance(evidence, Evidence)
    assert isinstance(evidence.source, str) and evidence.source, "source label required"
    assert isinstance(evidence.found, bool)
    assert isinstance(evidence.findings, list)
    assert isinstance(evidence.gaps, list)
    for f in evidence.findings:
        assert isinstance(f, Finding)
        assert f.claim, "finding.claim required"
        assert f.citation, "finding.citation required (schema-enforced)"
        assert f.confidence in {"confident", "believe", "think", "verify_required"}, \
            f"unknown confidence label: {f.confidence}"


# ---------- feedback_reader ----------

def test_feedback_reader_returns_evidence_shape():
    """Real-data run: confirms the gatherer returns the contract."""
    evidence = gather_feedback(PROBLEM_AREA)
    _assert_evidence_shape(evidence)


def test_feedback_reader_handles_missing_source(monkeypatch):
    """Disabled-source path: rename the data dir, verify graceful gap surfacing."""
    from pathlib import Path
    import evidence_gatherers.feedback_reader as fr

    monkeypatch.setattr(fr, "FEEDBACK_PROCESSING_PATH", Path("/nonexistent/path/feedback"))
    evidence = gather_feedback(PROBLEM_AREA)

    assert evidence.found is False, "missing source must surface as found=False"
    assert evidence.gaps, "missing source must produce a named gap"
    assert any("not accessible" in g.lower() or "not found" in g.lower() for g in evidence.gaps), \
        f"gap should name the access failure; got: {evidence.gaps}"


# ---------- jira_searcher ----------

def test_jira_searcher_returns_evidence_shape():
    """Real-data run against the ON board."""
    evidence = search_jira(PROBLEM_AREA)
    _assert_evidence_shape(evidence)


def test_jira_searcher_handles_empty_keywords():
    """Garbage-in path: scope that yields no keywords returns the gap, not a crash."""
    # All-stopword scope produces zero keywords after filtering.
    evidence = search_jira("the and or but if")
    _assert_evidence_shape(evidence)
    assert evidence.findings == [], "no-keyword scope should produce empty findings"
    assert evidence.gaps, "no-keyword scope should name the gap"
