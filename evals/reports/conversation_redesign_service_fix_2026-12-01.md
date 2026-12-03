# Canonical-query service failure investigation, 1 December 2026

The live versioned query for the exact catalogue question “Should I include a personal statement?” returned HTTP 503 from the authenticated service on port 8090. A paraphrase returned HTTP 200 and ten candidates. Five guard-comparison setup requests therefore remained inconclusive: their interpreters succeeded, but DCR followed its retrieval-unavailable path before answerability ran.

This was not established to be a timeout or concurrency problem. A separate authenticated service on port 8091, started with the existing cached encoder in offline model-loading mode, reproduced the failure. Its safe diagnostic reported `score_out_of_range` with score `1.0017285346984863`. The old strict cosine bound rejected this normalization drift. A first tolerance of 1e-6 was insufficient and was not adopted as a verified fix.

The service now permits at most 0.005 drift beyond a cosine endpoint and clamps to [-1,1] before serializing the compact result. Larger drift, nonfinite values and unknown IDs remain errors. Candidate order, encoder, vectors, catalogue, thresholds and baseline responses are unchanged. The host still rejects wire scores outside [-1,1]. A boundary regression uses the actual measured score, along with invalid larger/nonfinite scores. Safe service errors expose only an allowlisted code, numeric score and query length.

Live confirmation of the corrected isolated service and the full active DCR path is recorded below when available. No active service or graph was changed during the isolated investigation.

The corrected isolated service returned HTTP 200 for the exact canonical query, ten candidates, and `FAQ_P05` first at wire score 1.0. The authenticated active service still returned 503 before reload. This is live service evidence; the active DCR path and guard replay await that reload.

After the user instructed continuation, the active retrieval service was reloaded with its normal authenticated launcher while its tunnel stayed running. The exact canonical question then passed through the real DCR Robot and checker and displayed `FAQ_P05` directly on app port 8085 (simulation trace interaction `8882621b82a74fa5b611db61d2e57430`). Ten candidates and matching catalogue/index versions were observed. The total request took 16.16 seconds. Guard setup replay subsequently also succeeded. No graph/effect URL edit was required.
