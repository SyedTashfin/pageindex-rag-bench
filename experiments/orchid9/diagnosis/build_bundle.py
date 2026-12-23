"""Deterministic offline evidence export for the frozen Orchid-9 study."""

import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

from run_handoff import DIGEST, MODEL, prompt_template, retrieved_text

REPO = Path(__file__).resolve().parents[3]
STUDY = Path("experiments/orchid9")
OUTPUT = STUDY / "diagnosis/evidence-v1.json"
QUESTIONS_SHA = "19b5e952ef6e4d7d80113abe39dbbffc2579cd5419e1c4ba5b65aab62396a6a2"
PDF_SHA = "10a72dd140f2b10d77891352d38d790bbe63b5972bc7ed522e44d088088d711b"
GROUPS = (
    ("pgvector-0.2.10", "pgvector · old stack", "0.2.10", "pgvector", "standard"),
    ("pageindex-0.2.10", "PageIndex 0.2.10", "0.2.10", "pageindex", "standard"),
    ("pgvector-0.8.13", "pgvector · newer stack", "0.8.13", "pgvector", "standard"),
    ("pageindex-0.8.13", "PageIndex 0.8.13", "0.8.13", "pageindex", "standard"),
    ("pageindex-oracle-0.8.13", "Oracle page · 0.8.13", "0.8.13", "pageindex_oracle", "oracle"),
    (
        "pageindex-handoff-0.8.13",
        "Retrieved-page handoff · 0.8.13",
        "0.8.13",
        "pageindex_handoff",
        "handoff",
    ),
)
FINAL = {
    "correct_factual",
    "wrong_factual",
    "correct_abstention",
    "ambiguous_abstention",
    "incorrect_abstention",
}
KNOWN = FINAL | {
    "tool_envelope",
    "tool_error_envelope",
    "turn_budget",
    "empty_envelope",
    "technical_failure",
    "incomplete_generation",
    "not_run_budget",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def source(root, path):
    return {
        "path": path.as_posix(),
        "sha256": hashlib.sha256((root / path).read_bytes()).hexdigest(),
    }


def read(root, path):
    return json.loads((root / path).read_text(encoding="utf-8"))


def valid_pages(pages):
    require(
        isinstance(pages, list) and all(type(p) is int and 1 <= p <= 8 for p in pages),
        "invalid page numbers",
    )
    return pages


def extract_events(raw, system):
    if system == "pageindex_oracle":
        events = [
            {
                "name": "get_page_content",
                "arguments": raw["arguments"],
                "is_error": raw["tool_error"],
                "output": raw["tool_output"],
            }
        ]
    elif system == "pageindex":
        events = raw.get("tools", [])
    else:
        events = []
    result = []
    for i, event in enumerate(events, 1):
        require(
            isinstance(event["arguments"], dict) and type(event["is_error"]) is bool,
            "invalid tool event",
        )
        output = event["output"]
        require(isinstance(output, dict), "invalid tool output")
        returned = []
        if event["name"] == "get_page_content" and not event["is_error"]:
            items = output.get("content", [])
            require(isinstance(items, list), "invalid page content")
            for item in items:
                require(isinstance(item.get("text"), str), "missing returned page text")
                returned.append(item["page"])
            valid_pages(returned)
        result.append(
            {
                "index": i,
                "name": event["name"],
                "arguments": event["arguments"],
                "is_error": event["is_error"],
                "returned_pages": returned,
                "output": output,
            }
        )
    return result


def classify(question, judgment, hit, events, mode):
    flags = []

    def add(code, message):
        flags.append({"code": code, "message": message})

    wrong_names = [
        e
        for e in events
        if "doc_name" in e["arguments"] and e["arguments"]["doc_name"] != "doc1.pdf"
    ]
    errors = [e for e in events if e["is_error"]]
    if wrong_names:
        add(
            "incorrect_doc_name",
            f"{len(wrong_names)} recorded argument(s) differ from registered doc1.pdf.",
        )
    if errors:
        add("tool_error", f"{len(errors)} tool event(s) explicitly recorded an error.")
    if hit is True:
        if mode == "oracle":
            add("gold_page_given", "At least one annotated page was provided by the oracle.")
        elif mode == "handoff":
            add(
                "gold_page_inherited",
                "At least one annotated page was inherited unchanged from the original "
                "agent tool output. No new retrieval.",
            )
        else:
            add(
                "gold_page_encountered",
                "At least one annotated page appears among recorded retrieved/returned "
                "pages; this does not prove complete context.",
            )
    elif hit is False:
        add(
            "gold_page_not_encountered",
            "No annotated page is present among recorded retrieved/returned pages; "
            "this is not isolated retriever recall.",
        )
    else:
        add(
            "no_gold_page",
            "Question is intentionally unanswerable; no annotated answer page exists.",
        )
    if judgment not in FINAL:
        add(
            "no_substantive_answer",
            "Existing manual judgment does not classify the final output as a substantive answer.",
        )
        if hit:
            add(
                "retrieved_but_no_answer",
                "Annotated page was encountered, but no substantive final answer was "
                "delivered; later pipeline stages need inspection.",
            )
    if judgment == "turn_budget":
        add("turn_budget", "Recorded agent exhausted its configured turn budget.")
    if judgment in {"tool_envelope", "tool_error_envelope", "empty_envelope"}:
        add(
            judgment,
            "Existing manual judgment identifies a tool/error/empty envelope "
            "rather than an answer.",
        )
    if judgment == "wrong_factual":
        add("wrong_answer", "Existing strict factual rubric marks the answer incorrect.")
    if judgment == "correct_factual":
        add(
            "correct_answer",
            "Existing strict factual rubric marks the answer correct; not proof of grounding.",
        )
    if not question["answerable"]:
        if judgment == "correct_abstention":
            add(
                "explicit_abstention",
                "Existing rubric records explicit absence-of-evidence language.",
            )
        elif judgment == "ambiguous_abstention":
            add(
                "ambiguous_abstention",
                "Existing rubric records ambiguous wording, not a clear "
                "absence-of-evidence statement.",
            )
        elif judgment in FINAL:
            add(
                "unanswerable_incorrect",
                "Existing rubric records an incorrect response on an unanswerable question.",
            )
        else:
            add(
                "abstention_not_observed",
                "No substantive final response; abstention behavior cannot be established.",
            )
    return flags


def preflight(raw):
    """Offline structural policy, not an accuracy scorer or new experiment."""
    pages, context = retrieved_text(raw)
    if not context.strip():
        return {
            "action": "block_generation",
            "pages": pages,
            "message": "Insufficient retrieved context; do not invoke the model. "
            "Ask for evidence or abstain.",
        }
    return {
        "action": "allow_synthesis",
        "pages": pages,
        "message": "Nonempty recorded evidence permits synthesis; relevance and "
        "correctness remain unverified.",
    }


def validate_handoff(root, raw, question):
    parent = STUDY / "runs/pageindex-0.8.13" / f"pageindex-{question['id']}.json"
    require(raw["source_agent"] == source(root, parent), "handoff original source mismatch")
    require(raw["model_digest"] == DIGEST, "handoff model digest mismatch")
    protocol = STUDY / "diagnosis/HANDOFF_PROTOCOL.md"
    require(raw["protocol_sha256"] == source(root, protocol)["sha256"], "handoff protocol mismatch")
    parent_raw = read(root, parent)
    pages, context = retrieved_text(parent_raw)
    require(raw["pages"] == pages, "handoff altered page order/content")
    expected = {
        "model": MODEL,
        "messages": [
            {
                "role": "user",
                "content": prompt_template().format(context=context, question=question["question"]),
            }
        ],
        "stream": False,
        "options": {"temperature": 0, "num_predict": 160},
    }
    require(raw["request"] == expected, "handoff request contained unexpected prompt/model/options")
    native = raw.get("native_response")
    if raw["status"] == "answer":
        require(
            native is not None
            and native.get("done") is True
            and raw["finish_reason"] == native.get("done_reason") == "stop"
            and raw["response"] == native.get("message", {}).get("content"),
            "handoff result mismatch",
        )
    return preflight(parent_raw)


def observation(root, group, question, judgment, raw_path, judge_path):
    gid, _, _, system, mode = group
    raw = read(root, raw_path)
    qid = question["id"]
    require(raw["id"] == qid and raw["system"] == system, f"identity mismatch: {raw_path}")
    require(judgment in KNOWN, f"unknown judgment: {judgment}")
    require(
        (
            question["answerable"]
            and judgment
            not in {"correct_abstention", "ambiguous_abstention", "incorrect_abstention"}
        )
        or (not question["answerable"] and judgment not in {"correct_factual", "wrong_factual"}),
        f"judgment incompatible with question: {qid}",
    )
    pages = valid_pages(raw["pages"])
    refs = question["evidence_pages"]
    events = extract_events(raw, system)
    if system in {"pageindex", "pageindex_oracle"}:
        require(
            set(pages) == {p for e in events for p in e["returned_pages"]},
            f"page/event mismatch: {raw_path}",
        )
    if system == "pgvector":
        require(
            set(pages) == set(raw["answer"]["retrieved_pages"]),
            f"page/context mismatch: {raw_path}",
        )
    policy = validate_handoff(root, raw, question) if mode == "handoff" else None
    hit = bool(set(pages) & set(refs)) if question["answerable"] else None
    response = raw.get("response")
    error = raw.get("error")
    elapsed = raw.get("elapsed_s")
    require(response is None or isinstance(response, str), "invalid response")
    require(error is None or isinstance(error, str), "invalid error")
    require(
        elapsed is None
        or (type(elapsed) in (float, int) and math.isfinite(elapsed) and elapsed >= 0),
        "invalid elapsed time",
    )
    flags = classify(question, judgment, hit, events, mode)
    if policy and policy["action"] == "block_generation":
        flags.append(
            {
                "code": "empty_context_preflight",
                "message": "The later structural policy would block this empty-context invocation; "
                "the measured answer and score are unchanged.",
            }
        )
    result = {
        "id": f"{gid}/{qid}",
        "group_id": gid,
        "question_id": qid,
        "raw_status": raw["status"],
        "adjudication": judgment,
        "answer_shape": "substantive" if judgment in FINAL else judgment,
        "correct": judgment.startswith("correct_"),
        "reference_pages": refs,
        "retrieved_pages": pages,
        "gold_page_hit": hit,
        "elapsed_s": elapsed,
        "response": response,
        "error": error,
        "tool_events": events,
        "retrieval_sources": raw.get("answer", {}).get("raw", {}).get("sources", []),
        "flags": flags,
        "source": source(root, raw_path),
        "judgment_source": source(root, judge_path),
    }
    if policy:
        result.update(
            source_agent=raw["source_agent"],
            preflight=policy,
            judgment_reason=read(root, judge_path)[qid]["reason"],
        )
    return result


def summary(rows):
    calls = [e for row in rows for e in row["tool_events"]]
    name_calls = [e for e in calls if "doc_name" in e["arguments"]]
    times = [
        r["elapsed_s"]
        for r in rows
        if r["elapsed_s"] is not None and not r["raw_status"].startswith("not_run")
    ]
    return {
        "trials": len(rows),
        "correct": sum(r["correct"] for r in rows),
        "factual_correct": sum(r["adjudication"] == "correct_factual" for r in rows),
        "factual_total": sum(bool(r["reference_pages"]) for r in rows),
        "abstention_correct": sum(r["adjudication"] == "correct_abstention" for r in rows),
        "unanswerable_total": sum(not r["reference_pages"] for r in rows),
        "gold_page_hits": sum(r["gold_page_hit"] is True for r in rows),
        "gold_page_total": sum(r["gold_page_hit"] is not None for r in rows),
        "final_outputs": sum(r["answer_shape"] == "substantive" for r in rows),
        "median_elapsed_s": statistics.median(times) if times else None,
        "tool_calls": len(calls),
        "tool_errors": sum(e["is_error"] for e in calls),
        "doc_name_calls": len(name_calls),
        "incorrect_doc_name_calls": sum(
            e["arguments"]["doc_name"] != "doc1.pdf" for e in name_calls
        ),
    }


def build(root=REPO):
    qpath = STUDY / "questions.json"
    pdf = STUDY / "documents/orchid-playbook.pdf"
    require(
        source(root, qpath)["sha256"] == QUESTIONS_SHA and source(root, pdf)["sha256"] == PDF_SHA,
        "frozen fixture hash mismatch",
    )
    questions = [dict(q, answerable=q["reference"] is not None) for q in read(root, qpath)]
    require(
        [q["id"] for q in questions] == [f"Q{i:02}" for i in range(1, 11)],
        "unexpected question set",
    )
    for q in questions:
        valid_pages(q["evidence_pages"])
        require(q["answerable"] == bool(q["evidence_pages"]), "ground truth mismatch")
    observations = []
    groups = []
    page_rows = []
    for group in GROUPS:
        gid, label, version, system, mode = group
        folder = (
            STUDY / "diagnosis/handoff-run"
            if mode == "handoff"
            else STUDY / "runs" / f"pageindex-{version}"
        )
        judge_path = folder / "adjudication.json"
        raw_judgments = read(root, judge_path)
        judgments = (
            {key: value["label"] for key, value in raw_judgments.items()}
            if mode == "handoff"
            else raw_judgments[system]
        )
        expected = [q for q in questions if mode != "oracle" or q["answerable"]]
        require(set(judgments) == {q["id"] for q in expected}, f"incomplete judgments for {gid}")
        rows = []
        for q in expected:
            qid = q["id"]
            raw_path = folder / (
                f"{qid}.json"
                if mode == "handoff"
                else f"gold-control/{qid}.json"
                if mode == "oracle"
                else f"{system}-{qid}.json"
            )
            row = observation(root, group, q, judgments[qid], raw_path, judge_path)
            rows.append(row)
            if mode == "oracle":
                for event in row["tool_events"]:
                    for item in event["output"].get("content", []):
                        page_rows.append(
                            {"number": item["page"], "text": item["text"], "source": row["source"]}
                        )
        observations.extend(rows)
        groups.append(
            {
                "id": gid,
                "label": label,
                "version": version,
                "system": system,
                "mode": mode,
                "summary": summary(rows),
                "requirements_source": None
                if mode == "handoff"
                else source(root, folder / "requirements.txt"),
            }
        )
    page_rows.sort(key=lambda p: p["number"])
    require(
        [p["number"] for p in page_rows] == list(range(1, 9)), "missing/duplicate oracle page texts"
    )
    require(
        len(observations) == 58,
        "expected 48 historical observations + 10 measured handoff attempts",
    )
    lookup = {o["id"]: o for o in observations}
    comparisons = []
    for q in questions:
        qid = q["id"]
        old_id, new_id = f"pageindex-0.2.10/{qid}", f"pageindex-0.8.13/{qid}"
        oracle_id = f"pageindex-oracle-0.8.13/{qid}" if q["answerable"] else None
        old, new = lookup[old_id], lookup[new_id]
        before, after = summary([old]), summary([new])
        changes = [f"Answer: {old['adjudication']} → {new['adjudication']}"]
        if q["answerable"]:
            changes.append(
                f"Gold page: {'encountered' if old['gold_page_hit'] else 'missing'} → "
                f"{'encountered' if new['gold_page_hit'] else 'missing'}"
            )
        changes.append(
            f"Wrong filename arguments: {before['incorrect_doc_name_calls']} → "
            f"{after['incorrect_doc_name_calls']}"
        )
        changes.append(f"Tool errors: {before['tool_errors']} → {after['tool_errors']}")
        handoff_id = f"pageindex-handoff-0.8.13/{qid}"
        handoff = lookup[handoff_id]
        changes.append(
            f"Retrieved-page handoff: {new['adjudication']} → "
            f"{handoff['adjudication']} (same recorded pages)"
        )
        comparisons.append(
            {
                "question_id": qid,
                "old_id": old_id,
                "new_id": new_id,
                "oracle_id": oracle_id,
                "handoff_id": handoff_id,
                "changes": changes,
            }
        )
    return {
        "schema_version": 1,
        "dataset": {
            "id": "orchid9",
            "title": "Orchid-9 fictional operations playbook",
            "document_path": pdf.as_posix(),
            "document_sha256": PDF_SHA,
            "page_count": 8,
            "question_count": 10,
            "answerable_count": 8,
            "questions_source": source(root, qpath),
        },
        "questions": questions,
        "pages": page_rows,
        "groups": groups,
        "observations": observations,
        "comparisons": comparisons,
        "limitations": [
            "One synthetic eight-page document, ten questions, one model, one local "
            "host; 40 standard trials, 8 oracle controls and 10 post-hoc handoff "
            "attempts, no large-corpus score.",
            "The oracle supplies annotated pages rather than discovering them. Returned "
            "PageIndex pages and pgvector context pages are not equivalent "
            "ranked-retrieval measurements.",
            "Package stacks, prompting and retrieval mechanisms differ; comparisons are "
            "descriptive observations, not causal effects of one library change.",
            "Adjudications are preserved manual rubric judgments. Flags are "
            "deterministic descriptions of recorded evidence, not a semantic/causal "
            "judge.",
            "Handoff uses unchanged actual returned page text in encounter order and a "
            "changed native Ollama one-call interface; no new retrieval. The preflight "
            "policy was added after measurement and does not change any score.",
            "Latency is recorded per attempt; no warmup or statistical timing design. "
            "Missing final output is not successful abstention.",
        ],
    }


def encoded(bundle):
    return (json.dumps(bundle, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode(
        "utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REPO / OUTPUT)
    parser.add_argument(
        "--check", action="store_true", help="compare generated bytes to existing export"
    )
    parser.add_argument(
        "--preflight",
        choices=[f"Q{i:02}" for i in range(1, 11)],
        help="offline policy for existing newer agent output; no model call",
    )
    parser.add_argument(
        "--preflight-file",
        type=Path,
        help="offline policy for a compatible Orchid-9 PageIndex attempt JSON",
    )
    args = parser.parse_args()
    if args.preflight and args.preflight_file:
        parser.error("choose a frozen question or a local compatible file, not both")
    if args.preflight_file:
        require(args.preflight_file.is_file(), "preflight input must be a regular file")
        with args.preflight_file.open("rb") as file:
            data = file.read(1024 * 1024 + 1)
        require(len(data) <= 1024 * 1024, "preflight input exceeds 1 MiB")
        raw = json.loads(data)
        require(
            isinstance(raw, dict) and raw.get("system") == "pageindex",
            "expected a PageIndex attempt",
        )
        print(json.dumps(preflight(raw), indent=2))
        return
    if args.preflight:
        raw = read(REPO, STUDY / "runs/pageindex-0.8.13" / f"pageindex-{args.preflight}.json")
        print(json.dumps(preflight(raw), indent=2))
        return
    payload = encoded(build())
    if args.check:
        require(
            args.output.read_bytes() == payload,
            "bundle does not match preserved raw evidence; regenerate explicitly",
        )
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(payload)
    print(
        f"{'Verified' if args.check else 'Exported'} evidence bundle: "
        f"{len(payload)} bytes; SHA256 {hashlib.sha256(payload).hexdigest()}"
    )


if __name__ == "__main__":
    main()
