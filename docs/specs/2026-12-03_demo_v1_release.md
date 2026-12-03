# Demo 1.0.0: clean release baseline

Created 2026-12-03. Scope: a private FAQ and Application Help demo, using the conversation behavior formerly called V3. This is the current feature and release record. See [the operational handoff](../handoffs/DEMO_V1_CURRENT.md) for the next-session entry point and [final local verification](../../evals/results/release/2026-12-03-demo-v1/REPORT.md) for results and their limits. Earlier measurements remain in the historical release reports.

## Plan and acceptance

Ship one supported conversation and recovery path, OpenRouter model boundary and immutable knowledge bundle. Remove earlier experiment selection and unused modules from the release, while retaining current behavior tests, source/build inputs and evaluation evidence. Archive superseded work locally without deleting its bytes or rewriting observed evaluation results. Keep the Git index, credentials and unrelated local files safe.

A clean build must work from the nonignored release file set without `.env`, `external_scripts/`, old browser files, model weights or access to paid models. Its offline tests, frontend checks, workflow validation and image builds must pass. The production images must contain runtime code and the built UI; evaluation helpers, tests, documentation and build-source archives stay outside images. Deployment must bind app/retrieval images, bundle and credential versions, check both services and restore the previous complete release on failure.

PRs run checks only. After merge, the exact main commit is checked and deployed automatically through the configured AWS role. Repository setup and the first hosted deployment require separate verification; locally valid workflow files are not proof that remote infrastructure exists.

## Behavior and boundaries

The semantic release is `1.0.0`, recorded in [config/release.json](../../config/release.json). It starts in English and follows supported English/Danish input. Mapped answers and citations remain source content. DCR controls enabled events, pending state, answers and navigation through the live simulation API and event roles. The interpreter may clarify or propose a grounded question; it cannot change eligibility policy or application facts. Application Help preserves the application marking.

The release uses OpenRouter Luna generation with reasoning disabled, Luna Decisions, and Qwen API embeddings through the pinned provider. Model input, schemas and provider choices must not change silently as part of deleting old code. Both services use the same validated knowledge bundle. Updates reuse matching question vectors and rebuild only changed texts within the same embedding configuration; a model/configuration change requires a complete index rebuild.

The demo has shared gateway access and simulated MitID/file upload. Sessions remain process-local and deployment interrupts them. It is a colleague test environment, not an authenticated applicant service. Use fictional inputs, and keep applicant text and provider/reasoning bodies out of distributed artifacts.

## Implementation and evaluation record

The earlier remodeling produced a validated 55-FAQ, 273-row, 4096-dimensional API bundle. Its baseline data and safe manifest remain available. A graph-binding failure stopped a development checkpoint after 17 saved observations and 25 typed turns. The user corrected the effect URL and quoted the key on both Robots; subsequent FAQ and Help smokes completed without recovery. Those observations are retained as development evidence, not broad acceptance.

The initial archive-independent snapshot passed 800 offline tests with eight skips, lint and repository checks. Earlier image and local authentication/health checks passed, including actual local controller rollback with AWS calls mocked. This fresh-baseline pass removes additional obsolete paths and migrates shared fixtures to the current contract. Final local verification passed 685 tests with eight skips, Python lint/repository checks, frontend lint/five unit tests/build/audit, mocked browser and 107 recovery checks, three production image builds, and real local controller install/rollback/restart checks. Five concurrent authenticated reads returned 200. The gateway restart test found stale DNS; runtime DNS resolution fixed it. See the linked verification report and safe identity for exact scope. These checks did not call paid models or live DCR.

`evals/support/` contains shared development/evaluation helpers. It is required for the retained evaluation runners and their tests, and is excluded from production images. The [evaluation guide](../../evals/README.md) distinguishes cases, protocols, runners, baseline evidence and new release results. Historical version comparisons remain evidence, not supported runtime modes.

## Release status

The clean local build and deployment wiring are complete in this working tree. The supported target is EC2 plus CloudFront in Stockholm; App Runner is archived. PR checks and automatic deployment after a successful main merge are wired, including pinned image/bundle/credential versions and whole-release rollback. Local template/workflow validation passed. No commit, push, repository settings or cloud resources were created.

AWS access remains blocked by the connector authentication loop; no further retries are planned in this session. The first host, OIDC/environment setup, stable hosted DCR effect, real capacity/reboot/rollback and final-source live conversations remain acceptance work. The prepared pipeline cannot deploy until those external prerequisites exist. Follow the operational handoff rather than repeating historical cleanup or the full paid dataset for repository-only changes.
