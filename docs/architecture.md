# How RetrievalReplay explains a failed answer

**Did the assistant miss the right page, or did it find the page and still fail to answer?** Those failures need different fixes. RetrievalReplay lets a reviewer follow one question back to the pages, tool calls and final response that were actually recorded. No model runs while someone inspects the results.

[Open the public workbench](https://syedtashfin.github.io/pageindex-rag-bench/) and select **Q02**. The expected answer in the fictional playbook is *seven minutes*. The newer PageIndex agent obtained the relevant page but ran out of turns. A later one-call answer step using the text it had already retrieved returned “7”. That makes the final-answer step worth investigating **before** rebuilding the search index. It does not show that changing only the turn limit would fix the issue.

![Recorded attempts and judgments feed one evidence file. The public browser replays it; the local CLI and agent tools validate it before comparison. Neither reader runs inference.](rag-bench-architecture.svg)

[Open the full-size diagram](rag-bench-architecture.svg). In one line: **local experiment → saved responses and judgments → versioned evidence file → public browser or local agent/CI review**.

## Where each claim comes from

| Stage | Responsibility | Where to check |
| --- | --- | --- |
| Measure | One synthetic eight-page playbook, ten fixed questions, two retrieval systems. Preserve raw outputs, timing and failures. Manual judgments use a frozen rubric. | [Study protocol](../experiments/orchid9/PROTOCOL.md) · [recorded runs](../experiments/orchid9/runs/) |
| Separate the controls | Count **40 standard attempts**, **8 known-page controls** (answerable cases only), and **10 subsequently measured handoffs**. The handoff retained returned text but changed the prompt, call interface and generation budget. These are not 58 independent questions. | [Known-page protocol](../experiments/orchid9/GOLD_CONTROL_PROTOCOL.md) · [handoff protocol](../experiments/orchid9/diagnosis/HANDOFF_PROTOCOL.md) |
| Export | Bind each observation to a question, configuration, original record and judgment. Rebuild the canonical JSON from checked-in files and compare bytes; no model required. | [Exporter](../experiments/orchid9/diagnosis/build_bundle.py) · [snapshot](../experiments/orchid9/diagnosis/evidence-v1.json) |
| Show | Publish that JSON under a content-addressed asset name, alongside the static product page and workbench. The browser does not call the MCP process or the experiment runner. | [Static build](../workbench/build.py) · [Pages checks](../.github/workflows/workbench-pages.yml) |
| Review | The local reader validates structure, references and score consistency, then computes paired changes. The local browser export, CLI and MCP reuse the same bundle validator. The CLI and MCP call the same comparison code. A mismatch in scope or missing cases is not a pass. | [Review engine](../integration/evidence.py) · [CLI](../integration/report.py) · [stdio server](../integration/server.py) · [integration tests](../integration/tests/) |

The larger [benchmark runner](../bench/run.py) and [local interactive demo](../app/server.py) are separate routes for running adapters on a local corpus. Their output is **not** automatically published, and the ten-question results are not a score for that corpus.

## Technical boundaries and orchestration

```mermaid
flowchart TD
  subgraph MEASURE["Offline measured fixture"]
    Q["Frozen questions + fictional playbook"]
    S["PageIndex agent / pgvector baseline"]
    C["Separate known-page and handoff protocols"]
    O["Raw recorded responses, page reads, tool calls"]
    J["Manual frozen-rubric judgments"]
    Q --> S --> O
    Q --> C --> O
    O --> J
    O --> X["build_bundle.py"]
    J --> X
  end
  X --> B["Evidence v1 JSON (digest + declared source hashes)"]
  B --> P["workbench/build.py · static export"]
  P --> H["GitHub Pages · read-only public browser"]
  B --> V["integration/evidence.py · bounded validation"]
  U["A user-selected local conforming bundle"] --> V
  V --> R["integration/report.py · JSON / exit code"]
  V --> L["workbench/build.py --portable · loopback review"]
  V --> M["integration/server.py · seven read-only MCP tools"]
  M --> A["Configured local MCP client"]
  R --> CI["CI / human release review"]
  subgraph GENERAL["Separate general corpus benchmark"]
    G["bench/run.py · PageIndex / pgvector adapters"]
    K["Local checkpoints / raw result files"]
    G --> K
  end
  K -. "No automatic export or score claim" .-> U
```

The computation path and review path are deliberately separate. Only a benchmark run
executes inference; the browser, MCP and paired regression report consume saved records.
The MCP host can still choose a remote model, so sanitisation is the user's responsibility.
A general runner output needs an explicit conforming exporter and human/declared judgments;
it is not silently treated as a portable evidence bundle.

## A decision a team can actually make

Suppose a team changes the assistant used to look up its support handbook. Before accepting the change, export the two recorded versions into a [portable single-document bundle](../integration/README.md#portability-and-data-boundaries). Run the review gate in CI. If it reports a loss, a human or coding agent can inspect that question's source page, both answers and the grading reason. The team decides whether to change retrieval, change how the answer is produced, or collect more evidence.

Try the hand-written retention-policy example. The reference says **7 days**; this is a contract test, not a measured model experiment. From the repository root, after [installing the local reviewer](../integration/README.md#install-locally):

```bash
.venv-evidence/bin/python -m integration.report \
  --bundle integration/examples/minimal-bundle.json \
  --baseline retention-baseline --candidate retention-candidate
# Exit 2: review_observed_regression. Inspect retention-check.
```

With a coding agent, ask it to call `compare_case` for the flagged pair, then `read_page` or `read_tool_event` as appropriate. For a human reviewer, [build a private local browser review](../integration/README.md#review-your-own-bundle-in-a-browser-no-mcp-host-required) from the same validated file. The canonical study illustrates the same reasoning in the public browser; **the public site does not accept a team's uploads**. To verify the published study against this checkout, run `python3 experiments/orchid9/diagnosis/build_bundle.py --check`.

## What to trust, and what not to

- **An artifact, not a verdict.** SHA-256 identifies the local bundle bytes. The general reader does not open declared original source paths or authenticate a third party's judgments. For Orchid-9, rebuilding the bundle additionally checks those checked-in sources. A hash is not a signature.
- **A page hit, not proof of grounding.** A named reference page can be encountered without a correct answer; page reporting also differs by adapter. The later empty-context check flags Q08 for review. It neither rescored that wrong answer nor proved that every nonempty context is relevant.
- **A comparison, not release approval.** Exit zero means no *observed* loss on three paired checks within the admitted scope. It does not require either version to be good, establish identical grading conditions for third-party inputs, or say anything about untested documents. In particular, comparing the recorded 1/10 agent and the 6/10 handoff returns a scope mismatch.
- **A local reader, not automatic confidentiality.** The server takes one bounded bundle selected at launch. Tool requests cannot choose paths, launch a process or mutate the evidence. Local stdio sends excerpts to the configured client; that client may use a remote model. Use sanitized artifacts, and treat all document and model text as untrusted data.
- **No new observability platform.** [Phoenix](https://arize.com/docs/phoenix/datasets-and-experiments/overview-datasets) already executes and evaluates experiments; [Langfuse](https://langfuse.com/docs/evaluation/overview) also tracks live systems. Use those for larger programs. Use this workbench when a reviewer wants an inspectable, offline record of *why one comparison deserves another look*.


## Architecture decision: protect resumed measurements

A review of the general runner at `d2c32d0` found a reproducible problem outside the published study. In an offline two-document test, both documents contained “How long?”. After changing the configured model and asking to run only the first document, the checkpoint claimed the **new** model had answered one question. The one answer was actually the **old** model’s, from the **other** document. The frozen Orchid-9 bundle was produced on a separate path and was not changed by this test.

The runner now binds ordered, document-specific cases and source/configuration fingerprints to one checkpoint, rejects incompatible and legacy resumes **before** adapter preparation or writes, and replaces checkpoints atomically. Offline tests reproduce the original failure, verify a matching interrupted run records all three distinct cases, and show that a mismatched restart leaves the previous bytes unchanged. The report now reads the nested checkpoint and recomputes figures from actual rows, labeling partial or legacy evidence. This prevents this false-comparison path; it does not make model outputs deterministic or validate a persistent index cache. See the [integrity contract and limitations](resume-integrity.md).
