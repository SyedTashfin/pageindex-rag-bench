# Orchid-9 failure diagnosis workbench

## Why this exists

An aggregate score can tell an AI engineer something failed; it cannot tell them whether to investigate missing evidence, malformed tool arguments, an exhausted agent loop, failed synthesis or ambiguous abstention. This offline artifact makes those recorded boundaries inspectable on one small, reproducible study. It is not a new RAG framework, a general evaluator or a ranked comparison of vendors.

Existing products are more general: [Braintrust playgrounds](https://docs.braintrust.dev/evaluate/playgrounds) support prompt/model/scorer experiments and comparison; [Phoenix evaluators](https://arize.com/docs/phoenix/evaluation/pre-built-metrics) distinguish correctness, retrieval relevance, tool invocation and tool response handling; [PageIndex publishes a reproducible financial QA benchmark](https://pageindex.ai/benchmark). This workbench deliberately answers a narrower engineering question: inspect exact stored retrieval and answer-production evidence without a hosted eval platform or rerunning a model, and compare a specific handoff intervention. It does not claim these features are novel.

## Use the bundle without inference

```bash
# From repository root; Python 3.10+ standard library only.
python3 experiments/orchid9/diagnosis/build_bundle.py --check
python3 experiments/orchid9/diagnosis/build_bundle.py --output /tmp/orchid9-evidence.json
python3 experiments/orchid9/diagnosis/build_bundle.py --preflight Q08
```

`--check` rebuilds from committed files and requires byte-for-byte equality with `evidence-v1.json`. The exporter checks the original PDF/questions hashes, per-question identity, counts and manual judgment coverage, valid page numbers, successful tool page content, and equivalence of handoff requests to exactly the original retrieved pages + question. It includes SHA-256 source references for every trial, judgment, requirement snapshot and oracle page. The schema describes v1 JSON; tests validate the document against the schema and compare derived results to the frozen historical counts.

The first five groups are immutable original runs (40 standard attempts + eight oracle controls). A separate sixth group contains ten measured post-hoc handoff attempts. Compare individual PageIndex 0.2.10 and 0.8.13 records with their oracle/handoff counterparts using `comparisons`: each row describes changes in manual outcome, encountered pages and error counts. These are recorded differences, **not regression attribution**. pgvector group version suffixes describe each whole dependency stack, not a pgvector package version.

| Source | Meaning |
|---|---|
| `questions`, `pages` | Original reference answers/page numbers; page texts from the original oracle tool outputs, with source hashes. These are inspection material, not proof the autonomous agent saw them. |
| `groups`, `observations` | One row per attempt; explicit manual adjudication, raw status/response/error, measured elapsed time, recorded retrieved/returned pages, exact tool events and references. `null` means absent/not applicable, not success. |
| `flags` | Deterministic descriptions of observable conditions, not inferred hidden model causes. Gold-page presence does not establish semantic grounding; page provenance differs by mode. |
| `source_agent`, `preflight` | For handoff attempts, original tool-output source and separate after-the-fact structural safety rule. |
| `comparisons` | Same question across PageIndex versions and separate control/intervention; no claim that one package change caused a difference. |

## Apply the policy to your own compatible recording

Run `--preflight-file /path/to/your-pageindex-attempt.json` for a locally reproduced Orchid-9 attempt. The file must have `system: "pageindex"`, a `pages` array (1–8), and `tools` events in the historical format (`name`, `arguments`, `is_error`, `output.content` page/text entries). It checks that actual successful page-tool text matches the reported page set and returns an allow/block decision; it does not transmit or print source text. Input is bounded to 1 MiB. No model is called. An integration can use `preflight(raw)` directly before synthesis. A general corpus/run import is deliberately not implemented: full bundle export is bound to the frozen synthetic study and manual labels. For other document formats, adapt the input schema, page-range and ground-truth rules rather than transplanting these scores.

## Measured handoff and structural safety check

The [protocol](HANDOFF_PROTOCOL.md) and [runner](run_handoff.py) were committed locally before calls (`fdd863d6457dfc5fc65732538b84a384a7141967`). The [ten raw records](handoff-run/) preserve the request, installed model digest, exact source record hash, response, finish reason, timing and native response. [Case-specific manual judgments](handoff-run/adjudication.json) explain all labels. We did not change historical artifacts or score a new dataset.

For this small fixture the same six factual cases that had an annotated returned page changed from one strict correct answer in the historical newer agent group to six in the one-call handoff across all ten scheduled questions. The handoff did not retrieve any new pages. It still answered two factual cases incorrectly and produced ambiguous `None` for both unanswerable cases (0/2 explicit abstentions). The separate oracle control scored 8/8 factual only because the gold page was supplied. The newer pgvector configuration scored 9/10 under the same frozen rubric but a different system path. No inference beyond the measured configuration is supported; the 34-document real-world corpus remains unscored.

The empty-context preflight is intentionally structural and was added **after** collecting the ten handoff outcomes:

```text
Q08: block_generation — no returned evidence; ask for evidence or abstain.
Q01: allow_synthesis — nonempty recorded evidence; relevance and correctness unverified.
```

A client can run the preflight before an optional generation step and decline the call when it returns `block_generation`. It performs no inference. It is not a claim that adding the rule improves the measured 6/10 score; nonempty context may also be wrong or insufficient.

### Reproduce the bounded intervention separately

Only if the exact already-installed model and loopback Ollama endpoint are available, and you want to use local compute. The runner checks the full model digest before issuing calls, does not automatically install a model, makes at most one call per scheduled case and refuses an existing output directory. New outputs are not automatically graded or substituted into the preserved workbench.

```bash
python3 experiments/orchid9/diagnosis/run_handoff.py --output /tmp/orchid9-new-handoff
```

Review and manually grade that fresh result under the existing rubric. Do not overwrite the preserved measured run, report new claims without inspecting every case, or treat a changed model/interface as equivalent. See [historical study protocol and results](../README.md) for source stack versions and original model/embedding settings.

## Verification

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python pytest numpy pgvector ruff jsonschema
.venv/bin/python -m pytest tests -q
.venv/bin/ruff check .
python3 experiments/orchid9/diagnosis/build_bundle.py --check
```

Six new tests cover JSON schema and exact output/hash, original and post-hoc counts/controls, empty-context policy, missing source and forged handoff prompt rejection, invalid tool-page provenance and ambiguous abstention, and compatible-file preflight and its size cap. The existing 88 unit tests remain. No live model or database is required for verification; the intervention itself was measured separately on local Ollama.
