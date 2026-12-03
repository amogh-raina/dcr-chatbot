# Luna OpenRouter staged live regression

Status: all three stages complete. All 420 source cases / 490 expanded variants were attempted against the live application, DCR and retrieval service. This is completed coverage, not a correctness pass.

The user authorized the complete 420-case synthetic dataset in stages: development first, then unchanged-source calibration and held-out evaluation. Source cases expand into 490 independent language/surface variants with 750 planned typed turns. The labels are provisional and the dataset contains templated families; these counts do not represent independent intents or establish legal accuracy.

## Configuration and method

The isolated app on port 8089 uses V3, ten internal candidates, the document guard off, `OUTCOME_MODE=dcr`, OpenRouter Luna generation restricted to OpenAI with reasoning disabled, and the distinct `openai/gpt-6-luna-decisions` typed Decisions model restricted to OpenAI. The direct OpenAI API key is blank in this process. Normal startup privately loads required configuration without inspecting `.env`. The existing baseline processes remain available.

Every behavioral attempt uses the actual Flask app, live DCR simulation graph `2014118@a24d226a7084`, and the existing DCR retrieval effect/service. Neither the graph nor effect was changed for the provider migration. The existing local encoder, catalogue and question index remain unchanged. Source/prompt hashes, dataset hashes and nonsecret runtime configuration are checked on resume and for each stage. Two workers use separate fictional sessions. Calibration and held-out stages require an explicit freeze and run without prompt, model, threshold or runtime tuning.

The runner preserves visible responses, displayed options and explicit selections. When exactly one provisionally expected FAQ is offered, its selection is recorded separately from an immediate mapped answer. Dependent follow-ups stop inconclusive if their required prior answer was not established. The summary's `executed_typed_turns` counts attempted turns, including requests without confirmed responses; the final review separates attempted, confirmed and skipped turns. Completing the case list is not a correctness grade.

Help captures verify visible field identity and, where available, before/after DCR application marking hashes. Much of this staged dataset starts at the email field; the separate [physical-meaning development regression](OPENROUTER_PHYSICAL_MEANING_2026-12-02.md) reaches documentation field A5. These checks do not validate every application state.

## Harness checkpoint and request failures

After 104 development variants, the run checkpointed with two preserved client `ReadTimeout` failures. The isolated app restarted with identical source/configuration and stdout/stderr redirected to a file, to investigate possible output buffering. The original manifest matched and the run resumed without replacing observations. A later timeout occurred after this restart, so buffering is not established as the sole cause. Some timed-out requests completed later server-side; client response failures, late outcomes and normal latency must be reported separately.

OpenRouter structured-generation traces retain the legacy `api=responses` label. This label does not identify the HTTP protocol: runtime `LLM_PROVIDER`, requested model/route and actual provider/model establish attribution. Typed Decisions records use `api=openrouter_decisions`. The existing Decisions-to-generation fallback remains enabled in application code; enabled configuration alone does not prove every relevant turn used Decisions. Missing usage and late traces mean reported cost is a lower bound, not billing reconciliation. A zero reported reasoning count is narrower evidence than proof of no internal reasoning; missing counts are reported separately.

## Evidence locations

| Stage | Source cases | Variants | Planned / attempted typed turns | Confirmed responses | Request-error variants | Inconclusive variants |
|---|---:|---:|---:|---:|---:|---:|
| Development | 238 | 270 | 430 / 396 | 385 | 11 | 19 |
| Calibration | 84 | 100 | 152 / 144 | 144 | 0 | 7 |
| Held-out | 98 | 120 | 168 / 157 | 156 | 1 | 5 |
| Total | 420 | 490 | 750 / 697 | 685 | 12 | 31 |

Fifty-three dependent turns were not attempted because their prerequisite context/continuation was not established. All twelve request-error variants recorded a `ReadTimeout`; they remain failures in the original captures. Of 685 confirmed typed responses, 326 immediately displayed a mapped answer, 56 offered options, 66 were unavailable, seventeen offered related information, 95 were out of scope, 71 requested clarification/rephrasing, and 54 ended or had no match. After 51 recorded provisionally guided selections, 377 responses had displayed mapped answers. Those selections do not establish independent answerability or turn the outcome counts into accuracy.

All 365 available paired Help field/marking checks were unchanged; six attempted Help turns lack after-state evidence. Coverage was 371 attempted Help turns / 365 confirmed responses and 326 FAQ turns / 320 confirmed responses. Language labels covered 346 Danish turns / 341 confirmed, 341 English / 334 confirmed, and ten unspecified-language edge turns / ten confirmed. English/Danish groups differ in scenario and surface mix, so their outcome counts are not a controlled language ranking. The machine-readable aggregate provides category and scenario breakdowns.

Completed typed-request latency (excluding missing client responses) had median / 95th percentile of 10.27 / 16.09 seconds in development, 9.58 / 14.08 in calibration, and 9.17 / 19.13 in held-out. Timeout and late-completion durations must not be mixed with these distributions. Selection request latency is reported separately in the aggregate.

The original captures contain 1,288 model-call records: 1,044 successful generation records, 178 successful typed Decisions records and 66 invalid-generation records. Successful generation records report Luna / OpenAI, the requested `openai` route, disabled reasoning and zero reasoning tokens. Decisions records omit reasoning-token counts; invalid generation records omit usage/provider results. No provable same-turn Decisions-to-generation fallback was found by the conservative trace rule; this is narrower than proof that no fallback occurred. Reported cost in original captures is $0.14811381 across 1,222 records with cost.

A later metadata-only read of the exact fictional traces found fifteen additional records: fourteen in development and one in held-out. It totals 1,303 records, including 76 invalid records and 1,227 with cost, with reported cost $0.14863055. No reported positive reasoning tokens were found. Missing usage means neither figure reconciles billing. Late traces include mapped/choice outcomes as well as unavailable outcomes after client timeouts; their durations reach 395.281 seconds. They do not replace the original client failures or establish that abandoned work was harmless. The dedicated post-restart app log contains JSON-decoding and provider-error classifications; response bodies were not inspected, and the underlying causes remain unverified.

The [machine-readable aggregate and frozen manifest](OPENROUTER_FULL_REGRESSION_2026-12-02.json) preserve stage summaries, language/surface/scenario breakdowns, requested routes, reported usage, latency distributions, source/dataset hashes and separate late-trace reconciliation without conversation messages or session identifiers. No calibration or held-out outcomes were used to tune this version.

## Assessment and next work

Both OpenRouter APIs work through the live DCR path. This profile is not ready to become the production or demo default: twelve request failures, 66 confirmed unavailable responses, unresolved follow-up/correction behavior and top-ten candidate omissions need targeted development work. Complete synthetic execution is not expert validation of answers, Danish labels or false direct-answer rates. The related-only physical-meaning cases also show that transport migration alone does not fix conversation quality.

Prioritize a total deadline/cancellation and late-state design, then diagnose generation decoding/contract failures using safe phase diagnostics. Review ambiguous development labels and clarification continuations before revising interpretation or retrieval. Version any changes and replay matched development cases; these held-out results are now observed and must not serve as a repeatedly tuned test set. See [the timeout review](../../docs/reviews/OPENROUTER_TIMEOUT_RELIABILITY_2026-12-02.md), [development sample review](OPENROUTER_DEV_REVIEW_2026-12-02.md) and [physical-meaning review](OPENROUTER_PHYSICAL_MEANING_2026-12-02.md). No final model-role assignment is made from these results.

Offline verification ran 778 tests: 771 passed and seven were skipped, with no paid calls or weight downloads. Final Ruff, repository consistency and whitespace checks passed. No frontend source changed for the migration. No branch switch, staging change, commit, push, `.env` inspection or graph/effect deployment occurred. The isolated Luna app remains on port 8089 for review alongside the existing baselines.

## Development details and provenance

Development processed all 238 source cases / 270 expanded variants. Of 430 planned typed turns, 396 were attempted and 385 produced a confirmed message response; dependent turns were skipped when prerequisite context was not established. Eleven variants had request errors and nineteen were inconclusive. There were 193 immediate mapped displays and 223 mapped displays after recorded continuations, including thirty provisionally guided selections; neither figure is a correctness score. Thirty-five confirmed typed responses were unavailable. Help had 217 unchanged paired field/marking checks and six missing checks, with no observed changes. The capture contained 747 model-call records, including 111 typed Decisions calls; reported cost was $0.08554621 across 712 records with cost. Missing and late-call cost remains unaccounted for. See [the development-only sample review](OPENROUTER_DEV_REVIEW_2026-12-02.md).

The unchanged-source freeze passed at `2026-12-01T22:43:49Z` (2 December in the user's timezone), source digest `e6ef91b56c4ef466a20394577bdc47240d4b6b6d1ace72ebbbe4483dfe8a982c`. No post-development runtime tuning preceded calibration.

Raw fictional captures remain outside Git:

- `/tmp/dcr-openrouter-luna-full-dev-2026-12-02.json`
- `/tmp/dcr-openrouter-luna-full-calibration-2026-12-02.json`
- `/tmp/dcr-openrouter-luna-full-heldout-2026-12-02.json`
- `/tmp/dcr-openrouter-luna-freeze-2026-12-02.json`

The resumable runner is `evals/openrouter_regression_live.py`. Transport probes and model reasoning restrictions are documented in [the capability report](OPENROUTER_CAPABILITIES_2026-12-02.md); those probes are separate from conversation quality.
