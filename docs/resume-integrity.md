# Resume integrity for the local benchmark

An interrupted run used to resume by question text alone. Two documents can
contain the same question, and a user can restart with a different judge,
question set or limit. The old runner could then skip a different document's
question and label an earlier observation with the new run configuration.

The runner now accepts only compatible checkpoints. The 58 recorded Orchid-9
observations are a separate historical experiment; this change does not rewrite
or rescore them.

## Run and resume

After obtaining and verifying the pinned corpus and deriving the annotations:

```bash
python -m bench.run --system pgvector_baseline --set comparable_90 \
  --limit 10 --out results/raw/baseline-pilot.json

# Repeat precisely the same command after interruption.
python -m bench.run --system pgvector_baseline --set comparable_90 \
  --limit 10 --out results/raw/baseline-pilot.json
```

With a compatible partial checkpoint, only the unrecorded suffix of the ordered
case set is executed. Failed or unscored observations are still recorded attempts
and are not silently retried by resume. A complete checkpoint is not rewritten or
reprepared unless the user explicitly requests `--prepare-only` for ingestion.

Changing the judge, model, selected cases, `--limit`, `--no-judge`, input bytes
or fingerprinted implementation/settings requires a new output filename. For
example, after a ten-case pilot, use `--out results/raw/baseline-full.json` for a
different limit. **Do not concatenate or overwrite the earlier observations.**

If the runner reports a legacy, malformed or incompatible checkpoint, it stops
before adapter preparation or output writes. Keep the existing file as historical
evidence and choose a new `--out`; there is no automatic conversion because
the old format did not record enough provenance to establish compatibility.

## What version 1 records

The SHA-256 fingerprint is the hash of a canonical JSON object containing its
version and specification. It covers:

- The system, set, positive explicit limit (or no limit), and grading mode.
- Every public effective adapter setting as a digest of its canonical JSON.
  Only known non-secret scalar configuration fields appear in the display header;
  connection credentials and unknown fields are not copied into it.
- Effective judge model, temperature, timeout and retry count.
- Selected endpoint environment settings as digests, not raw URLs.
- The exact annotation-file and corpus-manifest bytes. Each selected document is
  read and hashed before preparation, with both bytes and SHA-256 checked against
  the pinned manifest.
- The ordered selected cases. Each case ID hashes the full annotation and its
  zero-based position. The document identifier is part of that annotation, so
  identical question strings in different documents do not collide. Repeated
  identical rows at different positions also remain distinct.
- The local runner, selected adapter, adapter helpers, metrics, judge and preload
  source hashes, relevant installed package versions, and Python version.

The fingerprint is deliberately conservative: even formatting changes to the
annotation file or a change elsewhere in the pinned manifest can require a new
run. The normal `QuestionResult` fields remain unchanged; each checkpoint result
corresponds to the case ID at the same position in the fingerprint. The loader
validates that all rows are an ordered prefix of the expected cases and match
the recorded document, question, reference and evidence pages, with consistent
system/set header, typed observations and any completed summary.

Each checkpoint is serialized to a temporary file in the same directory, flushed,
synced, and atomically replaced. Failed serialization or replacement leaves the
previous file intact. Use one writer per output path and keep input files
unchanged during execution.

## What this does not verify

**A matching checkpoint fingerprint is not a cache validity proof.** Existing
PageIndex and pgvector adapters keep persistent indices/chunks; the runner does
not inspect or invalidate their internal state. When document bytes, index model,
embedding model, chunking or other indexing settings change, use a fresh,
isolated storage namespace or database as well as a fresh output file. For
PageIndex, configure a new `PAGEINDEX_STORAGE` path. For pgvector, use a new
dedicated database via `PGVECTOR_DSN`. Never delete or silently reuse a shared
index whose provenance is unknown.

Package versions and model identifiers are not immutable provider weight
digests. The fingerprint cannot detect a provider changing a mutable model alias,
a database modified outside the runner, or a cache changed in another process.
Those remain separate reproducibility responsibilities. This is a local resume
guard, not a signed attestation or a guarantee of inference determinism.

## Reports

The report command reads the nested checkpoint envelope and recomputes figures
from the actual recorded observations. A partial checkpoint is labeled by
recorded/intended count; missing final summaries do not imply zero accuracy.
Legacy runs are labeled unverified. Fingerprint presence is not a historical
revalidation. The report's comparison-scope digest includes the recorded case
prefix, pinned source identity, judge, and recorded chat/reasoning settings, so
a partial run and a full run cannot silently appear to share measured scope.
Only descriptive metrics are displayed; matching scope is necessary, not proof
of comparable model weights, caches or timing. Connection settings and unknown
configuration fields are not dumped into Markdown reports.

```bash
python -m bench.report   # reads results/raw/*.json; writes results/SUMMARY.md
```
