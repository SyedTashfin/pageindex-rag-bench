from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from integration.evidence import MAX_BYTES, Evidence

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "integration/examples/ragas"


def command(tmp_path, *, baseline=None, candidate=None, pages=None, exact=True):
    output = tmp_path / "review.json"
    args = [
        sys.executable, "-m", "integration.import_ragas",
        "--baseline", str(baseline or FIXTURE / "baseline.jsonl"),
        "--candidate", str(candidate or FIXTURE / "candidate.jsonl"),
        "--pages", str(pages or FIXTURE / "handbook.txt"),
        "--output", str(output),
    ]
    if exact:
        args.append("--exact-match")
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True), output


def rows(name="candidate"):
    return [json.loads(line) for line in (FIXTURE / f"{name}.jsonl").read_text().splitlines()]


def mutate(tmp_path, transform):
    data = rows()
    transform(data)
    path = tmp_path / "candidate.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in data))
    return path


def test_native_fixture_import_and_gate(tmp_path):
    run, output = command(tmp_path)
    assert run.returncode == 0, run.stderr
    evidence = Evidence(output)
    result = evidence.regression_report("baseline", "candidate")
    assert result["decision"] == "review_observed_regression"
    assert result["correctness_regressions"] == ["Q001", "Q002"]
    assert result["gold_page_losses"] == ["Q002"]
    assert "not semantic or factual judgment" in result["warning"]
    assert "does not verify actual model, system, or run" in result["warning"]
    assert evidence.groups["baseline"]["label"] == "Exact-match baseline"
    assert evidence.groups["candidate"]["label"] == "Exact-match candidate"
    assert evidence.matrix["candidate", "Q001"]["gold_page_hit"] is True
    assert evidence.matrix["candidate", "Q001"]["response"] == "14 days"
    assert all(o["elapsed_s"] is None and not o["tool_events"]
               for o in evidence.matrix.values())
    assert evidence.data["dataset"]["document_sha256"] == hashlib.sha256(
        (FIXTURE / "handbook.txt").read_bytes()
    ).hexdigest()
    assert evidence.matrix["candidate", "Q001"]["source"]["sha256"] == hashlib.sha256(
        (FIXTURE / "candidate.jsonl").read_bytes()
    ).hexdigest()
    assert "line 2" in evidence.matrix["candidate", "Q001"]["judgment_reason"]
    gate = subprocess.run([
        sys.executable, "-m", "integration.report", "--bundle", str(output),
        "--baseline", "baseline", "--candidate", "candidate",
    ], cwd=ROOT, capture_output=True, text=True)
    assert gate.returncode == 2
    assert json.loads(gate.stdout)["gold_page_losses"] == ["Q002"]
    assert "not semantic or factual judgment" in json.loads(gate.stdout)["warning"]
    old = output.read_bytes()
    again, _ = command(tmp_path)
    assert again.returncode == 3 and output.read_bytes() == old


@pytest.mark.parametrize("change", [
    lambda a: a[0].update(retrieved_context_ids=["1"]),
    lambda a: a[0].update(retrieved_context_ids=[True]),
    lambda a: a[0].update(retrieved_context_ids=[1.0]),
    lambda a: a[0].update(retrieved_context_ids=[3]),
    lambda a: a[0].update(retrieved_contexts=["partial snippet"]),
    lambda a: a[0].update(reference_contexts=["wrong page"]),
    lambda a: a[0].update(reference_context_ids=[1]),
    lambda a: a[0].update(reference="different"),
    lambda a: a[0].update(reference=""),
    lambda a: a[0].update(response=None),
    lambda a: a[0].update(response=float("nan")),
    lambda a: a[0].update(user_input=a[1]["user_input"]),
    lambda a: a.pop(),
    lambda a: a[0].update(extra="metric not supported"),
    lambda a: a[0].pop("response"),
])
def test_invalid_input_never_writes(tmp_path, change):
    path = mutate(tmp_path, change)
    run, output = command(tmp_path, candidate=path)
    assert run.returncode == 3, run.stderr
    assert not output.exists()


def test_explicit_empty_response_and_no_retrieval(tmp_path):
    path = mutate(tmp_path, lambda a: a[0].update(
        response="", retrieved_context_ids=[], retrieved_contexts=[]
    ))
    run, output = command(tmp_path, candidate=path)
    assert run.returncode == 0, run.stderr
    row = Evidence(output).matrix["candidate", "Q002"]
    assert row["answer_shape"] == "empty_result"
    assert not row["correct"] and not row["gold_page_hit"]


def test_exact_not_semantic(tmp_path):
    path = mutate(tmp_path, lambda a: a[1].update(
        response="7 days ", retrieved_contexts=["  Fictional handbook:   keep reports for 7 days."]
    ))
    run, output = command(tmp_path, candidate=path)
    assert run.returncode == 0, run.stderr
    assert not Evidence(output).matrix["candidate", "Q001"]["correct"]


def test_oversize_traversal_and_opt_in(tmp_path):
    huge = tmp_path / "huge.jsonl"
    huge.write_bytes(b"x" * (MAX_BYTES + 1))
    for options in ({"candidate": huge}, {"candidate": tmp_path / ".." / "unknown"},
                    {"exact": False}):
        run, output = command(tmp_path, **options)
        assert run.returncode != 0
        assert not output.exists()


def test_duplicate_json_key(tmp_path):
    path = tmp_path / "bad.jsonl"
    text = (FIXTURE / "candidate.jsonl").read_text()
    path.write_text(text.replace('"response":', '"response": "shadow", "response":', 1))
    run, output = command(tmp_path, candidate=path)
    assert run.returncode == 3
    assert not output.exists()


def test_imported_bundle_official_mcp_client(tmp_path):
    import asyncio

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    result, output = command(tmp_path)
    assert result.returncode == 0, result.stderr

    async def verify():
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(ROOT / "integration/launch.py"), "--bundle", str(output)],
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                assert len((await session.list_tools()).tools) == 7
                response = await session.call_tool("regression_report", {
                    "baseline_id": "baseline", "candidate_id": "candidate",
                })
                assert not response.isError
                assert response.structuredContent["gold_page_losses"] == ["Q002"]
                assert "not semantic or factual judgment" in response.structuredContent["warning"]
                compare = await session.call_tool("compare_case", {
                    "question_id": "Q001", "baseline_id": "baseline",
                    "candidate_id": "candidate",
                })
                assert not compare.isError
                assert compare.structuredContent["candidate"]["response"]["text"] == "14 days"
                assert compare.structuredContent["candidate"]["gold_page_hit"] is True
                assert "not semantic or factual judgment" in compare.structuredContent["warning"]

    asyncio.run(asyncio.wait_for(verify(), timeout=20))
