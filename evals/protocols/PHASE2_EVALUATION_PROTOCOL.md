# Phase 2 evaluation protocol — working draft

The baseline is the existing 15-case paired pilot in [the Phase 1 report](../reports/phase1_pilot_2026-11-27.md), not the historical 147-run report. Its labels are provisional; a single run per version cannot establish improvement. `phase2_heldout_draft.json` is a separately identified set of synthetic scenarios for human review. Do not tune prompts, thresholds or variants using this held-out set; its labels must be reviewed before any score is presented as authoritative.

## Review and coverage

For each held-out case, a reviewer should confirm the intended meaning, applicable current source and version, whether each proposed FAQ is an acceptable answer, acceptable alternative outcomes, and any missing context. Review the expected handling of the two-part question, ambiguous reference, individual assessment and FAQ_25 in particular. Record reviewer, date, rationale and disagreement without real applicant data. FAQ_25, FAQ_42 and FAQ_43 are marked as needing review in the catalogue; do not interpret an expected-ID label as approval of their content.

The cases cover independent and Danish questions, unsupported and out-of-scope requests, ambiguous references, follow-ups, corrections, topic switches, current-field Help, individual assessments, two-part questions, handover, failure/timeout, session reset and overlapping documentation topics. More cases and an independent, human-reviewed calibration set are needed before this can serve as a representative benchmark. The JSON is intentionally not passed to the existing follow-up evaluator: its outcome vocabulary includes field help, failure fixtures and clarification semantics that the existing grader cannot represent. Do not silently map them to `no_answer` or mark related offers as correct answers.

## Measurement and reproducibility

Freeze the cases and labels before testing. Record commit and working-tree patch hash, graph revision and whether it is a stub or live Portal, corpus/vector metadata and hashes, model identifiers, prompt and registry versions, thresholds, interface, mode, date, number of repeats and provider. Compare candidate recall before API filtering, candidates exposed to answerability, classification, final outcome and the answer actually shown separately. Report false direct answers, appropriate clarification and abstention, related-offer usefulness, source/citation support, latency and provider-reported usage/cost where available. A candidate not returned by the API cannot be recovered by a full-answer checker. Missing measurements must be marked unavailable rather than estimated.

Use synthetic data only. The existing harness may change the model rewrite between two runs, so its paired pilot measures full pipelines with model variability, not a controlled causal effect of answer length. For a tighter comparison, replay identical frozen queries and candidates through both answerability checks with matching model, settings and prompt except the intended answer-input difference. Keep independent repeated end-to-end runs as a separate measurement. Require a human to assess legal/source support; model grading alone is insufficient.

## Failure and state checks

Run local mocked tests for each FAQ and Help continuation and verify unavailable is distinct from no match, Help does not mutate application answers, unconfirmed interpretations do not become form facts, sessions do not leak state, and explicit handover is available. Direct Portal checks should use a known graph and isolated synthetic simulations. Existing graph 2014118 passed the 11-case isolated and sequential outcome-table fixture; search success was observed on both surfaces, while separately induced failure and timeout remain unverified. Do not modify the current production/demo effect solely to force failures; use an isolated authorized test graph/effect or a safe documented fixture.

Phase 2 is complete only once the reviewed cases, reproducible execution and limitations are documented, with a human-reviewed baseline. No numeric production gate is implied by this draft; select thresholds after stakeholder review.

## Recording and reporting observations

`phase2_observations` is an **offline reporting tool**, not a driver of the app or an automatic legal grader. Capture each synthetic run separately using this JSON shape (the example is illustrative, not a measured result):

```json
{
  "metadata": {
    "code_revision": "<commit>", "working_tree_hash": "<diff hash>",
    "graph_revision": "<revision or stub>", "corpus_hash": "<hash>",
    "model": "<model and embedding model>", "prompt_version": "<version>",
    "registry_version": "<version>", "thresholds": {"single": 0.8},
    "mode": "dcr", "provider": "<provider>", "date": "<date>"
  },
  "observations": [{
    "case_id": "h13", "repeat": 1, "surface": "application_help",
    "outcome": "unavailable", "ranked_ids": null, "exposed_ids": null,
    "shown_ids": null, "latency_seconds": null
  }]
}
```

Allowed outcomes are `answer`, `confirm`, `options`, `clarify`, `related`, `field_help`, `not_covered`, `out_of_scope`, `handover`, `unavailable`, `same_faq`, `error` and `unknown`. Record `options` for a list of candidate choices and use `clarify` only when evidence shows a clarification question; do not infer targeted clarification from a generic candidate list. Record `unknown` when the available response or trace is insufficient. Use `null` for missing stage data and `[]` for an observed empty list. Outcome names describe what happened, not whether it was appropriate. Store the text actually shown and any reviewer commentary separately in a synthetic-only reviewed record when needed; this summary intentionally does not evaluate them.

Run `python -m evals.support.phase2_observations --cases evals/cases/phase2_heldout_draft.json --observations <synthetic-observations.json> --report <new-report.md>`. The tool checks case/surface, repeats, outcome names and basic types; it hashes the case file, counts outcomes and stage availability, reports missing provenance, and will not overwrite an existing report. It does not execute fixtures, label outputs correct, establish candidate recall, compute cost, or certify source support. A human must review each case and observation before drawing conclusions. Keep raw runtime traces and real applicant text out of Git.

## Independent-case live capture

`phase2_live` drives the existing app in a fresh session for each explicitly selected synthetic case. It supports explicit prior turns and synthetic form steps, verifies that the requested FAQ answer or field was actually reached, and records an inconclusive setup if not. It refuses live fault injection. Its output records visible status, displayed IDs, the response and final-turn latency; it does not read interaction logs, establish ranking or candidate exposure, verify the running app's model or configuration, or grade the result. Observer provenance is kept separate from unknown running-app provenance.

Example: `python -m evals.support.phase2_live --cases evals/cases/phase2_research_draft.json --ids r01,r03 --graph 2014118 --output /private/tmp/phase2-observations.json`. Then run `phase2_observations` on the result. Use a new output path, synthetic case data and an authorized graph. These calls can invoke paid models. Multi-turn and form-field cases require explicit setup verified by the driver. Independently induced failure/timeout cases require controlled local fixtures or a separate authorized test graph; do not count them as live-tested by this driver. Output is checkpointed after each observation and marked incomplete until the run finishes.

`phase2_research_draft.json` is a separate set of paraphrased research-informed calibration candidates, not the held-out set. Source notes reference the evidence synthesis and the local interview/workbook materials as sources of needs and phrasing, not as legal authority. They do not imply population prevalence or approval of a factual answer. Review and freeze any future benchmark labels before scoring.
