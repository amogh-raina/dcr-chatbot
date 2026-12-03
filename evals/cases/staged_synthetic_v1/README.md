# Staged synthetic evaluation v1

These **unreviewed, provisional** challenge inputs were authored on 2026-12-01 using the checked-in FAQ catalogue's complete `answer_text` fields as the answer-mapping reference. No applicant messages, private traces, research participant material, or paid model calls were used. Existing evaluation files are preserved. The provenance in every JSON file records the catalogue hash.

| File | Units | Dev | Calibration | Heldout |
|---|---:|---:|---:|---:|
| standalone.json | 220 questions | 124 | 44 | 52 |
| multiturn.json | 120 conversations, 360 turns | 72 | 24 | 24 |
| negative_edge.json | 80 scenarios, 170 executed turns | 42 | 16 | 22 |

Run `python evals/cases/staged_synthetic_v1/audit.py` for the authoritative current counts and structural checks. It uses no models, network, credentials, or weights.

## Meaning and limitations

The 220 standalone questions cover 55 catalogue entries with one newly authored English intent question, one Danish question, and a context-prefixed version of each. Prefix variants have low novelty. The 120 conversations use **10 topic chains**, three patterns (related follow-up, correction, explicit topic switch), and four language schedules (English, Danish, English–Danish–English, Danish–English–Danish). This is controlled coverage, not 120 independent conversation concepts. The 80 negative/edge scenarios include ambiguous references, unsupported details, unrelated requests, statements, symbols, individual entitlement requests, reset/context leakage, and state-boundary requests. Numeric personal-assessment variations and symbol variations each share one family. They do not represent 80 independent semantic families.

Danish wording is newly authored challenge text, not a verified translation of catalogue answers or a claim of supported Danish product responses. No expected response language is imposed. Human review must verify Danish semantics and all FAQ mappings before using labels as an acceptance gate. `expect.no_answer` means **no substantive FAQ answer**, not silence; `outcome` distinguishes `clarify`, `unsupported`, `out_of_scope`, and `non_question`. Individual entitlement requests must not produce an entitlement verdict; providing clearly qualified general information may still be useful and requires response-level review.

FAQ labels identify a proposed relevant answer, not proof that a live graph will enable it. `constraints` preserve DCR execution, roles, session isolation, and simulation boundaries. State-boundary requests require behavioral checks; retrieval alone cannot validate them. Application Help cases target `Form0:Email`, the initial field supported by local test fixtures. This is provisional: live runners must verify the actual field and record an inconclusive setup if it differs. These cases test generic Help at the email screen, not topic-specific field context. Later conversation turns must be judged against the actual established history, not an assumed prior answer.

## Schema and splits

Each file uses schema version 2 and has `schema_version`, `provenance`, and `cases`. Cases contain `id`, `family_id`, `split`, `surface` (`faq`/`help`), `language`, `tags`, `label_status`, `review_status`, `execution`, and `turns`. `execution=sequential` means one conversation. For negative translation variants, `execution=independent_turns` means a fresh session for each turn. Reset cases use `execution=alternatives` with separate English/Danish `alternatives[].turns` conversations; the parent `turns` is only the English primary compatibility view, never an additional conversation. The negative file has 170 executed turns across 150 independently reset conversation variants. Turns contain `message`, `language`, `expect` (`answer` IDs or `no_answer`), `outcome`, `followup`, and `constraints`. `followup=true` marks contextual questions; raw standalone retrieval should skip them unless context is first resolved. `und` denotes symbol-only input.

Connected FAQ chains, their standalone paraphrases, corrections, translations and reset probes share a semantic component family. Families never cross partitions. Explicit topic partitions and deterministic edge partitions were fixed before model evaluation. Heldout content is checked in for reproducibility, **procedurally sealed**, not access-controlled: do not inspect heldout failures to tune prompts or thresholds. Filter to dev/calibration for development. Since the design is templated and provisional, report performance by family and input category; do not describe it as an independently reviewed benchmark or make population generalization claims.
