# Local development

Run commands from the repository root. This runs the supported release configuration locally; it does not create a hosted deployment. The app and retrieval service use the same validated FAQ bundle, and DCR remains responsible for executing the graph and its effects.

## One-time setup

Use a Python 3.12 environment. For example, with `uv` installed, create a virtual environment:

```sh
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install --python .venv/bin/python -r requirements.txt -r faq_search/requirements.txt
```

Create `.env` from [the template](../../.env.example) if you do not already have it, and edit it privately. Do not overwrite an existing file:

```sh
test -e .env || cp .env.example .env
```

Fill in `API_KEY`, `OPENROUTER_API_KEY`, `FAQ_API_KEY`, `DCR_GRAPH_ID`, `DEMO_USERNAME`, and `DEMO_PASSWORD_HASH`. `TOKEN` is optional and falls back to `API_KEY`. The graph ID must identify the intended graph in your Portal. Remove retired model, behavior and endpoint settings from any older environment; the release rejects them. Keep the file and all credentials private.

To create the demo login hash, run the following and enter the chosen password at the hidden prompt. Copy the resulting hash privately into `DEMO_PASSWORD_HASH` in `.env`:

```sh
python -c 'from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass("Demo password: "), method="pbkdf2:sha256:600000"))'
```

The default bundle path is `faq_search/bundles/current`. It must point to an existing validated bundle, not the baseline data directory alone. Validate it without model calls:

```sh
python -m faq_search.knowledge_release validate faq_search/bundles/current
```

If the link or bundle is missing, restore a previously validated bundle or follow the [bundle maintenance instructions](../../faq_search/README.md) to build one. Building can incur provider charges. Keep both services on the same bundle. To select another validated bundle for both services, run `python -m dcrai.dev --service all --bundle /path/to/bundle`; when starting separately, pass the same `--bundle` path to each command.

## Start and stop

Activate your Python environment, then start both services in one terminal:

```sh
python -m dcrai.dev --service all
```

Open [http://127.0.0.1:8080/demo](http://127.0.0.1:8080/demo) and sign in with the demo credentials. The app uses `DCR_GRAPH_ID`; no graph ID query parameter is needed. The application flow is at `/application` and simulated login at `/mitid`. Press Ctrl-C in the terminal to stop the services. Sessions are process-local, so start a fresh chat after restarting or changing a graph or effect.

For separate terminals, activate the same environment in each and run:

```sh
python -m dcrai.dev --service retrieval
```

```sh
python -m dcrai.dev --service app
```

Retrieval listens on `127.0.0.1:8090` and the app on `127.0.0.1:8080`. The launcher's service and bundle selection do not select a different conversation pipeline or model; those are defined by the release configuration.

## Connect the Portal to local retrieval

DCR runs remotely, so its Robots cannot call your computer's loopback address. For a temporary development connection, install `cloudflared` and run this in a separate terminal while retrieval is running:

```sh
cloudflared tunnel --url http://127.0.0.1:8090
```

In the Portal, set the retrieval effect URL used by **both** FAQ and Application Help Robots to exactly `https://<printed-hostname>/api/faq/search/v3?q=$(q)`. Keep the query placeholder only once; do not append a second search path. Keep their `header#X-API-Key` bindings set to the same `FAQ_API_KEY` as the retrieval service, with the key entered as a quoted literal in each Robot. Do not paste the key into documentation or share the tunnel URL as a substitute for authentication. Start a new chat and verify both paths after changing the effect.

A [Cloudflare Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) lasts only while `cloudflared` runs; a new process gets a new hostname. When that hostname changes, update the effect URL used by both Robots. Restarting just the app or retrieval service does not require restarting a still-running tunnel or changing its URL; retrieval is unavailable while it is stopped. A computer reboot ordinarily stops the tunnel, so starting it again produces a new URL.

For a stable development hostname, a named Cloudflare Tunnel needs a Cloudflare account and a domain managed in Cloudflare DNS; it must be configured separately. Do not assume one already exists. A hosted retrieval service with a stable reachable endpoint is another option and does not need this local Quick Tunnel. Neither option is provisioned by this guide.

## Rotate the FAQ key

The FAQ key does not need to change on each restart or when a Quick Tunnel hostname changes. Rotate it when needed, such as after exposure. Choose a new strong key privately, update `FAQ_API_KEY` in the local private environment, and update the quoted `header#X-API-Key` binding on both Robots to match. Restart retrieval to load the new key and start a fresh chat. Requests will fail until both sides agree; check FAQ and Application Help after the change. Never put the key in a graph export, repository, log, or chat.

The [deployment runbook](../../deploy/README.md) covers the separate hosted release. Existing deployment prerequisites and live acceptance still require verification; local startup does not establish them.
