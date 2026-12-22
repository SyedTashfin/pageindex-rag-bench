"""Run preselected cases serially under hard per-stage and aggregate budgets."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
OUT = ROOT / "output"
DEADLINE = time.monotonic() + 540
QUESTIONS = json.loads((ROOT / "questions.json").read_text())


def run(sysname, stage, qid=None, timeout=60):
    out = OUT / f"{sysname}-{qid or stage}.json"
    if out.exists():
        return json.loads(out.read_text())
    command = [sys.executable, str(ROOT / "run_one.py"), sysname, stage, "--out", str(out)]
    if qid:
        command += ["--qid", qid]
    start = time.monotonic()
    remain = max(0, DEADLINE - start)
    if not remain:
        result = {
            "system": sysname,
            "stage": stage,
            "id": qid,
            "status": "not_run_budget",
            "elapsed_s": 0,
            "pages": [],
        }
        out.write_text(json.dumps(result, indent=2))
        return result
    proc = subprocess.Popen(
        command,
        env=os.environ.copy(),
        start_new_session=True,
        stdout=open(OUT / f"{sysname}-{qid or stage}.log", "w"),
        stderr=subprocess.STDOUT,
    )
    try:
        proc.wait(timeout=min(timeout, remain))
    except subprocess.TimeoutExpired:
        import signal

        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
        if not out.exists():
            result = {
                "system": sysname,
                "stage": stage,
                "id": qid,
                "status": "timeout",
                "elapsed_s": time.monotonic() - start,
                "pages": [],
            }
            out.write_text(json.dumps(result, indent=2))
    if not out.exists():
        out.write_text(
            json.dumps(
                {
                    "system": sysname,
                    "stage": stage,
                    "id": qid,
                    "status": "error",
                    "error": f"process exit {proc.returncode} without output",
                    "elapsed_s": time.monotonic() - start,
                    "pages": [],
                },
                indent=2,
            )
        )
    result = json.loads(out.read_text())
    print(sysname, stage, qid or "", result["status"], round(result["elapsed_s"], 2), flush=True)
    return result


def main():
    # Fixed order alternates systems per question. Indexing is recorded separately.
    systems = ("pgvector", "pageindex")
    prepared = {
        s: run(s, "prepare", timeout=120 if s == "pgvector" else 180)["status"] == "prepared"
        for s in systems
    }
    for i, question in enumerate(QUESTIONS):
        for s in systems if i % 2 == 0 else systems[::-1]:
            if prepared[s]:
                run(s, "answer", question["id"], timeout=55)
            else:
                p = OUT / f"{s}-{question['id']}.json"
                p.write_text(
                    json.dumps(
                        {
                            "system": s,
                            "stage": "answer",
                            "id": question["id"],
                            "status": "not_run_indexing_failure",
                            "elapsed_s": None,
                            "pages": [],
                        },
                        indent=2,
                    )
                )
    print("Pilot complete", prepared, flush=True)


if __name__ == "__main__":
    main()
