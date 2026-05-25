# PM Data Analyst

Internal PM tool for Auris.io. Gathers evidence across internal sources (Feedback Processing, Jira, Confluence prior work) and external sources (competitor sites, industry publications, review platforms), then drafts Discovery & Research Confluence pages tied to the Auris PRD template structure.

**Status**: in build (Phase 1 of 6 — scaffolded, not yet wired)
**See**: `CLAUDE.md` for full architecture and conventions; `docs/forge/pm-data-analyst/` for the discovery-to-plan chain.

## Setup

```bash
cd /Users/jcolburn/PROJECT/PMDataAnalyst
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your Anthropic + Atlassian credentials
```

## Usage (target shape — not yet implemented)

```bash
# Preview run — gathers evidence, drafts to chat, never writes
python analyst.py --prd <confluence-page-id>

# Publish run — writes draft pages to Confluence (never publishes them; you publish manually after review)
python analyst.py --prd <confluence-page-id> --publish

# Skip plan approval prompt (testing only)
python analyst.py --prd <confluence-page-id> --auto-approve
```

## Architecture

Linear Python pipeline mirroring `../HelpGuideIntelligence/` (Release Brief workflow):

1. Read PRD via Confluence MCP
2. Generate research plan via Claude tool-use; pause for chat approval
3. Run evidence gatherers (Confluence prior work, Feedback Processing, Jira, competitor sites, web research)
4. Synthesize evidence into Discovery & Research draft + Persona evidence + PRD section proposals
5. Publish draft pages to Confluence; attach methodology appendix

Each phase output is inspectable. `output/` (gitignored) holds intermediate dumps for debugging.

## Standing Rules (baked into prompts and code)

- **Cite every claim** — citations are schema-enforced fields, not prompt suggestions
- **Calibrated confidence on every claim** — `confident` / `believe` / `think` / `verify_required` (Jennifer's scale)
- **Never publish** — always draft, human review is non-negotiable
- **Surface gaps honestly** — failed sources name themselves in the methodology appendix
- **Voice calibrated to Jennifer's prior PRDs** — synthesizer prompt embeds 2–3 of her own pages as few-shot

## Reuse from HelpGuideIntelligence

| Module | Source | Reuse type |
|---|---|---|
| `confluence_publisher.py` | `../HelpGuideIntelligence/confluence_publisher.py` | Literal copy |
| `prd_reader.py` | `../HelpGuideIntelligence/prd_reader.py` | Literal copy |
| `evidence_synthesizer.py` | Pattern from `../HelpGuideIntelligence/hcmr_drafter.py` | Pattern reuse (Claude tool-use with strict schema + voice few-shot) |
| `analyst.py` CLI shape | Pattern from `../HelpGuideIntelligence/release_brief.py` | Pattern reuse (argparse, `--publish` flag, preview default) |
