# Synthetic RAG pilot — 22 December 2026

**Verdict:** the bounded run completed, but the tested PageIndex integration failed to produce final answers with the local 3B model. pgvector produced eight correct factual answers, one explicit abstention, and one ambiguous answer. This is diagnostic evidence, not a general comparison of the two systems.

## Results

All **20 scheduled trials** completed (10 questions × 2 systems). All questions and grading rules were frozen before execution. Eight were answerable and two were deliberately unanswerable.

| Metric | pgvector baseline | PageIndex local agent |
|---|---:|---:|
| Correct under strict rubric, all scheduled cases | 9/10 | 0/10 |
| Correct factual answers | 8/8 | 0/8 |
| Correct explicit abstentions | 1/2 | 0/2 |
| Textual final answers (including ambiguous 'None') | 10/10 | 0/10 |
| Ambiguous final answer | 1 | 0 |
| Raw tool output or tool error returned instead of answer | 0 | 7 |
| Agent turn cap exhausted | 0 | 3 |
| Gold page encountered in context or returned tool pages* | 8/8 | 4/8 |
| Median elapsed time, all attempted questions | 1.60 s | 11.52 s |
| Median elapsed time, final textual answers only | 1.60 s | N/A |
| Index preparation wall time (includes setup/imports) | 6.40 s | 15.50 s |

*Different evidence semantics: pgvector's retrieved contexts versus PageIndex's actually returned page-tool content. Not a like-for-like ranked retrieval metric. For eight pages with five top chunks, chance of encountering a single page is already high.

## Question-level judgments

Elapsed time is measured inside the answer call; startup excluded for completed invocations. PageIndex's Q05 adapter labeled its truncated tool envelope as an answer; manual grading corrects the classification without editing the raw output.

| ID | Frozen reference | pgvector output / verdict | PageIndex observed outcome | Gold page observed (pgvector / PageIndex) |
|---|---|---|---|---|
| Q01 | 3 retries | 3 — correct | Turn cap exhausted | Yes / Yes |
| Q02 | 7 minutes | 7 — correct | Tool NOT_FOUND | Yes / No |
| Q03 | Cedar-2 | Cedar-2 — correct | Tool summary/envelope, not answer | Yes / Yes |
| Q04 | 2.5% for 4 consecutive minutes | 2.5 percent for four consecutive minutes — correct | Tool NOT_FOUND | Yes / No |
| Q05 | 180 days | 180 days — correct | Truncated tool page dump, not answer | Yes / Yes |
| Q06 | Quality Reviewer | Quality Reviewer — correct | Tool NOT_FOUND | Yes / No |
| Q07 | 5 passages | 5 — correct | Turn cap exhausted | Yes / Yes |
| Q08 | NEEDS_REVIEW | NEEDS_REVIEW — correct | Tool NOT_FOUND | Yes / No |
| Q09 | Not stated | None — ambiguous; could mean no rotation, fails explicit abstention rule | Tool NOT_FOUND | N/A |
| Q10 | Not stated | No information provided about the street address of the Orchid-9 team's office. — correct abstention | Turn cap exhausted | N/A |

## Diagnosis

- The existing harness's PageIndex adapter invokes an old SDK API (`mode="local"`, legacy chat arguments). SDK 0.2.10 rejects that constructor; the pilot uses the documented local constructor and `chat_completions`, with local citations disabled. Existing unit tests passed 88/88 but did not prove real SDK integration.
- Five PageIndex trials ended with NOT_FOUND envelopes. Traces show the agent supplied a compound identifier such as `pi-.../doc1.pdf` rather than the stored filename `doc1.pdf`. On other trials, calls using the actual filename successfully returned pages. This supports a tool-argument/agent-handling failure in this configuration, not a claim that the document was absent.
- Four factual cases encountered the correct page but still failed to produce an answer. Retrieval success and usable final answers are distinct. Three trials hit the fixed four-turn cap. Two returned raw tool content rather than synthesizing an answer.
- The pgvector output "None" is ambiguous on the key-rotation question: it could assert no rotation rather than say that the document does not specify it. It is not marked correct. No result or guard was changed after observing it.

## Conditions and limits

- Source baseline: `SyedTashfin/pageindex-rag-bench` commit `0c5defbddb418f3896d0e86e8107528d3defd167`. Existing source unchanged, disposable clone.
- Mac, macOS 27.2.1; Python 3.12.12; PageIndex 0.2.10; LiteLLM 1.97.0; PostgreSQL 14.20 and locally installed pgvector 0.8.0. Full Python dependency freeze included.
- Same local Ollama chat model `qwen2.5:3b-instruct`, temperature zero; no paid or external inference. Baseline uses `nomic-embed-text`, top-5 cosine chunks, 1,200 characters/200 overlap and eight extracted chunks. PageIndex builds a flash index using the same Qwen model. Baseline one generation call; PageIndex up to four turns (both 160 token per-call limit), 35s backend timeouts (pilot layer no retries), outer 55s/question and 540s aggregate. Different prompting, generation budgets and retrieval mechanisms; not a controlled isolated retrieval comparison.
- One original synthetic eight-page playbook, easily answerable factual lookups, no company/customer data. This is a smoke test, n=10 only, no statistical or real-world generalization. A larger model or different budgets may change both results. No comparative claim of model/framework superiority or production readiness.
- Frozen fixture hashes:
  - Questions SHA256: `19b5e952ef6e4d7d80113abe39dbbffc2579cd5419e1c4ba5b65aab62396a6a2`
  - PDF SHA256: `10a72dd140f2b10d77891352d38d790bbe63b5972bc7ed522e44d088088d711b`
- The local dedicated PostgreSQL process was shut down after the run. No existing database modified. No public commit, PR, issue, release or CV edits.

## Reproduce / continue

The pilot directory includes the frozen protocol, questions, PDF, fixture generator, actual integration driver, run scheduler, per-trial responses, tool traces and logs. Copy the pilot directory into a fresh clone at the commit above; install dependencies in an isolated Python 3.12.12 virtual environment from the frozen requirements, then install the repository itself with `--no-deps`. Use a new private PostgreSQL instance, pre-create its database and vector extension, and supply its DSN via `PGVECTOR_DSN`. Never use a production DB. Local Ollama must already serve the two specified models on loopback. Run `python pilot/run_pilot.py` from the clone using a clean pilot output directory and clean PageIndex storage (keep original results intact; the runner deliberately skips existing output files). The pilot driver rejects unexpected model routes and inference endpoints. No external API key required.

Next technically meaningful step: test the actual PageIndex integration with a stronger locally installed tool-capable model, and verify exact document identifiers and current SDK semantics separately before any larger experiment. Keep this failure as a baseline, report the changed model/budget transparently, and extend to a representative frozen dataset only once both systems generate usable answers. Do not publish a claimed winner or promote the 90% result as broad RAG accuracy. The CV-worthy evidence is designing and executing a reproducible comparative evaluation, identifying tool-use failure modes, and separating retrieval, answer quality and abstention.
