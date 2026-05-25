"""
Competitor scraper — fetch competitor homepage + obvious product pages and
extract feature claims relevant to the problem area via Claude tool-use.

v1 is static-only. JS-rendered sites surface as a gap; Playwright is a
v2 candidate documented in implementation-plan.md.

Per-competitor pipeline:
  1. Resolve name → base domain (known-overrides dict, then slug heuristic)
  2. Fetch base + /product + /features with polite User-Agent
  3. Extract visible text via BeautifulSoup
  4. If total text < MIN_USABLE_TEXT_CHARS → JS-rendered or blocked → gap
  5. Send text to Claude tool-use; extract 1-4 feature claims with citations

Each successful claim is a Finding citing the actual fetched URL.
Each per-competitor failure is named in Evidence.gaps.
"""

import httpx
import anthropic
from bs4 import BeautifulSoup

from config import ANTHROPIC_API_KEY, CLAUDE_MODEL
from evidence_gatherers import Evidence, Finding


client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


# Hand-curated overrides where the company name doesn't slug cleanly
# to the canonical domain. Update freely; the slug fallback handles the
# common case.
KNOWN_DOMAINS: dict[str, str] = {
    "guru": "getguru.com",
    "indeed": "indeed.com",
    "linkedin": "linkedin.com",
    "lever": "lever.co",
    "greenhouse": "greenhouse.io",
    "deel": "deel.com",
    "hibob": "hibob.com",
    "sage hr": "sage.com/en-us/hr",
    "ceridian": "ceridian.com",
    "personio": "personio.com",
    "paychex": "paychex.com",
}

# Paths we try beyond the homepage for product/feature content
CANDIDATE_PATHS = ["", "/product", "/products", "/features", "/platform"]

# Below this, we treat the response as JS-rendered or empty rather than usable HTML
MIN_USABLE_TEXT_CHARS = 500

# Cap per-fetch text passed to Claude to keep tool-use payload bounded
MAX_TEXT_PER_FETCH_CHARS = 8_000

HTTP_TIMEOUT_SECONDS = 15
USER_AGENT = "PMDataAnalyst-research/0.1 (Auris.io internal PM tool; contact: jcolburn@auris.io)"


FEATURE_EXTRACTION_TOOL = {
    "name": "extract_competitor_feature_claims",
    "description": (
        "Extract feature claims from competitor page text that are relevant to "
        "the given problem area. Each claim is anchored in the fetched URL and "
        "carries a calibrated confidence label."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "claims": {
                "type": "array",
                "minItems": 0,
                "maxItems": 4,
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {
                            "type": "string",
                            "description": (
                                "1-2 short sentences naming a specific feature or product "
                                "behavior the competitor describes. Plain English. Name the "
                                "feature concretely; avoid marketing-speak paraphrase."
                            ),
                        },
                        "confidence": {
                            "type": "string",
                            "enum": ["confident", "believe", "think", "verify_required"],
                            "description": (
                                "confident = explicit page copy describing the feature in "
                                "concrete terms; believe = clear but using marketing language; "
                                "think = inferred from page structure; verify_required = "
                                "ambiguous or single hint only."
                            ),
                        },
                        "raw_excerpt": {
                            "type": "string",
                            "description": "Verbatim excerpt from the page, max ~30 words.",
                        },
                    },
                    "required": ["claim", "confidence", "raw_excerpt"],
                },
            },
        },
        "required": ["claims"],
    },
}


def _slugify_name(name: str) -> str:
    return "".join(c for c in name.lower() if c.isalnum())


def _resolve_domain(competitor_name: str) -> str:
    key = competitor_name.lower().strip()
    if key in KNOWN_DOMAINS:
        return KNOWN_DOMAINS[key]
    slug = _slugify_name(competitor_name)
    return f"{slug}.com" if slug else ""


def _fetch_url(url: str) -> str | None:
    """Return visible page text or None on failure/block."""
    try:
        resp = httpx.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
            timeout=HTTP_TIMEOUT_SECONDS,
            follow_redirects=True,
        )
    except (httpx.HTTPError, httpx.InvalidURL):
        return None

    if resp.status_code >= 400:
        return None

    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    text = soup.get_text(separator="\n", strip=True)
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines)[:MAX_TEXT_PER_FETCH_CHARS]


def _extract_claims(text: str, url: str, problem_area: str) -> list[dict]:
    system = (
        "You are analyzing competitor product pages for Jennifer Colburn (Sr PM, Auris.io). "
        "Extract 0-4 feature claims relevant to the given problem area from the page text. "
        "Be conservative — only extract claims grounded in the page copy. If nothing on "
        "the page touches the problem area, return an empty list. Plain English, no "
        "marketing-speak paraphrase, name features concretely."
    )
    user = (
        f"PROBLEM AREA: {problem_area}\n\n"
        f"FETCHED URL: {url}\n\n"
        f"PAGE TEXT (truncated):\n{text}"
    )
    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1500,
        system=system,
        tools=[FEATURE_EXTRACTION_TOOL],
        tool_choice={"type": "tool", "name": "extract_competitor_feature_claims"},
        messages=[{"role": "user", "content": user}],
    )
    tool_use_block = next(b for b in response.content if b.type == "tool_use")
    return tool_use_block.input.get("claims", [])


def _scrape_one_competitor(
    competitor_name: str,
    problem_area: str,
) -> tuple[list[Finding], list[str]]:
    """Returns (findings_for_this_competitor, gaps_for_this_competitor)."""
    domain = _resolve_domain(competitor_name)
    if not domain:
        return [], [f"{competitor_name}: could not resolve a domain from name."]

    findings: list[Finding] = []
    gaps: list[str] = []
    usable_pages = 0

    for path in CANDIDATE_PATHS:
        url = f"https://www.{domain}{path}"
        text = _fetch_url(url)
        if text is None:
            continue
        if len(text) < MIN_USABLE_TEXT_CHARS:
            continue
        usable_pages += 1
        claims = _extract_claims(text, url, problem_area)
        for c in claims:
            findings.append(Finding(
                claim=c["claim"],
                citation=url,
                confidence=c["confidence"],
                raw_excerpt=c.get("raw_excerpt", ""),
            ))

    if usable_pages == 0:
        gaps.append(
            f"{competitor_name} ({domain}): no usable static HTML on homepage or product pages. "
            f"Likely JS-rendered; manual review needed."
        )
    elif not findings:
        gaps.append(
            f"{competitor_name} ({domain}): pages fetched but Claude found no claims relevant "
            f"to the problem area."
        )

    return findings, gaps


def scrape_competitors(competitor_list: list[str], problem_area: str) -> Evidence:
    """Iterate competitors, scrape, extract claims. Each per-competitor failure
    is named in gaps; per-competitor successes accumulate into findings."""
    source_label = "Competitor product pages (static)"

    if not competitor_list:
        return Evidence(
            source=source_label,
            found=True,
            gaps=["No competitors named in the research plan; competitor scrape skipped."],
        )

    all_findings: list[Finding] = []
    all_gaps: list[str] = []

    for name in competitor_list:
        f, g = _scrape_one_competitor(name, problem_area)
        all_findings.extend(f)
        all_gaps.extend(g)

    return Evidence(
        source=source_label,
        found=bool(all_findings) or len(all_gaps) < len(competitor_list),
        findings=all_findings,
        gaps=all_gaps,
    )
