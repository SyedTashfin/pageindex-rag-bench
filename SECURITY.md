# Security and safe use

## Supported surface

The public GitHub Pages Workbench is a static, read-only rendering of committed synthetic evidence. The offline evidence bundle validator, local CLI and stdio MCP server read a user-selected file; they do not execute model instructions or arbitrary tools. Keep bundles sanitized: configured MCP hosts may transmit source excerpts to an external model. Source excerpts, retrieved documents, answers and tool traces are untrusted data.

The local model benchmark and the interactive Uvicorn demo are research tools, not hardened document-upload services. The supplied Docker database configuration now binds only to loopback and uses development-only credentials. Bind the web demo to loopback too, use the manifest-verified corpus or controlled original fixtures, and do not accept untrusted PDFs or expose the demo publicly. Do not mount production credentials or source data when experimenting.

## Dependency scanning and known gap

The hash-pinned [offline verification dependencies](.github/requirements/offline.txt) have a strict [dependency audit](.github/workflows/dependency-audit.yml) on PRs, pushes and weekly schedules. The same workflow runs Bandit at medium-or-higher severity and confidence on reviewer and static-renderer Python source (not tests). The separate [benchmark runtime audit](.github/workflows/benchmark-dependency-audit.yml) resolves the current Linux research stack weekly and fails on known advisories. It is not a Pages deployment prerequisite because the research stack is not deployed there.

On 26 December 2026, `pip-audit` reported no known advisories in the offline verification dependency set. The then-current Linux benchmark resolution contained two transitive upstream PageIndex advisories:

| Package | Advisory | Status |
| --- | --- | --- |
| Pillow 13.0.0 | [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) | No patched version reported by the scanner at that check. |
| PyPDF2 3.0.1 | [GHSA-4vvm-4w3v-6mr8](https://github.com/advisories/GHSA-4vvm-4w3v-6mr8) | Migration to maintained `pypdf` is recommended upstream; PyPDF2 had no published fixed version at that check. |

These are unresolved research-stack dependencies, not discoveries in the offline reader. Do not interpret a passing offline audit as a claim that the full runtime, browser binary, or system dependencies are vulnerability-free. No advisories are ignored by the scanner. The full research-stack scan is intentionally distinct: the database queries bind document/question values and use a fixed table identifier; the DDL helper now rejects unsafe table identifiers. The URL probes accept only their intended HTTP(S) or HTTPS schemes before I/O. Re-run the workflow before making security decisions.

## Reporting

Please use [GitHub private vulnerability reporting](https://github.com/SyedTashfin/pageindex-rag-bench/security) if it is enabled. Otherwise use the [maintainer's published contact](https://syedtashfin.com) to request a private reporting route. Do not put credentials, private document content or exploit payloads in public issues. Include the affected commit, entry point, impact and a minimal safe reproduction.
