"""Product landing page: actual data, static hosting, and mobile interaction."""
from __future__ import annotations

import hashlib
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest
from playwright.sync_api import sync_playwright

from workbench.build import DEFAULT_BUNDLE, build


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("WORKBENCH_CHROMIUM_PATH"))
        yield browser
        browser.close()


@pytest.fixture(scope="module")
def published_product(tmp_path_factory: pytest.TempPathFactory):
    out = tmp_path_factory.mktemp("product")
    build(out, DEFAULT_BUNDLE)
    handler = partial(SimpleHTTPRequestHandler, directory=out)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield out, f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)


def test_product_export_reuses_canonical_bundle(published_product):
    out, _url = published_product
    bundle = next(out.glob("evidence-v1.*.json"))
    html = (out / "product" / "index.html").read_text()
    script = next((out / "product").glob("product-v1.*.js"))
    style = next((out / "product").glob("product-v1.*.css"))
    assert script.name in html and style.name in html
    assert f"../{bundle.name}" in script.read_text()
    assert hashlib.sha256(script.read_bytes()).hexdigest()[:12] in script.name
    assert hashlib.sha256(style.read_bytes()).hexdigest()[:12] in style.name
    assert bundle.read_bytes() == DEFAULT_BUNDLE.read_bytes()
    for name in ("workbench-desktop", "workbench-mobile"):
        image = next((out / "product").glob(f"{name}.*.png"))
        assert image.name in html
        assert hashlib.sha256(image.read_bytes()).hexdigest()[:12] in image.name


@pytest.mark.parametrize("width", [1440, 390, 320])
def test_product_responsive_real_explainer(browser, published_product, width):
    _out, url = published_product
    context = browser.new_context(
        viewport={"width": width, "height": 900 if width == 1440 else 844},
        device_scale_factor=1 if width == 1440 else 2,
        reduced_motion="reduce",
    )
    page = context.new_page()
    page.set_default_timeout(5000)
    external, errors = [], []

    def route(request):
        if request.request.url.startswith(url) and request.request.method == "GET":
            request.continue_()
        else:
            external.append(request.request.url)
            request.abort()

    page.route("**/*", route)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{url}product/")
    page.locator(".demo[data-loaded=true]").wait_for()
    preview = page.locator(".product-preview img")
    assert preview.evaluate("(img) => img.complete && img.naturalWidth > 1000")
    selected = preview.evaluate("(img) => img.currentSrc")
    assert ("workbench-desktop" if width == 1440 else "workbench-mobile") in selected
    assert page.title().startswith("RetrievalReplay")
    assert page.get_by_role("heading", level=1).inner_text().startswith("Debug document AI")
    assert "secondary on-call" in page.locator("[data-question]").inner_text()
    assert page.locator("[data-handoff-answer]").inner_text() == "7 minutes"
    assert "No final answer" in page.locator("#demo-compare").inner_text()
    assert page.locator("[data-total]").inner_text() == "58"
    assert page.locator('[data-result="agent"]').inner_text() == "1/10"
    assert page.locator('[data-result="handoff"]').inner_text() == "6/10"
    assert page.locator('[data-result="baseline"]').inner_text() == "9/10"
    page.locator("#tab-trace").click()
    assert page.locator(".trace-list li").count() == 4
    assert "p. 2, 7" in page.locator(".trace-hit").inner_text()
    page.keyboard.press("ArrowRight")
    assert page.locator("#tab-evidence").get_attribute("aria-selected") == "true"
    assert page.locator("[data-excerpt] mark").inner_text() == "seven minutes"
    assert "7 minutes" in page.locator("[data-reference]").inner_text()
    page.keyboard.press("Home")
    assert page.locator("#tab-compare").get_attribute("aria-selected") == "true"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    page.locator(".hero-actions .button-primary").click()
    assert page.url == url
    page.locator("[data-question=Q02]").wait_for(state="attached")
    assert not errors and not external
    context.close()
