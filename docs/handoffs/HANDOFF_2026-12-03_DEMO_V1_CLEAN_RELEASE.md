# Demo 1.0.0 clean release handoff — 2026-12-03

## Start here

Read this file, [the release spec](../specs/2026-12-03_demo_v1_release.md), [verification](../../evals/results/release/2026-12-03-demo-v1/REPORT.md), and [AGENTS.md](../../AGENTS.md). Read older handoffs only for a specific historical question. The user asked this session to finish cleanup/streamlining and deployment wiring, using agents economically. They do not want more AWS sign-in loops or App Runner investigation.

The supported baseline is **demo 1.0.0**, using the conversation behavior formerly called V3. There is one conversation/recovery path and one OpenRouter boundary. The local build and release integration were verified. **No hosted environment has been provisioned or accepted.**

## Workspace and privacy

The observed branch is `experiment/phases-1-5-working-changes`. The dirty/untracked tree contains the release work; do not switch branches, reset it, discard files, commit or push without instruction. The two staged deletions are `external_scripts/__init__.py` and `external_scripts/graph_parser.py`, intentionally untracked at the user's request. Their local copies remain. Other edits remain unstaged.

`external_scripts/` is wholly ignored, including archived previous implementations, old tests, prompts, reports, graph variants and hosting experiments. Originals were preserved locally; [the archive index](ARCHIVE_INDEX_2026-12-03.md) records paths/hashes. A clean checkout must never depend on that folder. Production images exclude it, tests, evaluation tools, docs, private configuration and model weights.

Never inspect or print `.env`, credentials, provider/reasoning bodies or unrelated applicant traces. Normal launchers load private configuration; evaluation runners do not load `.env`. This session's checks used fictional credentials and inputs. No paid model calls, source-answer edits or live graph changes were made for this cleanup.

## What changed

- Removed the old FAQ host, prior conversation interpreter, version-selection branches, comparator guard, direct OpenAI calls, provider-role overrides, obsolete classifiers/ranking paths and unused prompts. Five active prompt files retain their wording.
- Migrated shared current behavior tests to compact retrieval and the current interpreter. Preserved DCR outcome, application marking, panel-context persistence, trace, deadline and recovery assertions. Retired-only assertions were archived; the smaller test count does not mean failures were hidden.
- `config/release.json` declares version 1.0.0 and model/deadline/retrieval settings. Historical environment switches are rejected by name, never value. The provider SDK was removed; the hashed runtime lock was regenerated.
- Added native shared Basic access for the app. Only GET/HEAD `/health/live` is public. Password hashes use Werkzeug `pbkdf2:sha256:600000`; old nginx hashes need regeneration privately. Retrieval has its own matching FAQ key. Role-specific `DCR_RUNTIME_CONFIG_JSON` supports separate SSM app/retrieval credentials.
- Added `python -m dcrai.dev` to validate and run both loopback services, supervise only its own child processes, and stop both on Ctrl-C. It neither creates tunnels nor rotates credentials.
- Removed raw form reply/value logging, and gave standalone field interpretation one shared metadata/generation deadline.
- Production images contain the same reviewed bundle. Gateway DNS is refreshed so backend restarts do not retain dead addresses. The restart check found this issue and verified the fix.

## Local operation

Follow [LOCAL_DEVELOPMENT.md](../guides/LOCAL_DEVELOPMENT.md) for exact setup, password-hash generation and tunnel steps. Use Python 3.12; the observed `dcr` conda environment is Python 3.13.11 and must not silently substitute for the release environment. This session used `/tmp/dcr-demo-v1-py312`; temporary environments can disappear after a reboot. Create a persistent project `.venv` as documented.

After privately updating `.env` to the current template:

```sh
source .venv/bin/activate
python -m dcrai.dev --check
python -m dcrai.dev
```

The app is `http://127.0.0.1:8080/demo`, retrieval is loopback 8090. CLI options select `--service app|retrieval|all`, `--bundle PATH`, and ports; they do not select a pipeline version. The default `faq_search/bundles/current` symlink points to the validated ignored bundle `cdd86d0f8adf64688f92c12e4588d120ec2a91e2b815fc665b4a2b0d34b31ce5`: 55 FAQs, 273 vectors, 4096 dimensions. No re-embedding is needed to restart it. A fresh clone must restore this artifact or build a reviewed bundle.

The ordinary app/retrieval services were not running after the restart. Synthetic launch and Docker smoke processes were shut down after checks; do not assume an old development process or tunnel still exists.

Remote DCR must reach retrieval. For local Quick Tunnel use a separate terminal:

```sh
cloudflared tunnel --url http://127.0.0.1:8090
```

A new Quick Tunnel process gets a new hostname. Save exactly `https://<hostname>/api/faq/search/v3?q=$(q)` in the effect, once, when it changes. Restarting only the Python services does not require restarting the tunnel. A named tunnel needs separate Cloudflare/DNS setup; it has not been created. Keep the existing FAQ key unless rotation is needed, and keep it quoted and matching on both Robots. CloudFront provides a stable hosted URL after deployment and removes the local tunnel dependency.

## Current graph/model/artifact facts

DCR graph `2014118` is shared, not a copied isolated graph. Both retrieval Robots were manually attached to `handicap-faq-pilot-v1`. `FAQ_Retrieve.q` refers to `FAQ_UserQuestion`; Help refers to `Help_UserQuestion`. Header key literals and all six continuation targets must be quoted. The last recorded revision `1734401caa1a` preceded later user binding corrections; capture the actual revision before another live evaluation.

Earlier live execution failed with `Unknown FEEL operator '__freeze'` before reaching retrieval. After the user corrected the URL and quoted both keys, a prior isolated process answered FAQ_01 in 12.76 seconds and Help produced a documentation clarification in 13.74 seconds, both without recovery. These are earlier narrow smokes, not live acceptance of the final cleaned source. The current session did not repeat paid conversations.

Generation uses OpenRouter `openai/gpt-6-luna`, provider `openai`, reasoning disabled. Follow-up selection uses `openai/gpt-6-luna-decisions` with bounded generation fallback. API embeddings use `qwen/qwen3-embedding-8b`, pinned to `deepinfra/us`; internal candidates = 20. [identity.json](../../evals/results/release/2026-12-03-demo-v1/identity.json) records nonsecret bundle/source/prompt/configuration identities for this uncommitted workspace. A container contains a narrower file set, so its source digest can differ; its own loaded-versus-disk check and release commit are the relevant provenance.

## Deployment target and exact blocker

Use the prepared **EC2 + CloudFront** deployment in [deploy/README.md](../../deploy/README.md), not App Runner. It uses one Stockholm t3.micro, 16 GiB encrypted gp3, a private primary origin interface, a secondary outbound-only interface/Elastic IP, ECR, S3 and SSM. The indicative baseline is around $13/month before provider calls, usage, transfer and tax; verify prices before provisioning. CloudFront supplies HTTPS with its default hostname. No custom domain or NAT gateway is required.

PRs run checks. A main merge runs the same checks for the merged commit, then publishes three immutable image references and a manifest and uses SSM to apply the release. Two exact SecureString versions keep app/retrieval credentials separate. The host locks releases, checks bundle and commit identity and authentication, and verifies the previous complete set on failure. CI includes a synthetic real-Docker install/failure/rollback/restart check. Runtime sessions restart on deployment. See the runbook for required GitHub variables and first-host steps.

**AWS access is blocked in this session.** ChatGPT shows the connector linked, but current API calls repeatedly returned an authentication handoff and a 400 sign-in page instead of API results. Retries were stopped at the user's request. Do not ask them to reconnect repeatedly or switch accounts/CLIs to evade the failure. Historical App Runner reads were denied by an organization SCP, and AWS has closed it to new customers; that target was abandoned and archived. No AWS APIs were used for the final offline verification. No resources, SSM values, GitHub settings, commits or pushes were created by this work.

The current EC2 template passed local schema lint. It still needs account-aware validation, actual provisioning, AL2023 egress/IMDS/SSM and reboot checks, CloudFront ingress and a hosted rollback. Local Docker and a previous Linux route experiment do not establish those cloud behaviors. Confirm the EIP association/boot wait and 7200-second deployment-role session setting on the first host.

## Next-session order and efficient work

1. Inspect branch/staging and the final verification report; do not repeat cleanup or historical inventory without a new finding.
2. If AWS access is restored, make one harmless read. If authentication loops again, stop and report it; keep unaffected work local. Do not investigate App Runner again.
3. Validate/provision the reviewed EC2 stack within the agreed budget, configure GitHub OIDC/environment/main protection and private SSM values, publish the reviewed bundle, and deploy the exact commit after authorization to commit/push is provided.
4. Verify public liveness, denied unauthenticated UI/search, authenticated UI/search, both matching bundle identities, restart and rollback on the actual host. Configure the stable DCR effect and run one fictional FAQ and Help conversation.
5. Resume targeted known-failure regressions before any broad run: corrections/references, physical-work meaning, contact, return-topic and supplement scope. Capture a fresh source/configuration/graph manifest. Previous held-out cases are observed regression evidence. The earlier failed checkpoint (17 saved cases/25 turns) must not be called a completed evaluation.
6. Run the staged 420 cases and fresh acceptance only when behavior/source are frozen and that semantic evaluation is in scope. Do not rerun the paid dataset for repository-only cleanup. Five concurrent authenticated reads are verified locally; five actual conversations and target-host peak memory are not.

Use small, independent agent tasks with explicit file ownership. Routine docs/inventory can use an economical model; use a stronger coding model for stateful runtime, IAM and rollback integration. Do not pay multiple agents to repeat the same audit. Run focused checks while editing, then one final integrated suite; broaden only for an actual failure or source change. Keep architecture/permission blockers separate from code defects and distinguish local, live DCR and hosted evidence.

## Final precommit addendum

The [pickup prompt](START_NEXT_SESSION.md) starts with bounded connection verification. The [precommit audit](../../evals/results/release/2026-12-03-demo-v1/PRECOMMIT_AUDIT.md) found no confirmed secrets in release candidates; four Gitleaks findings were reviewed false positives. It also archived the unreferenced scope research/chat export and superseded integration plan. Current files are commit candidates, but no commit/push or history rewrite was performed; existing Git history was not certified secret-free. Staging remains the two intentional archive removals only.

## Connection pickup — 2026-12-03

The tagged AWS Core connector successfully executed an authenticated STS identity read. EC2 confirmed `eu-north-1` is enabled; CloudFormation listed no stacks in the queried active states in that region, and IAM listed no OIDC providers. The intended account has not yet been confirmed with the user. No identifiers or credentials were recorded. No infrastructure was created. The prior sign-in failure above is historical, not the result of this pickup.

The GitHub connector found the origin repository and reported administrative permissions, but its available tools did not expose reads of branch protection or environment settings; those settings remain unverified. No repository settings were changed. The existing branch and the two staged archive deletions remain unchanged.

Neither local service responded on ports 8080 and 8090. The documented launcher check rejected legacy environment settings and reported missing `DCR_GRAPH_ID`, `DEMO_USERNAME`, and `DEMO_PASSWORD_HASH`; private configuration was not read directly or modified. The current bundle validated without a model call. DNS resolution of the DCR Portal and repository failed from the local command environment, so authenticated Portal/repository connectivity and graph state remain unverified. No paid calls or graph changes were made.

Before provisioning, confirm the intended connected AWS account, current account-specific regional prices and plan, and account-aware template, capacity and permissions. The documented approximately $13 baseline remains an estimate; the current public IPv4 rate was confirmed at $0.005/hour, while the complete regional estimate was not revalidated. Restore current-template private local configuration through the normal workflow, then independently test services and DCR access. Hosted acceptance and the targeted live regressions remain outstanding. A fictional live conversation incurs model and embedding provider calls.

## First AWS deployment attempt — 2026-12-03

The user confirmed the connected AWS account, approved the approximately $13/month baseline and authorized commit and push. Commit `9951ad1` was pushed on `experiment/phases-1-5-working-changes`; draft PR https://github.com/amogh-raina/dcr-chatbot/pull/2 passed its GitHub Actions checks. Do not merge without appropriate review and the configured production prerequisites.

AWS CloudFormation ValidateTemplate passed and the Stockholm `dcr-demo-v1` change set reported 25 changes and no validation errors. Executing it failed at `AWS::CloudFront::Distribution`: AWS returned HTTP 403 stating that the account must be verified by AWS Support before new CloudFront resources can be added. This is an account verification requirement, not a proven IAM permission problem. The VPC origin and deployment role were cancelled as rollback effects; their eventual behavior remains unverified. CloudFormation began rollback. Check rollback status, residual instance/EIP and retained S3/ECR resources before retrying; do not delete retained resources or the failed stack without explicit authorization. The user must contact AWS Support and include the CloudFront error. Do not retry creation before verification is resolved.

The identity policy simulation allowed the sampled creation actions when the requested region was set to `eu-north-1`; organization policies were not independently readable. An initial simulation omitted the region context and produced misleading explicit denials. No CloudTrail trail was visible in the region, reducing long-term audit coverage. AWS Guard was installed under `/tmp/dcr-guard` with the AWS rules registry, with user approval. S3 and EC2 rule sets flagged optional object lock, access logging, replication and detailed monitoring, plus findings involving ACL defaults, intrinsic references, and the intended internet egress route; these require contextual review and are not an unqualified compliance pass. Earlier local cfn-lint passed, and live service validation is separate from actual provisioning.

The reviewed bundle was validated and prepared at `/tmp/dcr-demo-v1-bundle.tar`, SHA-256 `3f9e056394393a52329b2d3c31a31cb3229e946893e4bfcf92014f65b53b9f42`; it was not uploaded. The user says the required private credentials are available. No private parameter values were read or created. The GitHub connector lacks environment and branch-protection settings APIs, the local `gh` login was invalid, and browser access was unavailable. Configure those prerequisites once access is available. The app and hosted conversations remain unverified.

Rollback subsequently ended in `ROLLBACK_FAILED`: deletion of `VpcOrigin` returned HTTP 400, "delete is not allowed for this vpc origin". The dependency chain left the instance and network resources present. The stack's instance was stopped and verified stopped to avoid compute-hour charges; its 16 GB EBS volume and other retained resources may still incur charges. The Elastic IP was released by rollback. Ask AWS Support to address both CloudFront account verification and the stuck VPC origin deletion, then inspect the stack and determine a safe recovery; do not blindly retry or delete. No application or secrets were deployed.

## Lightsail alternative — 2026-12-03

The user authorized trying Lightsail in Stockholm and accepted that credential values in its deployment configuration are visible to AWS principals permitted to inspect deployments. AWS created `dcr-demo-v1`, power `micro`, scale 1, at $10/month plus transfer overage and provider calls; the service is `READY` and bills even before an app deployment. No CloudFront stack cleanup was attempted. The previous EC2 instance remains stopped as last observed; its storage may also incur charges.

The three amd64 images were built from the reviewed bundle and registered privately as `:dcr-demo-v1.app.1`, `:dcr-demo-v1.retrieval.2`, and `:dcr-demo-v1.gateway.3`. The Lightsail gateway routes locally to app port 8081 and retrieval port 8090. A local shared-network smoke passed liveness, app access denial/acceptance, and retrieval key denial/acceptance, without model calls. The user is being assisted in creating a private bootstrap SecureString; do not print its value, deployment configuration, or credentials. No Lightsail deployment has yet been activated or externally verified. See `deploy/lightsail/README.md` for the deployment shape. Complete managed HTTPS, bundle and commit identity, authentication, DCR Robot binding, fictional conversations and regressions before claiming acceptance. Existing GitHub deployment automation targets the earlier EC2 design and is not configured for Lightsail.

### Lightsail activation update

The user created the private bootstrap SecureString and accepted Lightsail's readable-by-authorized-principals deployment configuration. Deployment version 1 became `ACTIVE` on `dcr-demo-v1` in Stockholm. Both public health endpoints returned the same bundle manifest and commit `6a942f6a46f151b2cb035d0dde6549e9cad77dcd`; unauthenticated UI and retrieval returned 401. Local container tests used fictional credentials. The DCR Portal and repository responded to unauthenticated HTTPS checks, but authenticated graph connectivity, authenticated hosted access, live effect execution, conversations, restart and rollback remain unverified. The user was asked to test demo login and to open the existing DCR effect. The stable effect URL must be set to the Lightsail hostname plus `/api/faq/search/v3?q=$(q)`; do not change or expose the FAQ key, and verify both Robot bindings and continuations. Never print exported graph XML because it can contain Robot keys.

An automatic security review rejected an attempted tool call that would return decrypted API keys and tokens in tool output. Do not repeat it or use an indirect workaround. Check authentication through user interaction or another safe mechanism. The public UI and service are not yet accepted as an end-to-end demo. No paid model conversation has run. The $10/month Lightsail service is active; AWS's earlier CloudFront stack remains `ROLLBACK_FAILED` and its instance was stopped. GitHub PR checks for `6a942f6` passed; Lightsail automatic deployment is not yet configured.

### Hosted FAQ connected

The user confirmed that the hosted demo login opens. The initial FAQ search returned a temporary-unavailability message; the user then updated the existing `handicap-faq-pilot-v1` DCR effect to the Lightsail retrieval URL and reported that FAQ works. This is user-reported narrow hosted FAQ evidence, not an independently inspected trace or broad evaluation. Application Help, authenticated retrieval in isolation, exact graph revision and bindings, restart/reboot, rollback, concurrency, and known-failure regressions remain unverified. GitHub Actions automation for Lightsail remains unconfigured. Do not read applicant traces or log credentials. The AWS CloudFront stack remains a separate unresolved rollback failure.

### Next-session priorities: latency and traces

The user reports hosted FAQ responses feel slow and wants the next session to focus on interaction traces. Begin with a privacy-conscious audit of actual Lightsail trace settings, write permissions, retention and persistence; do not assume local trace files exist in the container or inspect applicant text without authorization. The release config currently has `ops.interaction_log: false`; the Lightsail setup documented here has no configured persistent trace volume. Confirm actual behavior before promising traces are saved or survive replacement. Agree with the user on what should be captured, access, retention, redaction and a safe synthetic test, then implement and verify the chosen design.

Measure current hosted latency by stage with fictional inputs and without provider reasoning or applicant data. The 2026-12-02 warm local evaluation found searched-turn p50/p95 11.78/15.89 seconds; mean model attempts 3.89 seconds, DCR event POSTs 3.53 seconds, and residual reads/orchestration 4.68 seconds. That profile used a local encoder and is not a measurement of the current hosted Qwen embedding deployment. Instrument DCR reads and compare repeated round trips first; preserve DCR authority, answer quality and recovery, and evaluate any prompt/model/behavior change. User-reported live FAQ works; Application Help remains unconfirmed.

### Scope mapping restored

At the user's request, restored copies of all four scope research documents from the ignored precommit archive to `docs/Scope_mapping/`. SHA-256 values match the archive index; archived copies remain. The restored files are currently untracked and may contain research or chat material: review privacy and publication scope before adding them to the public repository. The user plans to provide a consolidated findings document as input to future knowledge-base, application UX and FAQ UI work. Do not treat research statements as verified policy answers without source review.
