"""
Confluence prior-work gatherer — CQL search for related PRDs, research notes,
and meeting notes in the PM's spaces.

The plan refers to "Confluence MCP confluence_search" — Python scripts can't
call MCP directly, but the same underlying search is exposed at Confluence
Cloud's `/rest/api/content/search` endpoint with a CQL query parameter, which
is what we use here.

`relevance_confidence` per result is the gatherer's own assessment, not Claude's —
a keyword-overlap heuristic mapped to Jennifer's calibrated confidence scale.
Phase 5's synthesizer can re-score with judgment if needed.
"""

from dataclasses import dataclass, field

import requests
from requests.auth import HTTPBasicAuth

from config import (
    JIRA_URL,
    JIRA_USERNAME,
    JIRA_API_TOKEN,
    CONFLUENCE_BASE_URL,
    DEFAULT_CONFLUENCE_SPACES,
)
from evidence_gatherers._keywords import extract_keywords, stem


@dataclass
class PriorWorkResult:
    page_id: str
    title: str
    url: str
    last_modified: str
    snippet: str
    relevance_confidence: str  # confident / believe / think / verify_required
    matched_keywords: list[str] = field(default_factory=list)


def _auth() -> HTTPBasicAuth:
    if not JIRA_URL or not JIRA_USERNAME or not JIRA_API_TOKEN:
        raise EnvironmentError("JIRA_URL, JIRA_USERNAME, and JIRA_API_TOKEN must be set in .env")
    return HTTPBasicAuth(JIRA_USERNAME, JIRA_API_TOKEN)


def _build_cql(keywords: list[str], spaces: list[str]) -> str:
    """Build a Confluence CQL query. Keywords joined with OR for recall;
    spaces filter caps the scope so search doesn't sprawl across the whole site."""
    if not keywords:
        raise ValueError("No keywords extracted from problem area — refusing to run an unbounded CQL search.")

    keyword_clause = " OR ".join(f'text ~ "{kw}"' for kw in keywords)
    if spaces:
        space_list = ",".join(spaces)
        return f'(space in ({space_list})) AND type = "page" AND ({keyword_clause})'
    return f'type = "page" AND ({keyword_clause})'


def _score_relevance(title: str, excerpt: str, keywords: list[str]) -> tuple[str, list[str]]:
    """Map distinct-keyword-match count to Jennifer's calibrated confidence scale.

    Calculation: count keywords (after stem-trim) whose stem appears in
    title + excerpt (lowercased).

    Mapping (calibrated to Jennifer's confidence scale — see
    feedback_confidence_language.md in memory):
      matches >= 4 → confident         (strong domain overlap, multiple specific terms)
      matches  2-3 → believe           (moderate overlap, likely related)
      matches == 1 → think              (CQL guaranteed minimum — directional only)
      matches == 0 → verify_required    (defensive — CQL should have filtered these out)

    Why count over ratio: CQL search has already pre-filtered for at least one
    keyword match. Penalizing breadth (ratio = matched / total) under-rates
    pages when the keyword list mixes specific (release, briefs) and general
    (help, ops). Counting distinct matches reflects 'how much overlap', which
    is what the PM actually wants to know when triaging the result list.
    """
    if not keywords:
        return "verify_required", []

    haystack = f"{title} {excerpt}".lower()
    matched = [kw for kw in keywords if stem(kw) in haystack]
    n = len(matched)

    if n >= 4:
        confidence = "confident"
    elif n >= 2:
        confidence = "believe"
    elif n == 1:
        confidence = "think"
    else:
        confidence = "verify_required"
    return confidence, matched


def search_prior_work(
    problem_area: str,
    limit: int = 10,
    spaces: list[str] | None = None,
) -> list[PriorWorkResult]:
    """CQL search for pages related to the given problem area.

    Args:
        problem_area: free-text scope from the research plan (1-2 sentences).
        limit: max results to return (Confluence CQL default cap is 25).
        spaces: list of Confluence space keys; defaults to DEFAULT_CONFLUENCE_SPACES.
    """
    keywords = extract_keywords(problem_area)
    cql = _build_cql(keywords, spaces if spaces is not None else DEFAULT_CONFLUENCE_SPACES)

    resp = requests.get(
        f"{CONFLUENCE_BASE_URL}/rest/api/content/search",
        params={
            "cql": cql,
            "limit": limit,
            "expand": "version,space",
        },
        auth=_auth(),
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()

    results: list[PriorWorkResult] = []
    for item in data.get("results", []):
        title = item.get("title", "")
        excerpt = item.get("excerpt", "") or ""
        page_id = item.get("id", "")
        webui = (item.get("_links") or {}).get("webui", "")
        page_url = f"{CONFLUENCE_BASE_URL}{webui}" if webui else ""
        last_modified = (item.get("version") or {}).get("when", "")

        confidence, matched = _score_relevance(title, excerpt, keywords)
        results.append(PriorWorkResult(
            page_id=page_id,
            title=title,
            url=page_url,
            last_modified=last_modified,
            snippet=excerpt,
            relevance_confidence=confidence,
            matched_keywords=matched,
        ))

    return results


def format_prior_work(results: list[PriorWorkResult]) -> str:
    """Pretty-print prior-work search results for chat display."""
    if not results:
        return "═══ PRIOR WORK ═══\n(no related pages found)\n"

    lines = [f"═══ PRIOR WORK ({len(results)} pages) ═══", ""]
    for i, r in enumerate(results, 1):
        lines.append(f"  {i}. [{r.relevance_confidence}] {r.title}")
        lines.append(f"     {r.url}")
        if r.last_modified:
            lines.append(f"     last modified: {r.last_modified}")
        if r.matched_keywords:
            lines.append(f"     matched: {', '.join(r.matched_keywords)}")
        lines.append("")
    return "\n".join(lines)
