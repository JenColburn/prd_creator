"""
Persona appender — append user-research evidence to a canonical Persona
Confluence page. Never replaces existing content.

Each append is a timestamped section attributing the source PRD, so the
Persona page becomes an audit trail of when each insight was added and
which PRD's research contributed it.

v1: caller (CLI) names the target persona page via --persona <id>.
v2 candidate: auto-discover which Persona pages match the findings.
"""

from datetime import date
from html import escape

import requests
from requests.auth import HTTPBasicAuth

from config import (
    JIRA_URL,
    JIRA_USERNAME,
    JIRA_API_TOKEN,
    CONFLUENCE_BASE_URL,
)
from confluence_publisher import update_page


def _auth() -> HTTPBasicAuth:
    if not JIRA_URL or not JIRA_USERNAME or not JIRA_API_TOKEN:
        raise EnvironmentError("JIRA_URL, JIRA_USERNAME, and JIRA_API_TOKEN must be set in .env")
    return HTTPBasicAuth(JIRA_USERNAME, JIRA_API_TOKEN)


def _fetch_page_storage(page_id: str) -> dict:
    """Fetch a Confluence page with body.storage (not view). Needed because we
    must preserve the storage-format markup when we append to it — view-format
    HTML rendering can't be round-tripped."""
    resp = requests.get(
        f"{CONFLUENCE_BASE_URL}/rest/api/content/{page_id}",
        params={"expand": "body.storage,version,space"},
        auth=_auth(),
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def _build_append_block(
    source_prd_id: str,
    source_prd_title: str,
    findings: list[dict],
) -> str:
    """Build the timestamped section that gets appended to the persona page.

    `findings` items are dicts from synthesis user_research_findings —
    {theme, claim, citation, confidence}.
    """
    today = date.today().isoformat()
    prd_url = f"{CONFLUENCE_BASE_URL}/spaces/_/pages/{source_prd_id}"
    header = (
        f"<hr/>"
        f"<h3>Evidence added {escape(today)} from PRD "
        f'<a href="{escape(prd_url)}">{escape(source_prd_title or source_prd_id)}</a></h3>'
    )

    if not findings:
        return header + "<p><em>(no user-research findings in this run)</em></p>"

    rows = []
    for f in findings:
        theme = escape(f.get("theme", ""))
        claim = escape(f.get("claim", ""))
        citation = escape(f.get("citation", ""))
        confidence = escape(f.get("confidence", ""))
        rows.append(
            f"<tr>"
            f"<td><strong>{theme}</strong></td>"
            f"<td>{claim}</td>"
            f"<td>{confidence}</td>"
            f"<td><code>{citation}</code></td>"
            f"</tr>"
        )

    table = (
        '<table><thead><tr>'
        '<th>Theme</th><th>What we heard</th><th>Confidence</th><th>Citation</th>'
        '</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )
    return header + table


def append_persona_evidence(
    persona_page_id: str,
    findings: list[dict],
    source_prd_id: str,
    source_prd_title: str = "",
) -> dict:
    """Append user-research findings to a canonical Persona page.

    Returns the update response dict (includes the new version number).
    """
    page = _fetch_page_storage(persona_page_id)
    existing_body = (page.get("body", {}).get("storage") or {}).get("value", "")
    current_version = (page.get("version") or {}).get("number", 1)
    title = page.get("title", "")

    append_block = _build_append_block(source_prd_id, source_prd_title, findings)
    new_body = existing_body + append_block

    return update_page(
        page_id=persona_page_id,
        new_body=new_body,
        current_version=current_version,
        title=title,
    )
