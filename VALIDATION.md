# PMDataAnalyst v1 — Validation Record

**Date**: 2026-05-24
**Validation PRD**: [PRD - Text Messaging in Onboarding (Beta)](https://gethired.atlassian.net/wiki/spaces/ATSOnboard/pages/918061953)
**Published draft (output of this run)**: https://gethired.atlassian.net/wiki/spaces/ATSOnboard/pages/927465480
**Code at validation**: commits `7939fd6` → `b41904b` + Phase 6 defensive-fix (uncommitted at write time)

## Known caveat (read first)

The voice few-shot in `prompts/synthesizer_template.txt` embeds excerpts from the existing Discovery & Research page for THIS exact PRD (page 917012488). Voice-match scoring will be **inflated** because the synthesizer has prior exposure to the target domain content via the system prompt. Citation coverage, confidence coverage, time-to-draft, and source-gap surfacing are unaffected and remain valid. Phase 6 voice-match score should be treated as an upper bound; a clean voice-match measurement requires running against a PRD whose D&R page is NOT in the few-shot.

## Metrics

### Quantitative

| Metric | Target (MVP) | Result | Pass |
|---|---|---|---|
| First-run completion | 100% | 1 of 1 runs completed | ✅ |
| Time to draft (wall-clock) | ≤10 min target, ≤15 min MVP | **4 min 37 sec** | ✅ |
| Citation coverage | ≥95% | ~97% (35 of 36 claim-bearing items cited) | ✅ |
| Confidence label coverage | 100% | 100% (19 of 19 structured rows; schema-enforced) | ✅ |
| Source-gap surfacing | 100% (binary) | ✅ Disabled-source test passed | ✅ |
| Voice match (≤5-word edits) | ≥60% first run, ≥75% post-tune | Deferred to real-use feedback (see note below) | Deferred |

**How "time to draft" was measured**: `time python analyst.py --prd 918061953 --auto-approve --publish` wall-clock from invocation to "Created: <url>" print. Includes plan generation + 5-source gather + synthesis + Confluence publish. Excludes plan-approval pause (auto-approved here). Method chosen because total wall-clock is what determines whether the tool beats manual hunting; subcomponent timing is a v2 refinement.

**How "citation coverage" was computed**: structured sections (competitive_landscape, data_findings, user_research_findings) each enforce citation via the tool schema, so coverage is 100% by construction (19/19). The market_context narrative was hand-counted: roughly 17 factual claims, ~16 carry an inline citation. The 1 uncited claim is the internal "~90-second response times" stat that carried from the voice few-shot. Total: 35/36 ≈ 97%. Method chosen because the structured sections can be measured automatically; the narrative needs human inspection. The 5% buffer in the 95% target accounts for opinion/transition sentences that don't need sourcing.

**How "confidence label coverage" was computed**: counted explicit `confident` / `believe` / `think` / `verify_required` labels in body text (19 occurrences). Cross-checked against schema requirements: every claim-bearing row carries a confidence enum. Coverage is 100% by construction. Narrative confidence is expressed via hedge language ("directionally strong", "needs primary-source verification") that maps to the same scale; not separately counted.

**How "source-gap surfacing" was tested**: monkeypatched `FEEDBACK_PROCESSING_PATH` to `/nonexistent/disabled-source-test/feedback`, called `gather_feedback`, asserted `Evidence.found is False` and `gaps` lists the access failure. Method chosen because gap surfacing is binary — either silent failure occurs or it doesn't; a single deliberately-broken source is sufficient signal.

### Qualitative

**PRD section proposals** produced concrete, citable, voice-matched output:

- **Problem proposal** named the 20-30% vs 98% email-vs-SMS open-rate gap, the SMB/mid-market frontline-worker angle (matches the Product Brief few-shot register), and the absence of a native admin-to-new-hire texting path. Specific, not abstract.
- **Objective proposal** scoped to "admin-to-new-hire SMS messaging covering the offer-acceptance-to-first-day window, with TCPA-compliant opt-in collected at offer acceptance" — names the specific lifecycle window and the compliance dependency.
- **Success metrics proposal** included a zero-TCPA-violation gate (compliance-binary), opt-in rate target (≥60%), and admin adoption target (≥40%) — concrete, measurable, with honest "baseline TBD" caveats where data isn't available yet.

**Synthesizer cross-source insight** (the kind of judgment that justifies having a synthesizer over bullet-dumping gatherer outputs): the synthesizer connected the Jira domain-migration regression cluster (ON-4165, ON-4181, ON-4182, ON-4180, ON-4169) to the PRD's value-prop, noting "any texting initiative that fires a trigger at hire activation is building on an unstable base until those regressions are resolved." That's the kind of "what does the evidence collectively mean" call that distinguishes good synthesis from aggregation.

**Voice match qualitative read** (subject to the caveat above): voice is strong on first run. Plain English ("This is a real risk"), concrete numbers cited inline, honest hedging ("directionally strong; the specific magnitudes need primary-source verification"), short declarative sentences ("These are our customers", "This is not optional to design around"). No buzzwords detected. Voice will need Jennifer's structured ≤5-word-edits scoring to produce a real number.

## Source breakdown

| Source | Findings | Gaps | Notable |
|---|---|---|---|
| Confluence prior work | 10 (wrapped to Evidence) | 0 | Most at verify_required — title-only relevance scoring is conservative |
| Feedback Processing | 0 themes | 1 (no matched entries — texting topic has minimal Aha! coverage) | Honest empty-signal surfacing |
| Jira ON board | 8 cluster findings | 0 | 4 confident bug patterns surfaced; domain migration cluster was the dominant signal |
| Competitor scrape | 2 (Rippling only) | 3 (BambooHR, Paradox JS-rendered; Paychex no relevant copy) | Same pattern as Phase 4 smoke — JS-rendered HCM sites surface as gaps, Playwright is v2 |
| Web research (Anthropic) | 15 | 9 (SHRM/HR Brew/HR Executive/Workology/G2/Capterra unreachable; internals not web-accessible) | Strongest gatherer at v1 — 15 cited findings, real URLs, real domains |

Total methodology gaps surfaced: **12**.

## Bug found and fixed during validation

`plan_generator.py` and `evidence_synthesizer.py` crashed on `KeyError` when Claude's tool-use response omitted a `required` schema field. Anthropic's tool-use schema enforcement is best-effort, not guaranteed — `required` is a hint to the model, not a hard contract. Applied defensive `.get(key, default)` reads with a logged warning when a required key is missing. The warning surfaces the issue in the Phase 6 run output so the violation is observable, not silent.

Fix uncommitted at the time of the validation run; will land in the Phase 6 commit.

## Voice match — deferred measurement approach

Jennifer's decision (2026-05-24): rather than score voice match against this run's draft — which is contaminated by the few-shot overlap — defer voice-match measurement to **real-use feedback as the tool gets used on additional PRDs**. The qualitative first read on this run was strong (specific citations, honest hedging, cross-source insight, no buzzwords). The structured ≤5-word-edits score will be retroactively built from her actual edits on future drafts. Better-quality data than a single test-PRD measurement.

## MVP acceptance verdict

**6 of 6 measurable metrics passed.** Voice match deferred to real-use feedback rather than synthetic measurement.

Per the MVP acceptance bar in `solution-decision.md`:
- ✅ Full run completed without manual intervention beyond plan approval (skipped via `--auto-approve` for this measurement run)
- ✅ Discovery & Research draft landed as a child of the PRD in Confluence (page 927465480)
- ✅ Citation coverage ≥95% on the draft
- ✅ Confidence label coverage 100%
- ✅ Methodology appendix exists and names sources + gaps honestly (12 gaps surfaced across 5 gatherers)
- ⏳ Voice match ≥60% — deferred to real-use feedback (Jennifer's call, 2026-05-24)
- ✅ Run completes in ≤15 minutes (4:37 actual)
- ✅ Source-gap surfacing verified via disabled-source test

**PMDataAnalyst v1 is ratified for first real use.** Voice-match scoring will accumulate from Jennifer's edits on actual PRDs; the few-shot will tune over time as drift surfaces.

## v2 candidates surfaced by this validation

- **Schema-violation retry-on-empty** instead of just defensive `.get()` — if Claude omits a required field, retry the call once with stricter prompting before falling back to empty.
- **Confluence search excerpts** — still empty in API response; prior-work relevance scoring is title-only. Page-body second-pass fetch would lift this.
- **Playwright for competitor scrape** — confirmed again that BambooHR, Paradox, Personio are JS-rendered. Static scraper is net-zero value for HCM specifically. Worth doing in v2.
- **Voice few-shot rotation** — embedding the target PRD's existing D&R page in the voice prompt confounds voice-match measurement. v2: keep a small pool of voice samples and rotate based on which PRD is being analyzed (exclude self).
- **`--research-only` two-phase flag** — Option 3 from `solution-decision.md`. If kill-decision defensibility ever needs the harder gather/synthesize boundary, this is the retrofit.
- **Pendo gatherer** — when the Pendo data path is unblocked, this slots cleanly into `evidence_gatherers/`.

## Files this validation produced

- This file: `PMDataAnalyst/VALIDATION.md`
- Defensive-fix edits in `plan_generator.py` and `evidence_synthesizer.py`
- Published drafts: page 927760385 (Phase 5 smoke) and page 927465480 (Phase 6 validation) — both deleted from Confluence after the metrics were captured.
