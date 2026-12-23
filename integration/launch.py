"""Absolute-path launcher for MCP hosts whose working directory is not the repo."""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    runpy.run_module("integration.server", run_name="__main__")
