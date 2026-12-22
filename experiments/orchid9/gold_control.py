"""Diagnostic positive control: use known evidence, never present as retrieval."""

import json
import time

from run_one import BASE, MODEL, ROOT, guard_litellm, pageindex, save

from bench.adapters.pgvector_baseline import GROUNDED_PROMPT


def main():
    litellm = guard_litellm()
    from pageindex.agent_tools import call_tool

    client = pageindex()
    doc = json.loads((ROOT / "pageindex_id.json").read_text())
    out = ROOT / "gold-control"
    out.mkdir(exist_ok=True)
    deadline = time.monotonic() + 180
    for q in json.loads((ROOT / "questions.json").read_text()):
        if not q["evidence_pages"]:
            continue
        r = {
            "id": q["id"],
            "system": "pageindex_oracle",
            "status": "error",
            "pages": [],
            "arguments": {
                "doc_name": doc["name"],
                "pages": ",".join(map(str, q["evidence_pages"])),
            },
        }
        start = time.monotonic()
        try:
            if start >= deadline:
                r["status"] = "not_run_budget"
            else:
                payload, is_error = call_tool(
                    client, "get_page_content", r["arguments"], doc_ids=[doc["doc_id"]]
                )
                r["tool_output"] = json.loads(payload)
                r["tool_error"] = is_error
                if is_error:
                    raise RuntimeError("Page tool returned error")
                items = r["tool_output"].get("content", [])
                r["pages"] = [
                    item["page"]
                    for item in items
                    if isinstance(item, dict) and isinstance(item.get("page"), int)
                ]
                if not set(q["evidence_pages"]).issubset(r["pages"]):
                    raise RuntimeError("Expected page not returned")
                ctx = "\n".join(item["text"] for item in items if isinstance(item.get("text"), str))
                response = litellm.completion(
                    model=MODEL,
                    messages=[
                        {
                            "role": "user",
                            "content": GROUNDED_PROMPT.format(context=ctx, question=q["question"]),
                        }
                    ],
                    api_base=BASE,
                    temperature=0.0,
                    max_tokens=160,
                    timeout=min(20, max(1, deadline - time.monotonic())),
                    max_retries=0,
                )
                c = response.choices[0]
                r["response"] = c.message.content or ""
                r["finish_reason"] = c.finish_reason
                r["status"] = (
                    "answer"
                    if r["response"].strip() and c.finish_reason == "stop"
                    else "incomplete"
                )
        except Exception as exc:
            r["error"] = f"{type(exc).__name__}: {exc}"
        r["elapsed_s"] = time.monotonic() - start
        save(out / (q["id"] + ".json"), r)
        print(
            q["id"],
            r["status"],
            repr(r.get("response", ""))[:200],
            round(r["elapsed_s"], 2),
            flush=True,
        )


if __name__ == "__main__":
    main()
