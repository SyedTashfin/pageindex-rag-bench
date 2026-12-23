"""Command-line gate for paired evidence; no model, database or MCP host required."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .evidence import DEFAULT_BUNDLE, Evidence, EvidenceError


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    args = parser.parse_args()
    try:
        report = Evidence(args.bundle).regression_report(args.baseline, args.candidate)
    except EvidenceError as exc:
        print(json.dumps({"decision": "invalid_input", "error": str(exc)}), file=sys.stderr)
        return 3
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["decision"] == "no_observed_regression_on_recorded_cases" else 2


if __name__ == "__main__":
    raise SystemExit(main())
