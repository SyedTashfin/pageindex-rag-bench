"""Portable (local-only) browser build and independent evidence contract gates."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from workbench.build import REPO, build

EXAMPLE = REPO / "integration/examples/minimal-bundle.json"


def serve(output: Path):
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=output)
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://127.0.0.1:{server.server_port}/"


@pytest.fixture
def portable(tmp_path):
    output = tmp_path / "review"
    build(output, EXAMPLE, portable=True)
    server, thread, url = serve(output)
    try:
        yield output, url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("WORKBENCH_CHROMIUM_PATH"))
        yield browser
        browser.close()


def guard(page, url):
    external, errors = [], []

    def route(request):
        if request.request.url.startswith(url) and request.request.method == "GET":
            request.continue_()
        else:
            external.append(request.request.url)
            request.abort()

    page.route("**/*", route)
    page.on("pageerror", lambda error: errors.append(str(error)))
    return external, errors


def test_portable_build_preserves_exact_input_omits_product_and_external_links(portable):
    output, _ = portable
    assert next(output.glob("evidence-v1.*.json")).read_bytes() == EXAMPLE.read_bytes()
    assert not (output / "product").exists()
    assert not (output / ".nojekyll").exists()
    html = (output / "index.html").read_text()
    assert 'data-portable="true"' in html
    assert "Content-Security-Policy" in html
    assert hashlib.sha256(EXAMPLE.read_bytes()).hexdigest() in html
    assert "github.com" not in html
    assert "Orchid-9" not in html
    assert "./product/" not in html


@pytest.mark.parametrize("width", [1440, 390, 320])
def test_generic_fixture_end_to_end(browser, portable, width):
    _, url = portable
    ctx = browser.new_context(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    page = ctx.new_page()
    external, errors = guard(page, url)
    page.goto(url)
    page.get_by_role("heading", name="Producer-adjudicated incorrect answer.").wait_for()
    assert "retention period" in page.get_by_role("heading", level=1).inner_text()
    assert page.locator("[data-group-select=left]").input_value() == "retention-baseline"
    assert page.locator("[data-group-select=right]").input_value() == "retention-candidate"
    assert page.locator(".answer-panel").nth(0).locator(".answer-output").text_content() == "7 days"
    assert (
        page.locator(".answer-panel").nth(1).locator(".answer-output").text_content() == "14 days"
    )
    assert page.locator(".answer-panel").nth(0).locator(".verdict").inner_text() == "Correct answer"
    assert (
        page.locator(".answer-panel").nth(1).locator(".verdict").inner_text() == "Incorrect answer"
    )
    assert not page.locator("a[href]").count()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    page.locator("[data-tab=evidence]").click()
    assert "seven days" in page.locator(".page-document").inner_text()
    assert "Declared SHA-256" in page.locator(".page-document").inner_text()
    page.locator("[data-tab=trace]").click()
    assert "No tool-call events were recorded" in page.locator("#inspector-content").inner_text()
    page.locator("[data-tab=record]").click()
    assert "14 days" in page.locator("#inspector-content").inner_text()
    assert "Producer-declared metadata" in page.locator("#inspector-content").inner_text()
    assert (
        "integration/examples/minimal-source.json"
        in page.locator("#inspector-content").inner_text()
    )
    assert not page.locator("a[href]").count()
    page.locator("#show-study").click()
    study = page.locator("#study-dialog")
    assert "2 executed records" in study.inner_text()
    assert hashlib.sha256(EXAMPLE.read_bytes()).hexdigest() in study.inner_text()
    assert "1/1" in study.inner_text() and "0/1" in study.inner_text()
    assert "PageIndex" not in study.inner_text()
    page.keyboard.press("Escape")
    assert not external and not errors
    ctx.close()


@pytest.mark.parametrize("status", ["missing", "not_run", "single"])
def test_missing_or_unexecuted_groups_never_count_as_failures(browser, tmp_path, status):
    d = json.loads(EXAMPLE.read_text())
    if status in ("missing", "single"):
        d["observations"].pop()
        if status == "single":
            d["groups"].pop()
    else:
        d["observations"][1]["raw_status"] = "not_run_unavailable"
    fixture = tmp_path / "fixture.json"
    fixture.write_text(json.dumps(d))
    output = tmp_path / "review"
    build(output, fixture, portable=True)
    server, thread, url = serve(output)
    try:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        external, errors = guard(page, url)
        page.goto(url)
        page.locator(".answer-panel").first.wait_for()
        if status == "single":
            assert page.locator("[data-group-select=left]").is_disabled()
            assert page.locator("[data-group-select=right]").input_value() == "retention-baseline"
        else:
            assert "No executed observation" in page.locator(".finding").inner_text()
            page.locator("[data-filter=failed]").click()
            assert page.locator(".question-row").count() == 0
            page.locator("[data-tab=evidence]").click()
            assert (
                "Reference pages remain available"
                in page.locator("#inspector-content").inner_text()
            )
            assert "seven days" in page.locator(".page-document").inner_text()
        assert not external and not errors
        page.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_portable_source_and_tool_trace_are_literal_untrusted_text(browser, tmp_path):
    d = json.loads(EXAMPLE.read_text())
    literal = (
        '<img src="https://invalid.example/pixel" onerror="alert(1)">'
        "\n9\nFictional benchmark fixture"
    )
    d["pages"][0]["text"] = literal
    d["observations"][1]["tool_events"] = [
        {
            "index": 1,
            "name": "producer-tool",
            "arguments": {"q": "retention"},
            "is_error": False,
            "returned_pages": [1],
            "output": {"text": "<script>alert(1)</script>"},
        }
    ]
    d["observations"][1]["retrieval_sources"] = [{"unexpected": "generic producer metadata"}]
    fixture = tmp_path / "fixture.json"
    fixture.write_text(json.dumps(d))
    output = tmp_path / "review"
    build(output, fixture, portable=True)
    server, thread, url = serve(output)
    try:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        external, errors = guard(page, url)
        page.goto(url)
        page.locator(".answer-panel").first.wait_for()
        assert page.locator(".source-paper .paper-text").text_content() == literal
        assert not page.locator(".source-paper img").count()
        page.locator("[data-tab=evidence]").click()
        assert page.locator(".page-document .page-text").text_content() == literal
        page.locator("[data-tab=trace]").click()
        page.locator(".trace-event summary").first.click()
        assert "<script>alert(1)</script>" in page.locator(".trace-event pre").last.inner_text()
        assert not external and not errors
        page.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_portable_browser_refuses_non_loopback_before_fetch(browser, portable):
    output, _ = portable
    page = browser.new_page()
    requests = []

    def route(request):
        path = request.request.url.replace("http://non-loopback.invalid/", "")
        requests.append(path)
        file = output / (path or "index.html")
        kind = (
            "text/html" if not path else "text/javascript" if path.endswith(".js") else "text/css"
        )
        request.fulfill(status=200, body=file.read_bytes(), content_type=kind)

    page.route("http://non-loopback.invalid/**", route)
    page.goto("http://non-loopback.invalid/")
    page.get_by_text("Portable review requires a loopback HTTP server", exact=False).wait_for()
    assert not any(path.endswith(".json") for path in requests)
    page.close()


def test_invalid_oversized_and_noncanonical_public_builds_fail_before_writing(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    output = tmp_path / "not-created"
    with pytest.raises(ValueError):
        build(output, bad, portable=True)
    assert not output.exists()
    bad.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match="2 MiB"):
        build(output, bad, portable=True)
    assert not output.exists()
    with pytest.raises(ValueError, match="--portable"):
        build(output, EXAMPLE)
    assert not output.exists()
    output.mkdir()
    existing = output / "do-not-touch"
    existing.write_text("unchanged")
    with pytest.raises(ValueError, match="new or empty"):
        build(output, EXAMPLE, portable=True)
    assert list(output.iterdir()) == [existing] and existing.read_text() == "unchanged"
    cli = subprocess.run(
        [
            sys.executable,
            str(REPO / "workbench/build.py"),
            "--portable",
            "--bundle",
            str(bad),
            "--output",
            str(tmp_path / "cli-output"),
        ],
        capture_output=True,
        text=True,
    )
    assert cli.returncode == 2 and not (tmp_path / "cli-output").exists()


def test_native_ragas_import_review_in_browser(tmp_path, browser):
    example = REPO / "integration/examples/ragas"
    bundle = tmp_path / "imported.json"
    imported = subprocess.run([
        sys.executable, "-m", "integration.import_ragas",
        "--baseline", str(example / "baseline.jsonl"),
        "--candidate", str(example / "candidate.jsonl"),
        "--pages", str(example / "handbook.txt"), "--output", str(bundle), "--exact-match",
    ], cwd=REPO, capture_output=True, text=True)
    assert imported.returncode == 0, imported.stderr
    output = tmp_path / "review"
    build(output, bundle, portable=True)
    server, thread, url = serve(output)
    try:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        external, errors = guard(page, url)
        page.goto(url)
        page.get_by_role("heading", name="Producer-adjudicated incorrect answer.").wait_for()
        assert "How long" in page.get_by_role("heading", level=1).inner_text()
        assert "Exact-match baseline" in page.locator(
            "[data-group-select=left] option:checked"
        ).inner_text()
        assert "Exact-match candidate" in page.locator(
            "[data-group-select=right] option:checked"
        ).inner_text()
        assert page.locator(".answer-output").nth(0).text_content() == "7 days"
        assert page.locator(".answer-output").nth(1).text_content() == "14 days"
        page.locator("[data-tab=evidence]").click()
        assert "keep reports for 7 days" in page.locator(".page-document").inner_text()
        page.locator("[data-tab=record]").click()
        assert "Exact string equality" in page.locator("#inspector-content").inner_text()
        assert not external and not errors
        page.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
