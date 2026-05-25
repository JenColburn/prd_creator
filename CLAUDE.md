# PM Data Analyst — Auris.io

## Purpose & Business Context

Internal PM tool for Jennifer Colburn (Sr PM, Auris.io). Solves one problem: she spends disproportionate time on the *gathering* phase of her PRD research — pulling internal data from Feedback Processing and Jira, scanning competitor sites, reading industry sources, surfacing prior Confluence work — instead of the *interpreting* phase where her senior judgment adds value.

The analyst gathers evidence across configured sources and drafts Confluence pages tied to her PRD template structure: Discovery & Research as a child of the PRD, Persona evidence appends to canonical Persona pages, and PRD section proposals for Problem / Objective / Success Metrics. **Never publishes** — drafts only. Jennifer reviews in Confluence native UI.

**Audience**: Jennifer (sole user). Personal tooling.
**Output destination**: Confluence draft pages — never local files (for the deliverable; meta-build artifacts in `docs/forge/pm-data-analyst/` are fine).
**Volume**: 1–2 PRDs in active research at a time. Low volume, high discipline.

## Architecture Overview

```
Confluence PRD page (problem seeded)
            ↓
   analyst.py --prd <id>
            ↓
   prd_reader.py  ← reads PRD via Confluence MCP
            ↓
   plan_generator.py  ← Claude tool-use produces research plan
            ↓
   [pause for plan approval in chat]
            ↓
   evidence_gatherers/
      ├─ confluence_prior_work.py  (Confluence CQL search)
      ├─ feedback_reader.py         (local Feedback Processing files)
      ├─ jira_searcher.py           (Jira MCP queries)
      ├─ competitor_scraper.py      (httpx + BeautifulSoup, static sites)
      └─ web_research.py            (WebSearch + WebFetch)
            ↓
   evidence_synthesizer.py  ← Claude tool-use with schema-enforced
                              citation + confidence fields
            ↓
   confluence_publisher.py  ← creates draft Discovery & Research
                              child page under the PRD
   persona_appender.py      ← appends evidence to canonical Persona
                              pages with timestamp + source-PRD attribution
   methodology_appendix.py  ← attaches "what was researched / what
                              wasn't / why" appendix for kill-decision
                              defensibility
```

Pattern mirrors `HelpGuideIntelligence/` (Release Brief workflow). `confluence_publisher.py` and `prd_reader.py` are copied from HGI; `hcmr_drafter.py` is the template for the synthesizer's tool-use shape.

## Key Files

| File | Purpose |
|------|---------|
| `analyst.py` | CLI entry: `python analyst.py --prd <confluence-page-id>` (preview default; `--publish` writes) |
| `config.py` | Env var loading; Claude model constant |
| `prd_reader.py` | Confluence MCP page fetch (copied from HGI) |
| `plan_generator.py` | Claude tool-use call producing research plan |
| `evidence_gatherers/__init__.py` | Defines the canonical `Evidence` dataclass |
| `evidence_gatherers/confluence_prior_work.py` | CQL search for prior PRDs / research / meeting notes |
| `evidence_gatherers/feedback_reader.py` | Reads local Feedback Processing data |
| `evidence_gatherers/jira_searcher.py` | Jira MCP queries via JQL |
| `evidence_gatherers/competitor_scraper.py` | httpx + BeautifulSoup; static sites only in v1 |
| `evidence_gatherers/web_research.py` | WebSearch + WebFetch for industry pubs + G2/Capterra with graceful block handling |
| `evidence_synthesizer.py` | Claude tool-use draft of Discovery & Research, Persona evidence, PRD sections — schema requires citation + confidence per finding |
| `confluence_publisher.py` | Creates draft Confluence pages (copied from HGI; never publishes) |
| `methodology_appendix.py` | Structured "what was researched / what wasn't" appendix |
| `persona_appender.py` | Appends evidence to canonical Persona pages; creates new Proto personas when warranted |
| `prompts/plan_template.txt` | System prompt for `plan_generator.py` |
| `prompts/synthesizer_template.txt` | System prompt for `evidence_synthesizer.py` (includes voice few-shot from prior PRDs) |
| `tests/` | Smoke tests for shape correctness — gatherers return `Evidence`, schemas reject malformed responses |

## Coding Conventions

- Python 3.11+, no frameworks — plain scripts Jennifer can run directly
- All Claude API calls use the model from `config.CLAUDE_MODEL` (default `claude-sonnet-4-6`)
- All API keys and config loaded from `.env` via `python-dotenv`
- Functions over classes — keep files readable at a glance (HGI pattern)
- Every script that outputs files prints the output path on completion
- Citation + confidence are **schema-enforced**, not prompt-instructed. Every tool-use response that's missing either field is a validation failure, not a tone problem.
- Confidence enum: `confident` (90%+) / `believe` (70–89%) / `think` (55–69%) / `verify_required` (<55%) — Jennifer's calibrated scale
- Every gatherer returns the canonical `Evidence` dataclass: `{source, findings, found, gaps}`. Failure to retrieve a source → `found=False` + named gap. Never silent.
- Never write to Salesforce. Never publish to Confluence — always draft.

## Success Metrics (MVP acceptance bar)

All must pass on the validation run against one real PRD:

- First-run completion rate: 100% across first 3 real-PRD runs
- Citation coverage: ≥95% on validation PRD
- Confidence label coverage: 100% (schema-enforced — anything less means structural enforcement failed)
- Time to draft: ≤10 min target, ≤15 min during calibration
- Voice match: ≥60% on first PRD, ≥75% after one tuning iteration
- Source-gap surfacing: 100% (binary, tested via disabled-source test)
- Discovery & Research draft lands as child page of the PRD in Confluence
- Methodology appendix honestly names found vs. gaps

Qualitative: you actually use it on the next real PRD without prompting; voice reads like yours; kill-decision defensibility holds.

## Phase Status

- [ ] Phase 1: Foundation & Reuse — scaffold complete (2026-05-23); pickup at Task 2 (copy HGI modules)
- [ ] Phase 2: Plan Generator + Confluence Prior Work
- [ ] Phase 3: Internal Evidence Gatherers (Feedback + Jira)
- [ ] Phase 4: External Evidence Gatherers (competitor scrape + web research)
- [ ] Phase 5: Synthesizer + Publisher + Methodology Appendix
- [ ] Phase 6: Validation Run + Voice Tuning

## Do Not

- Do not publish to Confluence — always draft, Jennifer reviews in native UI
- Do not write PM deliverables as local files — output is always Confluence draft pages
- Do not skip the plan-approval pause — `--auto-approve` exists for testing only
- Do not hardcode API keys — always `.env`
- Do not replace existing Persona page content — append-only with timestamp + source-PRD attribution
- Do not invent citations — schema-enforced; if a finding has no source, drop the finding
- Do not silently degrade when a source fails — return `found=False` + named gap
- Do not commit `output/`, `.env`, or `__pycache__/`

## Workspace Reference

See `docs/forge/pm-data-analyst/context-bundle.md` for the complete discovery-to-plan chain.

- `docs/forge/pm-data-analyst/problem-brief.md` — why this exists
- `docs/forge/pm-data-analyst/research-brief.md` — landscape analysis (build > buy)
- `docs/forge/pm-data-analyst/solution-decision.md` — Option 1 selected, success metrics
- `docs/forge/pm-data-analyst/implementation-plan.md` — 6-phase build plan
- `docs/forge/pm-data-analyst/CHECKPOINT.md` — current session state (update at every boundary)
- `docs/forge/pm-data-analyst/RESUME.md` — paste into fresh session to restore context
- `docs/forge/pm-data-analyst/SESSION-1.md` — first session kickoff prompt
