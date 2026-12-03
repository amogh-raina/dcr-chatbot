# FAQ source and review governance

Status: working review process, 27 November 2026. This is an engineering inventory and release procedure, not legal approval. The demo continues to serve its existing catalogue; neither the review register nor the validator filters search results. The approved-only serving rule and review authorities still require a separate decision.

## What is recorded

- [`faq_search/review_register.json`](../../faq_search/review_register.json) has one entry per current catalogue ID. It records the catalogue's existing provenance status and citation **as recorded**, a fingerprint of the question, variants, answer, citation, topic, availability and status, and fields for an accountable owner, verified source, source version/date, applicability, reviewer, review date and review evidence. All review states initially say `unreviewed`; this reflects missing evidence in the register, not a conclusion that no external review occurred.
- [`faq_needs_coverage.json`](faq_needs_coverage.json) is an initial need-to-candidate map from the WIP interview themes and anonymized workbook needs. Coverage is deliberately `uncertain`: linked IDs are candidates, not proven complete answers. Candidate variants are unpublished. A local guideline copy, archived official-page snapshot and internal FAQ draft have distinct `source_kind` values; an internal FAQ is not an official source. An unreviewed snapshot is not verified current law. Neither the ten needs nor the supplied research are a population prevalence estimate.
- Three catalogue entries, FAQ_25, FAQ_42 and FAQ_43, currently carry `drafted_needs_review`. The other catalogue statuses describe how records were built; none is automatically equivalent to human approval. The register includes all 55 entries as unresolved until evidence is recorded.
- `index_snapshot` binds the inventory to SHA-256 hashes of the catalogue, vectors and embedding metadata. A content fingerprint binds each review entry to the exact catalogue record. A matching hash proves identity, not factual accuracy, legal authority or reviewer competence.

## Review process

1. Use the [Phase 1 domain review](PHASE1_DOMAIN_REVIEW.md) and the [Phase 2 calibration review](PHASE2_CALIBRATION_REVIEW.md) to identify questions for the domain owner. Do not copy Reddit usernames, medical details or applicant traces into the register.
2. For each need, check whether any existing answer covers it, at what application stage, and with what qualifications; record exact official source and effective/version dates, and keep coverage uncertain when the evidence is insufficient. Research wording can motivate variants, but cannot establish an answer or approval. Do not publish `candidate_variants_unpublished` automatically.
3. For each catalogue record, identify a responsible owner and independently verify the exact official source passage, source version or effective date, applicability, exceptions and meaning. Ask an authorized domain reviewer to assess the wording and record the reviewer, ISO review date, durable review evidence and next review date as appropriate. Record where evidence is absent or conflicting rather than infer approval. Existing source citations are starting points, not proof of current authority.
4. Use states `unreviewed`, `candidate`, `evidence_linked`, `drafted`, `under_review`, `approved` or `retired`. Normal progression is unreviewed/candidate → evidence linked → drafted → under review → approved; a changed source or record returns to review, and retirement prevents future publication once a serving policy is implemented. The validator checks the current entry's shape and approval evidence; it **cannot** establish reviewer identity or enforce historical transitions. Use Git review/history and linked evidence for the audit trail.
5. An approved record requires an owner, reviewer, review date, exact source locator, source version/effective date, applicability and exclusions, and a durable review-evidence locator. The validator accepts a syntactically valid HTTPS URL or an existing repository-relative file with an optional anchor. It does not open a URL, validate an anchor, or determine whether a source/reviewer is authoritative. A domain owner must make those decisions.
6. Before refreshing a fingerprint or the three snapshot hashes after a content change, inspect the diff and return affected records to review. Never update hashes or mark records approved merely to silence a validation error. Maintain existing FAQ IDs; the expanded FAQ markdown uses a different numbering scheme, so do not match those numbers mechanically.

## Offline validation

From the repository root in the project environment:

```sh
python -m faq_search.governance
python -m unittest tests.test_faq_governance
```

The validator checks register IDs and fingerprints, documented approval fields, coverage links, metadata schema and row IDs/text/variants, vector shape, finiteness and approximate normalization, and all three snapshot hashes. It makes no model or network call and writes no files. It checks local candidate-source files exist, so a checkout missing the user's supplied source snapshots will report missing locators until those sources are made available. An HTTPS locator is checked syntactically only. A passing run is **not** approval, current-law verification, a legal-accuracy test, a retrieval-quality evaluation, or proof of a live DCR configuration.

## Review and release plan

The existing builder, embedding script and search service do not implement a versioned atomic release or approval filter. Do not confuse a successful validation with a deployed revision. For a future controlled release:

1. Produce a new versioned staging directory with the reviewed catalogue, vector file, embedding metadata, review register, coverage map and a manifest of hashes, model name, dimensions, normalization, source versions, build date and reviewer decisions. Keep the previous release unchanged. Record the exact source and code revisions and model; question/variant or embedding-model changes require rebuilding the relevant embeddings.
2. Validate the staged artifacts as one set with the governance validator, existing builder/index tests, candidate/citation checks and synthetic evaluation. A model or prompt change also needs its own evaluation. Domain approval and explicit serving policy are separate checks. No legal claim is inferred from a passing test.
3. Implement and test a versioned-release pointer or equivalent atomic switch **before** relying on one. The current service loads its fixed data paths into memory, and the repository currently has no such atomic-switch or live-reload implementation. Do not replace its files piecemeal while serving. Until a switch is implemented and reviewed, stop the service for a controlled replacement and restart it; that procedure causes downtime and is not an atomic hot deployment.
4. On restart confirm the active release and model, readiness, candidate IDs/citations and both DCR retrieval paths with synthetic input, including failures and timeouts in an authorized test setup. Roll back by restoring the complete prior artifact set and restarting; do not mix records, vectors and metadata from different releases. Never put keys in an artifact or graph.

Do not import a graph, alter a live Portal effect, deploy to AWS, or change the current serving gate merely by following this review document. Those actions have their own scope and verification requirements.
