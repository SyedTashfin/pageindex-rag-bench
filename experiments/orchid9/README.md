# When retrieved evidence does not become an answer

**A local RAG integration case study, 22 December 2026.** This is a bounded diagnostic experiment, not a peer-reviewed paper, a general retrieval benchmark or a claim that one architecture is superior. It extends the existing [small-model failure notes](../../docs/FINDINGS.md) with a frozen synthetic fixture, version-sensitive measurements, raw tool traces and an oracle-page positive control.

## The question

If an LLM agent cannot turn retrieved pages into a final answer, is that necessarily a retrieval failure? A useful evaluation must separate document access, evidence retrieval, answer delivery, correctness and abstention. This matters when an agentic document-QA pipeline is deployed with small local models.

## Reproducible measurements

Two end-to-end systems answered the same ten questions over one original eight-page fictional operations playbook (eight answerable; two intentionally unanswerable). All 20 scheduled trials in each package stack completed. The old-stack trial was followed by a frozen version replication on the latest PageIndex SDK available on the date of study. A separate eight-case positive control then provided the gold page to the same model. **48 total trials**, no paid model calls.

| Metric | pgvector, old stack | PageIndex 0.2.10 | pgvector, newer stack | PageIndex 0.8.13 | Oracle-page control |
|---|---:|---:|---:|---:|---:|
| Correct, strict rubric | 9/10 | 0/10 | 9/10 | 1/10 | 8/8 |
| Correct factual answers | 8/8 | 0/8 | 8/8 | 1/8 | 8/8 |
| Explicit abstentions | 1/2 | 0/2 | 1/2 | 0/2 | N/A |
| Substantive final outputs* | 10/10 | 0/10 | 10/10 | 2/10 | 8/8 |
| Gold page encountered** | 8/8 | 4/8 | 8/8 | 6/8 | 8/8 (given) |
| Median elapsed, all attempted questions | 1.60 s | 11.52 s | 1.79 s | 10.17 s | 0.45 s |

*Includes ambiguous or incorrect textual answers; excludes raw tool payloads and empty envelopes. **PageIndex returned tool pages and pgvector retrieved context pages are not equivalent ranked-retrieval measurements. Oracle-page access was given, not discovered.

Both systems used `qwen2.5:3b-instruct` (Ollama ID prefix `357c53fb659c`), temperature zero, 160 tokens per generation call. pgvector used `nomic-embed-text` (ID prefix `0a109f422b47`), five retrieved chunks from eight, 1,200 characters/200 overlap. PageIndex used Flash indexing with the same Qwen model and a fixed four-turn cap. Prompting, retrieval mechanisms and compute budgets differed by design; the observations concern the entire configuration, not the isolated retrieval algorithm.

| Actual trace observation | PageIndex 0.2.10 | PageIndex 0.8.13 |
|---|---:|---:|
| Tool calls | 31 | 31 |
| Incorrect document-name arguments / argument-bearing calls | 9/27 | 0/31 |
| Tool-level errors | 9 | 1 |
| Cases exhausting four turns | 3 | 5 |
| Cases returning raw tool content/error envelope | 7 | 2 |
| Empty JSON object instead of answer | 0 | 1 |

The original repository already describes filename/tool-output issues. The addition here is a repeatable, strictly scored comparison across versions and an explicit positive control. In the new stack, every name argument used the registered filename `doc1.pdf`; however, only one of ten answers cleared the strict rubric. Five cases exhausted the turn budget. One returned an empty object, two returned tool envelopes, and one guessed a wrong status identifier without retrieving evidence.

Providing the *known* evidence page through the same current SDK's real page tool and using one grounded completion yielded all eight factual answers. This shows that, for these particular questions, the document tool and model **can** produce evidence and correct answers when orchestration is removed. It does not show that an agent can discover the correct page or handle arbitrary documents. The improved version changed PageIndex and a required dependency (LiteLLM); the measurements do not establish which individual implementation change caused the difference.

### Why these details matter

- A page hit is not a correct answer; four old-stack and six newer-stack questions retrieved the relevant page, but the end-to-end agent returned zero and one correct factual answers, respectively.
- Tool errors, tool envelopes and exhaustion are distinct outcomes; neither should be evaluated as ordinary model mistakes or quietly excluded.
- "None" on an unanswerable key-rotation question fails the explicit-abstention rule; it could assert no rotation rather than say the evidence is absent.
- The oracle control separates page access/answer generation from autonomous orchestration. It is not a third competing retriever.

## Post-hoc retrieved-page handoff, 23 December 2026

The 48 historical observations above remain unchanged. A separately predeclared ten-case intervention passed only the newer agent's actual successful returned page text to the original grounded prompt, retaining first-encounter order and deduplicating repeated pages. It used the exact installed Qwen 3B model digest, native local Ollama chat, temperature 0, 160-token cap and one call per question; no new retrieval, gold page lookup, retries or paid inference. The call interface and context format differ from the original autonomous agent.

| Configuration | Strict correct | Factual correct | Explicit abstention | Gold-page provenance |
|---|---:|---:|---:|---|
| Newer historical agent | 1/10 | 1/8 | 0/2 | 6/8 encountered |
| Retrieved-page handoff | 6/10 | 6/8 | 0/2 | Same 6/8 inherited, not newly retrieved |
| Oracle control | 8/8 | 8/8 | N/A | 8/8 supplied |
| Newer pgvector baseline | 9/10 | 8/8 | 1/2 | 8/8 context pages |

All six factual cases where the agent had already returned the annotated page were answered correctly by the post-hoc step. Q03 lacked its gold page and answered incorrectly; Q08 had no returned pages yet guessed `Rejected` (incorrect). Q09 and Q10 both answered `None`, which is ambiguous under the original strict abstention rubric. The later offline empty-context preflight would block Q08 generation; it was **not part of** the measured intervention, and the score is still 6/10. It does not evaluate whether nonempty context is relevant.

See the [predeclared protocol](diagnosis/HANDOFF_PROTOCOL.md), [raw run and case judgments](diagnosis/handoff-run/), and [failure diagnosis workbench](diagnosis/README.md). These observations support testing a simpler handoff path on this fixture, not proof of a single failure cause or a general improvement claim. No result was regenerated or rewritten.

## Inspect the evidence

- [Frozen questions](questions.json), [synthetic PDF](documents/orchid-playbook.pdf), and [initial protocol](PROTOCOL.md).
- [Version replication protocol](FOLLOWUP_PROTOCOL.md) and [oracle-control protocol](GOLD_CONTROL_PROTOCOL.md).
- [Historical raw records and adjudication](runs/pageindex-0.2.10/) and [new-stack raw records, adjudication and oracle traces](runs/pageindex-0.8.13/).
- [Historical report](runs/pageindex-0.2.10/report.md).
- Run `python experiments/orchid9/summarize.py` from the repository root to regenerate the counts and medians from preserved raw JSON and explicit case-level judgments. It checks every scheduled question has a judgment and matching raw record. Judgments were manually reviewed against the predeclared rubric, not assigned by an LLM-as-judge score. The original captured driver source is in commit `64179f4`; the current source was formatted to pass repository lint after the runs, without changing settings, questions or results. CI checks the frozen fixture hashes and regenerates the summary.

## Reproduce

Original harness base commit: `0c5defbddb418f3896d0e86e8107528d3defd167`. Run on an isolated local machine, Python 3.12.12, PostgreSQL 14 with pgvector 0.8.0, Ollama serving the two models above at `127.0.0.1:11434`. The two dependency snapshots specify PageIndex 0.2.10 / LiteLLM 1.97.0 and PageIndex 0.8.13 / LiteLLM 1.109.0. The official SDK docs describe [local agent chat](https://pageindex.ai/docs/sdk/chat); newer-package availability was checked against [PyPI](https://pypi.org/project/pageindex/0.8.13/). The same pilot runner uses the SDK's local constructor and chat completions API rather than editing the main benchmark adapter.

From the repo root, for each version separately:

```bash
VERSION=pageindex-0.8.13 # repeat with pageindex-0.2.10
uv venv --python 3.12.12 ".venv-$VERSION"
PY="$PWD/.venv-$VERSION/bin/python"
uv pip install --python "$PY" -r "experiments/orchid9/runs/$VERSION/requirements.txt"
uv pip install --python "$PY" --no-deps -e .
WORK=$(mktemp -d)
cp experiments/orchid9/{questions.json,run_one.py,run_pilot.py,gold_control.py} "$WORK/"
cp -R experiments/orchid9/documents "$WORK/"
mkdir "$WORK/output" "$WORK/home"
# Set PGVECTOR_DSN to an empty dedicated local PostgreSQL database.
# CREATE EXTENSION vector; must run there before the pilot.
# Do not point this experiment at an existing or production database.
env -i HOME="$WORK/home" PATH="$PATH" \
  PGVECTOR_DSN="$PGVECTOR_DSN" OLLAMA_HOST=http://127.0.0.1:11434 \
  LITELLM_LOCAL_MODEL_COST_MAP=True LITELLM_TELEMETRY=False \
  OTEL_SDK_DISABLED=true OPENAI_AGENTS_DISABLE_TRACING=1 \
  "$PY" "$WORK/run_pilot.py"
# On the 0.8.13 stack only, after the main run:
env -i HOME="$WORK/home" PATH="$PATH" OLLAMA_HOST=http://127.0.0.1:11434 \
  LITELLM_LOCAL_MODEL_COST_MAP=True LITELLM_TELEMETRY=False \
  OTEL_SDK_DISABLED=true OPENAI_AGENTS_DISABLE_TRACING=1 \
  "$PY" "$WORK/gold_control.py"
```

The measured runs used a fresh private PostgreSQL Unix socket and dedicated local PageIndex store per stack, with the PostgreSQL instance stopped afterward. Index preparation took 6.40 / 15.50 seconds (pgvector/PageIndex old stack) and 6.69 / 6.41 seconds on the newer stack, including preparation/import overhead. Answer trials used alternating order, 55-second outer time limit, 540-second aggregate budget, no pilot-layer retries. The gold control used a 180-second aggregate budget. Reported latencies are descriptive; no warmup or statistical timing design. Existing harness unit tests passed 88/88 on each dependency stack; this does not establish integration correctness. Keep the **included frozen PDF** rather than regenerating its bytes. The two fixture hashes are listed in the [historical report](runs/pageindex-0.2.10/report.md).

## Limits and next step

One tiny synthetic document, easy questions, one model, one local host, one run per version. The four-turn cap is restrictive; a larger tool-capable model or different budgets could yield different results. The 34-document real-world corpus and 90/284 question sets **remain unscored** by this experiment. No external generalization, no statistical significance or universal performance ranking is implied. A larger corpus study with a stronger model, fixed operational limits, explicit coverage of unanswerable questions and paired per-question scoring is needed before making comparative research claims.
