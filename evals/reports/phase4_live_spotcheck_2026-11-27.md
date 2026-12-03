# Phase 4 live synthetic spot check — 2026-11-27

Two temporary local app processes used the same working tree and Portal graph 2014118, with `TURN_CONTEXT_V1` respectively off and on. Each ran one fictional FAQ-chat and one Application Help scenario. The setup asked “Should I include a personal statement?” and required FAQ_P05 to actually be displayed before asking “Does it have to be recent?” The Portal graph revision and independently running retrieval-service configuration were not verified. This is an exploratory spot check, not an accuracy comparison or domain review.

| Surface | Flag off | Flag on |
| --- | --- | --- |
| FAQ chat | Inconclusive: the expected prior FAQ was not explicitly offered. | Inconclusive: request timed out. |
| Application Help | Prior FAQ displayed; the follow-up returned the existing closest-answer/no-more-detail response. | Prior FAQ displayed; the follow-up asked which item was meant, offering “medical documentation” and “personal statement”. |

The observation driver labels the new clarification status `unknown`; the status and options above are the actual response, not a grade. The Help results are single stochastic observations, and the chosen option and resulting search were not exercised by this live driver. The feature-enabled Help follow-up took approximately 60 seconds; this isolated result does not establish the cause. Browser preview and offline tests cover the choice interaction with mocks, not the live Portal effect.

Keep the flag disabled. A broader paired evaluation must establish actual context on both surfaces, complete the selection and search, exercise correction, topic changes, session isolation and failures, and review outcomes and latency. The guard currently recognizes a narrow pair of documentation references and does not establish general conversational understanding. See [the evaluation protocol](../phase4_EVALUATION.md) and [component observations](phase4_component_2026-11-27.md).
