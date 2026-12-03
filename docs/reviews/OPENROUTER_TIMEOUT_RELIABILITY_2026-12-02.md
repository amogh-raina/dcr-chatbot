# OpenRouter timeout reliability review — 2 December 2026

This is a diagnosis and proposed **post-baseline** work. It does not change the frozen 420-case evaluation, model configuration, prompts, or runtime behavior.

## Observed and verified

The development capture contained `conversation_turn_v3` model-call trace latencies of 310.303 and 394.666 seconds despite a configured 45-second model timeout and a 120-second evaluation-client timeout. These values are model-call trace durations, not proof of a single provider request lasting that long. The current structured-call loop may make two attempts, each receiving the full model timeout. The adapter also performs a separate metadata request with its own timeout before generation.

The adapter and evaluator use Python `requests` timeouts. Those timeouts bound connection and socket-read inactivity, not the complete elapsed duration of a request. The evaluation client timing out does not itself cancel the Flask/Waitress handler or its upstream request. A late handler could therefore continue consuming resources and potentially complete state-changing work after the client stops waiting; this consequence has not been established for each observed timeout.

Retries and continuing network activity are possible contributors to the long durations. The available evidence does **not** establish which phase or upstream behavior caused them. Report client timeouts as uncertain outcomes, not proof that the server did no work or that a provider canceled or did not bill the request.

## Proposed work after the baseline

Define a monotonic total deadline for each structured model operation, covering metadata, connection, response headers and body, parsing, and all retries. Pass only the remaining budget to each phase and do not start a retry after it expires. Use a cancellable transport that closes responses on timeout; bound response size and check the remaining budget around synchronous parsing. Record timeout phase, elapsed time, attempt count and safe routing metadata, without response bodies or reasoning text.

Do not rely on canceling a future around a blocking `requests` call: cancellation alone does not stop the underlying thread or socket. Bound concurrent work and cleanup, including DNS resolution. A managed asynchronous transport with bounded resolver behavior, or a suitably bounded worker-process design if hard isolation is required, should be assessed. Cancellation of a local request cannot guarantee that the provider stops generation or billing. Ensure timed-out or superseded work cannot commit a late result to the session or DCR; verify the actual state transitions before choosing a guard.

A model-operation deadline alone does not bound a complete user turn with sequential DCR, retrieval, Decisions, fallback and other calls. If a turn-level latency objective is required, define a separate end-to-end deadline and propagate its remaining budget across those operations.

Verify the implementation offline with a fake clock and a controllable local server: stalled headers, slow or trickled bodies, delayed metadata, exhausted retry budgets, cancellation and response cleanup, bounded concurrency, and prevention of late state changes. Preserve existing valid-output and refusal handling, and confirm that traces distinguish failed and timed-out attempts. Live checks should follow only after the frozen baseline is complete.
