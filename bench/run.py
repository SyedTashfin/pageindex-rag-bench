"""Run one system over one question set.

    python -m bench.run --system pgvector_baseline --set comparable_90
    python -m bench.run --system pageindex_local --set comparable_90 --limit 10

Writes `results/raw/<system>__<set>.json`, which contains the run configuration
alongside every per-question observation. Runs are resumable: questions already
answered in a compatible checkpoint are skipped. A versioned fingerprint
protects the case set, corpus bytes, configuration, and harness implementation.
Use a new --out when any of those change.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.metadata
import json
import math
import os
import sys
import tempfile
import traceback
from dataclasses import fields
from pathlib import Path

from . import metrics
from .adapters.base import System
from .judge import Judge, default_judge
from .preload import preload_litellm

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANNOTATIONS_DIR = os.path.join(REPO_ROOT, "corpus", "annotations")
DOCUMENTS_DIR = os.path.join(REPO_ROOT, "corpus", "documents")
RAW_DIR = os.path.join(REPO_ROOT, "results", "raw")
MANIFEST_PATH = os.path.join(REPO_ROOT, "corpus", "manifest.json")
FINGERPRINT_VERSION = 1
HARNESS_VERSION = "0.1.0"
RESULT_FIELDS = {field.name for field in fields(metrics.QuestionResult)}

# A question set is either derived from Apache-2.0 annotations (committed as a
# fetch step) or the reference set, which is never redistributed and must be
# supplied locally.
DERIVED_SETS = ("comparable_90", "full_284")
REFERENCE_SETS = ("curated_62",)


def build_system(name: str) -> System:
    if name == "pageindex_local":
        from .adapters.pageindex_local import PageIndexLocal

        return PageIndexLocal()
    if name == "pgvector_baseline":
        from .adapters.pgvector_baseline import PgvectorBaseline

        return PgvectorBaseline()
    raise SystemExit(f"unknown system: {name}")


class IntegrityError(ValueError):
    """The requested run or existing checkpoint cannot be verified."""


def _unique_pairs(pairs: list[tuple]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise IntegrityError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def _invalid_constant(value: str):
    raise IntegrityError(f"non-finite JSON value {value}")


def _finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise IntegrityError(f"non-finite JSON value {value}")
    return parsed


def _read_json(path: str) -> tuple[object, str]:
    try:
        raw = Path(path).read_bytes()
        value = json.loads(
            raw, object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant,
            parse_float=_finite_float,
        )
    except (OSError, ValueError) as exc:
        raise IntegrityError(f"cannot read {path}: {exc}") from exc
    return value, hashlib.sha256(raw).hexdigest()


def _canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def load_questions(set_name: str) -> tuple[list[dict], str]:
    if set_name in DERIVED_SETS:
        path = os.path.join(ANNOTATIONS_DIR, f"{set_name}.json")
    elif set_name in REFERENCE_SETS:
        path = os.path.join(ANNOTATIONS_DIR, "curated_reference.json")
    else:
        raise SystemExit(f"unknown set: {set_name}")

    if not os.path.exists(path):
        raise SystemExit(
            f"{path} not found.\n"
            "For derived sets run:  python -m corpus.questions\n"
            "For curated_62, place a local copy at corpus/annotations/curated_reference.json. "
            "That set is deliberately not redistributed — its source grants no licence "
            "(see THIRD_PARTY.md)."
        )
    rows, digest = _read_json(path)
    if not isinstance(rows, list) or not rows:
        raise IntegrityError("question source must contain a nonempty JSON list")
    return rows, digest


def selected_cases(rows: list[dict], limit: int | None) -> list[dict]:
    cases = []
    for position, row in enumerate(rows[:limit]):
        if not isinstance(row, dict):
            raise IntegrityError(f"question {position + 1} is not an object")
        doc_id, question = row.get("doc_id"), row.get("question")
        if (
            not isinstance(doc_id, str)
            or not doc_id
            or doc_id in {".", ".."}
            or "/" in doc_id
            or "\\" in doc_id
            or not isinstance(question, str)
            or not question.strip()
        ):
            raise IntegrityError(f"question {position + 1} lacks a valid document ID or question")
        try:
            # Hash the complete annotation row and its ordinal, not merely the
            # question text. Even identical rows at different positions are distinct.
            case_id = _digest({"position": position, "annotation": row})
            pages = metrics.parse_pages(row.get("evidence_pages"))
        except (ValueError, TypeError, OverflowError) as exc:
            raise IntegrityError(f"question {position + 1} has invalid annotation data") from exc
        cases.append({
            "case_id": case_id,
            "doc_id": doc_id,
            "question": question,
            "reference": str(row.get("answer", "")),
            "evidence_pages": pages,
        })
    return cases


def document_digests(doc_ids: list[str]) -> tuple[list[dict], str]:
    manifest, manifest_digest = _read_json(MANIFEST_PATH)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("documents"), list):
        raise IntegrityError("invalid corpus manifest")
    entries = {}
    for entry in manifest["documents"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("doc_id"), str):
            raise IntegrityError("invalid document entry in corpus manifest")
        if entry["doc_id"] in entries:
            raise IntegrityError("duplicate document ID in corpus manifest")
        entries[entry["doc_id"]] = entry
    documents = []
    for doc_id in doc_ids:
        entry = entries.get(doc_id)
        if entry is None:
            raise IntegrityError(f"{doc_id} is not pinned in the corpus manifest")
        path = Path(DOCUMENTS_DIR) / doc_id
        digest = hashlib.sha256()
        size = 0
        try:
            with path.open("rb") as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    size += len(block)
                    digest.update(block)
        except OSError as exc:
            raise IntegrityError(f"cannot verify selected document {doc_id}: {exc}") from exc
        actual = {"doc_id": doc_id, "bytes": size, "sha256": digest.hexdigest()}
        if (actual["sha256"] != entry.get("sha256") or size != entry.get("bytes")
                or type(entry.get("bytes")) is not int):
            raise IntegrityError(f"selected document {doc_id} differs from the corpus manifest")
        documents.append(actual)
    return documents, manifest_digest


def _config(system: System) -> tuple[dict, str]:
    config = {k: v for k, v in vars(system).items() if not k.startswith("_")}
    # All public settings participate in the hash. Only known non-secret
    # settings are shown in the human-readable header: a DSN, API key, or
    # future credential field must never be copied into an observation file.
    if "storage_path" in config:
        config["storage_path"] = os.path.abspath(config["storage_path"])
    try:
        config_digest = _digest(config)
    except (TypeError, ValueError) as exc:
        raise IntegrityError("system has non-JSON effective configuration") from exc
    safe_keys = {
        "chat_model", "index_model", "embed_model", "storage_path", "mode", "citations",
        "think", "chunk_chars", "overlap_chars", "top_k", "embed_batch",
    }
    # The allowlist fields are scalar on the current two adapters. Never expose
    # an unexpected structured value or a URL that may embed credentials.
    public = {
        key: value for key, value in config.items()
        if key in safe_keys
        and type(value) in (str, int, float, bool, type(None))
        and not (isinstance(value, str) and "://" in value)
    }
    return public, config_digest


def _implementation_digests(system_name: str) -> dict:
    paths = [
        "bench/run.py", "bench/metrics.py", "bench/judge.py", "bench/preload.py",
        "bench/adapters/base.py", f"bench/adapters/{system_name}.py",
    ]
    try:
        return {
            name: hashlib.sha256((Path(REPO_ROOT) / name).read_bytes()).hexdigest()
            for name in paths
        }
    except OSError as exc:
        raise IntegrityError(f"cannot fingerprint harness implementation: {exc}") from exc


def _package_versions() -> dict:
    packages = ("pageindex", "litellm", "pgvector", "psycopg", "pypdfium2", "numpy")
    result = {}
    for name in packages:
        try:
            result[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            result[name] = None
    return result


def make_fingerprint(
    system: System, args: argparse.Namespace, judge: Judge | None, cases: list[dict],
    documents: list[dict], annotation_digest: str, manifest_digest: str,
) -> dict:
    public_config, config_digest = _config(system)
    spec = {
        "system": system.name,
        "config": public_config,
        "config_sha256": config_digest,
        "set": args.set_name,
        "limit": args.limit,
        "no_judge": args.no_judge,
        "judge": None if judge is None else {
            "model": judge.model,
            "temperature": judge.temperature,
            "timeout_s": judge.timeout_s,
            "max_retries": judge.max_retries,
        },
        "annotation_sha256": annotation_digest,
        "manifest_sha256": manifest_digest,
        "case_ids": [case["case_id"] for case in cases],
        "documents": documents,
        "implementation_sha256": _implementation_digests(system.name),
        "package_versions": _package_versions(),
        "python_version": list(sys.version_info[:3]),
        # Routing may change even while a model alias is unchanged. Record a
        # digest, not a potential credential embedded in an endpoint URL.
        "endpoint_sha256": {
            name: _digest(os.environ[name])
            for name in (
                "OLLAMA_API_BASE", "OLLAMA_HOST", "OPENAI_API_BASE", "OPENAI_BASE_URL",
                "LITELLM_API_BASE",
            )
            if name in os.environ
        },
    }
    versioned = {"version": FINGERPRINT_VERSION, "spec": spec}
    return {**versioned, "sha256": _digest(versioned)}


def load_checkpoint(path: str) -> dict | None:
    if not os.path.lexists(path):
        return None
    if os.path.islink(path) or not os.path.isfile(path):
        raise IntegrityError("resume source must be a regular checkpoint file")
    payload, _ = _read_json(path)
    if not isinstance(payload, dict) or not isinstance(payload.get("run"), dict):
        raise IntegrityError("invalid existing checkpoint header")
    fingerprint = payload["run"].get("fingerprint")
    if (
        not isinstance(fingerprint, dict)
        or type(fingerprint.get("version")) is not int
        or fingerprint["version"] != FINGERPRINT_VERSION
    ):
        raise IntegrityError("legacy or unsupported checkpoint fingerprint")
    if (
        fingerprint.keys() != {"version", "spec", "sha256"}
        or not isinstance(fingerprint["spec"], dict)
        or fingerprint["sha256"] != _digest({
            "version": fingerprint["version"], "spec": fingerprint["spec"],
        })
    ):
        raise IntegrityError("checkpoint fingerprint is malformed")
    if not isinstance(payload.get("results"), list):
        raise IntegrityError("checkpoint results must be a list")
    return payload


def _valid_measurement(value: object, *, optional: bool = False) -> bool:
    if value is None:
        return optional
    try:
        return type(value) in (float, int) and math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def _validate_row(row: object, case: dict, run: dict) -> None:
    if not isinstance(row, dict) or row.keys() != RESULT_FIELDS:
        raise IntegrityError("checkpoint observation has unsupported fields")
    if (
        any(row[key] != case[key] for key in case if key != "case_id")
        or row["system"] != run["system"]
        or row["set_name"] != run["set"]
    ):
        raise IntegrityError("checkpoint row does not match the next selected case")
    if any(row[key] is not None and not isinstance(row[key], str) for key in ("response", "error")):
        raise IntegrityError("checkpoint response/error is malformed")
    if row["correct"] is not None and type(row["correct"]) is not bool:
        raise IntegrityError("checkpoint verdict is malformed")
    if run["judge_model"] is None and row["correct"] is not None:
        raise IntegrityError("unjudged checkpoint contains a verdict")
    for key in ("evidence_pages", "retrieved_pages"):
        if not isinstance(row[key], list) or any(type(page) is not int for page in row[key]):
            raise IntegrityError("checkpoint page provenance is malformed")
    for key in ("prompt_tokens", "completion_tokens", "context_chars"):
        if type(row[key]) is not int or row[key] < 0:
            raise IntegrityError("checkpoint counters are malformed")
    if not _valid_measurement(row["latency_s"], optional=True) or not _valid_measurement(
        row["cost_usd"]
    ):
        raise IntegrityError("checkpoint measurements are malformed")


def validate_progress(payload: dict | None, run: dict, cases: list[dict]) -> list[dict]:
    if payload is None:
        return []
    prior = payload["run"]
    fingerprint = run["fingerprint"]
    if prior["fingerprint"]["sha256"] != fingerprint["sha256"]:
        old_spec = prior["fingerprint"].get("spec")
        changed = (
            sorted(key for key, value in fingerprint["spec"].items() if old_spec.get(key) != value)
            if isinstance(old_spec, dict)
            else []
        )
        suffix = f" ({', '.join(changed)})" if changed else ""
        raise IntegrityError(f"incompatible checkpoint fingerprint{suffix}")
    for key in ("system", "config", "set", "n_questions", "n_documents", "judge_model",
                "harness_version"):
        if key not in prior or _canonical(prior[key]) != _canonical(run[key]):
            raise IntegrityError(f"checkpoint header disagrees with fingerprint: {key}")
    for key in ("started_at", "updated_at"):
        timestamp = prior.get(key)
        try:
            datetime.datetime.fromisoformat(timestamp)
        except (TypeError, ValueError) as exc:
            raise IntegrityError(f"checkpoint timestamp is malformed: {key}") from exc
    results = payload["results"]
    if len(results) > len(cases):
        raise IntegrityError("checkpoint contains more observations than selected cases")
    for row, case in zip(results, cases, strict=False):
        _validate_row(row, case, run)
    if "summary" in prior:
        if len(results) != len(cases):
            raise IntegrityError("checkpoint has a summary before all cases are completed")
        expected = metrics.summarize([metrics.QuestionResult(**row) for row in results])
        if _canonical(prior["summary"]) != _canonical(expected):
            raise IntegrityError("checkpoint summary disagrees with observations")
    return results


def save(path: str, run: dict, results: list[dict]) -> None:
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=dest.parent,
            prefix=f".{dest.name}.", suffix=".tmp", delete=False,
        ) as fh:
            temporary = Path(fh.name)
            json.dump({"run": run, "results": results}, fh, indent=2, allow_nan=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporary, dest)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bench.run", description=__doc__)
    ap.add_argument("--system", required=True, choices=("pageindex_local", "pgvector_baseline"))
    ap.add_argument("--set", required=True, dest="set_name", choices=DERIVED_SETS + REFERENCE_SETS)
    ap.add_argument("--limit", type=int, default=None, help="only the first N questions")
    ap.add_argument(
        "--judge-model",
        default=None,
        help="overrides JUDGE_MODEL; must be the same across systems being compared",
    )
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-judge", action="store_true", help="collect responses without grading")
    ap.add_argument(
        "--prepare-only",
        action="store_true",
        help="ingest the corpus and exit, without answering questions",
    )
    args = ap.parse_args(argv)

    if args.limit is not None and args.limit <= 0:
        ap.error("--limit must be positive")

    out_path = args.out or os.path.join(RAW_DIR, f"{args.system}__{args.set_name}.json")
    try:
        payload = load_checkpoint(out_path)
        # Import before adapter construction to prevent concurrent litellm imports.
        preload_litellm()
        system = build_system(args.system)
        rows, annotation_digest = load_questions(args.set_name)
        cases = selected_cases(rows, args.limit)
        doc_ids = sorted({case["doc_id"] for case in cases})
        documents, manifest_digest = document_digests(doc_ids)
        judge = None if args.no_judge else (
            Judge(model=args.judge_model) if args.judge_model else default_judge()
        )
        fingerprint = make_fingerprint(
            system, args, judge, cases, documents, annotation_digest, manifest_digest
        )
        run = {
            "system": system.name,
            "config": fingerprint["spec"]["config"],
            "set": args.set_name,
            "n_questions": len(cases),
            "n_documents": len(doc_ids),
            "judge_model": judge.model if judge is not None else None,
            "started_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "updated_at": None,
            "harness_version": HARNESS_VERSION,
            "fingerprint": fingerprint,
        }
        results = validate_progress(payload, run, cases)
        if payload is not None:
            run = payload["run"]
    except IntegrityError as exc:
        raise SystemExit(
            f"Run refused: {exc}. Existing output is unchanged; use a new --out "
            "for a different run. For changed index, embedding, or corpus settings, use a "
            "fresh adapter storage namespace/database as well."
        ) from exc

    print(f"{system.name} on {args.set_name}: {len(cases)} questions, {len(doc_ids)} documents")
    if results:
        print(f"resuming: {len(results)} case(s) already recorded")
    if args.prepare_only or len(results) < len(cases):
        system.prepare(doc_ids, DOCUMENTS_DIR)
    if args.prepare_only:
        print("prepare-only: corpus ingested, exiting")
        return 0

    for i, case in enumerate(cases[len(results):], len(results) + 1):
        question = case["question"]
        record = metrics.QuestionResult(
            system=system.name,
            set_name=args.set_name,
            doc_id=case["doc_id"],
            question=question,
            reference=case["reference"],
            evidence_pages=case["evidence_pages"],
        )
        try:
            answer = system.answer(case["doc_id"], question)
            record.response = answer.response
            record.retrieved_pages = answer.retrieved_pages
            record.latency_s = answer.latency_s
            record.prompt_tokens = answer.prompt_tokens
            record.completion_tokens = answer.completion_tokens
            record.cost_usd = answer.cost_usd
            record.context_chars = answer.context_chars
            if judge is not None and answer.response:
                verdict, usage = judge.grade(question, record.reference, answer.response)
                record.correct = verdict
                record.prompt_tokens += usage["prompt_tokens"]
                record.completion_tokens += usage["completion_tokens"]
        except Exception as exc:  # noqa: BLE001 - one failure must not kill the run
            record.error = f"{type(exc).__name__}: {exc}"
            traceback.print_exc(limit=3)

        row = record.to_dict()
        _validate_row(row, case, run)
        results.append(row)
        run["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        save(out_path, run, results)

        flag = "ERR" if record.error else ("ok " if record.correct else "miss")
        print(
            f"[{i:>3}/{len(cases)}] {flag} {record.latency_s or 0:6.1f}s "
            f"pages={record.retrieved_pages[:4]} {question[:58]}"
        )

    summary = metrics.summarize([metrics.QuestionResult(**row) for row in results])
    if "summary" not in run:
        run["summary"] = summary
        save(out_path, run, results)

    print(f"\nwrote {out_path}")
    acc = summary["accuracy"]
    ci = summary["accuracy_ci95"]
    print(
        f"  accuracy {acc:.3f}" if acc is not None else "  accuracy n/a",
        f"(95% CI {ci[0]:.3f}-{ci[1]:.3f})" if ci else "",
        f"| hit rate {summary['retrieval_hit_rate']}"
        if summary["retrieval_hit_rate"] is not None
        else "",
        f"| errors {summary['n_errors']}",
    )
    return 0 if summary["n_errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
