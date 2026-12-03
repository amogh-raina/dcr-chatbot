# Demo 1.0.0 precommit audit — 2026-12-03

## Decision

The reviewed working-tree baseline is suitable for a commit, with the limitations below. No commit or push was performed. This audit does not authorize publishing, establish hosted acceptance, certify all security properties, or rewrite Git history. The existing index contains only the two intentional `external_scripts` deletions; the other release files still need deliberate staging before a baseline commit. A commit made directly from the present index would omit the release.

## Files and archive

`git ls-files external_scripts` returns no files. The directory and private `.env` are ignored. The two formerly tracked helper files still exist locally and their index removals remain staged. Old runtime paths, unused prompts, superseded tests/tools and historical artifacts were already preserved in local archives. This final pass also archived the unreferenced `docs/Scope_mapping/` research documents/chat export and `docs/architecture/INTEGRATION_PLAN.md`; byte hashes and destinations are in the archive index. Canonical source documents, current code/build inputs, behavior tests, relevant specs/handoffs and reviewed regression evidence remain release candidates. Development evaluation helpers are intentionally retained outside production images.

A remaining historical document is not automatically unused: retained specs/reports explain current behavior, known failures and provenance; retained graph sources/fixtures reproduce and test the release. No claim is made that all documentation belongs inside runtime containers.

## Secret scan and security boundary

Official Gitleaks 8.24.2 (download checksum verified) scanned a separate snapshot of release candidate files, with DOCX XML expanded for inspection. Private `.env`, ignored archives, runtime traces and model artifacts were excluded. Four scanner findings were reviewed: one static conversation-state label and three identical SHA-256 source checksums in evaluation manifests. None was a credential. No confirmed secret was found in the reviewed release candidates, including documentation. Values were not printed. Final repository checks also passed credential-pattern and release-file/link validation.

This is a current-file scan, not a complete historical secret audit. Earlier Git commits retain files removed from the new baseline. Ignoring or deleting a file does not erase it from history. History was not rewritten or claimed clean; any separate historical exposure investigation/credential rotation would need its own scope. A scanner cannot guarantee absence of every possible secret or personal detail.

The reviewed controls include shared app Basic access with a required password hash, FAQ-key protected retrieval, role-separated private configuration, bounded model transport/recovery, no raw form reply/value logging, runtime-only image contents, and GitHub OIDC with deployment gated on checks. Local auth/rollback/restart tests passed. Simulated login and process-local sessions remain demo limitations. Actual AWS policies/networking, HTTPS, hosted access and live DCR behavior still require first-deployment acceptance.

## Verification and next action

The previous clean snapshot passed 685 Python tests (eight skipped), lint and repository checks; UI/container results remain in the final verification report. This final pass changes documentation/archive contents only. Repository checks, lint, workflow validation, diff whitespace and index/ignore checks were repeated without rerunning paid evaluations or reading private configuration. Existing staging was preserved.

Read [the pickup prompt](../../../../docs/handoffs/START_NEXT_SESSION.md) for bounded AWS/GitHub/DCR connection checks. Do not commit or push automatically. Once the user requests a baseline commit, deliberately stage reviewed additions/changes/deletions, inspect the staged names/diff and rescan that exact staged snapshot before committing. Never force-add ignored archives, `.env`, captures, traces or bundle artifacts. Configure the deployment prerequisites before relying on the prepared main-merge workflow.
