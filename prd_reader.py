"""
Fetch a Confluence page (PRD or any other content page) by URL or numeric ID.

Confluence Cloud URLs come in two main shapes:
  - .../wiki/spaces/{SPACE}/pages/{PAGE_ID}/{slug}
  - .../wiki/x/{TINY_ID}          (short link — needs a follow-redirect lookup)

For PMDataAnalyst the CLI passes a page ID directly (`--prd <id>`), so
`fetch_prd_by_id` is the primary entry point. `fetch_prd(url)` is kept for
any future URL-driven flows.

Page body is returned as plain text framing context, NOT scope-of-truth —
scope drifts during development.
"""

import re
import requests
from requests.auth import HTTPBasicAuth

from bs4 import BeautifulSoup

from config import JIRA_URL, JIRA_USERNAME, JIRA_API_TOKEN, CONFLUENCE_BASE_URL


PAGE_ID_PATTERN = re.compile(r"/pages/(\d+)")
PAGE_ID_QUERY_PATTERN = re.compile(r"[?&]pageId=(\d+)")
TINY_LINK_PATTERN = re.compile(r"/wiki/x/([\w\-]+)")

MAX_CONTENT_CHARS = 12_000


def _auth() -> HTTPBasicAuth:
    if not JIRA_URL or not JIRA_USERNAME or not JIRA_API_TOKEN:
        raise EnvironmentError("JIRA_URL, JIRA_USERNAME, and JIRA_API_TOKEN must be set in .env")
    return HTTPBasicAuth(JIRA_USERNAME, JIRA_API_TOKEN)


def _extract_page_id(url: str) -> str:
    """Return the numeric Confluence page ID from a URL, or resolve a tiny link."""
    match = PAGE_ID_PATTERN.search(url)
    if match:
        return match.group(1)

    match = PAGE_ID_QUERY_PATTERN.search(url)
    if match:
        return match.group(1)

    tiny = TINY_LINK_PATTERN.search(url)
    if tiny:
        resp = requests.get(url, auth=_auth(), allow_redirects=True, timeout=30)
        resp.raise_for_status()
        resolved = PAGE_ID_PATTERN.search(resp.url)
        if resolved:
            return resolved.group(1)
        raise ValueError(f"Could not resolve tiny Confluence link: {url}")

    raise ValueError(f"No Confluence page ID found in URL: {url}")


def _html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text(separator="\n", strip=True)
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines)


def _fetch_by_id(page_id: str, source_url: str = "") -> dict:
    """Shared API call. Returns the canonical PRD dict shape."""
    resp = requests.get(
        f"{CONFLUENCE_BASE_URL}/rest/api/content/{page_id}",
        params={"expand": "body.view,space"},
        auth=_auth(),
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()

    body_html = data.get("body", {}).get("view", {}).get("value", "")
    content = _html_to_text(body_html)

    if len(content) > MAX_CONTENT_CHARS:
        content = content[:MAX_CONTENT_CHARS] + "\n[... truncated ...]"

    webui = (data.get("_links") or {}).get("webui", "")
    resolved_url = source_url or (f"{CONFLUENCE_BASE_URL}{webui}" if webui else "")

    return {
        "id": page_id,
        "title": data.get("title", ""),
        "url": resolved_url,
        "content": content,
        "space_key": (data.get("space") or {}).get("key", ""),
    }


def fetch_prd_by_id(page_id: str) -> dict:
    """Fetch a Confluence page by its numeric ID.

    Returns:
      {
        "id": "1234567",
        "title": "PRD: ...",
        "url": "https://.../wiki/...",
        "content": "...plain text body...",
        "space_key": "ATSOnboard",
      }
    """
    return _fetch_by_id(str(page_id).strip())


def fetch_prd(url: str) -> dict:
    """Fetch a Confluence page given its URL. Resolves tiny links."""
    page_id = _extract_page_id(url)
    return _fetch_by_id(page_id, source_url=url)
