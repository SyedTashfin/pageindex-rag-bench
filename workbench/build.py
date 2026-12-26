"""Build the read-only, content-addressed Workbench for static hosting."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
DEFAULT_BUNDLE = REPO / "experiments" / "orchid9" / "diagnosis" / "evidence-v1.json"


def hashed_name(name: str, content: bytes) -> str:
    path = Path(name)
    return f"{path.stem}.{hashlib.sha256(content).hexdigest()[:12]}{path.suffix}"


def portable_bytes(bundle: Path) -> bytes:
    # Direct script launch does not necessarily have the repository on sys.path.
    if not __package__:
        sys.path.insert(0, str(REPO))
    try:
        from integration.evidence import MAX_BYTES, Evidence
    except ImportError as exc:
        raise ValueError(
            "Portable mode requires jsonschema; install integration/requirements.txt"
        ) from exc
    validated = Evidence(bundle)
    # Copy the exact validated original bytes, not a rewritten or augmented dataset.
    with bundle.open("rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != validated.sha256:
        raise ValueError("Bundle changed during validation; retry with a stable local file")
    return raw


def local_html(html: str, digest: str) -> str:
    """Strip canonical-only branding, links and product route before first render."""
    html = html.replace("<body>", f'<body data-portable="true" data-bundle-sha="{digest}">')
    html = html.replace(
        "Inspect real recorded RAG answers, retrieval evidence and failure modes "
        "from the synthetic Orchid-9 study.",
        "Review a validated, locally supplied recorded evidence snapshot.",
    )
    html = html.replace(
        "RetrievalReplay — Failure workbench", "RetrievalReplay — Local evidence review"
    )
    # These are fixed source markup replacements, not substitutions on producer data.
    html = re.sub(
        r'<a class="brand"[^>]+>(.*?)</a>',
        lambda match: '<span class="brand">' + match[1] + "</span>",
        html,
        count=1,
    )
    html = re.sub(r'<a class="source-btn"[^>]+>.*?</a>', "", html, count=1)
    html = re.sub(r'<a class="rail-button rail-source"[^>]+>.*?</a>', "", html, count=1)
    html = html.replace("Orchid-9 playbook", "Local evidence").replace("Orchid-9", "Local evidence")
    html = html.replace(
        'Synthetic fixture only <span class="status-separator">·</span> Full corpus not yet scored',
        'Local snapshot <span class="status-separator">·</span> No uploads',
    )
    html = re.sub(
        r"<noscript>.*?</noscript>",
        '<noscript><p class="noscript">JavaScript is required to review the local snapshot.'
        "</p></noscript>",
        html,
        count=1,
    )
    # Explicit same-origin-only content policy. No external fonts, API or model requests.
    policy = (
        "default-src 'self'; connect-src 'self'; object-src 'none'; "
        "base-uri 'none'; form-action 'none'"
    )
    html = html.replace(
        '<meta charset="utf-8">',
        f'<meta charset="utf-8">\n  <meta http-equiv="Content-Security-Policy" content="{policy}">',
    )
    if re.search(r"<a\b[^>]*href=", html):
        raise ValueError("Portable template contains unexpected navigation links")
    return html


def build(output: Path, bundle: Path, *, portable: bool = False) -> None:
    if portable:
        raw = portable_bytes(bundle)
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise ValueError("Portable output must be a new or empty local directory")
    else:
        # The public product copy and screenshots describe only the canonical study.
        canonical = DEFAULT_BUNDLE.read_bytes()
        with bundle.open("rb") as handle:
            raw = handle.read(len(canonical) + 1)
        if raw != canonical:
            raise ValueError("Custom evidence requires --portable; public build is canonical-only")
        evidence = json.loads(raw)
        if evidence.get("schema_version") != 1 or not evidence.get("observations"):
            raise ValueError("Expected the canonical v1 recorded diagnosis bundle")
    evidence_name = hashed_name("evidence-v1.json", raw)
    script = (
        (HERE / "workbench-v1.js")
        .read_bytes()
        .replace(b"./evidence-v1.json", f"./{evidence_name}".encode())
    )
    style = (HERE / "workbench-v1.css").read_bytes()
    js_name = hashed_name("workbench-v1.js", script)
    css_name = hashed_name("workbench-v1.css", style)
    html = (
        (HERE / "index.html")
        .read_text(encoding="utf-8")
        .replace("workbench-v1.js", js_name)
        .replace("workbench-v1.css", css_name)
    )
    if portable:
        html = local_html(html, hashlib.sha256(raw).hexdigest())
    output.mkdir(parents=True, exist_ok=True)
    (output / evidence_name).write_bytes(raw)
    (output / js_name).write_bytes(script)
    (output / css_name).write_bytes(style)
    (output / "index.html").write_text(html, encoding="utf-8")
    if portable:
        return
    (output / ".nojekyll").write_text("", encoding="utf-8")

    product = HERE / "product"
    product_output = output / "product"
    product_output.mkdir(exist_ok=True)
    product_js = (
        (product / "product-v1.js")
        .read_bytes()
        .replace(b"../evidence-v1.json", f"../{evidence_name}".encode())
    )
    product_css = (product / "product-v1.css").read_bytes()
    product_js_name = hashed_name("product-v1.js", product_js)
    product_css_name = hashed_name("product-v1.css", product_css)
    (product_output / product_js_name).write_bytes(product_js)
    (product_output / product_css_name).write_bytes(product_css)
    product_html = (
        (product / "index.html")
        .read_text(encoding="utf-8")
        .replace("product-v1.js", product_js_name)
        .replace("product-v1.css", product_css_name)
    )
    for image_name in ("workbench-desktop.png", "workbench-mobile.png"):
        image = (product / image_name).read_bytes()
        asset_name = hashed_name(image_name, image)
        (product_output / asset_name).write_bytes(image)
        product_html = product_html.replace(image_name, asset_name)
    (product_output / "index.html").write_text(product_html, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument(
        "--portable", action="store_true", help="Build a local-only validated review"
    )
    args = parser.parse_args()
    try:
        build(args.output, args.bundle, portable=args.portable)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Build rejected: {exc}\n")
    print(f"{'Portable local' if args.portable else 'Static'} Workbench built at {args.output}")


if __name__ == "__main__":
    main()
