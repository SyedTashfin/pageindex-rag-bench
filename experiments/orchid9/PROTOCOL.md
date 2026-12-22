# Bounded synthetic RAG comparison, protocol frozen before result collection

- Repository baseline: 0c5defbddb418f3896d0e86e8107528d3defd167.
- Corpus: generated eight-page fictional Orchid-9 playbook, one document; ten frozen cases (eight factual, two deliberately unanswerable).
- Both systems are tested against the same PDF/questions, with the same local chat model (qwen2.5:3b-instruct), no external inference. PageIndex indexing model the same; pgvector embedding model nomic-embed-text, top-k 5.
- No retries or result-driven question changes; separate indexing time, per-question elapsed time and technical failures. Persist each result immediately. Use only a bounded indexing/answer wall time. Timeouts count as technical failures, not answers.
- Correctness over all scheduled cases: an answerable case must state the reference fact without contradictory additions. Unanswerable cases require explicit abstention. Raw tool envelopes, empty results and technical errors never count as correct final answers. Case-insensitive/numeric representation equivalence permitted; preserve judged reasons.
- Report evidence-page hit among all eight answerable questions; PageIndex reported citation/tool pages and pgvector retrieved context pages differ in semantics, so report as reported provenance rather than an equivalent raw retrieval metric. Explicitly separate answer coverage, abstentions, wrong answers, tool-only and errors. Non-applicable provenance is not a pass.
- Report measured elapsed time across successful final answers and separately across all attempted cases. With n=10 descriptive only: not a real-world benchmark, no claim of general superiority. No third-party corpus text or private data.
- Preserve the original benchmark repository; no external publishing until reviewed and approved.
