"""Build the read-only, content-addressed Workbench for static hosting."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
DEFAULT_BUNDLE = REPO / "experiments" / "orchid9" / "diagnosis" / "evidence-v1.json"


def hashed_name(name: str, content: bytes) -> str:
    path = Path(name)
    return f"{path.stem}.{hashlib.sha256(content).hexdigest()[:12]}{path.suffix}"


def build(output: Path, bundle: Path) -> None:
    raw = bundle.read_bytes()
    evidence = json.loads(raw)
    if evidence.get("schema_version") != 1 or not evidence.get("observations"):
        raise ValueError("Expected the canonical v1 recorded diagnosis bundle")
    output.mkdir(parents=True, exist_ok=True)
    evidence_name = hashed_name("evidence-v1.json", raw)
    (output / evidence_name).write_bytes(raw)
    script = (HERE / "workbench-v1.js").read_bytes().replace(
        b"./evidence-v1.json", f"./{evidence_name}".encode()
    )
    style = (HERE / "workbench-v1.css").read_bytes()
    js_name = hashed_name("workbench-v1.js", script)
    css_name = hashed_name("workbench-v1.css", style)
    (output / js_name).write_bytes(script)
    (output / css_name).write_bytes(style)
    html = (
        (HERE / "index.html")
        .read_text(encoding="utf-8")
        .replace("workbench-v1.js", js_name)
        .replace("workbench-v1.css", css_name)
    )
    (output / "index.html").write_text(html, encoding="utf-8")
    (output / ".nojekyll").write_text("", encoding="utf-8")

    product = HERE / "product"
    product_output = output / "product"
    product_output.mkdir(exist_ok=True)
    product_js = (product / "product-v1.js").read_bytes().replace(
        b"../evidence-v1.json", f"../{evidence_name}".encode()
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
    args = parser.parse_args()
    build(args.output, args.bundle)
    print(f"Static Workbench built at {args.output}")


if __name__ == "__main__":
    main()
