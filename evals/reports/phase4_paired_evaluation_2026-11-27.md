# Phase 4 paired synthetic evaluation — 2026-11-27

**Decision: keep `TURN_CONTEXT_V1` disabled.** This exploratory run shows a useful clarification in one Help scenario, but does not establish reliable behavior across both surfaces, completion of the choice flow, or general conversational understanding. It is not expert review of the answer content.

## Method and provenance

Two temporary loopback app processes ran the same working tree with the flag explicitly off and on respectively; the existing running app was not changed. Both used Portal graph 2014118 and its configured retrieval effect. The exact Portal graph revision and independently running retrieval-service configuration were not verified. The evaluator provenance recorded local registry and prompt versions `2cae0c6148bd` and `17187f6471ff`; it does not independently verify the running service configuration. Each observation used a separate simulated session and fictional text. Cases and provisional intent categories are in [the input set](../cases/phase4_live_paired_draft.json), SHA-256 `41ef412d1dc649356629b93d315232468d2a3a11815a3469ace854552b7beb79`; the guard SHA-256 was `62401e6ecdcfc334d595300d29be4fae2744c05c58a33a6b47edac57420f8f5a`. One observation per case and flag cannot establish rates or control model variability.

For prior-answer cases, setup required “Should I include a personal statement?” to display FAQ_P05. The follow-up was submitted only if setup established that answer. The no-context case used a fresh session. Eight scenarios were attempted under each flag, across FAQ chat and Application Help.

## Observations

| Surface and fictional follow-up | Flag off | Flag on | Interpretation |
| --- | --- | --- | --- |
| Help: “Does it have to be recent?” after FAQ_P05 | No additional answer; prior FAQ described as closest. | Asked which item, with “medical documentation” and “personal statement” options. | Setup succeeded in both; promising clarification, but no choice was selected in this live run. |
| Help: “How recent must medical records be?” after FAQ_P05 | Displayed FAQ_P04. | Displayed FAQ_P04. | Both reached an answer; correctness and source wording need expert review. |
| Help: “How much can I earn?” after FAQ_P05 | No matching FAQ returned. | No matching FAQ returned. | Both returned the same no-match response; this does not prove correct routing for other topic switches. |
| Help: “What about that?” in a fresh session | Offered FAQ_P01 as related. | Asked the user to name the item. | The enabled guard provided a clarification rather than offering a related FAQ in this one run. |
| Chat: the three preceding prior-answer scenarios | Setup inconclusive in all three: FAQ_P05 was not explicitly offered. | Setup inconclusive in all three for the same reason. | No target follow-up was submitted; no conclusion about the flag in these scenarios. |
| Chat: “What about that?” in a fresh session | Asked a scope-check question. | Asked the same scope-check question. | Existing triage handled this before the guard on both runs. |

The observation driver reports the new `faq_reference_clarify` as `unknown`; the displayed status and options above are recorded directly, not treated as an error or as an outcome grade. Latencies for successful target turns ranged from about 2 to 14 seconds; these single measurements include variable live services and do not isolate the feature's latency or establish cost.

## Remaining evaluation before enabling

Establish a prior answer reliably in real FAQ-chat sessions and compare both modes; follow a selected reference through the resulting search and final visible answer on both surfaces. Include typed corrections while a prompt is pending, another topic switch, different ambiguous subjects, Danish, form-field context, session separation, human handover and controlled failure cases. Check that no application fields change and that searches contain the intended subject. Review actual answers and labels with a domain expert and inspect latency over repeated runs. Use controlled fixtures or a separately authorized test graph for failures; do not inject failures into the existing Portal effect.

The current guard recognizes only a narrow pair of documentation references, and unchanged cases are still handled by the existing model and DCR pipeline. These findings do not justify claiming general follow-up understanding or enabling the flag by default.
