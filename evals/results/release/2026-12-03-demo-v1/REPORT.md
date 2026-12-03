# Demo 1.0.0 final local verification — 2026-12-03

## Scope and identity

The former V3 conversation is the sole supported release path. This report covers the cleaned, uncommitted working tree on `experiment/phases-1-5-working-changes`, not a hosted deployment. [Safe identity](identity.json) records configuration, prompts and knowledge provenance. The bundle has 55 FAQs, 273 vectors and 4096 dimensions; its manifest SHA-256 is `cdd86d0f8adf64688f92c12e4588d120ec2a91e2b815fc665b4a2b0d34b31ce5`.

## Results

| Check | Result and boundary |
| --- | --- |
| Python 3.12 offline suite | 685 tests, eight skipped; passed. Retired-only tests were archived, shared behavior fixtures migrated. Counts from earlier reports are historical. |
| Archive-independent clean snapshot | Copied all 333 release candidate files into a fresh temporary Git repository without `.env`, archives or ignored artifacts. The same 685 tests (eight skipped), lint and repository checks passed. |
| Python lint and repository checks | Passed; checks include nonignored untracked release candidates without inspecting private configuration. |
| Frontend | Clean install, lint, five unit tests, build and dependency audit passed. Browser mock checks and 107 recovery checks passed; these do not call live DCR or models. |
| Local launcher | Synthetic credentials: app/retrieval health and bundle identity, app Basic access, retrieval key rejection/acceptance and owned-process shutdown passed. |
| Production packaging | Three linux/amd64 images built: app, retrieval and gateway. Runtime excludes archives, tests/evaluation helpers, docs, private configuration and local weights. |
| Real local release controller | First install passed. A healthy candidate followed by an injected release failure restored the previous complete release. Container restart passed, followed by five concurrent authenticated HTTP 200 reads. AWS artifacts, private parameters and registry references were mocked; Docker, Compose, controller and HTTP were real. |
| Infrastructure/workflows | CloudFormation schema lint (cfn-lint 1.61.0), actionlint 1.7.12 and shell syntax checks passed locally. |

The restart test exposed stale gateway DNS after backend recreation. Dynamic Docker DNS resolution fixed it; the final rebuilt images passed the install/rollback/restart check. Standalone form interpretation now shares its metadata/generation deadline, and raw reply/value logging was removed. No active prompt wording or model assignments changed during this final cleanup.

## Remaining acceptance

No paid model regression, final-source live DCR acceptance, GitHub workflow run, AWS account validation or hosted deployment was performed. The AWS connector repeatedly requested sign-in and returned a 400 page; retries stopped. App Runner is abandoned. The prepared target is EC2 plus CloudFront in Stockholm.

The first real host must verify networking/bootstrap, SSM, CloudFront ingress, restart/reboot, memory under conversations and complete-release rollback. Configure GitHub OIDC/environment variables and private versioned parameters, then configure the stable DCR effect URL and test fictional FAQ and Help conversations. Five concurrent local reads are not five model conversations. Earlier narrow live successes and the stopped 17-case/25-turn development checkpoint remain historical evidence, not current broad acceptance.

[Release spec](../../../../docs/specs/2026-12-03_demo_v1_release.md) records intent and implementation. [Handoff](../../../../docs/handoffs/HANDOFF_2026-12-03_DEMO_V1_CLEAN_RELEASE.md) gives launch commands, blockers and next-session order. No commit, push or cloud resources were created.
