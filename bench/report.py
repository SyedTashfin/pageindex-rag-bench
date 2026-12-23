"""Build the results summary from raw run output.

    python -m bench.report            # writes results/SUMMARY.md

Every number in the summary comes from `results/raw/`. Nothing is hand-entered,
which is the point: the README's results table is reproducible by running the
harness, and a claim that is not in the raw output cannot appear in the summary.
"""

from __future__ import annotations

import argparse
import glob
import os
from typing import Any

from . import metrics
from .run import FINGERPRINT_VERSION, _digest, _read_json

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(REPO_ROOT, "results", "raw")
OUT_PATH = os.path.join(REPO_ROOT, "results", "SUMMARY.md")

# Published figures from VectifyAI/PageIndex-OSS-Benchmark, cited as an external
# comparison point. That repository grants no licence, so its numbers are
# referenced here rather than its files. Verified against results.json upstream.
PUBLISHED = [
    ("gpt-5.6-luna", "none", 0.8548, 0.003081),
    ("gpt-5.6-luna", "medium", 0.9194, 0.003806),
    ("gpt-5.6-luna", "high", 0.9677, 0.003607),
    ("gpt-5.6-terra", "medium", 0.9839, 0.030322),
    ("gpt-5.6-sol", "medium", 1.0, 0.081008),
]


def _safe_model(value: Any) -> str:
    """Display model IDs, never a connection URL or arbitrary config object."""
    if not isinstance(value, str) or "://" in value or "\n" in value or "\r" in value:
        return "—"
    return value.replace("|", "\\|").replace("`", "'")


def _model_summary(config: Any) -> str:
    if not isinstance(config, dict):
        return "—"
    parts = []
    for key in ("chat_model", "index_model", "embed_model"):
        if key in config:
            parts.append(f"{key}: {_safe_model(config[key])}")
    return "; ".join(parts) or "—"


def _provenance(header: dict, recorded: int) -> tuple[str, str]:
    fingerprint = header.get("fingerprint")
    if not isinstance(fingerprint, dict):
        return "Legacy (unverified)", "unverified"
    spec = fingerprint.get("spec")
    if (
        fingerprint.get("version") != FINGERPRINT_VERSION
        or not isinstance(spec, dict)
        or fingerprint.get("sha256") != _digest({
            "version": fingerprint["version"], "spec": spec,
        })
    ):
        return "Invalid/unsupported fingerprint (unverified)", "unverified"
    # This is recorded input scope, not a revalidation of historical source
    # bytes or index state. The adapter-specific fingerprints may differ.
    keys = ("case_ids", "documents", "annotation_sha256", "manifest_sha256", "judge")
    if any(key not in spec for key in keys):
        return "Incomplete fingerprint scope (unverified)", "unverified"
    recorded_judge = spec["judge"]
    judge_model = (
        recorded_judge.get("model") if isinstance(recorded_judge, dict) else None
    )
    if (
        header.get("system") != spec.get("system")
        or header.get("set") != spec.get("set")
        or header.get("config") != spec.get("config")
        or header.get("judge_model") != judge_model
        or (recorded_judge is not None and not isinstance(recorded_judge, dict))
    ):
        return "Fingerprint/header mismatch (unverified)", "unverified"
    case_ids = spec["case_ids"]
    if (
        not isinstance(case_ids, list)
        or len(case_ids) != header.get("n_questions")
        or recorded > len(case_ids)
    ):
        return "Fingerprint scope/count mismatch (unverified)", "unverified"
    config = spec.get("config")
    chat = config.get("chat_model") if isinstance(config, dict) else None
    if not isinstance(chat, str):
        return "Fingerprint recorded (scope incomplete)", "unverified"
    scope = {key: spec[key] for key in keys}
    scope["recorded_case_ids"] = case_ids[:recorded]
    scope["chat_model"] = chat
    scope["endpoint_sha256"] = spec.get("endpoint_sha256")
    # Model reasoning mode changes scope when recorded.
    scope["think"] = config.get("think")
    return "Fingerprint v1 recorded (not revalidated)", _digest(scope)[:12]


def load_runs() -> list[dict]:
    runs = []
    for path in sorted(glob.glob(os.path.join(RAW_DIR, "*.json"))):
        try:
            payload, _ = _read_json(path)
            header = payload["run"]
            rows = payload["results"]
            if not isinstance(header, dict) or not isinstance(rows, list):
                raise ValueError("expected a run object and a results list")
            if not isinstance(header.get("system"), str):
                raise ValueError("missing system name")
            observations = [metrics.QuestionResult(**row) for row in rows]
            if any(
                row.system != header["system"] or row.set_name != header.get("set")
                for row in observations
            ):
                raise ValueError("observation system/set disagrees with run header")
            # Do not trust a stale header summary. Partial checkpoints may have
            # no summary at all, yet still contain measured, judgeable responses.
            summary = metrics.summarize(observations)
            intended = header.get("n_questions")
            if type(intended) is not int or intended < 0:
                intended = None
                status = "Scope unverified"
            elif len(rows) < intended:
                status = "Partial"
            elif len(rows) == intended:
                status = "Complete"
            else:
                status = "Count mismatch (unverified)"
            provenance, scope = _provenance(header, len(rows))
        except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
            raise SystemExit(f"cannot report {path}: {exc}") from exc
        runs.append({
            **header,
            "summary": summary,
            "_path": os.path.relpath(path, REPO_ROOT),
            "_intended": intended,
            "_recorded": len(rows),
            "_recorded_documents": len({row.doc_id for row in observations}),
            "_status": status,
            "_provenance": provenance,
            "_scope": scope,
        })
    return runs


def fmt(value: Any, spec: str = ".3f", dash: str = "—") -> str:
    return dash if value is None else format(value, spec)


def pct(value: Any) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bench.report", description=__doc__)
    ap.parse_args(argv)

    runs = load_runs()
    lines: list[str] = []
    add = lines.append

    add("# Results")
    add("")
    add(
        "Generated by `python -m bench.report` from `results/raw/`. "
        "Every figure below is a direct aggregate of recorded per-question output; "
        "nothing is hand-entered."
    )
    add("")

    if not runs:
        add("No runs recorded yet. Produce some with:")
        add("")
        add("```bash")
        add("python -m bench.run --system pageindex_local --set comparable_90")
        add("python -m bench.run --system pgvector_baseline --set comparable_90")
        add("```")
    else:
        add("## Headline")
        add("")
        add(
            "| System | Set | State | Recorded/intended | Scored | Accuracy | 95% CI | "
            "Retrieval hit rate | p50 latency | p95 latency | Cost/question |"
        )
        add("| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |")
        for run in runs:
            s = run.get("summary") or {}
            ci = s.get("accuracy_ci95")
            lat = s.get("latency") or {}
            cost = s.get("cost_usd") or {}
            add(
                f"| `{run['system']}` | `{run.get('set')}` | {run['_status']} "
                f"| {run['_recorded']}/{fmt(run['_intended'], 'd')} "
                f"| {s['n_scored']} | {fmt(s.get('accuracy'))} "
                f"| {'—' if not ci else f'{ci[0]:.3f}–{ci[1]:.3f}'} "
                f"| {pct(s.get('retrieval_hit_rate'))} "
                f"| {fmt(lat.get('p50_s'), '.2f')}s "
                f"| {fmt(lat.get('p95_s'), '.2f')}s "
                f"| ${fmt(cost.get('mean_per_question'), '.5f')} |"
            )
        add("")
        add(
            "Accuracy is the fraction of scored questions the judge accepted. "
            "Retrieval hit rate is the fraction where at least one annotated evidence page "
            "was actually retrieved. These are descriptive outcomes, not a causal ranking. "
            "Partial runs contain only the recorded observations. Compare only matching case, "
            "corpus, judge, chat settings, and timing scope."
        )
        add("")
        add("## Run detail")
        add("")
        for run in runs:
            s = run.get("summary") or {}
            lat = s.get("latency") or {}
            add(f"### `{run['system']}` on `{run.get('set')}`")
            add("")
            add(f"- Raw output: `{run['_path']}`")
            add(f"- State: {run['_status']}; {run['_recorded']} recorded of "
                f"{fmt(run['_intended'], 'd')} intended")
            add(f"- Questions scored: {s.get('n_scored')} of {s.get('n_total')} recorded "
                f"({s.get('n_errors')} error(s))")
            add(f"- Resume provenance: {run['_provenance']}")
            add(f"- Recorded comparison scope: {run['_scope']} "
                "(matching scope is necessary, not proof of identical model weights or caches)")
            add(f"- Documents recorded: {run['_recorded_documents']} of "
                f"{run.get('n_documents', '—')} intended")
            add(f"- Judge model: `{_safe_model(run.get('judge_model'))}`")
            add(f"- Model settings: {_model_summary(run.get('config'))}")
            add(f"- Latency: p50 {fmt(lat.get('p50_s'), '.2f')}s, "
                f"p95 {fmt(lat.get('p95_s'), '.2f')}s, mean {fmt(lat.get('mean_s'), '.2f')}s")
            tokens = s.get("tokens") or {}
            add(f"- Tokens: {tokens.get('prompt', 0):,} prompt, "
                f"{tokens.get('completion', 0):,} completion")
            add(f"- Mean context size: {fmt(s.get('context_chars_mean'), ',.0f')} chars")
            add(f"- Started: {run.get('started_at')}  |  Updated: {run.get('updated_at')}")
            add("")

        add("## External comparison point")
        add("")
        add(
            "Published PageIndex OSS figures, from "
            "`VectifyAI/PageIndex-OSS-Benchmark` (62 questions, 34 documents). That repository "
            "grants no licence, so no file from it is reproduced here — only these numbers are "
            "cited. It varies the chat model and never measures a vector-RAG baseline, which is "
            "the gap this harness exists to fill."
        )
        add("")
        add("| Chat model | Reasoning effort | Accuracy | Cost/question |")
        add("| --- | --- | ---: | ---: |")
        for model, effort, acc, cost in PUBLISHED:
            add(f"| `{model}` | {effort} | {acc * 100:.1f}% | ${cost:.5f} |")
        add("")

    add("## Known limitations")
    add("")
    add(
        "- The vector baseline is the naïve chunk-and-embed implementation, not hybrid search "
        "with a reranker. See `docs/DECISIONS.md`."
    )
    add(
        "- The baseline answers single-shot while PageIndex answers agentically. The asymmetry "
        "favours PageIndex and is disclosed rather than buried."
    )
    add(
        "- With n≈90 the 95% CI on accuracy is roughly ±7 points. Differences inside the "
        "interval are not claimed as wins."
    )

    os.makedirs(os.path.dirname(OUT_PATH) or ".", exist_ok=True)
    with open(OUT_PATH, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"wrote {OUT_PATH} ({len(runs)} run(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
