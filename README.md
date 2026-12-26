# RetrievalReplay — RAG failure diagnosis workbench

[![CI](https://github.com/SyedTashfin/pageindex-rag-bench/actions/workflows/ci.yml/badge.svg)](https://github.com/SyedTashfin/pageindex-rag-bench/actions/workflows/ci.yml) [![Offline review](https://github.com/SyedTashfin/pageindex-rag-bench/actions/workflows/evidence-integration.yml/badge.svg)](https://github.com/SyedTashfin/pageindex-rag-bench/actions/workflows/evidence-integration.yml) [![Workbench Pages](https://github.com/SyedTashfin/pageindex-rag-bench/actions/workflows/workbench-pages.yml/badge.svg)](https://github.com/SyedTashfin/pageindex-rag-bench/actions/workflows/workbench-pages.yml)

When a document agent retrieves the right page but returns no usable answer, an AI engineer needs to know whether to fix retrieval, tool orchestration, the synthesis step or abstention. **This workbench makes the recorded failure inspectable, not just a score.** Compare per-question responses, source-page provenance, tool arguments/errors and manual judgments across frozen configurations, then inspect a bounded intervention on exactly the pages the agent already returned.

**Measured on one original fictional eight-page playbook (10 questions):** PageIndex 0.8.13 answered **1/10** correctly; one post-hoc grounded synthesis call per question using the *same already-returned evidence*, via a changed native Ollama interface, achieved **6/10**. All six gold-hit factual cases were answered; both unanswerable cases still received ambiguous `None`, and the empty-context case guessed. Separate oracle-page control: **8/8 factual** (gold pages supplied, not discovered). Newer-stack pgvector baseline: **9/10**. These are descriptive observations, not causal proof or a ranking across real-world documents. The 34-document corpus remains unscored by this study.

**[Product overview](https://syedtashfin.github.io/pageindex-rag-bench/product/) · [Portfolio case study](https://syedtashfin.com/case-studies/rag-failure-diagnosis-workbench) · [Open the interactive evidence workbench](https://syedtashfin.github.io/pageindex-rag-bench/) · [Architecture and trust boundaries](docs/architecture.md) · [Evidence workbench and CLI guide](experiments/orchid9/diagnosis/README.md) · [Historical methodology](experiments/orchid9/README.md) · [Post-hoc intervention protocol](experiments/orchid9/diagnosis/HANDOFF_PROTOCOL.md) · [Raw handoff records and judgments](experiments/orchid9/diagnosis/handoff-run/)**

## Why this matters to a product team

A helpdesk or document-assistant team gets a failing evaluation and must decide what to change before the next release. Rebuilding the index when the actual failure was a tool error or an incomplete final answer wastes engineering time. RetrievalReplay keeps the original response, retrieved pages, tool trace and judgment together so the reviewer can distinguish these cases before changing the system. It does not claim measured time or cost savings.

**Try a decision in one minute:** [open the workbench](https://syedtashfin.github.io/pageindex-rag-bench/), inspect Q02, and compare the two recorded versions. The target page was found, but PageIndex ended without a final answer. A subsequent call using returned text answered seven minutes. The team would investigate synthesis or orchestration first, not assume retrieval was broken. Because the interface, prompt and generation budget also changed, this observation cannot isolate a single cause.

| Engineering decision | Benefit for the review process | Tradeoff / boundary |
| --- | --- | --- |
| Freeze source records, judgments and content-addressed artifacts | Reproduce an investigation without paying for inference or changing the evidence | Recorded judgments may themselves be wrong; hashes identify bytes, not authorship |
| Separate retrieval, response and abstention checks | Locate the stage that needs investigation | A page hit is not proof of grounding, and the ten-question pilot is not the full corpus |
| Use one bounded validator and paired comparison in CLI/MCP | Put evidence inspection in the engineer's existing workflow | The gate checks supplied scores and comparable scope; it is not semantic grading or release approval |
| Serve a static public replay; keep user bundles local | No hosted model, database or upload service is needed | The public demo shows only the fictional fixture; a connected MCP host may send excerpts to its own model |

### What is deployed and verified?

The public Workbench is a static GitHub Pages site displaying committed fictional evidence, not a document-upload service. The local review CLI and MCP tools run without inference. CI checks scoring, evidence integrity, bundle validation, and browser behavior before Pages deployment; the [offline dependency audit](.github/workflows/dependency-audit.yml) checks known Python package vulnerabilities. The separate local benchmark runtime has [documented upstream security advisories and constraints](SECURITY.md); use only manifest-verified or controlled PDFs. No public model, database or production agent is deployed.

[Reproduce the checks or contribute](CONTRIBUTING.md) · [Security and limitations](SECURITY.md)

## Quickstart: integrate with an AI agent or CI

The [local MCP server and regression CLI](integration/README.md) accept a bounded,
validated evidence snapshot, including the supplied Orchid-9 records or a compatible
local bundle. An agent can list failures, inspect source pages and trace events, compare
recorded runs, and obtain a deterministic review decision with record provenance.
No model calls, database, API keys, or hosted backend are required by the reviewer.

```bash
python3.12 -m venv .venv-evidence
.venv-evidence/bin/python -m pip install -r integration/requirements.txt
.venv-evidence/bin/python -m integration.report \
  --bundle integration/examples/minimal-bundle.json \
  --baseline retention-baseline --candidate retention-candidate
# Expected exit 2: review_observed_regression; inspect retention-check.
```

This tiny example is a hand-written test fixture, not a model measurement: both versions
retrieve page 1, but the candidate answers 14 days instead of the correct seven.
A manager or coding agent can review the wrong answer and its source without rerunning
a model. A [private local browser export](integration/README.md) opens a conforming bundle
with the same mobile-friendly evidence UI, without publishing its contents. The real Orchid-9 agent versus handoff comparison instead returns
`review_scope_mismatch` (different evaluation scope, not an equivalent release candidate).

Already use Ragas? A [native Ragas JSONL importer](integration/README.md#import-a-ragas-evaluation-dataset)
converts bounded, whole-page single-turn exact-output samples into local review
artifacts with no Ragas runtime or model calls. This is not semantic grading.

[Connect a local MCP client](integration/README.md#connect-a-local-ai-agent)
or add the optional [RAG evidence review skill](integration/skills/rag-evidence-review/SKILL.md).
The gate consumes producer-provided judgments, flags missing or regressing cases, and
does not semantically score answers or issue deployment authorization.

## Quickstart: inspect the evidence offline

```bash
# No model, database or API call required.
python3 experiments/orchid9/diagnosis/build_bundle.py --check
python3 experiments/orchid9/diagnosis/build_bundle.py --preflight Q08
# Render the browser workbench from the verified bundle.
python3 workbench/build.py --output /tmp/pageindex-workbench
python3 -m http.server 8001 --directory /tmp/pageindex-workbench
```

Open `http://127.0.0.1:8001/`. The versioned [evidence bundle](experiments/orchid9/diagnosis/evidence-v1.json) contains 58 observed records: 40 original standard attempts, eight oracle controls and ten post-hoc handoff attempts. Its [JSON schema](experiments/orchid9/diagnosis/schema-v1.json), source hashes, deterministic flags, exact responses and case judgments are reproducible without rerunning inference.

## Full research harness (separate larger-corpus goal)

The underlying evaluation harness is designed to test whether **vectorless, reasoning-based retrieval** actually
beats ordinary **vector RAG** on long professional documents — using the same documents, the same
chat model, and the same judge for both.

`PageIndex` replaces the vector index with a hierarchical tree index and lets an LLM reason its way
down it. The claim is that similarity is not relevance. This harness tests that claim rather than
assuming it.

## Run it yourself

The benchmark is a CLI; the demo is a local web page that runs both systems on
one question at a time and shows what each of them actually retrieved.

```bash
# 1. dependencies
uv venv --python 3.12 .venv && source .venv/bin/activate
uv pip install -e ".[dev,demo]"

# 2. corpus (34 documents, 108 MB, hash-verified against the manifest)
python -m corpus.fetch --docs
python -m corpus.questions          # derive the question sets

# 3. models — local, so a run costs nothing
ollama serve
ollama pull qwen3:8b                # answers the questions
ollama pull qwen3:1.7b              # builds the tree index (speed matters more here)
ollama pull nomic-embed-text        # embeddings for the vector baseline

# 4. the vector baseline needs a database
docker compose up -d                # pgvector on :5433

# 5a. interactive: pick a question, see both systems side by side
python -m app.make_demo_set --documents 3
python -m uvicorn app.server:app --port 8000     # open http://127.0.0.1:8000

# 5b. or run the benchmark and generate the results table
python -m bench.run --system pageindex_local  --set comparable_90
python -m bench.run --system pgvector_baseline --set comparable_90
python -m bench.report
```

The demo runs a **slice** (three of the 34 documents by default), because
indexing all 34 through a local model is measured in hours. The code path is
identical; only the corpus is smaller. The [runner resume contract](docs/resume-integrity.md)
binds checkpoints to ordered document-specific cases, input digests and effective
configuration. Compatible interrupted runs resume; changed or legacy checkpoints are
rejected before writing. Reports recompute metrics from recorded rows and label partial
runs. Use fresh index storage/database when indexing settings change; checkpoint validation
does not authenticate a persistent cache.

### What running it actually looks like

Question: *"Format the date mentioned on page 14 as YYYY-MM-DD."* — reference
answer `2021-02-08`, evidence on page 14. Three attempts against the
three-document demo slice, plus the baseline:

| | pgvector baseline | PageIndex (local), attempt 1 / 2 / 3 |
| --- | --- | --- |
| Found the evidence page | yes | **no** / yes / yes |
| Response | `2021-02-08` | empty / the text of page 14 / the text of page 14 |
| Latency | 16.3 s | 52.6 s / 53.5 s / 53.6 s |

The baseline answered correctly every time. PageIndex retrieved the right page in
two of three attempts and never produced a formatted answer — its local agent
loop terminates on a retrieval tool call instead of synthesising one. Both facts
are recorded rather than smoothed over: the page-content case is flagged
(`_shape: page_content`), and a silent empty response is **unscored, not
incorrect**, so a system that fails to answer reduces coverage instead of
deflating its accuracy.

**Three attempts is not a rate**, and one question is not a result. What this
demonstrates is that the harness runs, that it records failure honestly, and that
the comparison is worth making properly — not what the answer is. See
[`docs/FINDINGS.md`](docs/FINDINGS.md) for the full diagnosis, including why
documents are ingested under short names.

## The question this answers

The obvious baseline for a vectorless retrieval engine is vector RAG — chunk the document, embed
the chunks, cosine top-k, stuff the context. It is the thing almost everyone ships.

The upstream benchmark for PageIndex OSS measures PageIndex **against itself**: it varies the chat
model and reasoning effort, and reports accuracy and cost per model. That is a useful model-selection
study, but it does not tell you whether tree reasoning beats a pgvector index. Nothing in the
published numbers is a vector-RAG baseline.

This harness adds exactly that baseline, and holds everything else constant:

| | PageIndex (local) | pgvector baseline |
| --- | --- | --- |
| Retrieval | LLM reasoning over a document tree | chunk + embed + cosine top-k |
| Chat model | same | same |
| Judge | same | same |
| Documents | same 34 | same 34 |
| Questions | same set | same set |

The systems also differ in agent orchestration, prompting, tool interfaces and compute budgets.
Therefore, end-to-end accuracy differences cannot be attributed exclusively to retrieval.
The harness separately records evidence pages and answer correctness to help diagnose failure modes.

## What is mine, and what is not

This is not a fork of PageIndex, and it does not vendor anything. Attribution is in [`NOTICE`](NOTICE).

**Not mine:** the PageIndex engine (Vectify AI, MIT) is consumed as a dependency. The 34 documents
and the question annotations come from two Apache-2.0 upstream projects and are downloaded at setup
time. See [`THIRD_PARTY.md`](THIRD_PARTY.md).

**Mine:** the baseline, the harness, the metrics, the corpus pinning, and the findings.

## Question sets

Three sets are derived from Apache-2.0 annotations, so all of them are reproducible by anyone:

| Set | n | Rule | Comparable to published results? |
| --- | --- | --- | --- |
| `comparable_90` | 90 | questions over the 34 documents whose evidence is purely plain text | Yes — contains the curated 62 as a strict subset |
| `full_284` | 284 | every question attached to the 34 documents, all evidence sources | No — upstream excludes tables, figures and charts |
| `curated_62` | 62 | reference point only, **not redistributed** (its source grants no licence) | This is the published set |

The curated 62 was verified at derivation time to be **62 of 62 verbatim present** in the
Apache-2.0 derivation. Results on those 62 are therefore directly comparable to the published
figures, and the 222 further questions in `full_284` can be scored by the harness — which the comparison point
does not do.

## Results

**Bounded local case study (22 December 2026):** [When retrieved evidence does not become an answer](experiments/orchid9/README.md). Two version-pinned runs (40 end-to-end trials) plus eight oracle-page checks distinguish retrieval evidence, tool errors and final-answer quality. Includes the original synthetic fixture, raw responses, dependency snapshots and reproducible scoring. These results are diagnostic, not a general comparison of the architectures.

_Full 34-document benchmark: not yet scored._ The results table is generated by `bench.report` from `results/raw/`; the synthetic case study above is separate. Until a full-corpus run is committed, this section contains no placeholder figures.

To produce them:

```bash
uv venv --python 3.12 .venv && source .venv/bin/activate
uv pip install -e ".[dev]"

python -m corpus.fetch --docs          # 34 documents, 108 MB, hash-verified
python -m corpus.questions             # derive both question sets

python -m bench.run --system pageindex_local --set comparable_90
python -m bench.run --system pgvector_baseline --set comparable_90
python -m bench.report                 # writes results/SUMMARY.md
```

## Scope and limitations

Stated up front, because a benchmark that hides its boundaries is not worth reading:

- **34 documents, 90 questions in the comparable set.** With n=90 the 95% confidence interval on
  accuracy is roughly ±7 points. The harness reports a bootstrap CI next to every accuracy figure
  for that reason, and differences inside the interval are not claimed as wins.
- **Text-evidence questions only, for the comparable set.** `full_284` includes table, figure and
  chart evidence, which exercises the multimodal path; results there are reported separately and
  are not comparable to published numbers.
- **Documents are pre-verified to index successfully**, following the comparison point's practice.
  Documents that fail to ingest are excluded and reported as coverage, not scored as failures.
  `docs/FINDINGS.md` records which ones and why.
- **Cost figures for local models are zero by construction.** Cost only becomes informative when
  the same harness is pointed at a paid model; the price table is configurable.

## Layout

```
corpus/     fetch + verify documents; derive question sets from Apache-2.0 annotations
bench/      metrics, judge, adapters (pageindex_local, pgvector_baseline), runner, report
docs/       FINDINGS.md (results and failure modes), DECISIONS.md (why it is built this way)
tests/      scoring logic, tested without a database, a model, or a network
results/    aggregated summaries (raw per-question output is gitignored)
```

## Licence

MIT — see [`LICENSE`](LICENSE). Third-party attributions in [`NOTICE`](NOTICE) and
[`THIRD_PARTY.md`](THIRD_PARTY.md).
