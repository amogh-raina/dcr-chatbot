# Where the reliability-profile time goes

The warm local encoder is not the main observed latency cost. A normal turn that searches takes about **11.8 seconds median / 15.9 seconds p95**. Its entire retrieval-trigger POST, including DCR, its Robot/effect, service networking and encoding, takes only **0.62 / 0.94 seconds**. Repeated DCR process requests and model calls account for substantially more time.

## Evidence and boundaries

Read the completed `/tmp/dcr-reliability-full-{dev,calibration,heldout}.json` and `/tmp/dcr-reliability-fresh-24.json`, then only the exact fictional interaction traces named by those captures. All 780 typed turns matched their trace messages one-to-one; none was unmatched. Fifty selection/confirmation trace turns are excluded. No new model calls, `.env` reads, unrelated traces or runtime changes were made. The [safe aggregate](RELIABILITY_LATENCY_BREAKDOWN_2026-12-02.json) contains counts and timing distributions, without conversation messages or session IDs.

Trace model records measure individual attempts in this profile. DCR event records measure POST duration, including any synchronous Robot/effect work. `traced_search` covers the retrieval POST, state reads and full-answer checker: **it is inclusive and is not added again**. Untraced state GETs, parsing, local validation and orchestration remain in the residual. Their individual durations cannot be recovered from these traces. Embedding-only time is likewise unknown.

Client latency means the evaluator's completed HTTP request, not browser paint, startup or cold-model download. Counts of “nonfailure” turns describe response availability, not semantic correctness.

## Typical completed turns versus failures

| Observed bucket | Typed turns | Client p50 | Client p95 | Interpretation |
|---|---:|---:|---:|---|
| Nonfailure response with retrieval | 506 | 11.78s | 15.89s | Full interpretation/search/check/process path |
| Nonfailure response without retrieval | 221 | 5.09s | 8.25s | Often clarification, rephrase or out-of-scope handling |
| Deadline response | 15 | 44.01s | 44.01s | Bounded failure, not a completed answer |
| Other failure response | 38 | 6.54s | 11.84s | Mostly unusable model-output handling |

Across all 780 turns, p50/p95 are 10.50/16.18 seconds. Maximum observed client time is 44.012 seconds. Twelve deadline responses identify generation and three identify `dcr_request`; the latter label does not isolate every stalled DCR read/write phase. Deadline turns have about 43.3 seconds median traced model time, but a few have large untraced residuals. This prevents attributing every tail delay to the LLM alone.

## Three exclusive time buckets

For the 506 nonfailure turns that actually searched, the **mean backend time is 12.10 seconds**, partitioned as follows. Means add; component medians must not be added as though they described one typical request.

| Component | Mean per turn | Component p50 / p95 | Share of mean backend time |
|---|---:|---:|---:|
| Model attempts: interpreter + full-answer checker + Decisions | 3.89s | 3.62 / 6.33s | 32% |
| All DCR event POSTs | 3.53s | 3.47 / 4.39s | 29% |
| Residual: state GETs + local processing/orchestration | 4.68s | 4.59 / 6.83s | 39% |

The client-versus-trace overhead is only about 0.01 seconds mean in this local evaluation. That does not predict latency from an invited user's device or hosting region.

Within those searching turns, the retrieval-trigger POST averages **0.65 seconds**, and the other DCR POSTs average **2.88 seconds**. The path executes a median ten DCR POSTs (p95 eleven). Across all typed turns there are 6,181 POSTs, including 509 retrieval-trigger POSTs. Ordinary process event POSTs typically take about 0.28–0.30 seconds each. `TurnStart`, four gate inputs and `TurnOutcome` together account for 1,068.8 seconds of aggregate POST time. These currently implement the DCR/DMN outcome protocol; removing them blindly would change the authority boundary.

There are 1,587 typed-turn model-attempt records: 880 interpretation attempts, 510 full-answer checks and 197 Decisions calls. The 102 retry-attempt records are a **subset**, not extra records to add again. Across individual attempts, interpreter p50/p95 is 1.80/3.34 seconds, checker 1.48/2.04, and Decisions 0.58/0.88. Successful searching turns spend 2.11 seconds mean on interpretation, 1.54 on checking and 0.24 on Decisions averaged over all 506 turns; Decisions is not called on every turn. Retry attempts contribute 0.19 seconds mean within those turns, while persistent decoding failures and occasional long first attempts remain separate reliability concerns.

## What an API encoder or reranker changes

- **Hosted/API embeddings:** can move CPU/model-memory requirements off the demo host. It replaces only encoding inside the roughly 0.65-second retrieval-trigger span, adding another network dependency. Even hypothetically eliminating that entire span would save only about 5% of the mean searched-turn time; actual encoding is just part of it. This is a warm-run observation, not a cold-start or capacity benchmark.
- **Question reranking:** may improve candidate ordering or coverage if it receives a wider pool, but adds inference/network work. It does not remove the interpreter, full-answer check or DCR state protocol. Reranking the same ten cannot recover a target absent from those ten.
- **Full-answer checking:** verifies whether the mapped answer addresses the question. A question-only ranker is not equivalent and should not silently replace it to save time. Any smaller pool or model change needs a matched live quality/latency evaluation.

The strongest next latency work is to instrument individual DCR GETs, review repeated reads and per-turn process round trips, and measure before removing any. Consolidate redundant reads where freshness/enablement permits. Collapsing the current outcome-write protocol may require an explicitly designed and Portal-verified graph/API change; these measurements do not authorize bypassing DCR. Hosting the app, retrieval and DCR access closer together may reduce network cost, but the present data do not establish a particular deployment-region improvement.

The unchanged four splits have client p50 around 10.3–10.6 seconds. They differ in case mix and are regression observations, not independent model or language rankings. Latency optimization should retain the deadline/recovery behaviour and use new versioned measurements, without retuning against the fresh fixture just reviewed.
