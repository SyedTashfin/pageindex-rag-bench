from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from integration.evidence import DEFAULT_BUNDLE, MAX_BYTES, Evidence, EvidenceError

ROOT = Path(__file__).resolve().parents[2]
MINIMAL = ROOT / "integration/examples/minimal-bundle.json"
DIGEST = "2029e6ec8e6e0a29577b37e23ec7899c6dfc4dd261634e0f4d9f3493ad628737"


def load_fixture() -> dict:
    return json.loads(MINIMAL.read_text())


def save_fixture(tmp_path: Path, data: dict) -> Path:
    p = tmp_path / "test.json"
    p.write_text(json.dumps(data))
    return p


def test_canonical_recomputed_summary_and_scopes():
    x = Evidence(DEFAULT_BUNDLE)
    summary = x.summary()
    assert summary["bundle_sha256"] == DIGEST
    groups = {g["id"]: g["metrics"] for g in summary["groups"]}
    assert sum(m["recordings"] for m in groups.values()) == 58
    field_map = {
        "recordings": "trials", "correct": "correct",
        "factual_correct": "factual_correct", "factual_total": "factual_total",
        "abstention_correct": "abstention_correct", "unanswerable_total": "unanswerable_total",
        "gold_page_hits": "gold_page_hits", "gold_page_total": "gold_page_total",
        "substantive_outputs": "final_outputs", "median_recorded_seconds": "median_elapsed_s",
        "tool_errors": "tool_errors",
    }
    for g in x.data["groups"]:
        for derived_key, original_key in field_map.items():
            assert groups[g["id"]][derived_key] == g["summary"][original_key]

    assert groups["pageindex-0.8.13"]["correct"] == 1
    assert groups["pageindex-handoff-0.8.13"]["correct"] == 6
    assert groups["pageindex-oracle-0.8.13"]["correct"] == 8
    assert groups["pgvector-0.8.13"]["correct"] == 9
    comparison = x.regression_report("pageindex-0.8.13", "pageindex-handoff-0.8.13")
    assert comparison["decision"] == "review_scope_mismatch"
    assert len(comparison["correctness_improvements"]) == 5
    assert x.evidence_preflight("Q08", "pageindex-handoff-0.8.13")["action"] == "block_generation"
    assert x.evidence_preflight("Q02", "pageindex-handoff-0.8.13")["action"] == "allow_review"


def test_generic_fixture_reports_real_paired_regression():
    x = Evidence(MINIMAL)
    report = x.regression_report("retention-baseline", "retention-candidate")
    assert report["decision"] == "review_observed_regression"
    assert report["correctness_regressions"] == ["retention-check"]
    assert report["gold_page_losses"] == []
    assert report["complete_pairs"]
    assert report["baseline_paired_metrics"]["correct"] == 1
    assert report["candidate_paired_metrics"]["correct"] == 0
    assert x.regression_report("retention-candidate", "retention-baseline")[
        "decision"
    ] == "no_observed_regression_on_recorded_cases"


def test_missing_pair_and_supplied_control_do_not_pass(tmp_path):
    d = load_fixture()
    d["observations"].pop()
    x = Evidence(save_fixture(tmp_path, d))
    result = x.regression_report("retention-baseline", "retention-candidate")
    assert result["decision"] == "review_incomplete_pairs"
    assert result["candidate_missing"] == ["retention-check"]
    result = x.compare_case("retention-check", "retention-baseline", "retention-candidate")
    assert result["candidate"] is None
    d["groups"][1]["mode"] = "oracle"
    x = Evidence(save_fixture(tmp_path, d))
    assert x.regression_report("retention-baseline", "retention-candidate")[
        "decision"
    ] == "review_scope_mismatch"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["observations"].append(d["observations"][0]),
        lambda d: d["observations"][0].update(question_id="missing"),
        lambda d: d["observations"][0].update(retrieved_pages=[2]),
        lambda d: d["observations"][0].update(gold_page_hit=False),
        lambda d: d["observations"][0]["source"].update(path="../../secret"),
        lambda d: d["observations"][0]["source"].update(path="https://example.test/record"),
        lambda d: d["observations"][0].update(correct=False),
        lambda d: d["observations"][0].update(adjudication="correct_abstention"),
        lambda d: d["observations"][0].update(raw_status="not_run"),
        lambda d: d["dataset"].update(page_count=2),
        lambda d: d["questions"][0].update(answerable=False),
        lambda d: d["observations"][0].update(reference_pages=[]),
        lambda d: d["dataset"].update(document_path="/etc/passwd"),
    ],
)
def test_inconsistent_data_fails_closed(tmp_path, change):
    data = load_fixture()
    change(data)
    with pytest.raises(EvidenceError):
        Evidence(save_fixture(tmp_path, data))



def test_not_run_is_missing_not_failure(tmp_path):
    d = load_fixture()
    d["observations"][1]["raw_status"] = "not_run_unavailable"
    x = Evidence(save_fixture(tmp_path, d))
    report = x.regression_report("retention-baseline", "retention-candidate")
    assert report["decision"] == "review_incomplete_pairs"
    assert report["correctness_regressions"] == []
    assert report["candidate_missing"] == ["retention-check"]
    assert x.list_cases("retention-candidate", only_failures=True, offset=0, limit=1)["total"] == 0
    candidate = next(g for g in x.summary()["groups"] if g["id"] == "retention-candidate")
    assert candidate["metrics"]["not_run_records"] == 1
    assert x.evidence_preflight("retention-check", "retention-candidate")[
        "action"
    ] == "block_generation"


def test_json_limits(tmp_path):
    p = tmp_path / "oversized.json"
    p.write_bytes(b"a" * (MAX_BYTES + 1))
    with pytest.raises(EvidenceError, match="2 MiB"):
        Evidence(p)
    p.write_text('{"same":1,"same":2}')
    with pytest.raises(EvidenceError, match="Duplicate JSON key"):
        Evidence(p)
    p.write_text("["*34 + "0" + "]"*34)
    with pytest.raises(EvidenceError, match="nesting"):
        Evidence(p)
    p.write_text('{"bad":1e999}')
    with pytest.raises(EvidenceError, match="Non-finite"):
        Evidence(p)


def test_pagination_truncation_and_empty_context(tmp_path):
    d = load_fixture()
    d["pages"][0]["text"] = "x" * 8001
    x = Evidence(save_fixture(tmp_path, d))
    p = x.read_page(1)
    assert p["excerpt"]["truncated"]
    assert p["next_offset"] == 4000
    assert x.read_page(1, 8000)["excerpt"]["text"] == "x"
    assert x.list_cases("retention-candidate", only_failures=True, offset=0, limit=1)[
        "cases"
    ][0]["question_id"] == "retention-check"
    with pytest.raises(EvidenceError):
        x.read_page(99)
    with pytest.raises(EvidenceError):
        x.list_cases("retention-candidate", only_failures=True, offset=0, limit=99)


def test_cli_exit_codes():
    args = [sys.executable, "-m", "integration.report", "--bundle", str(MINIMAL),
            "--baseline", "retention-baseline", "--candidate", "retention-candidate"]
    review = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=10)
    assert review.returncode == 2
    assert json.loads(review.stdout)["decision"] == "review_observed_regression"
    args[-3], args[-1] = args[-1], args[-3]
    clean = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=10)
    assert clean.returncode == 0
    args[-1] = "unknown"
    invalid = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=10)
    assert invalid.returncode == 3
    assert json.loads(invalid.stderr)["decision"] == "invalid_input"


def test_official_mcp_client_end_to_end():
    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(ROOT / "integration/launch.py"), "--bundle", str(DEFAULT_BUNDLE)],
            cwd=str(ROOT.parent),
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                assert init.protocolVersion
                tools = (await session.list_tools()).tools
                assert len(tools) == 7
                assert all(t.annotations.readOnlyHint for t in tools)
                assert all(t.annotations.openWorldHint is False for t in tools)
                assert all(t.outputSchema for t in tools)

                async def call(name, arguments=None):
                    res = await session.call_tool(name, arguments=arguments or {})
                    assert not res.isError
                    assert res.structuredContent["bundle_sha256"] == DIGEST
                    return res.structuredContent

                summary = await call("study_summary")
                assert len(summary["groups"]) == 6
                cases = await call("list_cases", {"group_id": "pageindex-0.8.13",
                                                   "limit": 1})
                assert cases["next_offset"] == 1
                comparison = await call(
                    "compare_case", {"question_id": "Q02", "baseline_id": "pageindex-0.8.13",
                                     "candidate_id": "pageindex-handoff-0.8.13"}
                )
                assert comparison["baseline"]["gold_page_hit"]
                assert comparison["baseline"]["adjudication"] == "turn_budget"
                assert comparison["candidate"]["response"]["text"] == "7"
                page = await call("read_page", {"page": 2})
                assert "seven minutes" in page["excerpt"]["text"]
                event = await call(
                    "read_tool_event", {"question_id": "Q02", "group_id": "pageindex-0.8.13",
                                        "index": 3}
                )
                assert event["returned_pages"] == [2, 7]
                preflight = await call(
                    "evidence_preflight", {"question_id": "Q08",
                                           "group_id": "pageindex-handoff-0.8.13"}
                )
                assert preflight["action"] == "block_generation"
                report = await call(
                    "regression_report", {"baseline_id": "pageindex-0.8.13",
                                          "candidate_id": "pageindex-handoff-0.8.13"}
                )
                assert report["decision"] == "review_scope_mismatch"
                for name, args in [
                    ("read_page", {"page": "/etc/passwd"}),
                    ("read_page", {"page": 999}),
                    ("list_cases", {"group_id": "unknown"}),
                    ("read_tool_event", {"question_id": "Q02", "group_id": "pageindex-0.8.13",
                                         "index": 99}),
                ]:
                    result = await session.call_tool(name, args)
                    assert result.isError
    asyncio.run(asyncio.wait_for(run(), timeout=20))


def test_mcp_startup_rejects_bad_bundle_on_stderr(tmp_path):
    bad = tmp_path / "invalid.json"
    bad.write_text("{}")
    run = subprocess.run(
        [sys.executable, "-m", "integration.server", "--bundle", str(bad)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert run.returncode == 2
    assert run.stdout == ""
    assert "Evidence rejected" in run.stderr
