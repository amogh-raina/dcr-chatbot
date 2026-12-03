# Codebase remodeling and private colleague pilot

Created: 2026-12-03. Updated: 2026-12-03.
Status: implementation started with bounded behavior/evaluator fixes; remodeling and hosted deployment are not complete.
Target: one maintained conversational FAQ/Application Help application that its owner and invited colleagues can test online using fictional inputs.

Confirmed deployment scope (2026-12-03): the user has no existing host. FAQ and Application Help are the functional demo; the surrounding application remains a simulated presentation shell. Consider AWS credits, Railway and Vercel without building a real application-submission backend. The user authorized bounded independent fixes with economical subagents; Terra 6.1 at medium effort is the starting choice.

## 1. Decision and evidence

Use the existing V3 implementation as the starting point, with reliability incorporated into the supported release after its acceptance checks. Do not keep V1/V2/V3 as operator-selectable production modes. Structural remodeling can start now; declaring conversation quality complete cannot.

On 2026-12-03 a read-only local check found:

- Port 8080: V3, OpenRouter, reliability disabled; source fingerprint unavailable.
- Port 8091: V3, OpenRouter, reliability enabled; loaded source matches disk.
- Retrieval port 8090: health HTTP 200. This is liveness, not a new authenticated search or DCR effect test.

No new paid evaluation or hosted deployment was run for this plan. Current branch is `experiment/phases-1-5-working-changes`; the extensive dirty/untracked work and empty staging must be preserved. Do not read `.env`, switch branches, commit, push, erase files or change shared graph effects as part of writing the plan.

Existing evidence:

| Evidence | What it establishes | Limits |
|---|---|---|
| [Reliability results](../../evals/reports/RELIABILITY_LIVE_2026-12-02.md) | 780 confirmed typed responses across original and fresh runs; maximum 44.012 seconds; 418 unchanged paired Help checks | 15 deadline responses and 38 other unavailable responses; successful HTTP responses do not imply correct answers |
| [Fresh conversation review](../../evals/reports/RELIABILITY_FRESH_REVIEW_2026-12-02.md) | Remaining Danish correction, reference, topic-return and retrieval coverage failures | Some prerequisites were absent; ordinary-SU scope needs explicit domain review |
| [Latency breakdown](../../evals/reports/RELIABILITY_LATENCY_BREAKDOWN_2026-12-02.md) | Searched nonfailure turns: median 11.78 seconds, p95 15.89; models and DCR requests dominate | Individual DCR GET and embedding-only durations were not measured |
| [Index/deployment review](../reviews/RELIABILITY_DEPLOYMENT_AND_INDEX_REVIEW_2026-12-02.md) | Current builder, cache, packaging and session limitations | Review, not hosted verification |
| [Failure regression set](../../evals/cases/RELIABILITY_FAILURE_REGRESSIONS_DEV_2026_12_02.md) | 20 development conversations/54 turns, original-result mapping, separate protocol recipes | Development evidence, not unseen validation or a completed new run |

## 2. Supported system and boundaries

Retain both React surfaces: standalone FAQ and simulated Application Help. Share conversation interpretation, context, answerability, recovery and provider transport. Start in English and follow the user's language. Preserve mapped policy answers and citations; do not generate replacement policy answers.

DCR remains authority for events, enabled actions, choices, pending state, mapped answers and navigation. Models interpret language; retrieval proposes candidates. No XML-derived routing map or application shortcut may replace live DCR execution. Preserve the simulated application and filename-only attachments.

Keep the current OpenRouter Luna generation and Decisions routes as the initial release candidate, reasoning disabled for generation. Pin and verify provider/model capabilities. Alternative model trials, API embeddings and reranking are separate experiments, not prerequisites for remodeling. Do not infer a new model assignment from structural cleanup.

Runtime target:

```text
Browser → access-protected app → shared conversation service → DCR simulation
                              → provider adapter
DCR Robot/effect → authenticated retrieval service → versioned FAQ index
```

Use one app process/replica initially because sessions, locks, deduplication and recovery are process-local. Document session loss on restart. Durable sessions and real applicant authentication are separate work if later required.

## 3. Configuration: one release, few operator settings

Separate deployment configuration from implementation history:

- Put the supported model roles/routes, reasoning policy, candidate count and bounded timeout/retry policy in one validated, versioned release configuration checked into the repository.
- Keep `.env.example` short: only required credentials, external service URLs/graph identifiers and genuinely deployment-specific settings. Never put secret values in release profiles, traces or docs. Validate required values at startup and report names of missing settings without their values.
- Remove V1/V2/V3, turn-context experiment, code/shadow outcome and reliability toggles from the supported operator workflow after cutover. The supported conversation path uses DCR outcome authority and accepted reliability behavior by default.
- Classify every existing registry setting as retained deployment input, retained release policy, experiment-only, or retired. Publish an old-to-new migration table. Unsupported legacy settings should produce a safe deprecation/error message rather than silently changing runtime behavior.
- Keep experimental comparators outside the deployed runtime. Preserve their evidence and source provenance before retiring imports. A rollback means selecting a previous tested release artifact, not setting contradictory boolean flags.
- Preserve redacted registry/prompt versions and add a release manifest tying source, frontend, settings, graph/effect and catalogue/index to each evaluated artifact.

Do not rewrite private `.env` automatically. Supply a minimal migration example and explicit commands once the new loader is implemented. Development overrides must be explicit and excluded from the supported hosted profile.

## 4. Code and package layout

Keep useful existing boundaries instead of moving every file for appearance:

- `app.py`: thin launcher/app factory; route modules call application services.
- `dcrai/chat/`: one supported conversation service with separated context, interpretation mapping, answer selection and recovery. Rename `conversation_runtime_v3` only after import inventory and compatibility tests.
- `dcrai/application/`: application process and Help integration; avoid duplicate conversation policy.
- `dcrai/dcr/`: sole repository/transport boundary, including bounded requests and safe timing records.
- `dcrai/llm/`: provider transport and typed task contracts. Remove unreachable duplicate clients from the release after dependency review.
- `faq_search/`: separately packaged search service plus explicit catalogue/index maintenance commands.
- `demo-ui/` and generated `static/demo/`: the supported UI. Review/remove old UI routes and review endpoints from the release only after consumers are inventoried.
- `tools/`: graph and maintenance utilities, excluded from runtime unless required. Remove import-time global logging configuration from optional review helpers.

Use explicit imports and packaging exclusions. An archive directory that the app still imports is not retirement. Preserve the dirty workspace; prepare an explicit retirement manifest and review changes before any deletion. Preserve the existing generated asset that was deliberately retained; ensure the release artifact contains only bundles referenced by its built index.

## 5. Evaluation layout and execution contract

Proposed structure, implemented through an explicit file/import/link migration map:

```text
evals/
  README.md                 current commands and what each measures
  runners/                  supported live capture and comparison entry points
  datasets/                 versioned cases, family splits and provenance
  protocols/                setup, grading, safety and reproducibility rules
  results/<experiment>/<run>/ reviewed manifest, safe aggregate and report
  archive/                  superseded experiments with an index
```

Keep paid/live calls opt-in; ordinary tests must never call models or download weights. Raw captures and applicant text stay outside Git; checked-in reports/aggregates must be safe. Do not move ignored raw traces into the new results tree. Retain stable run identifiers, hashes, original reports and old-path links/migration records. Temporary command wrappers may ease migration but need a removal milestone.

Before relying on automatic grading, fix the runner's prerequisite handling: a conversation cannot be graded complete when the required prior answer or clarification was never established. Record inconclusive setup separately from semantic failure. Distinguish direct answers, related offers, selected answers, missing retrieval candidates, unavailable responses and recovery. Review disputed labels; do not expand policy scope to make tests pass.

Evaluation layers:

1. Offline transport, schema, context, duplicate-request, recovery and Help-state tests on each relevant change.
2. Targeted live failure groups plus healthy controls against app + actual DCR + retrieval after behavioral changes. Compare with the existing stored baseline, not a newly billed rerun of old code.
3. For a behavior-preserving structural migration, run import/CLI/link checks, full offline checks and representative live paths covering both surfaces, ambiguity, selection, follow-up, timeout/recovery and DCR effects.
4. Once the release candidate is frozen, run the broad 420-case regression once, with source/configuration provenance. Previously observed held-out cases are regression evidence. Reserve newly authored family-separated cases for fresh acceptance; do not tune on them.
5. On the hosted artifact, run a small fictional end-to-end smoke and fault/recovery check. A local run does not establish hosted correctness.

Report denominator, attempted/skipped/inconclusive counts, wrong direct answers, unavailable/timeouts, context/Help invariants, latency distributions, retries and available cost. Do not present protocol completion as answer accuracy. Budget and acceptance criteria must be recorded before the broad/fresh run.

## 6. Dated specs as feature records

New specs use `YYYY-MM-DD_<feature>.md`. Include created/updated dates, status, spec ID, owner/reviewer where known and supersession links. Each feature record contains:

1. Problem, intended behavior and scope.
2. Plan, alternatives and why the approach was chosen.
3. Implementation record: what changed, where, why, deviations and graph implications.
4. Evaluation protocol: case versions/hashes, split exposure, runtime/model/prompt configuration, graph/effect/index versions, setup/prerequisites, metrics and acceptance criteria.
5. Results: linked immutable run manifests/reports, actual counts, failures, limitations and unresolved questions. Mark unrun checks as unrun.
6. Release/activation, rollback and follow-up decisions.

Keep results as linked evidence rather than copy drifting numbers into many files. Distinguish plan, implemented, locally verified, live verified and hosted verified. Create a current-system index and feature-to-spec-to-code-to-run matrix. Handoffs remain dated session history, not the only source of implementation facts.

For older undated specs, recover dates from verifiable evidence where available; otherwise mark the original date unknown and add the current review date. Preserve original content/provenance and add a dated consolidation/supersession record; do not invent creation dates. Update incoming links and check them before moving files. Update README, AGENTS and the handoff skill to the supported layout after implementation; do not leave older defaults as the advertised quick start.

## 7. FAQ maintenance

Provide one documented authoring/build/validate/publish workflow with stable FAQ IDs, source attribution, reviewed answers, citations and variants. Editing generated JSON alone must not be the advertised authoring method.

Add incremental vector reuse keyed by exact embedding input and pinned encoder/configuration fingerprint. Encode new/changed questions only; reuse vectors for answer-only edits and removals. A model/configuration change requires a homogeneous full question-index rebuild. Reject silent fallback into a different vector space. Validate matrix shape, row/text correspondence and catalogue/index consistency, then publish a versioned bundle atomically and activate both services together. Include backup/rollback and deletion tests. No embedding rebuild is needed merely to reorganize the repository.

Ordinary FAQ additions generally use the generic retrieval path. New determinations, changed referenced IDs or scope may require a modeled graph change: use the DCR skill, validate XML and verify actual Portal behavior separately.

## 8. Private deployment deliverables

Host selection is open; compare a small persistent AWS host using eligible credits with Railway and Vercel. Do not provision until a concrete artifact, account access, resource requirement and cost estimate are available. Do not assume free tiers can hold the local encoder or preserve process-local sessions.

- Build reproducible app and retrieval artifacts with pinned dependencies and the exact frontend/index bundle; no checkout bind mount in hosted operation. Warm/cache model weights during a controlled build/startup step.
- Stable HTTPS application address protected by real invite-only access across app and API routes. Simulated MitID remains a demo screen, not the access control. Restrict graph IDs and disable review/debug endpoints.
- Stable machine-accessible retrieval endpoint with noninteractive API-key authentication compatible with DCR effects. The app's browser login gate must not block DCR Robots. Isolate or coordinate effect activation so local comparison deployments are not silently redirected.
- Secrets supplied privately at runtime, bounded request/input handling, controlled origin policy and appropriate proxy/header configuration. Do not log keys or provider bodies. Define trace access, retention and deletion; use fictional inputs for this pilot.
- One supervised app process and one warm retrieval service, resource limits, readiness/liveness, safe release/version diagnostics, provider usage limits and error/latency monitoring. Test restart, unavailable dependencies and paused-session recovery.
- A single documented start, stop, update and rollback procedure, plus colleague instructions and a feedback form recording safe run/turn IDs, expected behavior and screenshots/text only with fictional data.

## 9. Delivery order and acceptance gates

| Stage | Work | Evidence required before advancing |
|---|---|---|
| A: inventory and freeze | Classify paths/settings, preserve source/evidence, map dependencies and migrations, choose pilot acceptance criteria | Reviewed manifest of supported/retired code and current behavior; reproducible baseline configuration |
| B: behavior and evaluator corrections | Fix known correction/reference/coverage failures; resolve scope labels; enforce setup prerequisites | Targeted live groups and controls, no wrong direct answers in reviewed target cases, unchanged Help state; unresolved failures explicitly dispositioned |
| C: runtime/config cleanup | One conversation path, accepted reliability default, validated release settings, thin endpoints, retired imports | Full backend/frontend checks and representative real DCR paths; no unintended behavioral difference from accepted baseline |
| D: evidence/docs migration | Supported eval CLI/layout, dated feature records, historical archive/migration map, current quick start | Import/CLI/link checks; every active feature linked to implementation and actual evaluation evidence |
| E: FAQ maintenance | Incremental builder and versioned publishing | Reuse/new/change/delete/model-change and mismatched-bundle checks; authenticated live search after controlled activation |
| F: private release | Both service artifacts, access gate, restricted graphs, stable effects, supervision and runbook | Frozen broad regression + fresh acceptance, followed by hosted FAQ/Help smoke, access-denial and restart/recovery checks |

Stages B and the inventory/document mapping can proceed independently; behavioral fixes and structural edits must have separate reviewable change groups and source fingerprints. Avoid a single giant rewrite. Use subagents for independent bounded work when implementing; assign file ownership and integrate at each gate.

Pilot acceptance does not require a claim of perfection. It does require no known unsafe direct-answer or form-mutation failure in the reviewed critical paths, correctly surfaced outages, measured availability/latency on the frozen run and transparent limitations for colleagues. Establish numerical availability/latency targets from the baseline before release testing rather than inventing passing thresholds after results arrive. Any unresolved ordinary-SU policy boundary must be decided or explicitly excluded and explained before pilot acceptance.

Latency work first instruments DCR GETs and reviews safe read reuse. The current outcome protocol's repeated writes cannot simply be removed. Consolidation that changes process semantics is a separate graph/API design and live acceptance task. API embeddings and reranking remain optional quality/hosting experiments with their own matched measurements.

## 10. Implementation and evaluation record for this spec

Implementation started 2026-12-03 with two bounded tasks: clearer bilingual complete-request versus subject-only correction instructions, and explicit prerequisite assessment in the staged live runner. The prompt change also clarifies established domain versus changed task, ambiguous referents and returns to retained topics. No lexical FAQ routing or scope-policy expansion was added. The runner treats missing visible prerequisites as inconclusive and preserves semantic review where a status code cannot prove the required ambiguity. Original cases/captures are unchanged.

The first targeted live contact run exposed an invalid cross-field output: an in-scope topic-switch question with `no_search`, yielding a generic rephrase. The reliability interpreter now rejects this contradiction and uses the existing bounded structured-output retry; valid greetings, actual prompt replies, handover, ending and out-of-scope behavior remain allowed. This is contract validation, not application inference of the user's question.

Focused verification: 53 offline conversation/runner tests passed together after the validator change; full-repository Ruff passed. Live development checks are recorded separately after completion. Full remodeling stages and hosted deployment are pending. No graph, index, provider assignment, `.env` or cloud resources were changed. AWS identity, enabled-region discovery and Free-plan state were verified read-only after reconnection; see the [hosting assessment](../reviews/PRIVATE_PILOT_HOSTING_2026-12-03.md).

Live result: [initial targeted fixes report](../../evals/reports/REMODELING_TARGETED_FIXES_2026-12-03.md) records six distinct development cases, seven sequences and 19 typed turns, including a retained pre-validator FAQ contact failure and its successful post-validator replay. All 13 paired Help checks were unchanged. Correction ambiguity prerequisites were reviewed manually; automatic inconclusive status is retained. These are development observations, not broad/fresh release acceptance.

Verification also includes repository/docs/config-example inspection and read-only local status checks described in section 1; prior results are linked rather than claimed as results of remodeling. Update this section at each stage with actual changes, rationale, run manifests, results and unresolved issues. Do not describe completion of these bounded fixes as completion of stages A–F.

### Consolidated status, 2026-12-03

The current implementation, API embedding bundle, evaluation evidence and remaining gates are recorded in [the dated release consolidation](2026-12-03_release_consolidation.md). The supported app now uses the validated release configuration, conversation and reliability paths; retrieval uses the pinned API encoder and a shared versioned bundle. The 55-FAQ, 273-row API bundle was built and validated locally while the original index was retained. The recorded graph revision is a source baseline; activation of an isolated DCR effect and a complete new-bundle evaluation remain outstanding.

The intended private pilot is roughly five colleagues sharing access on a small AWS host. Docker images and Compose authentication/readiness have been checked locally; deployment artifacts and a manual workflow are prepared, but no host or cloud deployment exists. Full frozen and fresh regression, five-user concurrency, CI, Portal activation and hosted acceptance remain pending. These updates supersede the earlier optional-embedding and open-host wording above without changing the original plan or historical evidence.
