# Contributing

Start with the [architecture and trust boundaries](docs/architecture.md). A useful change is a reproducible failure, better evidence provenance, an importer compatibility fix or a review UX improvement.

```bash
uv venv --python 3.12 .venv
uv pip sync --require-hashes .github/requirements/offline.txt
.venv/bin/ruff check .
.venv/bin/python -m pytest tests integration/tests -q
.venv/bin/python experiments/orchid9/diagnosis/build_bundle.py --check
.venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest workbench/tests -q
```

The suite is offline after dependencies and the Chromium browser are installed. For a local existing Chromium binary, set `WORKBENCH_CHROMIUM_PATH` to its executable. See the [security policy](SECURITY.md) before running inference or processing PDF files.

- Open a focused pull request from a branch; keep scope explicit and include a regression test when behavior changes.
- Keep historical raw evidence and judgments immutable. New runs must record provenance, not silently rewrite past results.
- Do not commit the downloaded third-party corpus, annotations, private bundles, secrets or cached indexes.
- Separate synthetic fixtures, measured observations and causal claims in documentation.
- When changing offline dependencies, regenerate the hash-pinned files using the commands printed at their top and re-run the checks. The research runtime has a separate vulnerability audit.

The public Pages site is deployed only from `main` after the Workbench build and browser tests pass; no external model or database is deployed by that workflow.
