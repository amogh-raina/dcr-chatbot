# Conversational FAQ and Application Help: implementation plan

Status: agreed planning direction, 1 December 2026. This is a handoff for implementation, not evidence that the redesign or live evaluation is complete. Read the [next-session handoff](../handoffs/HANDOFF_2026-12-01_conversation_redesign.md), repository `AGENTS.md`, and current implementation before acting. Later user instructions override this plan.

## 1. Purpose and existing system

Build a conversational interface that interprets a user’s message in context, searches the existing FAQ question-and-answer catalogue, and returns mapped answers that actually address the question. The same conversation and answer-selection components serve standalone FAQ chat and Application Help.

```text
User message
  → interpret message using relevant session context
  → clarify, or produce a standalone search question
  → map interpretation to the appropriate DCR process choice
  → DCR permits or rejects the next process event
  → retrieve a wider set of FAQ question matches
  → LLM checks the full mapped answers
  → DCR governs answer, choice, related offer or no-answer flow
```

DCR remains authority for process state and permitted events. The application and models interpret language; the retrieval service finds candidates; the answerability model assesses mapped answers.

| Capability | Existing position at planning time |
|---|---|
| FAQ catalogue and search | Questions and variants are embedded with the current local encoder. The service exposes at most three candidates and may reduce that to one before answer checking. |
| Answer checking | The application can give an LLM full mapped answers and distinguish answers from related information, but cannot check omitted candidates. |
| Conversation interpretation | Experimental `CONVERSATION_V2` uses an LLM and restricted intent schema; its path is not reached uniformly for every message. |
| Session context | V2 keeps bounded process-local turns, shown answers, an active thread and pending clarification. It does not yet reliably separate unresolved intent from corrected subject or provide compact earlier-topic context. |
| DCR triage | A model uses policy text from the graph to classify messages. DCR gates search and controls outcomes. The graph policy also contains rewriting instructions, overlapping with V2. |
| Live evaluation | Synthetic cases and live runners exist; labels are provisional and some Help runs cannot verify form state. |
| Live findings | V2 handled a specific two-document clarification and selection on both surfaces. Other tests exposed a possible assumption after a correction and inconsistent Danish retrieval. These are limited observations, not general accuracy results. |

Reuse existing components and preserve the current experimental baseline. See the handoff for evidence and links.

## 2. Feature design

### A. Shared turn interpretation and intent taxonomy

**Why:** Triage and V2 overlap. One structured record should describe what the user appears to be doing and how that maps to the process.

Create a shared, versioned interpretation schema for typed messages in FAQ and Help. Keep conversational intent, scope and next action distinct:

| Field | Values or purpose |
|---|---|
| `intent` | `new_question`, `follow_up`, `clarification_reply`, `correction`, `topic_switch`, `handover_request`, `end_conversation`, `other` |
| `scope` | `in_scope`, `out_of_scope`, `uncertain` |
| `search_behavior` | `search_original`, `search_resolved`, `clarify`, `no_search` |
| `resolved_question` | Standalone search question when appropriate; otherwise empty. |
| `context_references` | Identifiers of session items used to interpret the turn. |
| `clarification` | A focused question and grounded selectable choices when appropriate. |
| `thread_update` | Proposed topic, subject, qualifiers and unresolved aspects; never application facts. |

Use one structured LLM interpretation call for each typed message on the experimental path. Explicit clicks on displayed options are matched to that actual prompt, not reclassified as free text. Validate schema values, references and choices in application code. Restricted output values constrain the contract but do not make model judgments deterministic or correct.

Maintain the chatbot's existing intended scope: general questions about rules may be in scope; an individual eligibility decision, medical advice or unrelated service is not. On interpreter failure or invalid output, explain that interpretation is temporarily unavailable and record an appropriate safe diagnostic. Multi-model fallback is future work.

**Where/dependencies:** Extend the existing V2 interpreter and `prompts/conversation/` instructions. Both surfaces must invoke the shared interpretation contract before mapping to DCR choices. Fixed prompts and test conversations must not contain real applicant or research data.

### B. Session context, rewriting and corrections

**Why:** Follow-ups need relevant history; topic switches must not inherit unrelated context. A fluent rewrite can add an unsupported assumption.

Keep bounded session-local context for recent user messages, actual displayed answers and selections, FAQ IDs/citations, the active task, pending clarification and its unresolved aspects, a compact list of recent topics, and the current visible Help field where appropriate. Preserve the original message, proposed search question and context references. Inferred conversational context never becomes a verified application fact.

Search a clear standalone message as written; resolve a clear follow-up into a standalone question; ask a focused clarification before searching when plausible interpretations would change the answer. A subject-only correction updates the subject without deciding an unresolved intent. On a topic switch, omit unrelated context; if an older topic cannot be resolved from retained state, ask rather than guess.

Keep the existing narrow document guard as an experimental comparator, not the general understanding architecture. Compare it enabled and disabled with matched live cases; retain, revise or remove it based on missed and unnecessary clarifications. Sessions remain temporary and process-local for this phase; persistent history and long-term user memory are deferred.

**Where/dependencies:** Extend V2 state in `dcrai/chat/` and record what each surface actually showed. Help uses field context but must preserve DCR form state and must not write inferred conversational facts to fields.

### C. DCR process boundary

**Why:** DCR can govern the process without owning detailed language interpretation and rewriting instructions.

Interpret typed messages in the application, then map them to DCR-facing choices: question, prompt reply, end, or out of scope. Reuse `FAQ_Triage` initially as the DCR gate. Remove overlapping model interpretation/rewriting instructions from the graph policy through a coordinated host/graph change. A model proposal never overrides an event that DCR has not enabled.

Match replies and corrections against the actual prompt on screen; do not mistake a new question or correction for an earlier choice. Preserve the application simulation, Help events and modeled determinations. Introduce the redesign as a separate experiment and retain the current baseline until matched live evaluation supports a default decision.

**Dependencies/graph impact:** The source graph currently contains triage policy and relations, so inspect the active graph and effect before determining the required change. Prepare the smallest compatible change, structurally validate it with the DCR skill, and execute relevant Portal paths before adoption. If live Portal activation is needed, pause dependent live tests until it is available. Preserve the source and rollback path; don't assume source validation proves Portal behavior.

### D. Wider retrieval and answerability

**Why:** A relevant FAQ ranked fourth or tenth cannot reach the checker through the current three-candidate response.

Keep the existing encoder and question/variant index. Do not activate staged variants, answer embeddings, rerankers or API-hosted embeddings in this phase. Add a versioned experimental response returning a wider list of unique FAQ candidates without early reduction to one or three; preserve the existing response for the baseline.

Start with 10 internal candidates and compare 3, 5, 10 and 20 in staged live runs; use 55 as a diagnostic reference where the live contract permits it. Choose the eventual count using coverage, answer quality, latency and cost rather than assuming 10 is optimal.

Keep DCR-carried data compact: prefer candidate IDs, scores and catalogue/version identifier, then load matching complete questions, answers and citations from the application's existing catalogue. Verify application/service catalogue versions before answer checking. A missing record or version mismatch means unavailable, not no answer. Verify the active Portal effect's response transformation and size limits; update the effect or graph only if required.

Use one structured LLM call to classify candidate answers as direct answers, related only, or not relevant, using the interpreted question and full mapped answers. Ranking is not proof of answerability. Show a supported answer or a small set of meaningful options; label related information and distinguish no coverage from interpreter, retrieval and checker failures. Adapt outcome mapping so a wide internal candidate set does not automatically force a user-facing choice.

**Where/dependencies:** Extend the retrieval service and shared answer checker in `dcrai/chat/retrieval_runtime.py`. Depends on interpretation, catalogue consistency and a verified effect/continuation. No answer embeddings are required.

### E. Language and interaction

**Why:** Users need to understand and correct the system's interpretation, including across English and Danish.

Support English, Danish and switches within a session. Use the user's current language for surrounding conversation and clarification where supported. When an answer only exists in English, display the mapped English answer unchanged. Show an interpreted question when it helps the user detect and correct an assumption, without requiring confirmation on every turn. Preserve actual selection and correction paths. Do not generate a replacement policy answer.

## 3. Dataset and live evaluation

### Dataset and ground truth

Extend synthetic turns with provisional `intent`, `scope`, `search_behavior`, acceptable interpretations, relevant context references, expected clarification/no-search behavior, acceptable FAQ IDs and expected final outcomes. Allow multiple acceptable interpretations and distinguish unsupported, out-of-scope, unclear and service failure cases.

Expand coverage of standalone questions, chained follow-ups, corrections, clarification replies and returns to older topics; English, Danish and language switches; out-of-scope follow-ups and context contamination; short, vague, misspelled, symbol-only and multi-question inputs; paired missed/unnecessary clarification cases; and Help on valid fictional documentation-related fields, not only the initial email field.

Review labels against complete mapped answers and review Danish wording. Maintain development/calibration/held-out splits by scenario family; do not tune on held-out failures. Preserve historical sets and report templating/label limitations. Use invented inputs only; no real applicant, interview, Reddit or research-participant content in prompts or test conversations. Existing mapped FAQ answers may be passed to the checker at runtime.

### Live behavioral evaluation

All behavioral/model evaluation for this work uses the actual running application, DCR and retrieval service. Do not substitute offline retrieval or mocked conversation tests for live results. If unavailable, inform the user promptly and pause dependent evaluation. Synthetic-only captures must distinguish observed behavior from inference.

1. Record running application configuration, graph/effect revision where available, prompts, models, catalogue/index versions and flags without recording secrets.
2. Run representative development batches across both surfaces and categories, using isolated fictional sessions. Continue displayed confirmations and clarification choices to the final outcome; mark missing setup, prompt or field-state evidence inconclusive.
3. Categorize failures by interpretation, context selection, rewrite, DCR routing, retrieval, answerability, UI continuation or application-state integrity. Fix targeted causes and replay affected and regression cases.
4. Compare baseline and experimental path with matched cases and the same catalogue, encoder and model settings. Measure guard-on versus guard-off outcomes.
5. Broaden development evaluation, then run calibration and held-out live evaluation without tuning on held-out failures.
6. Review interpretation accuracy, unsupported handling, false direct answers, clarification quality, candidate coverage, final outcome, Help state integrity, latency and model-call usage. Report counts and examples by language, surface and scenario family, including inconclusive cases.

Add opt-in diagnostics limited to fictional evaluation sessions for intent, context references, proposed rewrite, candidates, answerability and per-stage timing where available. Do not expose secrets or enable sensitive conversational logging by default.

## 4. Delivery and acceptance

1. Define the shared schema and DCR mapping; inspect active graph/effect and preserve baseline.
2. Implement feature-gated shared interpretation, context and correction semantics.
3. Add wider retrieval and full-answer checking; verify the compact response and version contract, updating graph/effect only if live integration requires it.
4. Extend synthetic labels and live runner, including valid field-specific Help and clarification continuations.
5. Run staged live comparisons, review failures, make targeted changes and repeat.
6. Decide the demo default only after review of live findings, limitations, latency and configuration.

Ready for review when both surfaces share interpretation but preserve DCR process and field boundaries; reviewed live cases exercise standalone/follow-up/correction/clarification/topic switches; the checker examines wider candidates and distinguishes answer/related/unavailable; live DCR prompts and application state are correct for exercised cases; labels and inconclusive results are reported honestly; and the baseline remains available for rollback. Synthetic tests do not establish legal accuracy or completeness.

## 5. Assumptions and deferred work

- Keep the existing encoder and catalogue. OpenRouter embeddings, answer embeddings and rerankers are later experiments.
- Keep DCR as the standalone FAQ process wrapper; do not implement a DCR-free FAQ in this phase.
- Interpret every typed turn initially; optimize calls after measuring quality, latency and cost.
- Durable sessions, long-term memory, model fallback, hosting deployment and expert content review are subsequent work.
- Preserve the branch, all untracked files and staging. Do not read `.env`, commit, push or change the live graph without preparing and verifying the specific change.
