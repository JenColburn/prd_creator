"""
evidence_gatherers — one module per source. Each gatherer returns the
canonical Evidence shape (defined in Phase 3) so the synthesizer can
combine them uniformly.

Phase 2 ships only confluence_prior_work; Phase 3 adds feedback_reader and
jira_searcher; Phase 4 adds competitor_scraper and web_research.
"""
