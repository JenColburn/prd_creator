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

import re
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


# Common English stopwords + PM-doc filler we don't want to query on.
# Calibrated by hand to drop high-frequency low-signal terms. PM-specific
# adds ("prd", "objective", "scope") and verb/adjective filler ("researching",
# "experience", "comparable") cut the words that appear in nearly every PRD
# scope statement without adding domain signal.
STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "for", "to",
    "of", "in", "on", "at", "by", "with", "without", "from", "into", "onto",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "doing", "this", "that", "these", "those", "it",
    "its", "as", "we", "our", "us", "you", "your", "they", "them", "their",
    "can", "will", "would", "should", "could", "may", "might", "must",
    "not", "no", "so", "such", "than", "very", "more", "less", "most",
    "all", "any", "some", "each", "every", "other", "another",
    "how", "when", "where", "why", "what", "which", "who", "whom",
    "about", "around", "between", "across", "through", "during", "after",
    "before", "above", "below", "under", "over",
    # PM-doc filler that shows up in scope sentences without being domain signal
    "prd", "problem", "objective", "scope", "research", "discovery",
    "context", "background", "summary", "overview", "researching",
    "teams", "team", "experience", "internal", "external", "comparable",
    "industry", "norms", "specifically", "generating", "boundaries",
    "tooling", "adoption", "friction", "platforms", "handoffs", "features",
    "examining", "exploring", "understanding", "evaluating",
}

KEYWORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z\-]{2,}")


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


def _extract_keywords(text: str, max_keywords: int = 8) -> list[str]:
    """Lowercase, drop stopwords, take the first N distinct meaningful tokens."""
    seen: set[str] = set()
    out: list[str] = []
    for match in KEYWORD_PATTERN.findall(text or ""):
        token = match.lower()
        if token in STOPWORDS or token in seen:
            continue
        seen.add(token)
        out.append(token)
        if len(out) >= max_keywords:
            break
    return out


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


def _stem(word: str) -> str:
    """Strip trailing 's' so 'briefs' matches 'brief'. Pragmatic v1 stemmer —
    no need for a real linguistic stemmer at this volume."""
    return word.rstrip("s") if len(word) > 3 else word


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
    matched = [kw for kw in keywords if _stem(kw) in haystack]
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
    keywords = _extract_keywords(problem_area)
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
