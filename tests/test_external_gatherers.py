"""
Shape-correctness smoke tests for the external evidence gatherers.

These verify the Evidence contract and graceful-degradation behavior.
They do NOT test scraping accuracy — sites change; that's a fragility we
accept by design (research-brief risk #2).

Both gatherers make real network calls. Web research additionally makes a
paid Anthropic web_search call (~$0.01-$0.05 per test run depending on how
many searches Claude triggers within MAX_WEB_SEARCHES=4). Skip via
`pytest -m "not paid"` if you don't want the spend.

Run from PMDataAnalyst/:  pytest tests/test_external_gatherers.py -v
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from evidence_gatherers import Evidence, Finding
from evidence_gatherers.competitor_scraper import scrape_competitors
from evidence_gatherers.web_research import gather_web


PROBLEM_AREA = (
    "How HCM and ATS vendors communicate product release changes to HR admins — "
    "release notes structure, help guide update cadence, and AI-drafted comms."
)


def _assert_evidence_shape(evidence: Evidence) -> None:
    assert isinstance(evidence, Evidence)
    assert isinstance(evidence.source, str) and evidence.source
    assert isinstance(evidence.found, bool)
    assert isinstance(evidence.findings, list)
    assert isinstance(evidence.gaps, list)
    for f in evidence.findings:
        assert isinstance(f, Finding)
        assert f.claim, "finding.claim required"
        assert f.citation, "finding.citation required"
        assert f.confidence in {"confident", "believe", "think", "verify_required"}


# ---------- competitor_scraper ----------

def test_competitor_scraper_returns_evidence_shape():
    """Real-fetch against BambooHR — a stable, static-HTML competitor site."""
    evidence = scrape_competitors(["BambooHR"], PROBLEM_AREA)
    _assert_evidence_shape(evidence)


def test_competitor_scraper_surfaces_unreachable_as_gap():
    """Deliberately-failing competitor: bogus name → no usable domain → gap, no crash."""
    evidence = scrape_competitors(["ZZZNotARealCompanyXYZ123"], PROBLEM_AREA)
    _assert_evidence_shape(evidence)
    assert evidence.findings == [], "bogus competitor should produce no findings"
    assert evidence.gaps, "bogus competitor must produce a named gap"
    assert any("ZZZNotARealCompanyXYZ123" in g for g in evidence.gaps), \
        "gap must name the failed competitor"


def test_competitor_scraper_handles_empty_list():
    evidence = scrape_competitors([], PROBLEM_AREA)
    _assert_evidence_shape(evidence)
    assert evidence.findings == []
    assert evidence.gaps, "empty competitor list must produce a named gap"


# ---------- web_research ----------

@pytest.mark.paid
def test_web_research_returns_evidence_shape():
    """Real Anthropic web_search call. Costs ~$0.01-$0.05 per run."""
    plan_sources = [
        {
            "name": "SHRM — release communication norms",
            "query": "release notes HCM ATS vendor communication",
            "rationale": "Industry context on how HR software buyers expect release comms.",
        },
    ]
    evidence = gather_web(PROBLEM_AREA, source_hints=plan_sources)
    _assert_evidence_shape(evidence)
    # Either findings or gaps must be populated — silent empty is a contract violation.
    assert evidence.findings or evidence.gaps, \
        "web_research must produce findings or gaps; never silent empty"
