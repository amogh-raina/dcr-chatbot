# FAQ knowledge bundles

Install the root requirements and `faq_search/requirements.txt` for hosted retrieval and bundle tools. The optional `faq_search/requirements-local.txt` adds the legacy local sentence-transformer encoder for baseline and maintenance work. Hosted retrieval does not load it.

Build an immutable bundle at a new path, using `OPENROUTER_API_KEY` in the environment:

```sh
python -m faq_search.knowledge_release build --records faq_search/data/faq_qa_records.json --output /path/to/bundles/release-1
python -m faq_search.knowledge_release validate /path/to/bundles/release-1
python -m faq_search.knowledge_release export /path/to/bundles/release-1 /path/to/package/release-1
```

To update an existing bundle, provide `--previous /path/to/bundles/release-1` and a new output path. Identical question texts reuse vectors only when the full embedding configuration matches; answer edits, deletions and reordering do not require re-embedding. An embedding configuration change rebuilds all vectors. The build calls OpenRouter and incurs provider charges for new texts; validation and export are offline. Existing destinations are never overwritten. Keep the original `faq_search/data/` index as the baseline.

A bundle contains the catalogue, normalized vectors, row metadata, a readable question-and-answer export, and a checksum manifest. The retrieval service validates the bundle before serving it. Its launcher sets `KNOWLEDGE_BUNDLE_DIR` to the selected bundle and supplies `OPENROUTER_API_KEY`; the application that hydrates compact results must use the same bundle. The API retains the existing catalogue and index digest envelope. Start the service with `python -m faq_search.api --host 0.0.0.0 --port 8090` in a container. Binding to all interfaces requires appropriate network controls and API authentication.
