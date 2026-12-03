# Release remodeling: implementation and verification record

Date: 2026-12-03. Status: local implementation verified; live DCR connection smoke restored; broader acceptance pending; **not promoted or deployed**.

## Implemented

The supported application has one validated release configuration and a thin factory/Waitress launcher. V3 conversation and reliability behavior are selected internally; older operator switches are rejected at normal startup. OpenRouter Luna generation and Decisions remain selected, with generation reasoning disabled. The UI obtains its allowed graph from `/api/config`; arbitrary graph selection and legacy/review web endpoints are closed.

The supported dependency path uses shared DCR choice helpers and does not import the old FAQ host or legacy package. Historical scripts, old web tests, legacy source and retained frontend bundles are preserved locally under ignored `external_scripts/archive/`. Original generated bundles are preserved byte-for-byte in its `frontend/` directory with hashes. Relevant historical cases and reports remain distributed; obsolete outputs moved to the local archive. Supported evaluation runners, helpers and protocols have separate directories and a migration manifest. Some shared helpers retain tested compatibility branches for historical fixtures, but these are not selectable release modes.

Hosted retrieval uses OpenRouter `qwen/qwen3-embedding-8b`, pinned to `deepinfra/us`. The API returns the verified canonical model name `Qwen/Qwen3-Embedding-8B`. The encoder enforces route, dimensions, response shape, normalization and an absolute eight-second operation cap with bounded transport and no automatic embedding retry. Retrieval admission shares that cap. Bundles support incremental reuse, validation and readable Q&A export; the original local index is unchanged.

The actual API build produced 55 records and a 273 × 4096 float32 matrix. The validated bundle is retained locally at ignored path `faq_search/bundles/cdd86d0f8adf64688f92c12e4588d120ec2a91e2b815fc665b4a2b0d34b31ce5`. Its [safe manifest](knowledge-manifest.json) identifies the content; no credentials or applicant inputs are in that bundle. No bundle has been published to AWS.

Two focused retrieval-component probes placed supporting FAQ_21 at rank 12 in English and Danish. The release candidate therefore uses 20 internal candidates. This establishes candidate inclusion for those probes, not answer correctness or acceptance of that pool size across the full dataset.

Packaging includes separate app/retrieval images, an authenticated nginx gateway, read-only matching bundle mounts, non-root Python processes, hashed runtime dependency lock, bounded container memory/log storage, CloudFormation, GitHub deployment, immutable manifests and whole-set rollback. These files prepare deployment; their presence does not prove hosted operation.

## Verification completed

| Check | Observed result | Boundary |
|---|---|---|
| Python suite after core consolidation | 838 tests, eight skipped | Later diagnostic/operational tests extended this suite; use final verification summary for the latest count |
| Final integrated Python suite | 846 tests, eight skipped; passed | Includes diagnostics, operational logs, evaluation checkpoint guard and deployment-controller failure cases; no paid calls |
| Ruff, whitespace and repository checker | Passed; 435 candidate files, zero repository problems | Final integration checks; staging remains unchanged |
| Frontend | Lint, five unit tests, build and mock UI passed; 107 recovery/fault browser checks passed | Mock backend, not Portal behavior |
| Node dependency audit | No known vulnerabilities after cross-spawn 7.1.0 update | Current advisory query, not a perpetual guarantee |
| Hashed Python runtime lock audit | No known vulnerabilities | Explicit pinned dependency audit; not an OS-image audit |
| Actual embedding API build | 273 unique texts embedded and bundle validation passed | Paid API interaction; usage totals were not captured for billing reconciliation |
| Local AMD64 images/Compose | All three Linux AMD64 images built; all 11 authentication/health cases passed; internal app and retrieval health returned 200 | Docker Desktop ARM emulation, not target EC2; synthetic credentials and complete 273-vector bundle |
| Container identity/memory | Python UID 10001; app 70.59 MiB, retrieval 77.55 MiB, gateway 35.1 MiB idle under AMD64 emulation | Not five-user load or target-host capacity proof; temporary test stack removed |
| Release-controller failure tests | Five mocked cases passed, including failed first install, rollback failure and concurrent deployment rejection; both services checked for readiness | Not an actual AWS rollback/restart exercise |
| AWS template | cfn-lint and AWS ValidateTemplate passed | No AWS resources created; no proof of VPC-origin topology/bootstrap/IAM |

## Live DCR connection and failed development checkpoint

The user attached the new `handicap-faq-pilot-v1` effect to both retrieval Robots on **the existing graph 2014118**, rather than copying the graph. Its observed revision changed from the prior baseline to `2014118@1734401caa1a`. Earlier baseline results must not be represented as measurements of this revision. Old app instances with the original index can also encounter catalogue/index mismatch after this shared effect change.

The isolated release app on 8095 and retrieval service on 8094 use the new bundle. The temporary API-key-protected tunnel is externally reachable: `/health` returned 200, and an authenticated empty search returned the expected 400 without an embedding call. Both graph Robots reference the new effect and their non-secret query/continuation bindings were checked.

A targeted 20-case development run was interrupted after **17 saved case observations / 25 typed turns** because repeated DCR retrieval executions failed. It is an operational checkpoint, not a completed semantic evaluation. Preserve the original saved observations; no broad 420-case or fresh acceptance run followed it. In-flight work at interruption is not included in that saved count.

A minimal initialized DCR-only reproduction, without the conversation model, returned:

```text
FAQ_Triage: HTTP 204
FAQ_UserQuestion: HTTP 500
[7194] Unknown FEEL operator '__freeze'
```

The retrieval service did not receive these failed DCR calls. The failure is before the API callback; its underlying effect/engine cause is not established. The user subsequently supplied a successful Portal Test Effect response with 20 candidates and matching catalogue/index versions. That proves the organization effect can reach retrieval in the test panel, not that the graph's bindings and continuations execute successfully. The supplied request log also contains a duplicated legacy search path inside the question; the URL should contain exactly one `/api/faq/search/v3?q=$(q)`.

A further graph/key-binding diagnostic was initially rejected by automatic approval because it would load `.env`. The user then explicitly authorized that one-off diagnostic, using the normal private loader in memory and sanitized findings only. The live graph contains no `__freeze` text. Both question references and all six quoted continuation targets are correct. On **both Robots**, `header#X-API-Key` is a nonempty text parameter whose value matches the private key **without either single or double quotation marks**. No key values were printed or saved. This is a concrete binding issue to correct in Portal; it is not yet proven to cause the particular internal operator error.

Two fresh initialized simulations compared a plain fictional question with the versioned question envelope. Each returned 204 for `Session_Chat` and `FAQ_Triage`, then 500 / code 7194 / unknown `__freeze` operator for `FAQ_UserQuestion`; neither executed `FAQ_RetrievalOk`. The envelope is therefore not necessary to reproduce the failure. No persistent graph or effect was changed by the diagnostic. Next: quote the header key on both Robots, correct the effect URL, save, and verify a fresh simulation before resuming paid conversation evaluation.

After the user reported correcting the effect URL, a fresh app smoke on 8095 initialized successfully (`welcome`, HTTP 200), but the fictional FAQ turn returned `recovery_required` after 5.03 seconds with no answer. This does not establish that the corrected URL was exercised or identify the underlying failure code; full graph execution remains unverified. The outstanding unquoted header bindings still require correction and a fresh check.

The user then saved quoted header key bindings on both Robots. The authorized secret-safe graph check confirmed that both literals match the private configuration, both question references are correct, and all six continuation literals remain correct. A fresh app session answered the fictional question “What is handicaptillæg?” with FAQ_01 in 12.76 seconds, without recovery mode. Application Help also completed requests without recovery: the general question returned the normal application-question view, while a documentation question returned `faq_clarify` in 13.74 seconds with the same application field ID. The clarification response omitted application answers, so its omission must not be treated as either mutation or proof of unchanged answers. These are narrow live smokes on the existing isolated process, not full semantic acceptance or evidence that its loaded source matches the latest disk source. The `__freeze` failure was not observed on these successful flows; quoting the bindings followed the URL correction, so the full sequence does not independently isolate every change's causal contribution.

The failed checkpoint also recorded isolated invalid-JSON and incomplete model outputs. Their original metadata did not distinguish every envelope/finish/parse cause. Sanitized response-shape, finish-reason and JSON-position diagnostics were added and tested without recording response text or changing prompts/retry policy. This is improved evidence collection, not a claim the underlying model-output issue is fixed.

The regression runner now checkpoints after three consecutive operationally failed cases, allowing in-flight work to finish, so a broken dependency does not consume the rest of a paid batch. Semantic inconclusive results alone do not trigger this guard. Missing cost information is reported as unknown rather than zero.

Raw fictional captures remain outside Git. The isolated evaluation used trace recording for its fictional sessions; the normal supported factory disables raw interaction logging according to the release policy. Safe published evidence must omit session IDs, messages, form values, keys and provider/reasoning bodies.

## Gates still open

1. Connection gate restored by corrected effect URL and quoted Robot header bindings; FAQ and Help smokes completed. Reload the latest isolated processes and record a matching source/configuration/graph manifest before resuming targeted development evaluation. Preserve the failed checkpoint as prior evidence.
2. Review the known correction, reference, physical-meaning, contact, return-topic and supplement-scope scenarios. Check retry/availability results; decoder diagnostics alone do not satisfy this gate.
3. Freeze the accepted release and run the broad 420-case regression once, then fresh family-separated acceptance. Previous held-out inputs are observed regression evidence.
4. Verify five-user load, peak memory and the stated availability/latency gates. Current ARM idle memory is not sufficient evidence.
5. Validate AWS service/topology/bootstrap/permissions and the final approximately USD 15/month estimate before provisioning. In particular, the documented private-subnet VPC-origin requirement versus the public-IP outbound topology remains an explicit validation gate.
6. Run CI on the reviewed committed source and exercise the automatic main-merge deployment, hosted FAQ/Help/access smoke, restart and rollback checks. The user changed promotion policy to automatic deployment after merge; repository/environment setup is still pending. No commit, push, CI execution, AWS host, secret publication or deployment has occurred in this work.

## Archive independence and CI follow-up

All `external_scripts/` contents are ignored. The two previously tracked helpers were untracked while preserving their local files. Historical-only tests and obsolete legacy portions were archived; the supported suite now runs 800 tests with eight skips. This reduction is retired coverage, not a claim that failures disappeared. Current release tests remain active. Historical files and original guide versions are indexed by path and hash in the archive index; relevant frozen cases and evaluation evidence remain distributed.

The workflows now reuse one check definition: PRs check only, while a main push checks the merged commit and deploys only on success. Manual main-branch dispatch can override the otherwise pinned environment variables. Actionlint 1.7.12 and shell syntax validation passed locally; no GitHub workflow has run. Deployment still requires configured AWS resources, OIDC/environment variables and the pending hosted acceptance gates above.

Final archive-independence verification used a fresh temporary Git snapshot of the 364 release-candidate files, without `.env` or `external_scripts/`. The full suite passed (800 tests, eight skipped), the repository checker found zero problems, and Ruff passed. Explicit graph-source/fixture allowlist entries and required-input checks ensure those reproducible files remain present. Internal documentation links are also checked against the release file set, so an ignored local file cannot silently satisfy a distributed documentation dependency. The snapshot is local validation, not a GitHub CI execution or commit.

See the [dated release feature record](../../../../docs/specs/2026-12-03_release_consolidation.md), [deployment runbook](../../../../deploy/README.md), [knowledge maintenance guide](../../../../faq_search/README.md) and [evaluation index](../../../README.md).
