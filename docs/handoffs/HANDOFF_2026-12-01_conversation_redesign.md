# Conversation redesign: next-session handoff

Status: planning handoff, 1 December 2026. The detailed agreed proposal is [Conversation redesign plan](../specs/CONVERSATION_REDESIGN_PLAN_2026-12-01.md). It is a plan, not a claim the changes have been implemented. The user wants the work continued in a fresh session. Inspect the actual files and process state before acting.

## Startup prompt

Copy this prompt into a new session from the repository root:

> Use the repository skill at `.agents/skills/xhaile-conversation-handoff/SKILL.md`. Read `AGENTS.md`, `docs/handoffs/HANDOFF_2026-12-01_conversation_redesign.md` and `docs/specs/CONVERSATION_REDESIGN_PLAN_2026-12-01.md`. Check the current branch, working tree, relevant files and running configuration before implementing the plan. Preserve untracked files and existing staging; do not read `.env`, switch branches, commit or push. Use fictional inputs and perform behavioral evaluation against the actual running app, DCR graph and retrieval service; tell me promptly if you cannot access them, rather than substituting offline evaluations. Use subagents for independent work where helpful, coordinate their changes, and report results, limitations and any graph changes needed. Start implementing the plan and keep me informed.

## What the user decided

- One structured LLM interpretation call per typed message in the initial experiment; the model proposes a restricted conversational intent, context, rewrite or clarification. DCR still controls process events and enabled state. User-visible choice clicks must match the actual prompt.
- Use bounded short-term context plus a compact list of recent topics. Ask a focused clarification when the reference is genuinely uncertain. A subject correction must not resolve an unanswered intent by assumption.
- Search the current embedded FAQ questions and variants using the existing local encoder. Give the full mapped answers for a wider candidate pool to an LLM answerability checker. Do not add a question-only reranker, answer embeddings or an OpenRouter encoder to this phase.
- Compare an isolated experimental path with the existing baseline. Start with staged representative live batches, then broaden; user approves a graph/effect change when necessary for the agreed work, but the specific need and live deployment must be verified.
- English and Danish questions, including language switches, are in scope. If an answer only exists in English, show the existing mapped English answer; use the user's language for surrounding conversation where supported.
- The user prioritizes PoC conversation quality and eventual hosting of the whole demo for a small invited group. Deployment, model fallback, long-term memory and expert review are later work, not claims of completion.

## Current evidence and caution

- At handoff the branch was `experiment/phases-1-5-working-changes`, with substantial tracked, untracked and possibly unstaged changes. Do not assume this remains current. The experimental V2 app was most recently reported started with `CONVERSATION_V2=1 TURN_CONTEXT_V1=0`; independently check reachability and treat process configuration as unverified unless evidence is available. The user last used graph `2014118`; Portal IDs and effects can change.
- The V2 live spot-check completed a clarification and answer selection on FAQ and Help. A later Help correction appeared to inherit an unresolved recency assumption. A Danish ambiguity was clarified but the resulting search offered a different FAQ from the provisional expected recency answer; the Danish wording itself needs review. See [V2 live context](../../evals/reports/v2_live_context_2026-12-01.md), [staged live development](../../evals/reports/staged_live_development_2026-12-01.md) and [live spot-check](../../evals/reports/live_conversation_spotcheck_2026-12-01.md).
- The staged dataset has 420 cases across 87 families, not 420 independent intents. Labels and Danish wording are provisional. Help field/state evidence has been insufficient in some runs. See [dataset README](../../evals/cases/staged_synthetic_v1/README.md) and [live runner](../../evals/protocols/STAGED_LIVE.md).
- Historical offline results are background only: top-three and top-ten candidate recall was measured on provisional examples, not final-answer quality. Do not run new offline behavioral/model evaluations instead of the live testing the user requested.
- Documentation about historical phases, flags, default modes or deployment can be stale; verify against the current code and active process. The detailed plan and current user instructions supersede older handoffs where they conflict. A checked-in source graph or unit test is not proof of live Portal behavior.
