# Conversation reliability: implementation and live results

The agreed reliability changes are implemented behind `CONVERSATION_RELIABILITY_V1`. The full frozen regression and 24 fresh journeys completed against the actual app, DCR and retrieval service. Operational failures now return within the budget in the exercised cases, but conversation quality remains inconsistent. Keep the feature isolated rather than promote it as production-ready.

## What changed

FAQ/Help turns share a 45-second budget covering session-lock waits, metadata, model attempts, fallback and DCR requests. Networking stops a second earlier for cleanup. Cancellable HTTPX requests have bounded request/DNS queues and response sizes, including compressed responses. Failed/late turns cannot publish proposed conversation context. An uncertain DCR write pauses the session instead of replaying it; read-only recovery requires positive state evidence and preserves form progress.

Model failures distinguish HTTP, envelope, model JSON, semantic contract, refusal, reasoning policy and timeout stages. One retry can recover decoding/contract failures without extending the original deadline. Decisions fallback shares the attempt allowance. Available numeric usage survives rejected output. Responses remain strictly validated rather than repaired or converted into generated policy answers.

The v3.1 contract separates subject-only corrections from complete replacement questions. Explicit complete questions can clear obsolete clarifications; subject-only corrections preserve unresolved aspects. Current question meaning takes priority over unrelated Help field context. The related-only distinction remains intact.

Browser fault testing additionally found native Chromium POST replay after a connection was lost before headers. Both clients now send one operation ID per action. Server-side serialization, payload hashes and a bounded 32-response cache suppress duplicate logical work, including failed actions. This is a process-local replay window, not durable idempotency across restarts or arbitrarily old operations.

## Verification and running version

The full offline suite ran **834 tests: 827 passed, seven skipped**. Controlled loopback faults cover stalled headers, trickled bodies, compressed JSON, cancellation cleanup, bounded admission/DNS, shared retry budgets and uncertain DCR writes. New runtime tests cover atomic publication, rollback, read-only recovery and sequential/concurrent duplicate requests. Ordinary tests made no paid model calls or weight downloads.

A fresh locked frontend install, lint, two frontend unit tests and build passed. The mock browser fault suite passed **107 checks**, including paused progress, editable drafts, blocked actions, lost accepted responses, aborts, explicit restart and native replay. Separate real-browser probes completed a fictional question through FAQ and Help with no browser exceptions; the Help probe preserved its unsent fictional email draft and active field. The initial probe's email-type selector was corrected to target the actual generic composer; that initial capture remains separate.

The user's app on 8080 reported V3 enabled, OpenRouter Luna generation/Decisions enabled and reliability disabled. `python app.py` loads `.env`; existing shell variables take precedence, and an existing process does not reload edited configuration. The new app on 8091 reports reliability enabled and a loaded Python-source digest matching disk. A same-source reliability-off comparator ran on 8092. The loaded source digest was `696c8dc2568ebe137f6454eb27e62b80f4ca92fc8b95892eb9daf00a7037076f`; the broader evaluation-source digest was `4531c5d8d19d91b868d354a9648112b1730f8758b8ce58edb48db9cae3c97072`.

Both profiles pinned Luna generation to OpenAI with reasoning disabled and used the separate Luna Decisions API. The direct OpenAI key was blank in these isolated processes. Catalogue, local encoder, index, ten candidates, guard-off setting and DCR outcome authority were preserved. Live graph revision was `2014118@464428caed95`. No graph/effect changes were made during this reliability implementation. Credentials were loaded normally in memory; `.env` was not inspected.

A live duplicate test returned the cached answer in **0.002 seconds**, with no additional model-call or DCR-write records. A different body with the same ID was rejected. A healthy read-only recovery restored the accepted state without DCR writes. Unknown-outcome recovery was fault-tested offline; the staged driver did not automatically resume paused live sessions.

## Full regression and fresh coverage

The original 420 cases had already been observed. Their replay is a regression comparison, not an unseen accuracy estimate. The new 24 journeys were withheld from the coordinating implementer until source freeze, but their author also implemented context changes; labels remain provisional. See [the independent fresh review](RELIABILITY_FRESH_REVIEW_2026-12-02.md).

| Stage | Source cases / variants | Planned / attempted typed turns | Confirmed responses | Client request errors | Inconclusive variants | Handled timeouts | Unavailable replies |
|---|---:|---:|---:|---:|---:|---:|---:|
| Development | 238 / 270 | 430 / 413 | 413 | 0 | 14 | 8 | 22 |
| Calibration replay | 84 / 100 | 152 / 147 | 147 | 0 | 3 | 2 | 7 |
| Previously observed held-out replay | 98 / 120 | 168 / 160 | 160 | 0 | 5 | 4 | 4 |
| Original dataset total | 420 / 490 | 750 / 720 | 720 | 0 | 22 | 14 | 33 |
| Fresh journeys | 24 / 24 | 64 / 60 | 60 | 0 | 3 | 1 | 5 |

Thirty original and four fresh dependent turns were skipped when prerequisite context was not established. All 780 attempted typed turns received a response; **15 were handled timeout replies, including three that paused for recovery**, and 38 were unavailable. The 25 inconclusive variants are coverage limits; driver-complete does not mean semantically correct. Maximum observed typed-request latency was **44.012 seconds**, median 10.495 seconds and 95th percentile 16.175 seconds; none exceeded 45 seconds. These timings exclude setup and diagnostics. Selection/confirmation latency is separate in the aggregate.

All **418 available Help marking/field pairs** were unchanged: 387 in the original dataset and 31 in fresh journeys. There were 402 immediate mapped displays and 452 after continuations, including 50 provisionally guided selections. These are observed display counts, not correct-answer counts.

One bounded retry recovered **64 of 102 observed retried turn/task groups**; 38 had no successful second attempt. Across 1,607 model-call records, failure diagnostics identify 121 model-JSON failures, fifteen semantic-contract failures, twelve generation timeouts, two HTTP failures and two incomplete outputs. Records are attempts, not necessarily distinct paid requests. All reported generation reasoning counts were zero; 217 Decisions records and fourteen failed network records lacked reasoning counts. This does not establish the absence of internal reasoning in unreported calls.

Reported model cost was **$0.18715820** for the original dataset and **$0.01999535** for fresh journeys, or **$0.20715355** combined. Cost appeared in 1,593 of 1,607 records; missing usage prevents billing reconciliation. Matched development, browser and supplementary probes are additional to those figures.

The previous Luna capture had twelve client request failures and 66 confirmed unavailable replies, versus zero client failures, fourteen handled timeouts and 33 unavailable replies in this original-dataset replay. Different numbers of dependent turns were reached, conditions changed and outputs are stochastic; this is useful operational evidence, not a controlled accuracy or causal performance claim.

## Conversation findings and limits

Eight matched development journeys processed 22 candidate typed turns with two inconclusive sequences, versus 21 comparator turns with three inconclusive sequences. Both had zero client errors. That small comparison does not rank models or establish general improvement.

In the fictional physical-meaning journey, candidate FAQ's final interpreter request timed out after 44.005 seconds. Candidate Help preserved the broader physical-versus-concentration/exhaustion question and offered related FAQ_15, displayed only after selection. The comparator displayed FAQ_15 automatically on both surfaces. The timeout remains a failed answer, and a related selection is not retroactively a direct answer.

The independent fresh review found complete replacement working in English Help but remaining inconsistent in Danish Help. Some intended scenarios never established the initial ambiguity despite being driver-complete. Subject-only corrections generally retained ambiguity. English return-to-topic searches omitted the provisional FAQ_21 target from fresh pools, while physical-meaning anchoring persisted in another Help wording. Grounded SU-versus-supplement ambiguity also exposed scope/label issues. No prompt, model, threshold or runtime tuning followed fresh results.

The next quality work should use reviewed development labels and matched replays to address these interpretation/scope and retrieval-coverage failures. The new failure handling does not make the demo an authenticated, durable production applicant service or validate legal accuracy.

## Evidence and preservation

[Machine-readable aggregate and frozen manifest](RELIABILITY_LIVE_2026-12-02.json) contain counts, categories, latency, nonsecret configuration and hashes without messages/session identifiers. Raw fictional captures remain in `/tmp/dcr-reliability-full-{dev,calibration,heldout}.json`, `/tmp/dcr-reliability-fresh-24.json`, the matched/physical captures, and exact session traces identified by those captures. The stage controller is complete; no evaluation source/configuration drift was observed.

Ruff and whitespace checks passed. Repository consistency has one documented exception: the preserved pre-existing untracked `static/demo/assets/index-C1Hb6jZh.js` is now obsolete. It was retained under the user's preservation instruction; the new index references the rebuilt bundle. No branch switch, staging change, commit, push, `.env` inspection or default promotion occurred.
