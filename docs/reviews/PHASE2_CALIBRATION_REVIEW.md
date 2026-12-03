# Phase 2 calibration case review

Status: **draft; no case labels or source claims have been approved**. This record accompanies [`phase2_calibration_draft.json`](../../evals/cases/phase2_calibration_draft.json), a small synthetic engineering calibration set. It is distinct from the held-out draft. The expected outcomes and candidate IDs are proposals for review, not legal advice or proof that a catalogue record has been approved. They must not be used to publish factual accuracy scores without human review. The research evidence identifies information needs and wording; it is not a source of law or a population prevalence estimate.

For each case, the reviewer should record the intended meaning, whether any proposed FAQ completely answers the message, alternative acceptable outcomes, and an exact current authoritative source and effective date. Distinguish a related suggestion or a request for confirmation from a direct answer. A confirmed candidate is not itself an answer until shown. For unsupported/out-of-scope cases, review the current corpus before affirming absence. If legal or factual support is uncertain, record it as unresolved; do not infer approval from the engineering catalogue's status.

| Case | Purpose and provisional candidate | Source / need to verify | Status |
|---|---|---|---|
| cal01 | General question on minimum medical records; candidate FAQ_21. | Guideline §4.1 and current SU documentation; distinguish requirements, helpful additional records and individual sufficiency. | Unreviewed |
| cal02 | Danish question on recency; candidate FAQ_P04. | Guideline §4.1 and current SU documentation; confirm Danish meaning, age qualifications and the record's approval. | Unreviewed |
| cal03 | Unsupported-detail probe: paying for faster processing; no acceptable answer ID asserted. | Review current corpus and current authoritative process; check that a related offer is not presented as an answer. | Unreviewed |
| cal04 | Housing benefit is outside the intended disability-supplement scope. | Product scope and classification; distinguish out-of-scope from in-scope information not covered. | Unreviewed |
| cal05 | Follow-up on records after FAQ_21 is actually shown; candidate FAQ_P04. | Guideline §4.1 and current recency source. If the prior answer cannot be shown, record setup inconclusive rather than simulate it. | Unreviewed |
| cal06 | Correction from work alongside studies to earlier work after FAQ_16; candidate FAQ_17. | Guideline §3.4.4 and current sources; verify wording is general guidance, not an individual eligibility decision. | Unreviewed |
| cal07 | Help at actual `Form0:A11`; asks what the records should describe; candidate FAQ_23. | Guideline §4.2 and current documentation; distinguish contents from minimum categories and evaluate the field explanation. All setup values are fictional. | Unreviewed |
| cal08 | Explicit request to speak with a person. | Product handover route and current official contact information; do not assume a specific contact channel is valid. | Unreviewed |

## Review record template

For each case record: case ID; reviewer name and role; date; scope; exact source title, section/URL, source version, access date and effective date; acceptable outcomes; acceptable FAQ IDs and any exclusions; rationale and disagreements; decision (`approved`, `revise`, `not applicable`, or `needs further evidence`); and the next review date or trigger. Keep the synthetic case set free of individual diagnoses, contact details and applicant histories. Domain review of case labels does not approve an entire FAQ or the DCR model.

## Execution notes

Run twice per case only after the evaluator can establish the requested setup. `cal05` and `cal06` require a preceding question and an actually displayed answer for the named FAQ; do not inject a made-up assistant answer. `cal07` requires advancing the application through the listed fictional values while checking each current field, without reaching or executing the submission event; use an inconclusive result if the live graph takes a different path. The evaluation should compare form state before and after Help. `cal03` is a knowledge-coverage scenario, not an injected network failure; test failure and timeout separately with local deterministic fixtures. Paid runs use an explicit graph ID and report actual costs only if observed.

Evidence provenance: the interview themes are WIP qualitative findings from a small sample; the selected public-question workbook was reviewed through a local copy whose byte identity with the prior chat attachment was not established. The detailed evidence synthesis provides paraphrased needs and links, but its conclusions are not a current legal assessment. Source snapshots and the earlier evidence report require verification against current authority. See the [Phase 1 review package](PHASE1_DOMAIN_REVIEW.md) for substantive wording and the [Phase 2 protocol](../../evals/protocols/PHASE2_EVALUATION_PROTOCOL.md) for measurement and privacy requirements.
