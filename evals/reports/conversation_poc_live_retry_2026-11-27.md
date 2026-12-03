# Conversation PoC live retry — 27 November 2026

Fictional conversations ran against an isolated local app started with `CONVERSATION_V2=1`, `TURN_CONTEXT_V1=0` and interaction logging disabled, using Portal graph 2014118 and the separately running retrieval service. The exact graph revision and retrieval-service configuration were not independently verified. The running user app was left alone. These are individual observations, not accuracy measurements or review of FAQ content.

The initial FAQ-chat setups stopped at a displayed DCR scope check. The evaluator was updated to select the explicitly offered in-scope option `1`, after which it still requires the expected FAQ to be explicitly offered and shown. Unit tests cover this change. Older observations remain unchanged; the initial chat cases are superseded only as setup attempts, not counted as follow-up results.

| Surface and scenario | Observed result |
| --- | --- |
| FAQ chat: ambiguous document follow-up and choice | Established FAQ_P05, asked which document, searched “Does the medical documentation have to be recent?”, offered FAQ_P04 among options, and displayed its mapped answer after selection. |
| Help: same complete choice sequence | Established FAQ_P05, asked which document, searched the selected subject, offered FAQ_P04 and displayed its mapped answer after selection. Actual before/after form marking was not observed in this live run. |
| Help: older specialist records after documentation and recency answers | Both required prior answers were shown. The system proposed a specific rewrite and offered a confirmation for FAQ_P04; the confirmation was not selected in this case. |
| FAQ chat: documentation → psychologist letter → correction → income | The first follow-up was rewritten to a psychologist-letter question and FAQ_22 was offered for confirmation. The subsequent doctor-letter correction and income question each produced a request to restate, rather than a useful search. |
| FAQ chat: correction after earlier work question | Setup reached FAQ_16; the correction about work before studies produced a request to restate. |
| FAQ chat and Help: income topic switch after FAQ_P05 | Both reached their prior-answer setup; each asked the user to restate the income question rather than proceeding to a useful result. |
| FAQ chat: longer specialist-record chain; Help: work correction and additional documentation chain | Inconclusive: at least one required prior FAQ was not offered, so the target message was not sent. |

During these concurrent tests, application logs reported `Conversation reference outside visible context` for some interpreter calls. The process uses a generic restatement response when interpretation fails, but interleaved logs do not identify which specific observed turns produced each warning. The reference-validation and model-output interaction is a concrete diagnostic lead; the exact cause of every restatement remains unconfirmed.

Fictional raw observations are retained locally under `/private/tmp/dcrai-retry-help-0926.json`, `/private/tmp/dcrai-retry-choice-0926.json`, `/private/tmp/dcrai-retry-chat-scope-0926.json`, `/private/tmp/dcrai-retry-chat-chain-scope-0926.json`, `/private/tmp/dcrai-rerun-chain-chat-0926.json` and `/private/tmp/dcrai-rerun-chain-help-0926.json`. The extra documentation-chain inputs are in `/private/tmp/dcrai-rerun-chained-cases.json`. Temporary files may be removed by the operating system. Neither source validity nor individual eligibility was evaluated. Keep V2 off by default pending fixes and broader paired testing.
