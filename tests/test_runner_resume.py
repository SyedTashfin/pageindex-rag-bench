"""Offline runner regression tests: no model, database, network or real PDFs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from bench import metrics, run
from bench.adapters.base import Answer


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    annotations = tmp_path / "annotations"
    documents = tmp_path / "documents"
    annotations.mkdir()
    documents.mkdir()
    rows = [
        {"doc_id": "a.pdf", "question": "Same question?", "answer": "A", "evidence_pages": [1]},
        {"doc_id": "b.pdf", "question": "Same question?", "answer": "B", "evidence_pages": [2]},
        {"doc_id": "a.pdf", "question": "Same question?", "answer": "A", "evidence_pages": [1]},
    ]
    for name in ("comparable_90", "full_284"):
        (annotations / f"{name}.json").write_text(json.dumps(rows))
    (documents / "a.pdf").write_bytes(b"fixture document A")
    (documents / "b.pdf").write_bytes(b"fixture document B")
    manifest = tmp_path / "manifest.json"

    def refresh_manifest():
        entries = [
            {"doc_id": p.name, "bytes": p.stat().st_size,
             "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
            for p in sorted(documents.iterdir())
        ]
        manifest.write_text(json.dumps({"documents": entries}))

    refresh_manifest()
    calls = {"prepare": [], "answer": [], "interrupt_after": None}
    config = {
        "chat_model": "local/test",
        "embed_model": "local/test-embedding",
        "dsn": "postgresql://test:my-private-password@localhost:5433/test",
        "api_key": "do-not-export-this-api-key",
        "think": False,
    }

    class FakeSystem:
        name = "pgvector_baseline"

        def __init__(self):
            vars(self).update(config)

        def prepare(self, doc_ids, documents_dir):
            calls["prepare"].append((list(doc_ids), documents_dir))

        def answer(self, doc_id, question):
            if calls["interrupt_after"] == len(calls["answer"]):
                raise KeyboardInterrupt
            calls["answer"].append((doc_id, question))
            return Answer(response=doc_id[0].upper(), retrieved_pages=[1], latency_s=0.1)

    judge_config = {"model": "local/judge", "temperature": 0.0, "timeout_s": 120, "max_retries": 3}

    monkeypatch.setattr(run, "ANNOTATIONS_DIR", str(annotations))
    monkeypatch.setattr(run, "DOCUMENTS_DIR", str(documents))
    monkeypatch.setattr(run, "MANIFEST_PATH", str(manifest))
    monkeypatch.setattr(run, "preload_litellm", lambda: None)
    def build_fake(name):
        system = FakeSystem()
        system.name = name
        return system

    monkeypatch.setattr(run, "build_system", build_fake)
    monkeypatch.setattr(run, "default_judge", lambda: run.Judge(**judge_config))
    monkeypatch.setattr(
        run.Judge, "grade",
        lambda self, q, ref, response: (
            ref == response, {"prompt_tokens": 1, "completion_tokens": 1}
        ),
    )
    out = tmp_path / "run.json"
    argv = ["--system", "pgvector_baseline", "--set", "comparable_90", "--out", str(out)]

    def partial():
        calls["interrupt_after"] = 1
        with pytest.raises(KeyboardInterrupt):
            run.main(argv)
        calls.update(prepare=[], answer=[], interrupt_after=None)
        return out.read_bytes()

    return {
        "out": out, "argv": argv, "calls": calls, "config": config, "partial": partial,
        "annotations": annotations, "documents": documents, "manifest": manifest,
        "rows": rows, "refresh_manifest": refresh_manifest, "judge_config": judge_config,
    }


def test_precise_resume_preserves_header_and_duplicate_case_identity(scenario):
    s = scenario
    first = json.loads(s["partial"]())
    assert len(first["results"]) == 1
    assert "summary" not in first["run"]
    assert run.main(s["argv"]) == 0
    final = json.loads(s["out"].read_bytes())
    # Same question in different documents (and an identical repeated row in
    # the same document) remains a distinct ordered case, not a string-key map.
    assert s["calls"]["answer"] == [("b.pdf", "Same question?"), ("a.pdf", "Same question?")]
    assert final["results"][0] == first["results"][0]
    assert [r["doc_id"] for r in final["results"]] == ["a.pdf", "b.pdf", "a.pdf"]
    assert [metrics.QuestionResult(**r).response for r in final["results"]] == ["A", "B", "A"]
    assert final["run"]["started_at"] == first["run"]["started_at"]
    assert final["run"]["fingerprint"] == first["run"]["fingerprint"]
    assert len(set(final["run"]["fingerprint"]["spec"]["case_ids"])) == 3
    assert final["run"]["summary"]["n_total"] == 3
    assert final["run"]["summary"]["accuracy"] == 1.0
    before = s["out"].read_bytes()
    assert b"my-private-password" not in before
    assert b"do-not-export-this-api-key" not in before
    assert b"postgresql://" not in before
    s["calls"].update(prepare=[], answer=[])
    assert run.main(s["argv"]) == 0
    assert s["calls"]["prepare"] == [] and s["calls"]["answer"] == []
    assert s["out"].read_bytes() == before


@pytest.mark.parametrize("change", [
    "judge", "judge_settings", "no_judge", "limit", "same_cases_limit", "set",
    "system", "chat_model", "dsn",
    "fixture_bytes", "annotation", "case_order", "annotation_bytes", "endpoint",
])
def test_incompatible_resume_is_refused_before_preparation(scenario, change, monkeypatch):
    s = scenario
    before = s["partial"]()
    argv = list(s["argv"])
    if change == "judge":
        argv += ["--judge-model", "another/local/judge"]
    elif change == "judge_settings":
        s["judge_config"]["temperature"] = 0.4
    elif change == "no_judge":
        argv += ["--no-judge"]
    elif change == "limit":
        argv += ["--limit", "2"]
    elif change == "same_cases_limit":
        argv += ["--limit", "99"]
    elif change == "system":
        argv[argv.index("--system") + 1] = "pageindex_local"
    elif change == "set":
        argv[argv.index("--set") + 1] = "full_284"
    elif change == "chat_model":
        s["config"]["chat_model"] = "local/new"
    elif change == "dsn":
        s["config"]["dsn"] = s["config"]["dsn"].replace("my-private-password", "new-password")
    elif change == "fixture_bytes":
        (s["documents"] / "a.pdf").write_bytes(b"changed, newly pinned fixture bytes")
        s["refresh_manifest"]()
    elif change == "annotation":
        s["rows"][0]["answer"] = "changed expected reference"
        (s["annotations"] / "comparable_90.json").write_text(json.dumps(s["rows"]))
    elif change == "case_order":
        (s["annotations"] / "comparable_90.json").write_text(
            json.dumps([s["rows"][1], s["rows"][0], s["rows"][2]])
        )
    elif change == "annotation_bytes":
        (s["annotations"] / "comparable_90.json").write_text(json.dumps(s["rows"], indent=4))
    elif change == "endpoint":
        monkeypatch.setenv("OLLAMA_API_BASE", "http://different.local")
    with pytest.raises(SystemExit, match="incompatible checkpoint fingerprint"):
        run.main(argv)
    assert s["out"].read_bytes() == before
    assert s["calls"]["prepare"] == [] and s["calls"]["answer"] == []


def test_unpinned_document_bytes_refused(scenario):
    s = scenario
    before = s["partial"]()
    (s["documents"] / "a.pdf").write_bytes(b"modified bytes without manifest update")
    with pytest.raises(SystemExit, match="differs from the corpus manifest"):
        run.main(s["argv"])
    assert s["out"].read_bytes() == before
    assert s["calls"]["prepare"] == [] and s["calls"]["answer"] == []


@pytest.mark.parametrize("raw", [
    b"not-json",
    b'{"run":{},"run":{},"results":[]}',
    b'{"run":{"system":"pgvector_baseline"},"results":[]}',
])
def test_legacy_or_invalid_checkpoint_precedes_adapter_construction(scenario, monkeypatch, raw):
    s = scenario
    s["out"].write_bytes(raw)
    monkeypatch.setattr(run, "build_system", lambda name: pytest.fail("adapter constructed"))
    monkeypatch.setattr(run, "preload_litellm", lambda: pytest.fail("model preload invoked"))
    with pytest.raises(SystemExit, match="Run refused:"):
        run.main(s["argv"])
    assert s["out"].read_bytes() == raw


@pytest.mark.parametrize("change", [
    "fingerprint", "header", "missing_field", "wrong_case", "duplicate_case",
    "counter_type", "nonfinite", "wrong_summary", "timestamp",
])
def test_malformed_fingerprinted_rows_refused(scenario, change):
    s = scenario
    payload = json.loads(s["partial"]())
    if change == "fingerprint":
        payload["run"]["fingerprint"]["spec"]["no_judge"] = True
    elif change == "header":
        payload["run"]["judge_model"] = "unrelated"
    elif change == "missing_field":
        del payload["results"][0]["response"]
    elif change == "wrong_case":
        payload["results"][0]["doc_id"] = "b.pdf"
    elif change == "duplicate_case":
        payload["results"].append(payload["results"][0])
    elif change == "counter_type":
        payload["results"][0]["completion_tokens"] = "1"
    elif change == "nonfinite":
        payload["results"][0]["latency_s"] = float("nan")
    elif change == "wrong_summary":
        payload["run"]["summary"] = {}
    elif change == "timestamp":
        payload["run"]["started_at"] = "yesterday-ish"
    before = json.dumps(payload).encode()
    s["out"].write_bytes(before)
    with pytest.raises(SystemExit, match="Run refused:"):
        run.main(s["argv"])
    assert s["out"].read_bytes() == before
    assert s["calls"]["prepare"] == [] and s["calls"]["answer"] == []


def test_prepare_only_does_not_create_checkpoint(scenario):
    s = scenario
    assert run.main([*s["argv"], "--prepare-only"]) == 0
    assert s["calls"]["prepare"]
    assert not s["calls"]["answer"]
    assert not s["out"].exists()


def test_incompatible_prepare_only_refused(scenario):
    s = scenario
    before = s["partial"]()
    with pytest.raises(SystemExit, match="incompatible checkpoint fingerprint"):
        run.main([*s["argv"], "--prepare-only", "--limit", "1"])
    assert s["out"].read_bytes() == before
    assert not s["calls"]["prepare"]


def test_atomic_checkpoint_write_failure_keeps_previous_bytes(tmp_path, monkeypatch):
    out = tmp_path / "run.json"
    out.write_bytes(b"previous output")
    attempts = []

    def interrupted_replace(src, dest):
        attempts.append((Path(src), Path(dest)))
        assert Path(src).parent == out.parent
        assert json.loads(Path(src).read_text()) == {"run": {}, "results": []}
        raise OSError("simulated failure before atomic replacement")

    monkeypatch.setattr(run.os, "replace", interrupted_replace)
    with pytest.raises(OSError, match="simulated failure"):
        run.save(str(out), {}, [])
    assert attempts
    assert out.read_bytes() == b"previous output"
    assert list(tmp_path.iterdir()) == [out]


def test_atomic_checkpoint_writes_relative_filename(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run.save("relative.json", {"ok": True}, [])
    assert json.loads(Path("relative.json").read_text()) == {"run": {"ok": True}, "results": []}


def test_corrupt_completed_summary_is_refused(scenario):
    s = scenario
    assert run.main(s["argv"]) == 0
    payload = json.loads(s["out"].read_bytes())
    payload["run"]["summary"]["accuracy"] = 0.0
    before = json.dumps(payload).encode()
    s["out"].write_bytes(before)
    s["calls"].update(prepare=[], answer=[])
    with pytest.raises(SystemExit, match="summary disagrees with observations"):
        run.main(s["argv"])
    assert s["out"].read_bytes() == before
    assert not s["calls"]["prepare"] and not s["calls"]["answer"]


def test_run_to_markdown_report_partial_complete_and_legacy(scenario, monkeypatch, tmp_path):
    from bench import report

    s = scenario
    partial = json.loads(s["partial"]())
    archive = tmp_path / "raw"
    archive.mkdir()
    (archive / "partial.json").write_text(json.dumps(partial))
    assert run.main(s["argv"]) == 0
    complete = json.loads(s["out"].read_bytes())
    # Demonstrate the report recomputes from observations, not the header summary.
    complete["run"]["summary"]["accuracy"] = 0.0
    (archive / "complete.json").write_text(json.dumps(complete))
    legacy = json.loads(json.dumps(partial))
    del legacy["run"]["fingerprint"]
    legacy["run"]["config"]["dsn"] = "postgresql://test:legacy-secret@localhost"
    legacy["run"]["config"]["api_key"] = "legacy-api-key"
    (archive / "legacy.json").write_text(json.dumps(legacy))
    markdown = tmp_path / "report.md"
    monkeypatch.setattr(report, "RAW_DIR", str(archive))
    monkeypatch.setattr(report, "OUT_PATH", str(markdown))
    assert report.main([]) == 0
    body = markdown.read_text()
    assert "| Complete | 3/3 | 3 | 1.000 |" in body
    assert "| Partial | 1/3 | 1 | 1.000 |" in body
    assert "Documents recorded: 1 of 2 intended" in body
    assert "Fingerprint v1 recorded (not revalidated)" in body
    assert "Legacy (unverified)" in body
    assert "legacy-secret" not in body and "legacy-api-key" not in body
    assert "my-private-password" not in body and "do-not-export-this-api-key" not in body
    assert "postgresql://" not in body
    assert "local/test" in body
    assert "identical across systems" not in body
    runs = {Path(item["_path"]).name: item for item in report.load_runs()}
    assert runs["partial.json"]["_scope"] != runs["complete.json"]["_scope"]
    assert runs["legacy.json"]["_scope"] == "unverified"


def test_report_rejects_mislabeled_rows(scenario, monkeypatch, tmp_path):
    from bench import report

    s = scenario
    legacy = json.loads(s["partial"]())
    legacy["run"]["system"] = "pageindex_local"
    archive = tmp_path / "raw"
    archive.mkdir()
    (archive / "legacy.json").write_text(json.dumps(legacy))
    markdown = tmp_path / "report.md"
    markdown.write_text("existing report")
    monkeypatch.setattr(report, "RAW_DIR", str(archive))
    monkeypatch.setattr(report, "OUT_PATH", str(markdown))
    with pytest.raises(SystemExit, match="system/set disagrees with run header"):
        report.main([])
    assert markdown.read_text() == "existing report"


def test_report_marks_changed_fingerprinted_header_unverified(scenario, monkeypatch, tmp_path):
    from bench import report

    s = scenario
    payload = json.loads(s["partial"]())
    payload["run"]["judge_model"] = "unrelated/new-judge"
    archive = tmp_path / "raw"
    archive.mkdir()
    (archive / "changed.json").write_text(json.dumps(payload))
    monkeypatch.setattr(report, "RAW_DIR", str(archive))
    runs = report.load_runs()
    assert runs[0]["_provenance"] == "Fingerprint/header mismatch (unverified)"
    assert runs[0]["_scope"] == "unverified"
