"""Aggregate explicitly adjudicated trials; never silently drop failures."""

import json
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent
qs = {q["id"]: q for q in json.loads((ROOT / "questions.json").read_text())}
for folder in sorted((ROOT / "runs").iterdir()):
    if not folder.is_dir():
        continue
    labels = json.loads((folder / "adjudication.json").read_text())
    print(folder.name)
    for system, grades in labels.items():
        oracle = system == "pageindex_oracle"
        expected = {k for k, q in qs.items() if not oracle or q["evidence_pages"]}
        assert set(grades) == expected, (system, "incomplete adjudication")
        trials = {}
        for qid in expected:
            path = (
                folder / "gold-control" / (qid + ".json")
                if oracle
                else folder / (system + "-" + qid + ".json")
            )
            trials[qid] = json.loads(path.read_text())
            assert trials[qid]["id"] == qid and trials[qid]["system"] == system
        counts = Counter(grades.values())
        facts = [qid for qid in expected if qs[qid]["evidence_pages"]]
        good = sum(c for g, c in counts.items() if g.startswith("correct_"))
        hits = sum(
            bool(set(trials[qid]["pages"]) & set(qs[qid]["evidence_pages"])) for qid in facts
        )
        attempts = [
            t["elapsed_s"]
            for t in trials.values()
            if t["status"] not in ("not_run_budget", "not_run_indexing_failure")
        ]
        answer_labels = {
            "correct_factual",
            "wrong_factual",
            "correct_abstention",
            "ambiguous_abstention",
            "incorrect_abstention",
        }
        final_times = [t["elapsed_s"] for qid, t in trials.items() if grades[qid] in answer_labels]
        print(
            f"  {system}: {good}/{len(expected)} correct; "
            f"factual={counts['correct_factual']}/{len(facts)}"
            f"; explicit abstention={counts['correct_abstention']}/{len(expected) - len(facts)}"
            f"; evidence pages={hits}/{len(facts)}; "
            f"final outputs={len(final_times)}/{len(expected)}"
            f"; median attempt={statistics.median(attempts):.2f}s"
            + (
                f"; median final={statistics.median(final_times):.2f}s"
                if final_times
                else "; median final=N/A"
            )
        )
        print("   ", dict(sorted(counts.items())))
        if system == "pageindex":
            calls = [x for t in trials.values() for x in t.get("tools", [])]
            names = [
                x["arguments"]["doc_name"] for x in calls if "doc_name" in x.get("arguments", {})
            ]
            print(
                "    calls=",
                len(calls),
                "tool errors=",
                sum(bool(x["is_error"]) for x in calls),
                "name args=",
                len(names),
                "non-exact names=",
                sum(n != "doc1.pdf" for n in names),
            )
