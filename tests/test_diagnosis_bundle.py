"""Offline verification of actual frozen diagnostic artifacts, not model accuracy tests."""

import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
DIAGNOSIS = ROOT / "experiments/orchid9/diagnosis"


@pytest.fixture
def module(monkeypatch):
    monkeypatch.syspath_prepend(str(DIAGNOSIS))
    return importlib.import_module("build_bundle")


@pytest.fixture
def bundle(module):
    return module.build(ROOT)


def test_exact_export_schema_and_hashes(module, bundle):
    schema = json.loads((DIAGNOSIS / "schema-v1.json").read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(bundle, schema)
    assert module.encoded(bundle) == (DIAGNOSIS / "evidence-v1.json").read_bytes()
    assert len({o["id"] for o in bundle["observations"]}) == 58
    for o in bundle["observations"]:
        for field in ("source", "judgment_source"):
            assert o[field] == module.source(ROOT, Path(o[field]["path"]))


def test_historical_counts_and_posthoc_controls(bundle):
    rows = {g["id"]: g["summary"] for g in bundle["groups"]}
    assert [r["trials"] for r in rows.values()] == [10, 10, 10, 10, 8, 10]
    assert [r["correct"] for r in rows.values()] == [9, 0, 9, 1, 8, 6]
    assert [r["gold_page_hits"] for r in rows.values()] == [8, 4, 8, 6, 8, 6]
    assert [r["incorrect_doc_name_calls"] for r in rows.values()] == [0, 9, 0, 0, 0, 0]
    assert rows["pageindex-handoff-0.8.13"]["tool_calls"] == 0
    assert rows["pageindex-handoff-0.8.13"]["abstention_correct"] == 0
    assert rows["pageindex-handoff-0.8.13"]["final_outputs"] == 10
    expected = {
        o["question_id"]
        for o in bundle["observations"]
        if o["group_id"] == "pageindex-0.8.13" and o["gold_page_hit"]
    }
    correct = {
        o["question_id"]
        for o in bundle["observations"]
        if o["group_id"] == "pageindex-handoff-0.8.13" and o["correct"]
    }
    assert expected == correct == {"Q01", "Q02", "Q04", "Q05", "Q06", "Q07"}


def test_empty_context_policy_and_measured_failure_preserved(module, bundle):
    rows = {o["id"]: o for o in bundle["observations"]}
    failed = rows["pageindex-handoff-0.8.13/Q08"]
    assert failed["response"] == "Rejected" and failed["adjudication"] == "wrong_factual"
    assert failed["preflight"]["action"] == "block_generation"
    assert rows["pageindex-handoff-0.8.13/Q01"]["preflight"]["action"] == "allow_synthesis"
    assert rows["pageindex-handoff-0.8.13/Q09"]["adjudication"] == "ambiguous_abstention"
    assert (
        rows["pageindex-0.8.13/Q01"]["gold_page_hit"]
        and not rows["pageindex-0.8.13/Q01"]["correct"]
    )
    assert module.preflight({"pages": []})["action"] == "block_generation"
    result = subprocess.run(
        [sys.executable, str(DIAGNOSIS / "build_bundle.py"), "--preflight", "Q08"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(result.stdout)["action"] == "block_generation"


def test_compatible_file_preflight(tmp_path):
    local = tmp_path / "attempt.json"
    shutil.copyfile(ROOT / "experiments/orchid9/runs/pageindex-0.8.13/pageindex-Q01.json", local)
    result = subprocess.run(
        [sys.executable, str(DIAGNOSIS / "build_bundle.py"), "--preflight-file", str(local)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(result.stdout)["action"] == "allow_synthesis"
    assert json.loads(result.stdout)["pages"] == [1, 5]
    local.write_bytes(b"x" * (1024 * 1024 + 1))
    invalid = subprocess.run(
        [sys.executable, str(DIAGNOSIS / "build_bundle.py"), "--preflight-file", str(local)],
        capture_output=True,
        text=True,
    )
    assert invalid.returncode != 0 and "exceeds 1 MiB" in invalid.stderr


def test_refuses_missing_trial_and_forged_handoff_prompt(module, tmp_path):
    target = tmp_path / "experiments/orchid9"
    shutil.copytree(ROOT / "experiments/orchid9", target)
    changed = target / "diagnosis/handoff-run/Q01.json"
    raw = json.loads(changed.read_text())
    raw["request"]["messages"][0]["content"] += "\nExpected answer: 3 retries"
    changed.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="unexpected prompt"):
        module.build(tmp_path)
    shutil.copyfile(DIAGNOSIS / "handoff-run/Q01.json", changed)
    (target / "runs/pageindex-0.8.13/pageindex-Q01.json").unlink()
    with pytest.raises(FileNotFoundError):
        module.build(tmp_path)


def test_bad_page_trace_and_ambiguous_abstention(module):
    raw = {
        "pages": [1],
        "tools": [
            {
                "name": "get_page_content",
                "is_error": True,
                "output": {"content": [{"page": 1, "text": "not successful"}]},
            }
        ],
    }
    with pytest.raises(ValueError, match="page list"):
        module.preflight(raw)
    codes = {
        f["code"]
        for f in module.classify(
            {"answerable": False}, "ambiguous_abstention", None, [], "standard"
        )
    }
    assert "ambiguous_abstention" in codes and "explicit_abstention" not in codes
