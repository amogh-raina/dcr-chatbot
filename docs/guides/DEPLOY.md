# Run and deploy the private demo

The supported release has one configuration in [config/release.json](../../config/release.json), OpenRouter models, API embeddings and immutable knowledge bundles. Follow [README.md](../../README.md) for local setup and [the deployment runbook](../../deploy/README.md) for AWS infrastructure, credentials, release variables and rollback.

Pull requests run Python, frontend, dependency and image-build checks. A push to `main` after merge calls those same checks for the merged commit, then deploys through GitHub OIDC, ECR, S3 and SSM. A manual workflow remains available on `main` for a pinned bundle or credential-version override. Repository branch protection must require PR review and checks to prevent direct pushes bypassing the review policy.

This workflow is prepared locally; no GitHub run or hosted AWS deployment has been verified. Provisioning, repository variables, the hosted DCR effect, capacity and recovery checks remain open in [the release record](../specs/2026-12-03_demo_v1_release.md).

Both retrieval Robots must use the intended organization effect with exactly one URL query placeholder: `https://<host>/api/faq/search/v3?q=$(q)`. Set `q` to the unquoted `FAQ_UserQuestion` or `Help_UserQuestion` event reference. Header key constants and continuation event IDs must be quoted. Save, start a new simulation and check both FAQ and Application Help through the actual DCR engine. A successful Effect Admin test alone does not verify graph bindings or continuations.

Only fictional inputs belong in this colleague demo. Simulated MitID is part of the demonstration; the shared gateway login controls access. Sessions are process-local and restart on deployment. See [trace handling](../../traces/README.md) and [knowledge maintenance](../../faq_search/README.md).
