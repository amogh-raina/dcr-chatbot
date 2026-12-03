# Lightsail demo deployment

The Lightsail container service runs one gateway, one app and one retrieval
container on a single node. The gateway is the only public endpoint and forwards
to the other containers over the shared localhost network. Both Python images
must contain the same validated knowledge bundle. The service is billed while
it exists, even when disabled.

Use the `lightsail-gateway` image target and run the app on port 8081 with:

```sh
python -c "from waitress import serve; from app import create_app; serve(create_app(), host='0.0.0.0', port=8081, threads=8)"
```

Retrieval listens on port 8090. Expose gateway port 8080 and use `/health/live`
for the Lightsail health check. App and retrieval require separate runtime
configuration; their `DCR_RUNTIME_CONFIG_JSON` values must contain only the
fields accepted for the respective role. Lightsail deployment configuration
is readable by principals who can inspect deployments; never log it or commit
credentials. The managed HTTPS endpoint does not by itself establish that the
app, retrieval effect, DCR conversations or rollback work.

Build images for `linux/amd64`, provide the validated five-file bundle as the
`release_bundle` build context, and publish the exact registered image versions.
Verify both health identities and the Basic and FAQ-key gates after activation.
Update the Portal's two retrieval Robot bindings to the stable HTTPS endpoint,
then verify fictional FAQ and Application Help conversations. Start a new chat
after changing a graph or effect. Session state is process-local and a deployment
can interrupt conversations.

## GitHub release workflow

The proposed GitHub workflow in `.github/workflows/deploy.yml` runs checks on
the exact main commit before invoking `python -m deploy.lightsail.publish` in
the restricted `production` environment. It reads a version-pinned bootstrap
SecureString and verifies a SHA-256-pinned private S3 bundle before building the
three images. Lightsail registers immutable image versions. After activation,
the publisher verifies both public health identities and checks that the UI and
retrieval endpoint deny unauthenticated requests. If a newly activated release
fails those checks, it redeploys the complete previous configuration and verifies
its identity. Lightsail retains the prior active release when activation fails.
An interrupted or uncertain deployment requires an operator to inspect the
service before retrying; this workflow is not a substitute for a verified
recovery procedure.

Configure these GitHub environment variables after provisioning the scoped
role and reviewed bundle: `AWS_DEPLOY_ROLE_ARN`, `KNOWLEDGE_BUNDLE_URI`,
`KNOWLEDGE_BUNDLE_SHA256`, and `RUNTIME_PARAMETER_VERSION`. The URI must be in
the authorized private bucket under `bundles/`, and the parameter version must
be an exact positive integer. Bundle URI, hash and version can also be supplied
as workflow-dispatch overrides. Never put credential values in GitHub variables.
The identity and trust policy templates alongside this file are deliberately
separate from the application runtime. The trust requires the repository's
`production` environment and `main` branch. Some Lightsail read and registry
login actions do not support resource-level restrictions; their `*` scope is
limited to the Stockholm region. Deployment and image registration are scoped
to the one Lightsail service.

The release workflow and the exact role still require a real GitHub-to-Lightsail
test before automatic deployment is considered verified. Do not merge the draft
release until the owner has reviewed it, checks pass, and its prerequisites are
confirmed. No release process can preserve in-memory chat sessions through a
container replacement.
