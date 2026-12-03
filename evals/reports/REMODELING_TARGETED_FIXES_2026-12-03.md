# Initial remodeling fixes: targeted development observations

Date: 2026-12-03. Status: bounded behavior/evaluator fixes verified locally and through actual app/DCR/retrieval; full remodeling and hosted deployment pending.

## Changes and rationale

- `prompts/conversation/interpret_v3_reliability.txt`: clarify bilingual complete replacements versus subject-only fragments, competing referents, retained domain versus changed task and returns to retained topics. This is an evaluated model-input change, not a lexical FAQ routing rule or policy-answer change.
- `dcrai/llm/conversation_llm.py`: reliability-only validation rejects an in-scope question/follow-up/correction/topic switch paired with `no_search`. It uses the existing bounded structured-output retry rather than changing intent or inventing a search question. Greetings/other, actual prompt replies, handover, ending and out-of-scope handling remain valid.
- `evals/staged_live.py`: validate explicit prerequisite declarations, check actual earlier displayed-answer evidence, stop missing dependencies as inconclusive and retain manual review for ambiguity/clarification meaning. Record operational failures separately. Old cases without declarations retain their previous behavior; original datasets/captures remain unchanged.

## Setup

Used the [failure-derived development cases](../cases/RELIABILITY_FAILURE_REGRESSIONS_DEV_2026_12_02.md), not fresh validation. Four correction cases and two Danish contact sequences were selected. An initial FAQ contact failure was preserved and only that three-turn sequence was rerun after adding the cross-field validator. Total: seven captured sequences, six distinct cases, 19 typed turns. No full 420-case run, model comparison, index rebuild or graph/effect change was performed.

The isolated app on 8093 used V3, reliability, OpenRouter Luna generation and Decisions, and generation reasoning disabled. Loaded source and prompt fingerprints were checked. Graph revision was `2014118@464428caed95`. The post-validator source digest is `b8e1dcb107c948f57714882a507e61d130da7cad83aad283485f3e297fc551e3`; prompt version `b1aa74f095ee`. Per-capture hashes and per-sequence runtime evidence are in the [safe aggregate](REMODELING_TARGETED_FIXES_2026-12-03.json). Initial runs precede the validator and must not be represented as final-source captures. The existing 8080/8091 apps and retrieval/tunnel were preserved.

## Observations

| Target | Observation | Interpretation |
|---|---|---|
| Danish complete replacement | Abandoned the unresolved old question, classified `complete_request`, searched current wording, displayed FAQ_25 | Previously failed behavior succeeded in this observed development replay |
| English complete replacement control | Same contract and mapped FAQ_25 | Retained behavior in this sample |
| Danish and English subject-only corrections | Retained the unresolved age-versus-content aspect, clarified; subsequent explicit replacement question displayed FAQ_P05 | No premature resolution observed |
| Danish contact sequence in Help | FAQ_36, FAQ_37, then contact/status FAQ_P02 | Established domain carried across changed task |
| Initial Danish contact sequence in FAQ | First two answers correct; third output `topic_switch/in_scope/no_search` produced generic rephrase | Semantic failure despite driver `complete`; retained as evidence |
| Post-validator FAQ contact replay | FAQ_36, FAQ_37, then FAQ_P02 | Desired behavior observed after validator change; this run alone does not prove retry was invoked or establish a causal success rate |

All 19 typed requests returned without recorded operational failures. All 13 paired Help field and application-marking checks were unchanged. No availability or latency conclusion should be generalized from this small targeted batch.

The four correction sequences have automatic `inconclusive` status because their pending-ambiguity prerequisite requires semantic review. Reviewing the actual fictional displayed clarifications confirmed they asked about age versus content, followed by the behavior described above. These are provisional coordinator reviews, not expert language/policy certification. The runner correctly avoids auto-grading semantic prerequisites from a status code. Contact driver `complete` is also not a semantic grade, as the retained failed attempt demonstrates.

## Verification and limits

Combined focused suite: **53 tests passed** covering staged runner, reliability, V3/integration and Application Help. Full-repository Ruff and whitespace checks passed. No frontend source changed, so no frontend rebuild was required. Offline tests establish contract/retry/state behavior; the live captures establish the specific observed conversations only.

Remaining work includes physical-meaning/documentation anchoring, return-topic candidate omissions, disputed ordinary-SU scope, broader context/language controls, one supported runtime/configuration, evidence/docs migration, FAQ maintenance and actual hosted packaging/acceptance. The observed fixes do not establish that V3 is perfect, that the complete regression passes or that deployment is complete.
