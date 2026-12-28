"""Reconstruct selections from v1 traces and test the cite-everything control."""
import json
from pathlib import Path

from ingest import DATA, load_case, read_pdf
from verify import verify

EVAL = Path(__file__).resolve().parents[1] / "evaluation"
RUNS = ("rules-01", "single-03", "multi-02")


def audit(run):
    gold = json.loads((EVAL / "scenarios.json").read_text(encoding="utf-8"))
    if run == "all":
        rows = {}
    else:
        lines = (EVAL / "runs" / f"{run}.jsonl").read_text(encoding="utf-8").splitlines()
        rows = {row["scenario"]: row for row in map(json.loads, lines)}
        if len(rows) != len(lines) or rows.keys() != {g["scenario"] for g in gold}:
            raise ValueError("Expected one saved prediction per stage")
    raw = verified = opens = decisions = 0
    mismatches = {}
    sessions = {}
    for stage in gold:
        case, key = stage["case"], stage["scenario"]
        if not stage["follow"]:
            sessions[case] = (*load_case(case), {}, set())
        target, ledger, docs, by_role, seen = sessions[case]
        if stage["follow"]:
            doc = read_pdf(DATA / "supplements" / case / (stage["follow"] + ".pdf"))
            docs[doc["id"]] = doc
        if run == "all":
            selected = set(ledger) | set(docs)
            opens += len(selected - seen)
            seen.update(selected)
        else:
            row = rows[key]
            if row["status"] == "error":
                raise ValueError(f"{key} has no complete selection to replay")
            for event in row["trace"]:
                decisions += int(row["backend"] == "openai")
                if event["action"] == "open":
                    opens += len(event["ids"])
                    seen.update(event["ids"])
                elif event["action"] == "finish":
                    # In a multi-agent follow-up the ledger specialist may not run.
                    by_role[event["role"]] = set(event["ids"])
            selected = set().union(*by_role.values())
            if not selected <= seen:
                raise ValueError(f"{key} cites unopened records")
        result = verify(target, ledger, docs, selected)
        if run != "all" and any(result[k] != row[k] for k in ("status", "sources")):
            raise ValueError(f"{key} no longer reproduces the saved outcome")
        expected = set(stage["source_ids"])
        reported = {record["id"] for record in result["sources"]}
        raw += selected == expected
        verified += result["status"] == stage["status"] and reported == expected
        if selected != expected:
            mismatches[key] = {
                "extra": sorted(selected - expected), "missing": sorted(expected - selected)
            }
    return dict(run=run, stages=len(gold), raw_exact=raw, verified_exact=verified,
                opened=opens, model_decisions=decisions, raw_differences=mismatches)


if __name__ == "__main__":
    print(json.dumps([audit(run) for run in (*RUNS, "all")], indent=2))