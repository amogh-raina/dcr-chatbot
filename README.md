# DCR FAQ and application demo

A Flask and React demo for questions about the SU disability supplement and a simulated application. DCR remains the authority for process events, choices, pending state, answers and navigation. Retrieval supplies candidates through a DCR effect. Login and file uploads inside the application are simulated; sessions are process-local.

The supported release uses the conversation and reliability paths, OpenRouter generation and decisions models, and a separately served FAQ knowledge bundle. The [current release record](docs/specs/2026-12-03_release_consolidation.md) distinguishes verified work from the remaining pilot gates. No hosted deployment or complete live evaluation of the new bundle has been accepted.

## Local setup

Use Python 3.12 from the repository root:

```sh
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install --python .venv/bin/python -r requirements.txt -r faq_search/requirements.txt
```

Copy [`.env.example`](.env.example) to `.env` and supply values privately. The supported environment contains `API_KEY`, optional `TOKEN`, `OPENROUTER_API_KEY`, `FAQ_API_KEY`, `DCR_GRAPH_ID`, `DEMO_USERNAME`, and `DEMO_PASSWORD_HASH`. `TOKEN` falls back to `API_KEY` when absent. Never commit `.env` or disclose credentials. The [deployment guide](docs/guides/DEPLOY.md) covers access and deployment prerequisites.

Release behavior, provider assignments and the DCR repository URL come from [`config/release.json`](config/release.json). **Migration:** remove historical behavior and model switches, including `ROOT_URL`, from the old environment before starting the release. `python app.py` rejects retired settings instead of silently honoring them; its error names the settings to remove. `OPENAI_API_KEY` is unused by this release. Do not copy old `.env` examples into the release configuration.

The app and retrieval service must use the same validated bundle. The launcher injects `KNOWLEDGE_BUNDLE_DIR` as an operational path; it is not a model or behavior setting. Build and validate a bundle using the [FAQ bundle instructions](faq_search/README.md); retain the checked-in `faq_search/data/` baseline. Configure the Portal effect to reach the retrieval service and authenticate with the matching `FAQ_API_KEY`. Portal graph IDs and effect URLs are deployment-specific; changing a graph requires a new chat.

```sh
python -m dcrai.dev --service all
```

Open `http://127.0.0.1:8080/demo`; the configured `DCR_GRAPH_ID` selects the graph. The search service listens on loopback port 8090 and needs a reachable, authenticated endpoint for DCR effects. See the [local development guide](docs/guides/LOCAL_DEVELOPMENT.md) for bundle setup, tunnel instructions, and key rotation. The source baseline recorded for this work is graph `2014118` at revision `464428caed95`; it does not establish the current state of another Portal or effect.

## Development checks

```sh
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m unittest discover -s tests -t .
python scripts/check_repo.py
cd demo-ui
npm ci
npm run lint
npm test
npm run build
```

Ordinary tests must not invoke paid models or download weights. See [evaluation instructions](evals/README.md) for live runs and [the release record](docs/specs/2026-12-03_release_consolidation.md) for completed and pending checks. Frontend changes require rebuilding and committing `static/demo/` with their source. Optional browser tests use the local mock backend: `npm run test:ui` after installing Playwright's Chromium.

## Repository map

- `app.py`, `dcrai/`: app factory, DCR integration, conversation, application and model boundaries.
- `faq_search/`: retrieval service and versioned knowledge bundle tooling.
- `demo-ui/`, `static/demo/`: React source and built assets; the retired browser client is in the local ignored archive and Git history.
- `tools/clean_graph/`, `xml graphs/`: graph tooling and reference exports.
- `prompts/`, `tests/`, `evals/`: instructions, offline tests and evaluation evidence.
- `docs/`, [AGENTS.md](AGENTS.md): documentation and shared agent instructions.

Start with the [documentation index](docs/README.md), [graph skill guide](docs/guides/DCR_SKILL.md), and [trace handling](traces/README.md).
