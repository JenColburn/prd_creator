"""
Methodology appendix — Confluence storage-format string appended to the
Discovery & Research draft page.

Designed for kill-decision defensibility: names every source consulted and
every gap honestly. The PM reads this to remember what was looked at; the
exec reads it to trust the conclusion. If a project gets canceled after the
analyst runs, this appendix is sufficient to defend the call without redoing
the research.

Storage format = Confluence's HTML-ish XML. Lives at the end of the
Discovery & Research page in Phase 5.
"""

from datetime import date
from html import escape

from plan_generator import ResearchPlan


def _list_block(items: list[str]) -> str:
    if not items:
        return "<p><em>(none)</em></p>"
    li = "".join(f"<li>{escape(item)}</li>" for item in items)
    return f"<ul>{li}</ul>"


def _sources_section(plan: ResearchPlan) -> str:
    rows = "".join(
        f"<tr>"
        f"<td>{escape(s['name'])}</td>"
        f"<td><code>{escape(s['query'])}</code></td>"
        f"<td>{escape(s['rationale'])}</td>"
        f"</tr>"
        for s in plan.sources
    )
    return (
        "<h3>Sources consulted</h3>"
        '<table><thead><tr><th>Source</th><th>Query / path</th><th>Why</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>"
    )


def _competitors_section(plan: ResearchPlan) -> str:
    rows = "".join(
        f"<tr><td>{escape(c['name'])}</td><td>{escape(c['why_relevant'])}</td></tr>"
        for c in plan.competitors
    )
    return (
        "<h3>Competitors considered</h3>"
        '<table><thead><tr><th>Competitor</th><th>Why relevant</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>"
    )


def _gathered_section(gathered_sources: list[str]) -> str:
    return (
        "<h3>Gatherers that ran</h3>"
        + _list_block(gathered_sources)
    )


def _gaps_section(title: str, gaps: list[str]) -> str:
    return f"<h3>{escape(title)}</h3>" + _list_block(gaps)


def build_appendix(
    plan: ResearchPlan,
    gathered_sources: list[str],
    gaps: list[str],
) -> str:
    """Build the methodology appendix Confluence storage-format string.

    Args:
        plan: the approved ResearchPlan that drove the gather pipeline
        gathered_sources: list of gatherer labels that ran (e.g. "Jira ON board")
        gaps: accumulated Evidence.gaps from every gatherer (methodology_gaps)
    """
    header = (
        "<h2>Methodology appendix</h2>"
        f"<p><em>Generated {date.today().isoformat()} by PMDataAnalyst.</em> "
        "This appendix names every source consulted and every gap surfaced. "
        "Read it to trust (or kill) the conclusion above without re-running the research.</p>"
    )

    scope_block = (
        "<h3>Scope</h3>"
        f"<p>{escape(plan.scope)}</p>"
    )

    return (
        header
        + scope_block
        + _sources_section(plan)
        + _competitors_section(plan)
        + _gathered_section(gathered_sources)
        + _gaps_section("Gaps surfaced during research", gaps)
        + _gaps_section("Gaps the plan expected up front", plan.expected_gaps)
    )
