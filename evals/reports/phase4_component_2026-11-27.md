# Phase 4 synthetic reference-guard inspection

**Component-only, provisional:** these results are not a live or model baseline, an end-to-end evaluation, or legal review.

Case file SHA-256: `d6f5ebf9de55058522aeda09d1f15082b56a8523b33eda7b4ef9eba580407a87`; component SHA-256: `62401e6ecdcfc334d595300d29be4fae2744c05c58a33a6b47edac57420f8f5a`.
Case review status: `draft_needs_human_review`.
Observed guard intents: {'clarify': 3, 'continue': 7}.

| Case | Scenario | Draft expectation | Guard output | References |
|---|---|---|---|---|
| p4c01 | both_referents | clarify | clarify | Medical records, personal statement |
| p4c02 | clear_referent | search | continue | none |
| p4c03 | correction | search | continue | none |
| p4c04 | topic_switch | search | continue | none |
| p4c05 | no_context | clarify | clarify | none |
| p4c06 | field | clarify_or_field | continue | none |
| p4c07 | danish | clarify | clarify | journaler, personlig beskrivelse |
| p4c08 | direct_independent | search | continue | none |
| p4c09 | unsupported_detail | search | continue | none |
| p4c10 | user_switch | search | continue | none |

The old pipeline is **not measured** by this test. `continue` means only that this guard did not intercept the message; the downstream model, DCR and retrieval behavior are not exercised. Review expected labels and compare full runtime outcomes separately before enabling the flag.
