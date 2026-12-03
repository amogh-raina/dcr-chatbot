---
name: xhaile-conversation-handoff
description: Resume implementation and live evaluation of the agreed XHAILE FAQ and Application Help conversation redesign. Use for this repository's conversation-redesign handoff, not generic chatbot work.
---

# XHAILE conversation redesign handoff

For demo 1.0.0, start with `docs/handoffs/DEMO_V1_CURRENT.md`, `docs/specs/2026-12-03_demo_v1_release.md`, and `config/release.json`. The app has one supported conversation and recovery path. Historical V1/V2/V3 flags and direct-OpenAI modes have been removed. Older handoffs and frozen reports are comparison evidence; read them only for a specific historical question. Current evaluation entry points are under `evals/runners/`. `external_scripts/` is an ignored local archive, never a clean-checkout dependency.

Read `AGENTS.md`, `README.md` and the current handoff. Inspect the current branch, working tree, implementation and running configuration before relying on records; uncommitted and untracked work is intentional. The user’s latest instructions take precedence. Do not repeat AWS authentication loops, investigate App Runner again, or rerun the complete paid dataset for a repository-only change. Follow the handoff's verification and deployment order.

Follow the plan's separation between conversation interpretation, DCR process authority, question retrieval, and answerability. Reuse existing work and keep the experimental baseline available. The graph's effect and live Portal state are deployment-specific; do not claim a graph change is required or deployed without checking. For DCR graph review or changes, use `.agents/skills/dcr-xml-builder/SKILL.md` and its relevant references.

The user requested live behavioral evaluations against the actual app, DCR and retrieval service, not offline substitutes. Check access before tests and communicate promptly if the running system cannot be reached; localhost may require network permission outside the sandbox. Use synthetic inputs only: no real applicant or research content in prompts or test conversations. Existing FAQ answers can be supplied to the answerability checker at runtime. Keep held-out cases out of tuning.

Preserve `.env` privacy: do not read it, print credentials, or put secrets in files or output. Preserve unrelated changes and staging; do not switch branches, commit or push unless asked. The user has authorized preparing graph changes when needed and coordinating live activation; verify actual live configuration and avoid claiming results before Portal and application checks.
