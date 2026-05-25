"""
Jira gatherer — JQL search via Jira Cloud REST, clustered into bug patterns
and feature requests by Claude (tool-use) with calibrated confidence.

Default scope is the ON board (product board). Caller can override JQL via
`jql_overrides` for cross-project or different-board searches.

Citation shape: each Jira ticket's browse URL.

Failure modes — Evidence(found=False, gaps=[reason]) never silent:
- Jira API unreachable or 4xx/5xx
- Zero matching tickets — found=True but empty findings + named gap
"""

import anthropic
import requests
from requests.auth import HTTPBasicAuth

from config import (
    JIRA_URL,
    JIRA_USERNAME,
    JIRA_API_TOKEN,
    ANTHROPIC_API_KEY,
    CLAUDE_MODEL,
    ON_PROJECT_KEY,
)
from evidence_gatherers import Evidence, Finding
from evidence_gatherers._keywords import extract_keywords


client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

# Jira-specific stopwords on top of the base set — these are PM-ticket filler.
JIRA_STOPWORDS = {"ticket", "issue", "bug", "story", "task", "epic", "jira"}

MAX_RESULTS = 50
MAX_TICKETS_TO_CLUSTER = 50


JIRA_CLUSTER_TOOL = {
    "name": "cluster_jira_findings",
    "description": (
        "Group the matched Jira tickets into bug patterns and feature-request "
        "patterns. Each finding is a claim about what the ticket pattern reveals, "
        "with a confidence label and supporting ticket keys."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "findings": {
                "type": "array",
                "minItems": 1,
                "maxItems": 8,
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {
                            "type": "string",
                            "description": (
                                "1-2 short sentences naming the pattern. "
                                "Plain English, active voice, Jennifer's voice. "
                                "Distinguish bug pattern vs feature request explicitly."
                            ),
                        },
                        "category": {
                            "type": "string",
                            "enum": ["bug_pattern", "feature_request", "support_load", "other"],
                        },
                        "confidence": {
                            "type": "string",
                            "enum": ["confident", "believe", "think", "verify_required"],
                            "description": (
                                "confident = 5+ tickets with consistent signal; "
                                "believe = 3-4; think = 2; verify_required = 1 or contradictory."
                            ),
                        },
                        "supporting_ticket_keys": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                            "description": "Jira ticket keys (e.g. 'ON-1234').",
                        },
                        "raw_excerpt": {
                            "type": "string",
                            "description": "One representative ticket summary, verbatim.",
                        },
                    },
                    "required": [
                        "claim", "category", "confidence",
                        "supporting_ticket_keys", "raw_excerpt",
                    ],
                },
            },
        },
        "required": ["findings"],
    },
}


def _auth() -> HTTPBasicAuth:
    if not JIRA_URL or not JIRA_USERNAME or not JIRA_API_TOKEN:
        raise EnvironmentError("JIRA_URL, JIRA_USERNAME, and JIRA_API_TOKEN must be set in .env")
    return HTTPBasicAuth(JIRA_USERNAME, JIRA_API_TOKEN)


def _build_jql(keywords: list[str], project_key: str) -> str:
    """Build a JQL string. `text ~` searches summary + description + comments."""
    if not keywords:
        raise ValueError("No keywords — refusing to run unbounded Jira search.")
    text_clause = " OR ".join(f'text ~ "{kw}"' for kw in keywords)
    return f'project = "{project_key}" AND ({text_clause}) ORDER BY updated DESC'


def _query_jira(jql: str) -> list[dict]:
    """POST against /rest/api/3/search/jql — the v2 GET endpoint is gone.

    Atlassian deprecated the synchronous GET /rest/api/2/search around late
    2024; the v3 replacement requires JSON body POST and uses nextPageToken
    pagination. We grab a single page up to MAX_RESULTS — sufficient for
    clustering volume; multi-page recall is a v2 candidate.
    """
    resp = requests.post(
        f"{JIRA_URL.rstrip('/')}/rest/api/3/search/jql",
        json={
            "jql": jql,
            "maxResults": MAX_RESULTS,
            "fields": ["summary", "status", "issuetype", "components", "labels", "created", "updated"],
        },
        auth=_auth(),
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("issues", [])


def _format_issues_for_claude(issues: list[dict]) -> str:
    lines = []
    for issue in issues[:MAX_TICKETS_TO_CLUSTER]:
        key = issue.get("key", "")
        fields = issue.get("fields", {})
        summary = fields.get("summary", "")
        status = (fields.get("status") or {}).get("name", "")
        issuetype = (fields.get("issuetype") or {}).get("name", "")
        components = ", ".join(c.get("name", "") for c in (fields.get("components") or []))
        comp_part = f" [{components}]" if components else ""
        lines.append(f"[{key}] ({issuetype}, {status}){comp_part} {summary}")
    return "\n".join(lines)


def _cluster_findings(issues: list[dict], problem_area: str) -> list[dict]:
    system = (
        "You are analyzing Jira tickets for Jennifer Colburn (Sr PM, Auris.io). "
        "The tickets below all matched the problem area's keywords on the ON "
        "(product) board. Cluster them into 1-8 findings: bug patterns, feature "
        "requests, support-load signals. Each finding is a CLAIM with a confidence "
        "label calibrated to ticket count and signal consistency. Reference ticket "
        "keys (e.g. 'ON-1234') are the citation — every finding must list its "
        "supporting keys. Plain English, active voice."
    )
    user = (
        f"PROBLEM AREA: {problem_area}\n\n"
        f"MATCHED JIRA TICKETS ({len(issues)} total, showing up to "
        f"{MAX_TICKETS_TO_CLUSTER}):\n\n{_format_issues_for_claude(issues)}"
    )

    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=2048,
        system=system,
        tools=[JIRA_CLUSTER_TOOL],
        tool_choice={"type": "tool", "name": "cluster_jira_findings"},
        messages=[{"role": "user", "content": user}],
    )
    tool_use_block = next(b for b in response.content if b.type == "tool_use")
    return tool_use_block.input["findings"]


def search_jira(
    problem_area: str,
    jql_overrides: str | None = None,
    project_key: str | None = None,
) -> Evidence:
    """JQL search + Claude clustering of related Jira tickets."""
    source_label = f"Jira ({project_key or ON_PROJECT_KEY} board)"

    if jql_overrides:
        jql = jql_overrides
        keywords_for_log = "(custom JQL)"
    else:
        keywords = extract_keywords(problem_area, extra_stopwords=JIRA_STOPWORDS)
        if not keywords:
            return Evidence(
                source=source_label,
                found=True,
                gaps=["Problem area produced no usable keywords; Jira search not run."],
            )
        jql = _build_jql(keywords, project_key or ON_PROJECT_KEY)
        keywords_for_log = ", ".join(keywords)

    try:
        issues = _query_jira(jql)
    except requests.HTTPError as e:
        return Evidence(
            source=source_label,
            found=False,
            gaps=[f"Jira search failed: {e.response.status_code} — {e.response.text[:200]}"],
        )
    except requests.RequestException as e:
        return Evidence(
            source=source_label,
            found=False,
            gaps=[f"Jira unreachable: {e}"],
        )

    if not issues:
        return Evidence(
            source=source_label,
            found=True,
            gaps=[
                f"No Jira tickets matched keywords [{keywords_for_log}] on the "
                f"{project_key or ON_PROJECT_KEY} board. Source was reachable; signal genuinely absent."
            ],
        )

    findings_raw = _cluster_findings(issues, problem_area)

    findings = [
        Finding(
            claim=f"[{f['category']}] {f['claim']}",
            citation=", ".join(
                f"{JIRA_URL.rstrip('/')}/browse/{key}" for key in f["supporting_ticket_keys"]
            ),
            confidence=f["confidence"],
            raw_excerpt=f.get("raw_excerpt", ""),
        )
        for f in findings_raw
    ]

    return Evidence(source=source_label, found=True, findings=findings, gaps=[])
