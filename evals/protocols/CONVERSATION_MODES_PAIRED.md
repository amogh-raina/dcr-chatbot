# Three-mode fictional conversation capture

`conversation_modes_paired.py` compares observations from three independently started local app instances, never changes their settings, and does not start processes or load `.env`. Configure normal with both `TURN_CONTEXT_V1` and `CONVERSATION_V2` off; the second with only `TURN_CONTEXT_V1` on; the third with only `CONVERSATION_V2` on. V2 has precedence if both are on. Use the same graph revision, retrieval service and index, model/provider, code, prompts, thresholds and other settings, and separately verify and record these settings without recording secrets. Distinct URLs alone do not prove distinct modes. The output explicitly marks operator-supplied modes and graph revision as unverified.

Use a fresh fictional session for each case and mode. Supply only synthetic case files and do not commit run captures containing applicant data. Example, after independently preparing isolated processes and verifying their configuration:

```sh
python -m evals.support.conversation_modes_paired --cases evals/cases/conversation_poc_paired_draft.json \
  --ids general_faq_ambiguity --graph 12345 --normal http://127.0.0.1:8081 \
  --turn-context-v1 http://127.0.0.1:8082 --conversation-v2 http://127.0.0.1:8083 \
  --output /tmp/conversation-mode-observations.json --repeat 2
```

The runner refuses to overwrite output and records partial results after each case/mode. It rotates the six mode orders, checks previous-answer setup where explicitly specified by the existing format, and records setup failures and transport errors; it is not a semantic judge. An odd or short run does not balance all orders. Staged dataset `faq` and `help` cases are converted to executable message steps and their labels remain provisional; they must be reviewed separately. Cases marked `independent_turns` or `alternatives` are expanded into distinct sessions, preserving their source case IDs; translations are never combined into a conversation. The driver does not automatically select displayed choices between messages. If a prior response did not establish the conversation context assumed by a subsequent message, or a field could not be verified, that turn is inconclusive, not a failed/passed context interpretation. Help cases currently specify `Form0:Email` as a provisional initial field; this is verified at runtime and does not test other fields. Live setup reaches only the current initial application field unless valid fictional form setup is explicitly supplied.

Inspect actual displayed response, answers, choices and the search string where available; record accepted interpretations, unsupported vs unavailable, language and final outcome. Snapshot form state through a separately verified callback or procedure, and independently verify graph revision, app configuration, prompt/registry/index versions and per-stage evidence. Latency is request duration, not per-stage timing or cost. Results do not prove source correctness, session isolation or actual event behavior beyond observed responses. No failure injection into the shared DCR effect.
