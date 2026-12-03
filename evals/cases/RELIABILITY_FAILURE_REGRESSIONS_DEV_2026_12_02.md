# Failure-derived development journeys

[Dataset](reliability_failure_regressions_dev_2026_12_02.json): **20 sequential cases / 54 typed turns**, covering nine semantic scenario groups, plus two separate protocol-fault recipes. Sixteen cases copy their original complete `turns` arrays exactly; four are minimally edited controls with no observed baseline. No original fixture or capture was changed, and no new model/DCR runs were made to create this set.

The user authorized using observed failures to develop the next pipeline. These inputs are therefore **development data**, including replays of the formerly blinded fresh journeys. They are not unseen evaluation. The old 420-case regression and its failures remain the baseline; this smaller set supplements rather than replaces it. A future unseen set must use inputs not inspected during tuning and stay separate until the improved version is frozen.

| Scenario group | What to inspect |
|---|---|
| `correction_scope` | Danish complete replacement versus successful full-question and subject-only controls |
| `physical_meaning` | Help field anchoring, preservation of the work-ability distinction, honest related-only coverage |
| `return_topic_faq`, `return_topic_help` | Return to minimum records and fresh retrieval coverage of supporting FAQ_21 |
| `ordinary_su_boundary` | Ambiguous referent and disputed general-SU scope; **domain review required, do not score** |
| `contact_domain_faq`, `contact_domain_help` | Danish contact/status clarification despite established benefit context; explicit-domain controls are unobserved |
| `prerequisite_evidence` | Driver-complete paths that never established the initial ambiguity |
| `full_dev_contact` | Exact earlier full-development contact/scope failure and a minimally explicit-domain control |

The protocol recipes cover invalid model JSON and a deadline with an uncertain DCR write. They belong in controlled fault tests, not semantic answer gold. They do not require paid models. The dataset names existing offline tests as implementation references; it does not add a fault-injection runner.

## Capture only the group affected by a change

After checking the intended app's nonsecret configuration, use the existing live capture driver from the repository root. Choose a fresh output filename:

```sh
python -m evals.staged_live \
  --cases evals/cases/reliability_failure_regressions_dev_2026_12_02.json \
  --split dev \
  --ids failure_dev_complete_da_help,failure_dev_complete_en_help,failure_dev_subject_da_help,failure_dev_subject_en_help \
  --graph 2014118 --base http://127.0.0.1:8091 \
  --diagnostics --timeout 55 --output /tmp/failure-dev-correction-new.json
```

For a retrieval change, select the `failure_dev_return_*` pairs instead. Add broader regression coverage at integration/freeze boundaries; a complete 420-case run is not necessary after every small development edit. Use actual app/DCR/retrieval for behavioral capture. This preparation itself made no network evaluations.

## Assessment and comparison

`reviewed_semantics` records prerequisites, acceptable outcomes, prohibited assumptions and source support. **These fields are manual assessment metadata; the current driver does not enforce or automatically grade them.** In particular, driver `complete` is not semantic success. If the required prior answer or pending ambiguity was absent, mark the dependent behavior inconclusive and record any operational failure separately. A later mapped answer cannot repair that missing prerequisite retroactively.

Original `expect.answer` fields remain unchanged in exact replays for provenance and displayed-option selection. They are not the new semantic gold. The ordinary-SU case is explicitly `do_not_score` / `domain_review_required`; its historical FAQ_05 target must not silently expand graph scope. FAQ_15/07 are related references for the physical-meaning question, not automatic direct-answer successes. Count provisionally guided selections separately from immediate mapped displays. Attribute candidates only when both captured turn IDs exist and match; stale/missing metadata does not prove current retrieval omission.

[Safe baseline projection](../reports/RELIABILITY_FAILURE_BASELINE_2026-12-02.json) maps new case IDs to original capture/case IDs and hashes, sequence status, typed outcomes, interpretation, search freshness and field/marking checks. It contains no messages, form values or session IDs. New controls have `baseline: null`; never claim they previously passed. Compare a future targeted capture against this existing-run projection without paying to rerun the old version merely to reconstruct its observations. Retain operational failures, inconclusive paths and disputed labels alongside successes.

All answer mappings and Danish wording remain provisional; behavioral/source review is not expert legal validation. Language and surface controls are single observations, not causal model or language rankings.
