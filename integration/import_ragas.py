"""Convert page-addressed Ragas SingleTurnSample JSONL to local evidence v1."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

from .evidence import (
    MAX_BYTES,
    RAGAS_EXACT_SYSTEM,
    Evidence,
    EvidenceError,
    _finite,
    _require,
    _safe_path,
    _unique_pairs,
    _validate_tree,
)

FIELDS = {
    "user_input", "response", "reference",
    "retrieved_contexts", "retrieved_context_ids",
    "reference_contexts", "reference_context_ids",
}


def _local(path: Path) -> None:
    _require(".." not in path.parts and ":" not in str(path) and "\\" not in str(path),
             "Use an explicit local path without traversal or URI syntax")
    _require(not path.is_symlink(), "Symbolic-link inputs/outputs are not supported")


def _read(path: Path, role: str) -> tuple[str, dict]:
    _local(path)
    try:
        # Nonblocking and no final symlink follow, including a file changed after _local.
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as handle:
            _require(stat.S_ISREG(os.fstat(handle.fileno()).st_mode),
                     f"{role} must be a regular file")
            raw = handle.read(MAX_BYTES + 1)
    except OSError as exc:
        raise EvidenceError(f"Unable to read {role} local file") from exc
    _require(0 < len(raw) <= MAX_BYTES, f"{role} must be nonempty and at most 2 MiB")
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise EvidenceError(f"{role} is not valid UTF-8") from exc
    metadata = f"{role}/{path.name}"
    _require(_safe_path(metadata) and len(metadata) <= 512,
             f"{role} filename is not valid provenance metadata")
    return content, {"path": metadata, "sha256": hashlib.sha256(raw).hexdigest()}


def _normalized(text: str) -> str:
    # Preserve case/punctuation and all non-whitespace characters.
    return " ".join(text.split())


def _pages(content: str) -> dict[int, str]:
    parts = content.split("\f")
    if len(parts) > 1 and not parts[-1].strip():
        parts.pop()  # pdftotext normally emits a final form feed
    _require(1 <= len(parts) <= 512 and all(p.strip() for p in parts),
             "Document must contain 1–512 nonblank form-feed-delimited pages")
    return dict(enumerate(parts, 1))


def _context_pages(row: dict, prefix: str, pages: dict[int, str], location: str) -> list[int]:
    ids, contexts = row[f"{prefix}_context_ids"], row[f"{prefix}_contexts"]
    _require(isinstance(ids, list) and isinstance(contexts, list)
             and len(ids) == len(contexts) <= 512,
             f"{location}: {prefix} context IDs and texts must be parallel lists")
    _require(all(type(i) is int and i in pages for i in ids),
             f"{location}: {prefix} IDs must be actual 1-based integer page numbers")
    _require(len(set(ids)) == len(ids), f"{location}: duplicate {prefix} page ID")
    for number, context in zip(ids, contexts, strict=True):
        _require(isinstance(context, str) and _normalized(context) == _normalized(pages[number]),
                 f"{location}: {prefix} context text does not match supplied whole page")
    return ids


def _samples(content: str, role: str, pages: dict[int, str]) -> dict[str, dict]:
    result = {}
    for number, line in enumerate(content.split("\n"), 1):
        if not line.strip():
            continue
        location = f"{role} line {number}"
        _require(len(result) < 256, f"{role} exceeds 256 samples")
        try:
            row = json.loads(line, object_pairs_hook=_unique_pairs, parse_constant=_finite)
        except (json.JSONDecodeError, RecursionError, EvidenceError) as exc:
            raise EvidenceError(f"{location}: invalid bounded JSON") from exc
        _validate_tree(row)
        _require(isinstance(row, dict) and set(row) == FIELDS,
                 f"{location}: expected exactly seven supported SingleTurnSample fields")
        _require(all(isinstance(row[k], str) for k in ("user_input", "reference", "response"))
                 and row["user_input"].strip() and row["reference"].strip(),
                 f"{location}: question/reference must be nonblank strings, response a string")
        question = row["user_input"]
        _require(question not in result, f"{location}: duplicate user_input")
        reference = _context_pages(row, "reference", pages, location)
        _require(bool(reference), f"{location}: require at least one annotated reference page")
        retrieved = _context_pages(row, "retrieved", pages, location)
        result[question] = {
            "reference": row["reference"], "reference_pages": sorted(reference),
            "retrieved_pages": retrieved, "response": row["response"], "line": number,
        }
    _require(bool(result), f"{role} contains no samples")
    return result


def import_bundle(baseline: Path, candidate: Path, pages_path: Path) -> dict[str, Any]:
    document, document_source = _read(pages_path, "pages")
    pages = _pages(document)
    raw_baseline, baseline_source = _read(baseline, "baseline")
    raw_candidate, candidate_source = _read(candidate, "candidate")
    left = _samples(raw_baseline, "baseline", pages)
    right = _samples(raw_candidate, "candidate", pages)
    _require(left.keys() == right.keys(), "Baseline and candidate user_input sets differ")
    questions, observations = [], []
    for index, (question, old) in enumerate(left.items(), 1):
        new = right[question]
        _require(old["reference"] == new["reference"]
                 and old["reference_pages"] == new["reference_pages"],
                 f"Paired question {index}: reference answer or reference page sets differ")
        qid = f"Q{index:03d}"
        questions.append({
            "id": qid, "question": question, "reference": old["reference"],
            "evidence_pages": old["reference_pages"], "answerable": True,
        })
        for group, row, source in (
            ("baseline", old, baseline_source), ("candidate", new, candidate_source)
        ):
            correct = row["response"] == old["reference"]  # exact, case/whitespace sensitive
            hit = bool(set(row["retrieved_pages"]) & set(row["reference_pages"]))
            substantive = bool(row["response"].strip())
            observations.append({
                "id": f"{group}/{qid}", "group_id": group, "question_id": qid,
                "raw_status": "answer",
                "adjudication": "correct_factual" if correct else "wrong_factual",
                "answer_shape": "substantive" if substantive else "empty_result",
                "correct": correct, "reference_pages": row["reference_pages"],
                "retrieved_pages": row["retrieved_pages"], "gold_page_hit": hit,
                "elapsed_s": None, "response": row["response"], "error": None,
                "tool_events": [], "retrieval_sources": [], "flags": [],
                "source": source, "judgment_source": source,
                "judgment_reason": f"Exact string equality: {'match' if correct else 'mismatch'}; "
                                   f"{group} JSONL line {row['line']}. Not semantic judgment.",
            })
    digest = hashlib.sha256(
        (document_source["sha256"] + baseline_source["sha256"]
         + candidate_source["sha256"]).encode()
    ).hexdigest()
    return {
        "schema_version": 1,
        "dataset": {
            "id": f"ragas-{digest[:24]}",
            "title": "Imported page-addressed Ragas samples (exact-output contract)",
            "document_path": document_source["path"],
            "document_sha256": document_source["sha256"],
            "page_count": len(pages), "question_count": len(questions),
            "answerable_count": len(questions), "questions_source": baseline_source,
        },
        "questions": questions,
        "pages": [{"number": n, "text": p, "source": document_source} for n, p in pages.items()],
        "groups": [{
            "id": name, "label": f"Exact-match {name}", "version": source["sha256"][:12],
            "system": RAGAS_EXACT_SYSTEM, "mode": "standard",
            "requirements_source": None,
        } for name, source in (("baseline", baseline_source), ("candidate", candidate_source))],
        "observations": observations,
        "limitations": [
            "Explicit exact-output contract: correctness labels mean literal response equals "
            "reference, not Ragas metric scores, factual/semantic judging or grounding.",
            "One supplied document; full-page contexts matched after whitespace normalization. "
            "Page IDs are producer-declared; no chunk-to-page mapping is inferred.",
            "Groups share the supplied comparison contract; actual system, model, execution "
            "parameters, run timing, traces, and causal attribution are not verified.",
            "No abstention grading or inference was performed; empty strings are recorded "
            "non-substantive results. Provenance uses logical role/basename labels and "
            "SHA-256 of actual input bytes; the resulting bundle is sensitive local data.",
        ],
    }


def _write(output: Path, bundle: dict) -> None:
    _local(output)
    raw = (json.dumps(bundle, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _require(len(raw) <= MAX_BYTES, "Resulting evidence exceeds 2 MiB")
    # Validate exactly the bytes to be installed, then atomically create the target.
    # Hard link refuses overwrite without a check/create race.
    try:
        with tempfile.TemporaryDirectory(prefix=".ragas-import-", dir=output.parent) as tmp:
            candidate = Path(tmp) / "bundle.json"
            candidate.write_bytes(raw)
            candidate.chmod(0o600)
            Evidence(candidate)
            os.link(candidate, output)
    except OSError as exc:
        raise EvidenceError(
            "Cannot create output; target must not exist and parent must be writable"
        ) from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "pages", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--exact-match", action="store_true", required=True,
                        help="Opt in to case/whitespace-sensitive literal output scoring")
    args = parser.parse_args()
    try:
        bundle = import_bundle(args.baseline, args.candidate, args.pages)
        _write(args.output, bundle)
    except (EvidenceError, UnicodeEncodeError, RecursionError) as exc:
        print(json.dumps({"decision": "invalid_input", "error": str(exc)}), file=sys.stderr)
        return 3
    print(json.dumps({"decision": "imported", "questions": len(bundle["questions"]),
                      "observations": len(bundle["observations"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
