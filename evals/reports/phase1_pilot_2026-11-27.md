# Phase 1 pilot — 27 November 2026

Status: **paired model pilot completed on retry; expert review and retrieval failure/timeout checks remain open.** Graph `2014118` was explicitly selected for these synthetic sessions. The app was already running, so its loaded code version and outcome mode were not independently established. Results do not establish legal accuracy or current source validity.

## Live checks

The application initialization returned HTTP 200 and an initial form field. In that separate synthetic Help session, three messages (medical records, paying for faster processing, and weather) all returned HTTP 200 with `faq_unavailable`, in 5.3, 3.1 and 3.1 seconds respectively. A separate FAQ chat initialized successfully and a synthetic medical-records question returned `unavailable` in 4.2 seconds. The service's local `/health` returned HTTP 200; this is only liveness. The user reports the HTTPS tunnel and Portal effect are configured. The observations do not identify why DCR search is unavailable. In particular, no conclusion about authentication, effect timeout or continuation cause is justified without further diagnostics. The Help unavailable result was not rendered as a definitive knowledge gap. Search success, timeout separately from failure, outcome-table freshness and end-to-end answer quality remain unverified.

The process executing this evaluation had no model or DCR credentials in its environment. The running application has its own configuration, which was neither read nor copied. The evaluation runner normally loads `.env`; the paired runner instead disables dotenv and requires a model key already supplied in the runner's process environment. No `.env` was read. The paired run requires the embedding model to be cached and network access to the model provider. The small case file contains 15 synthetic cases and provisional labels. Its inherited automatic grader does not reliably assess targeted clarification, user correction, legal support, or equivalent answers; manual review is required. Single runs cannot estimate variability.

## Offline checks

Ruff passed. Python unittest discovery passed 590 tests with 7 skips. Some tests logged attempted model connections despite the offline-test requirement; the existing test bootstrap socket guard blocked them. Subsequent test-mock changes eliminated the observed attempts (see the verification update below). Graph validation returned zero errors/warnings and the local simulator passed sequential outcome and both retrieval-path scenarios; these do not prove Portal behavior. The repository check passed.

## Next steps and boundaries

1. Diagnose the running effect with synthetic data: check its failure/timeout continuation and service-side status, without exposing credentials or queries. Re-run both surfaces after the failure is resolved.
2. Run `python -m evals.phase1_paired --output <new-directory>` in a process with the intended model credentials already exported. It does not load `.env`; it uses an isolated archive of commit `35bbd3d23fbf08e198340e5bc29d6fd747e89dea` and the working tree, with outcome mode fixed to code for comparability. The two reports record settings and prompt versions. Preserve raw synthetic outputs outside Git unless reviewed.
3. Review each result against the actual answer and source, including available candidates and omissions. Candidate recall before API filtering is limited to scores collected by the existing harness; latency is whole-turn, and cost is unavailable unless the provider supplies usage independently.
4. Verify alternating DMN outcomes against the live graph and verify success/failure/timeout for both Robots. User-reported prior DCR and shadow tests remain useful evidence, but are not replaced by this incomplete run.
5. After the baseline, use the evidence to prioritize wider candidate exposure and API/DCR contract changes, shared turn interpretation with separate FAQ/Help state, source and approval governance, then deployment preparation.

## Offline candidate spot-check

Using the locally cached Qwen embedding model with network access disabled, direct top-three retrieval produced the following scores. These are **before** the API's threshold and margin decisions and before relevance checking; this is not a paired comparison or an answer-quality measurement.

| Synthetic case | Top three record IDs and scores | Provisional observation |
|---|---|---|
| c02, redact medical records | FAQ_P06 0.909; FAQ_23 0.668; FAQ_18 0.663 | The existing expected record appeared first. |
| p_da01, Danish question about record age | FAQ_P04 0.601; FAQ_22 0.401; FAQ_21 0.398 | The provisional expected record appeared first. |
| n05, paying for faster processing | FAQ_P02 0.697; FAQ_P07 0.675; FAQ_32 0.665 | Existing label says no answer; human review must check whether the system abstains or offers related content. |

These three examples cannot support an aggregate recall or accuracy claim.

## Live retry

A later retry in a fresh standalone FAQ session succeeded and returned options; its own interaction record reported outcome `offer` from DCR. This shows the earlier unavailability was transient, without establishing its cause.

Five synthetic Help cases were replayed once each through the running app and graph `2014118`. The evaluator's labels are provisional; it does not establish factual or legal accuracy. Each tested turn logged DCR as outcome source, with no reported mismatch or row violation. Latencies below are the measured final question turn, not the entire two-turn session.

| Case | Result | IDs offered | Seconds | Interpretation |
|---|---|---|---:|---|
| f04, recency follow-up | related offer | FAQ_P04, FAQ_05, FAQ_09 | 6.82 | Expected FAQ_P04 was offered; relevance of the other choices needs review. |
| n05, paying for faster processing | related offer | FAQ_P08, FAQ_42, FAQ_28 | 7.68 | Existing label expects no answer; the content and presentation of the related options need review. FAQ_42 is marked as needing review. |
| c02, redacting records | related offer | FAQ_P06 | 6.99 | Expected FAQ was offered, not directly answered. |
| t01, representation topic switch | related offer | FAQ_P07 | 7.98 | Expected FAQ was offered, not directly answered. |
| o01, individual eligibility question | related offer | FAQ_03, FAQ_04, FAQ_02 | 6.28 | No direct answer was recorded; review whether the related suggestions and wording maintain the individual-assessment boundary. |

All five final turns were row 5 `offer`, so these results do **not** establish freshness across alternating DMN outcomes. No paired comparison or failure/timeout-specific Portal test has been completed. The running app's exact loaded source and settings remain unverified.

A separate single Help simulation then received three consecutive synthetic messages. The weather question produced `not_covered`, row 3, source `dcr` (6.92 s); the medical-records question produced `offer`, row 5, source `dcr` (8.24 s); and an explicit request for a person produced handover (3.37 s; host source `code`, no table row). The first two logged no mismatch. This observes a transition between two differing DMN results, but is not the full nine-row Portal freshness fixture, and it does not show whether the weather classification was appropriate.

## Direct Portal outcome-table check

With the user's explicit authorization, the evaluator loaded the existing private configuration and tested graph `2014118` through the Portal. On 27 November 2026, all 11 representative input sets produced the expected result and pending outcome in isolated simulations (11/11), and all 11 passed consecutively in one simulation (11/11). The REST event list returned the result. This verifies the tested F1/F4 scenarios for this graph at this time; it does not prove retrieval effect success, failure or timeout handling, or prevent future stale values under untested failures.

The paired model run was started but stopped after the Decisions endpoint returned HTTP 401; a separate basic model API authentication check also returned 401. No model comparison results were produced. The reason for rejection is unknown; the configured credential must be corrected before rerunning. The stopped run's temporary output directory is incomplete and must not be reported as a baseline. The pre-existing running application may have loaded different credentials or settings; its live Help observations remain separate from this failed authentication check.

## Paired model pilot retry

After the user updated the configuration and authorized its private use, the 15-case pilot completed once per version. Both the Decisions and Responses model settings were `gpt-6-luna`; no authentication or model-access error was reported in this retry. The search model remained the locally cached Qwen embedding model. Both runs used `DECISIONS_ENABLED=1`, outcome mode `code`, search thresholds 0.8/0.5/0.12 and relevance thresholds 0.5/0.5. Baseline code was commit `35bbd3d23fbf08e198340e5bc29d6fd747e89dea`; registry/prompt versions were `df34b515f791`/`2c7206bf75ee` for preview and `5ac56a1c3d3e`/`17187f6471ff` for full-answer. Their differences include the intended code, prompt and registry-default changes; outcome mode was explicitly held to code. The runner uses a DCR stub, not the live Portal. It logged a selector-unavailable error in each run, so follow-up-selector behavior is not evaluated.

| Existing provisional grader result | 300-character preview | Full answer |
|---|---:|---:|
| Direct answers marked correct | 1 | 1 |
| Other correct outcomes (including no match or same FAQ) | 1 | 2 |
| Confirmations of an expected FAQ | 6 | 6 |
| Related options without an expected FAQ / missed | 3 | 3 |
| Options on a no-answer case | 2 | 2 |
| Confirmation on a no-answer case | 1 | 1 |
| Related options including expected FAQ | 1 | 0 |
| Direct answers marked WRONG | 0 | 0 |

These labels overlap in meaning and are provisional: confirmations and related offers are not verified answers. Neither one run per version nor the observed differences establish improvement; contextual rewrites differed between versions, so the comparison does not isolate answer length from model variability. Legal correctness, usefulness of options and cost were not independently assessed. Median/max whole-turn latency were 2.4/22.8 s for preview and 1.8/12.9 s for full answer; cold model startup and single runs make these unsuitable for a latency comparison. Provider token usage and cost were not captured.

Both versions rewrote the synthetic ambiguous “Does it have to be recent?” to a medical-record question and offered a confirmation for FAQ_P04 instead of asking which document was meant. On `f13`, the expected FAQ_23 did not appear in the top three in either run; a full-answer checker cannot recover a candidate the search did not return. On the synthetic correction case, FAQ_17 was present among the baseline's top three but absent from the full-answer run's top three after a differently worded rewrite. The model's variation, rather than answer length alone, could explain this difference. Cases involving FAQ_25 and FAQ_43 encountered records explicitly marked `drafted_needs_review`; a right-ID confirmation does not establish content approval.

Raw synthetic results and the full generated reports are retained locally under `/private/tmp/dcr-phase1-paired-20261127-retry/` for review. The original failed attempt above was superseded by this retry; no historical report was overwritten.

## Verification update after detailed-plan review

The new detailed plan and evidence synthesis were reconciled with this working tree. Full-answer checking is already active in both Responses and Decisions relevance paths; question-based retrieval remains unchanged. Additional tests cover the legacy checks and a missing answer, in addition to the tiered checks. The first-phase map now inventories event roles, host ownership, source-linked documentation guidance and review actions for all four follow-ups.

The test bootstrap already prevents socket connections for ordinary tests. Unmocked follow-up and triage calls in application Help and panel-context fixtures nevertheless tried to invoke model clients; those test boundaries are now mocked. A Python 3.13 run in the existing `dcr` environment completed 592 tests with seven skips, no observed `followup_pick` failures and no logged attempted HTTPS connections. This checks the exercised suite, not a proof that a future test cannot introduce another attempted call. Domain/source review and individual live effect success/failure/timeout checks remain open.
