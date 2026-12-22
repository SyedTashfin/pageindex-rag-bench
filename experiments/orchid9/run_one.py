"""One bounded integration invocation; reuse only pilot-local indexes."""

import argparse
import dataclasses
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
MODEL = "ollama/qwen2.5:3b-instruct"
EMBED = "ollama/nomic-embed-text"
BASE = "http://127.0.0.1:11434"
DOC = "orchid-playbook.pdf"


def guard_litellm():
    import litellm

    allowed = {MODEL, EMBED}
    for name in ("completion", "acompletion", "embedding", "aembedding"):
        if not hasattr(litellm, name):
            continue
        original = getattr(litellm, name)

        def verify(args, kwargs):
            model = kwargs.get("model", args[0] if args else None)
            if model not in allowed:
                raise RuntimeError(f"Unexpected model route: {model!r}")
            for key in ("api_base", "base_url"):
                if kwargs.get(key) and kwargs[key].rstrip("/") not in (BASE, BASE + "/v1"):
                    raise RuntimeError("Unexpected inference endpoint")

        if name.startswith("a"):

            async def wrapped(*args, original=original, **kwargs):
                verify(args, kwargs)
                return await original(*args, **kwargs)
        else:

            def wrapped(*args, original=original, **kwargs):
                verify(args, kwargs)
                return original(*args, **kwargs)

        setattr(litellm, name, wrapped)
    return litellm


def pgvector(litellm):
    from bench.adapters.pgvector_baseline import PgvectorBaseline

    return PgvectorBaseline(
        chat_model=MODEL, embed_model=EMBED, think=True, dsn=os.environ["PGVECTOR_DSN"], top_k=5
    )


def pageindex():
    from pageindex import PageIndexClient

    # In SDK 0.2.10 local mode is implicit; enable_citations is cloud-only.
    return PageIndexClient(
        index_model=MODEL,
        chat_model=MODEL,
        storage_path=str(ROOT / "pageindex_store"),
        index_backend={"api_base": BASE, "timeout": 35, "max_retries": 0, "temperature": 0.0},
        chat_backend={"base_url": BASE, "timeout": 35, "max_retries": 0},
    )


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n")
    tmp.replace(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("system", choices=["pgvector", "pageindex"])
    ap.add_argument("stage", choices=["prepare", "answer"])
    ap.add_argument("--qid")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    output = Path(args.out)
    q = next(
        (x for x in json.loads((ROOT / "questions.json").read_text()) if x["id"] == args.qid), None
    )
    started = time.monotonic()
    record = {
        "system": args.system,
        "stage": args.stage,
        "id": args.qid,
        "status": "error",
        "pages": [],
    }
    traces = []
    try:
        litellm = guard_litellm()
        if args.system == "pgvector":
            adapter = pgvector(litellm)
            if args.stage == "prepare":
                adapter.prepare([DOC], str(ROOT / "documents"))
                record.update(status="prepared", documents=adapter.list_documents())
            else:
                # The original baseline's generation uses one temperature-zero call.
                # Match the per-turn output cap to the PageIndex side for this pilot.
                original = litellm.completion

                def completion(*a, **k):
                    k["max_tokens"] = 160
                    k["timeout"] = 35
                    k["max_retries"] = 0
                    return original(*a, **k)

                litellm.completion = completion
                started = time.monotonic()
                ans = adapter.answer(DOC, q["question"])
                status = (
                    "error" if ans.raw.get("error") else ("answer" if ans.response else "empty")
                )
                record.update(
                    status=status,
                    response=ans.response,
                    pages=ans.retrieved_pages,
                    answer=dataclasses.asdict(ans),
                )
        else:
            client = pageindex()
            if args.stage == "prepare":
                # Single short stable filename eliminates the old name/id confound.
                import shutil

                staged = ROOT / "doc1.pdf"
                shutil.copyfile(ROOT / "documents" / DOC, staged)
                rec = client.submit_document(str(staged), mode="flash")
                save(ROOT / "pageindex_id.json", rec)
                record.update(status="prepared", document=rec)
            else:
                from pageindex import agent_tools

                original_tool = agent_tools.call_tool

                def observed(client, name, arguments, doc_ids=None):
                    payload, is_error = original_tool(client, name, arguments, doc_ids=doc_ids)
                    entry = {"name": name, "arguments": arguments, "is_error": is_error}
                    try:
                        entry["output"] = json.loads(payload)
                    except (ValueError, TypeError):
                        entry["output"] = payload
                    traces.append(entry)
                    return payload, is_error

                agent_tools.call_tool = observed
                doc_id = json.loads((ROOT / "pageindex_id.json").read_text())["doc_id"]
                started = time.monotonic()
                response = client.chat_completions(
                    [
                        {
                            "role": "system",
                            "content": (
                                "Answer only from the provided document. If the document "
                                "does not contain the answer, say so plainly."
                            ),
                        },
                        {"role": "user", "content": q["question"]},
                    ],
                    doc_id=doc_id,
                    temperature=0.0,
                    max_turns=4,
                    max_tokens=160,
                    enable_citations=False,
                )
                choice = response["choices"][0]
                text = choice["message"].get("content")
                if not isinstance(text, str):
                    text = "" if text is None else json.dumps(text)
                status = "answer" if text.strip() else "empty"
                if choice.get("finish_reason") not in (None, "stop"):
                    status = "incomplete"
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, dict) and any(
                        k in parsed
                        for k in (
                            "success",
                            "error",
                            "page",
                            "structure",
                            "returned_pages",
                            "doc_name",
                            "next_steps",
                        )
                    ):
                        status = "tool_only"
                except (ValueError, TypeError):
                    pass
                # Tool outputs or page dumps cannot count as a final answer.
                for t in traces:
                    payload = t.get("output")
                    if isinstance(payload, dict) and not t["is_error"]:
                        for item in (
                            payload.get("content", [])
                            if isinstance(payload.get("content"), list)
                            else []
                        ):
                            if (
                                isinstance(item, dict)
                                and text.strip()
                                and text.strip() == str(item.get("text", "")).strip()
                            ):
                                status = "tool_only"
                record.update(status=status, response=text, envelope=response)
    except Exception as exc:
        record.update(status="error", error=f"{type(exc).__name__}: {exc}")
    finally:
        if traces:
            record["tools"] = traces
            record["pages"] = sorted(
                {
                    page["page"]
                    for item in traces
                    if item["name"] == "get_page_content"
                    and not item["is_error"]
                    and isinstance(item.get("output"), dict)
                    for page in item["output"].get("content", [])
                    if isinstance(page, dict) and isinstance(page.get("page"), int)
                }
            )
        record["elapsed_s"] = time.monotonic() - started
        save(output, record)
        print(
            f"{record['system']} {args.stage} {args.qid or ''} "
            f"{record['status']} {record['elapsed_s']:.1f}s",
            flush=True,
        )
        if record.get("error"):
            print(record["error"][:500], flush=True)


if __name__ == "__main__":
    main()
