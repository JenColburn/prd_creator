"""
Confluence page-creation primitives.

Copied from HelpGuideIntelligence/confluence_publisher.py with the
HGI-specific Release Brief / HCMR body builders removed — those don't
apply to PMDataAnalyst's content shape (Discovery & Research, Persona
evidence, methodology appendix). Phase 5 adds synthesis-specific
body builders on top of `create_child_page` below.

Standing rule: PMDataAnalyst NEVER publishes — only drafts. Confluence
Cloud's REST API has no native "draft" state for new pages, so the
analyst will create pages and rely on Jennifer reviewing in the
native UI before any audience sees them. Page titles include a
draft-indicating prefix added by callers in Phase 5.
"""

from html import escape

import requests
from requests.auth import HTTPBasicAuth

from config import (
    JIRA_URL,
    JIRA_USERNAME,
    JIRA_API_TOKEN,
    CONFLUENCE_BASE_URL,
)


def _auth() -> HTTPBasicAuth:
    if not JIRA_URL or not JIRA_USERNAME or not JIRA_API_TOKEN:
        raise EnvironmentError("JIRA_URL, JIRA_USERNAME, and JIRA_API_TOKEN must be set in .env")
    return HTTPBasicAuth(JIRA_USERNAME, JIRA_API_TOKEN)


def _paragraph_block(text: str) -> str:
    """Convert a multi-line string into one or more <p> blocks (Confluence storage format)."""
    lines = [escape(line.strip()) for line in (text or "").split("\n") if line.strip()]
    return "".join(f"<p>{line}</p>" for line in lines) or "<p></p>"


def create_child_page(parent_id: str, space_key: str, title: str, body: str) -> dict:
    """Create a Confluence page as a child of an existing page.

    Body must be Confluence storage format (HTML-ish XML). Returns:
      {"id": "...", "title": "...", "url": "..."}
    """
    if not space_key:
        raise RuntimeError("Cannot create child page — space_key is required.")
    if not parent_id:
        raise RuntimeError("Cannot create child page — parent_id is required.")

    payload = {
        "type": "page",
        "title": title,
        "space": {"key": space_key},
        "ancestors": [{"id": parent_id}],
        "body": {"storage": {"value": body, "representation": "storage"}},
    }

    resp = requests.post(
        f"{CONFLUENCE_BASE_URL}/rest/api/content",
        json=payload,
        auth=_auth(),
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"Confluence create failed: {resp.status_code} {resp.text}")

    data = resp.json()
    page_id = data["id"]
    webui = data["_links"].get("webui", "")
    page_url = (
        f"{CONFLUENCE_BASE_URL}{webui}"
        if webui
        else f"{CONFLUENCE_BASE_URL}/spaces/{space_key}/pages/{page_id}"
    )
    return {"id": page_id, "title": title, "url": page_url}


def update_page(page_id: str, new_body: str, current_version: int, title: str) -> dict:
    """Update an existing Confluence page. Used by persona_appender (Phase 5)."""
    payload = {
        "version": {"number": current_version + 1},
        "type": "page",
        "title": title,
        "body": {"storage": {"value": new_body, "representation": "storage"}},
    }
    resp = requests.put(
        f"{CONFLUENCE_BASE_URL}/rest/api/content/{page_id}",
        json=payload,
        auth=_auth(),
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"Confluence update failed: {resp.status_code} {resp.text}")
    return resp.json()
