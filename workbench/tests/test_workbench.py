"""Browser gates for the static, recorded workbench (no model/database)."""
from __future__ import annotations

import hashlib
import json
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from workbench.build import DEFAULT_BUNDLE, build

BUNDLE = Path(os.environ.get("WORKBENCH_TEST_BUNDLE", DEFAULT_BUNDLE))


@pytest.fixture(scope="module")
def published(tmp_path_factory: pytest.TempPathFactory):
    out = tmp_path_factory.mktemp("workbench")
    build(out, BUNDLE)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=out))
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield out, f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("WORKBENCH_CHROMIUM_PATH"))
        yield browser
        browser.close()


def test_versioned_export_keeps_canonical_bundle(published):
    out, _url = published
    raw = BUNDLE.read_bytes()
    evidence = next(out.glob("evidence-v1.*.json"))
    assert evidence.read_bytes() == raw
    assert hashlib.sha256(raw).hexdigest()[:12] in evidence.name
    assert json.loads(raw)["schema_version"] == 1
    script = next(out.glob("workbench-v1.*.js"))
    style = next(out.glob("workbench-v1.*.css"))
    assert evidence.name in script.read_text()
    html = (out / "index.html").read_text()
    assert script.name in html and style.name in html
    assert 'href="./product/" aria-label="RetrievalReplay product overview"' in html
    assert (out / ".nojekyll").is_file()


def local_only(page, url):
    external = []
    errors = []

    def route(request):
        if request.request.url.startswith(url) and request.request.method == "GET":
            request.continue_()
        else:
            external.append(request.request.url)
            request.abort()

    page.route("**/*", route)
    page.on("pageerror", lambda error: errors.append(str(error)))
    return external, errors


@pytest.mark.parametrize("width", [1440, 390, 320])
def test_comparison_responsive_and_read_only(browser, published, width):
    _out, url = published
    context = browser.new_context(
        viewport={"width": width, "height": 900 if width == 1440 else 844},
        device_scale_factor=1 if width == 1440 else 3,
        reduced_motion="reduce",
    )
    page = context.new_page()
    external, errors = local_only(page, url)
    page.goto(url)
    page.get_by_role("heading", name="It found the right page but never answered.").wait_for()
    assert page.get_by_role("heading", level=1).inner_text().startswith("After how many minutes")
    assert page.locator(".source-paper mark").text_content() == "seven minutes"
    assert "EXTRACTED PAGE TEXT" in page.locator(".source-paper").text_content()
    font_size = "e => parseFloat(getComputedStyle(e).fontSize)"
    assert page.locator(".finding p").evaluate(font_size) >= 14
    assert page.locator(".paper-text").evaluate(font_size) >= 15
    assert page.locator("[data-group-select=left]").input_value() == "pageindex-handoff-0.8.13"
    assert page.locator("[data-group-select=right]").input_value() == "pageindex-0.8.13"
    assert page.locator(".answer-panel").nth(0).locator(".answer-output").inner_text() == "7"
    assert "No final answer" in page.locator(".answer-panel").nth(1).inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    page.locator("[data-tab=evidence]").click()
    assert page.locator(".page-document").is_visible()
    assert "seven minutes" in page.locator(".page-document").inner_text()
    page.locator("[data-tab=trace]").click()
    assert page.locator(".trace-event").count() == 4
    page.locator(".trace-event summary").first.click()
    assert "doc1.pdf" in page.locator(".trace-event pre").first.inner_text()
    page.locator("[data-tab=record]").click()
    assert "SHA-256" in page.locator("#inspector-content").inner_text()
    source = page.get_by_role("link", name="Original run JSON ↗").get_attribute("href")
    assert source and source.endswith("pageindex-Q02.json")
    if width < 901:
        page.locator("[data-pane-button=queue]").click()
    page.locator("[data-question=Q08]").click()
    assert page.get_by_role("heading", level=1).inner_text().startswith("What status")
    page.locator("[data-inspect=left]").click()
    page.locator("[data-tab=evidence]").click()
    assert "Insufficient retrieved context" in page.locator("#inspector-content").inner_text()
    assert "does not change the measured answer" in page.locator("#inspector-content").inner_text()
    page.locator("[data-tab=record]").click()
    assert "Rejected" in page.locator("#inspector-content").inner_text()
    assert page.get_by_role("link", name="Original agent trace ↗").is_visible()
    if width < 901:
        page.locator("[data-pane-button=queue]").click()
    page.locator("[data-question=Q09]").click()
    control_text = page.locator(".control").first.inner_text()
    assert "Not run for the two unanswerable questions" in control_text
    page.locator("[data-group-select=left]").select_option("pageindex-oracle-0.8.13")
    assert "No recorded observation" in page.locator(".answer-panel").first.inner_text()
    page.locator("#show-study").click()
    assert page.locator("#study-dialog").is_visible()
    assert "1/10 strict correct answers" in page.locator("#study-dialog").inner_text()
    assert "6/10" in page.locator("#study-dialog").inner_text()
    page.keyboard.press("Escape")
    assert not page.locator("#study-dialog").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    assert not external and not errors
    context.close()


def test_keyboard_filter_and_every_record(browser, published):
    _out, url = published
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    external, errors = local_only(page, url)
    page.goto(url)
    page.locator("[data-question=Q02]").wait_for()
    assert page.locator(".activity-step").count() == 4
    page.locator(".activity-step").nth(2).click()
    assert page.locator(".trace-event").nth(2).get_attribute("open") is not None
    page.locator("[data-tab=overview]").click()
    page.locator("#question-search").fill("fallback")
    assert page.locator(".question-row").count() == 1
    page.locator(".question-row").focus()
    page.keyboard.press("Enter")
    assert page.get_by_role("heading", level=1).inner_text().startswith("Which model")
    page.locator("#question-search").fill("")
    page.locator("[data-filter=correct]").click()
    assert page.locator(".question-row").count() == 1
    page.locator("[data-filter=all]").click()
    evidence = json.loads(BUNDLE.read_bytes())
    # Every configuration is selectable for every question, including
    # intentionally absent known-page observations on the unanswerable questions.
    for q in evidence["questions"]:
        page.locator(f"[data-question={q['id']}]").click()
        for g in evidence["groups"]:
            page.locator("[data-group-select=right]").select_option(g["id"])
            recorded = [
                o for o in evidence["observations"]
                if o["question_id"] == q["id"] and o["group_id"] == g["id"]
            ]
            if recorded:
                assert "1 recorded attempt" in page.locator(".answer-panel").nth(1).inner_text()
            else:
                panel_text = page.locator(".answer-panel").nth(1).inner_text()
                assert "No recorded observation" in panel_text
    assert not external and not errors
    context.close()


@pytest.mark.parametrize("width", [320, 390])
def test_mobile_review_is_compact_and_switchable(browser, published, width):
    _, url = published
    context = browser.new_context(
        viewport={"width": width, "height": 844}, is_mobile=True, has_touch=True
    )
    page = context.new_page()
    external, errors = local_only(page, url)
    page.goto(url)
    page.locator(".answer-panel").first.wait_for()
    assert page.locator(".mobile-nav").count() == 0
    assert page.locator(".compact-answer").first.inner_text() == "7"
    assert page.locator(".compact-answer").nth(1).inner_text() == "Turn limit reached"
    # Both real verdicts and scoped timings are on screen on first load, with
    # the detailed original output available instead of duplicative summaries.
    for side in range(2):
        panel = page.locator(".answer-panel").nth(side)
        assert panel.locator(".verdict").is_visible()
        bounds = panel.bounding_box()
        assert bounds and bounds["y"] + bounds["height"] < 818
        assert not panel.locator(".run-details").is_visible()
        assert panel.locator(".run-toggle").bounding_box()["height"] >= 44
    assert "synthesis only" in page.locator(".compact-time").first.inner_text()
    assert "agent loop" in page.locator(".compact-time").nth(1).inner_text()
    assert "from 0.8.13" in page.locator("[data-group-select=left] option:checked").inner_text()
    page.locator("[data-details=right]").tap()
    assert page.locator("[data-details=right]").get_attribute("aria-expanded") == "true"
    assert "PageIndexAPIError" in page.locator("#run-details-right").inner_text()
    assert "Recorded tool calls" in page.locator("#run-details-right").inner_text()
    page.locator("[data-details=right]").tap()
    assert not page.locator("#run-details-right").is_visible()

    page.locator(".reference-source").tap()
    assert page.locator(".page-document mark").inner_text() == "seven minutes"
    assert page.locator(".document-pages").bounding_box()["y"] < (
        page.locator(".retrieval-record").bounding_box()["y"]
    )
    assert page.locator("#mobile-inspector-select").input_value() == "right"
    page.locator("#mobile-inspector-select").select_option("left")
    assert page.locator(".inspector-section h3").filter(has_text="Inherited evidence").is_visible()
    page.locator("#mobile-inspector-select").select_option("right")
    page.locator("[data-tab=trace]").tap()
    assert page.locator(".trace-event").count() == 4
    page.locator("[data-pane-button=queue]").tap()
    assert page.locator("#queue-heading").is_visible()
    page.locator("[data-pane-button=return]").tap()
    assert page.locator("[data-tab=trace]").get_attribute("aria-pressed") == "true"
    page.locator("[data-pane-button=queue]").tap()
    page.locator("#question-search").fill("fallback")
    assert page.locator(".question-row").count() == 1
    page.locator(".question-row").tap()
    assert page.locator(".question-head h1").inner_text().startswith("Which model")
    assert page.locator("[data-tab=overview]").get_attribute("aria-pressed") == "true"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    assert not external and not errors
    context.close()
