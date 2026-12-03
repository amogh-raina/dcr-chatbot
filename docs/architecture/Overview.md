# Demo 1.0.0 architecture

The React UI calls the Flask application with `X-Session-ID` and one operation ID per user action. Waitress uses one process with multiple threads; conversation and simulated application sessions remain process-local. Native HTTP Basic access protects the demo separately from simulated MitID.

## Conversation and DCR

FAQ chat and Application Help use one interpreter in `dcrai/chat/conversation_runtime.py`. The model proposes a grounded question, clarification or reply. DCR remains authoritative for enabled events, pending state, answer outcomes and navigation. The repository adapter uses the live `/api/graphs/{id}/simulation` API with event roles. It never routes FAQs from local XML.

Chat and Help have separate question events, retrieval Robots and continuation events. DCR invokes the authenticated retrieval endpoint `/api/faq/search/v3`; the suffix is an existing transport path, not a selectable application version. Retrieval returns compact candidate IDs, scores and catalogue/index versions. The app validates and hydrates that exact bundle and checks answerability before returning mapped FAQ content and citations. It does not generate eligibility-policy answers.

Help shares the application simulation and persists context in `Panel_Context`. Its interpretation does not change application answers or marking. Follow-up determinations appear only in the Help panel. `outcome.py` is the pure outcome specification; `outcome_runtime.py` executes the live DCR table and outcome events. There are no code/shadow mode selectors. Existing unreadable-table handling remains covered by tests; actual repeated Robot execution still needs live verification.

## Models and recovery

[config/release.json](../../config/release.json) owns the semantic version, OpenRouter routes, deadlines and retrieval pool. The five active prompt files are listed in [the prompt guide](../../prompts/README.md). Earlier pipeline flags, direct-OpenAI calls and unused classifiers have been removed. Configuration and prompt digests remain on diagnostics and evaluation evidence.

FAQ and Help operations share a 45-second budget, bounded model attempts and conservative recovery. An uncertain DCR write pauses the session and is not automatically replayed. The browser retains visible progress while checking status. Read-only recovery requires positive execution evidence; local HTTP cancellation cannot prove a remote write or model request stopped. Field interpretation also shares one bounded metadata/generation stage, and operational logs omit form replies and interpreted values.

## Packaging and operation

The app and retrieval images are non-root Python 3.12 processes with the same immutable five-file knowledge bundle. A small Nginx image routes retrieval calls and app traffic; it refreshes Docker DNS so backend restarts do not strand cached addresses. Shared login is enforced by the app, and the search API checks its separate FAQ key.

The prepared AWS path uses one Stockholm EC2 host with a private CloudFront origin and a separate outbound interface. GitHub checks PRs; the exact merged main commit passes the same checks before image publishing and SSM deployment. The manifest binds three image digests, the source commit, bundle hashes, Compose checksum and separate credential parameter versions. A host lock and verified whole-set rollback protect release changes. No hosted activation has been verified in this session.

`tests/`, `evals/`, documentation, old work and model weights are excluded from production images. [evals/support](../../evals/README.md) supplies development/CI helpers, not serving code. Graph and catalogue build inputs remain distributed for reproducibility. [The current handoff](../handoffs/DEMO_V1_CURRENT.md), [local setup](../guides/LOCAL_DEVELOPMENT.md), and [deployment runbook](../../deploy/README.md) describe exact operation and remaining external checks.
