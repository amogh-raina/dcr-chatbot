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
