"""One bounded native Ollama synthesis call from actual recorded tool pages only."""

import argparse
import ast
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

STUDY = Path(__file__).resolve().parents[1]
REPO = STUDY.parents[1]
BASE = "http://127.0.0.1:11434"
MODEL = "qwen2.5:3b-instruct"
DIGEST = "357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b"
PROTO = Path(__file__).with_name("HANDOFF_PROTOCOL.md")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError("Unexpected redirect; loopback endpoint only")


def http_json(path, request=None):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    data = None if request is None else json.dumps(request).encode()
    req = Request(BASE + path, data=data, headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=19) as response:
        return json.load(response)


def prompt_template():
    path = REPO / "bench/adapters/pgvector_baseline.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "GROUNDED_PROMPT" for t in node.targets
        ):
            value = ast.literal_eval(node.value)
            if isinstance(value, str):
                return value
    raise RuntimeError("Grounded prompt not found")


def retrieved_text(raw):
    seen = {}
    for tool in raw.get("tools", []):
        if tool["name"] != "get_page_content" or tool["is_error"]:
            continue
        for item in tool["output"].get("content", []):
            page, text = item["page"], item["text"]
            if type(page) is not int or not 1 <= page <= 8 or not isinstance(text, str):
                raise ValueError("Invalid recorded page")
            if page in seen and seen[page] != text:
                raise ValueError("Conflicting text for repeated recorded page")
            if page not in seen:
                seen[page] = text
    if set(seen) != set(raw["pages"]):
        raise ValueError("Raw page list does not match successful tool output")
    return list(seen), "\n".join(seen.values())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(output):
    # Validate all inputs before the first call; do not read gold control records or labels.
    candidates = []
    template = prompt_template()
    protocol_sha = sha(PROTO.read_bytes())
    questions = [
        (q["id"], q["question"]) for q in json.loads((STUDY / "questions.json").read_text())
    ]
    for qid, question in questions:
        path = STUDY / "runs/pageindex-0.8.13" / f"pageindex-{qid}.json"
        data = path.read_bytes()
        raw = json.loads(data)
        pages, context = retrieved_text(raw)
        request = {
            "model": MODEL,
            "messages": [
                {"role": "user", "content": template.format(context=context, question=question)}
            ],
            "stream": False,
            "options": {"temperature": 0, "num_predict": 160},
        }
        candidates.append((qid, path, sha(data), pages, request))
    versions = http_json("/api/tags")
    if not any(m["name"] == MODEL and m["digest"] == DIGEST for m in versions["models"]):
        raise RuntimeError("Installed model digest mismatch; stop without calls")
    output.mkdir(parents=True, exist_ok=False)
    deadline = time.monotonic() + 180
    for qid, source_path, digest, pages, request in candidates:
        start = time.monotonic()
        r = {
            "id": qid,
            "system": "pageindex_handoff",
            "status": "error",
            "source_agent": {"path": source_path.relative_to(REPO).as_posix(), "sha256": digest},
            "protocol_sha256": protocol_sha,
            "model_digest": DIGEST,
            "pages": pages,
            "request": request,
            "response": None,
            "error": None,
            "finish_reason": None,
        }
        remaining = deadline - start
        if remaining <= 0:
            r["status"] = "not_run_budget"
        else:
            try:
                child = subprocess.run(
                    [sys.executable, __file__, "--one"],
                    input=json.dumps(request),
                    text=True,
                    capture_output=True,
                    timeout=min(20, remaining),
                    check=True,
                )
                raw = json.loads(child.stdout)
                r["native_response"] = raw
                r["response"] = raw.get("message", {}).get("content")
                r["finish_reason"] = raw.get("done_reason")
                r["status"] = (
                    "answer"
                    if isinstance(r["response"], str)
                    and r["response"].strip()
                    and raw.get("done") is True
                    and r["finish_reason"] == "stop"
                    else "incomplete"
                )
            except subprocess.TimeoutExpired:
                r["status"] = "timeout"
                r["error"] = "Per-case or aggregate deadline expired; no retry"
            except (subprocess.CalledProcessError, ValueError, OSError) as exc:
                r["error"] = f"{type(exc).__name__}: {exc}"
        r["elapsed_s"] = time.monotonic() - start
        (output / f"{qid}.json").write_text(
            json.dumps(r, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(qid, r["status"], pages, repr(r["response"]), f"{r['elapsed_s']:.2f}s", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path)
    p.add_argument("--one", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.one:
        print(json.dumps(http_json("/api/chat", json.load(sys.stdin))))
        return
    if args.output is None:
        p.error("--output must be a new directory")
    run(args.output)


if __name__ == "__main__":
    main()
