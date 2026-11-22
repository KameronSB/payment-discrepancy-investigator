"""Evaluate all cases or rescore a saved prediction file."""
import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter

from openai import OpenAIError

from agents import AgentError
from ingest import ROOT
from run import Investigation, backend_options, make_client


SCENARIOS = ROOT / "evaluation" / "scenarios.json"


def score(gold, predictions):
    by_id = {row["scenario"]: row for row in predictions}
    expected_ids = {row["scenario"] for row in gold}
    if len(by_id) != len(predictions) or set(by_id) != expected_ids:
        raise ValueError("Expected exactly one prediction per scenario.")

    correct_status = 0
    correct_with_sources = 0
    errors = 0
    failures = []
    false_resolutions = []

    for label in gold:
        row = by_id[label["scenario"]]
        status = row["status"]
        source_ids = {item["id"] for item in row.get("sources", [])}

        same_status = status == label["status"]
        exact = same_status and source_ids == set(label["source_ids"])

        correct_status += same_status
        correct_with_sources += exact
        errors += status == "error"

        if not exact:
            failures.append(label["scenario"])
        if label["status"] == "unresolved" and status not in {"unresolved", "error"}:
            false_resolutions.append(label["scenario"])

    return {
        "scenarios": len(gold),
        "correct_status": correct_status,
        "correct_status_and_sources": correct_with_sources,
        "expected_unresolved": sum(row["status"] == "unresolved" for row in gold),
        "false_resolutions": len(false_resolutions),
        "false_resolution_cases": false_resolutions,
        "execution_errors": errors,
        "failed_status_or_sources": failures,
        "completed_model_decisions": sum(
            len(row.get("trace", []))
            for row in predictions if row["backend"] == "openai"
        ),
    }


async def run_suite(args, gold, stream):
    client = make_client(args.backend)
    sessions = {}
    predictions = []

    try:
        for label in gold:
            case_id = label["case"]
            follow = label["follow"]
            start = perf_counter()

            try:
                if follow:
                    if case_id not in sessions:
                        raise AgentError("Initial investigation did not complete.")
                    case = sessions[case_id]
                    outcome = await case.step(case.supplement(follow))
                else:
                    case = Investigation(case_id, args.mode, client, args.model)
                    outcome = await case.step()
                    sessions[case_id] = case

            except (AgentError, OpenAIError) as exc:
                outcome = {"status": "error", "reason": str(exc)}

            row = {
                "scenario": label["scenario"],
                "backend": args.backend,
                "mode": args.mode,
                "model": args.model if client else None,
                "elapsed_ms": round((perf_counter() - start) * 1000, 1),
                **outcome,
            }
            predictions.append(row)

            if stream:
                stream.write(json.dumps(row) + "\n")
                stream.flush()
    finally:
        if client:
            await client.close()

    return predictions


def main(args):
    gold = json.loads(SCENARIOS.read_text(encoding="utf-8"))

    if args.score:
        lines = args.score.read_text(encoding="utf-8").splitlines()
        predictions = [json.loads(line) for line in lines if line.strip()]
    elif args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as stream:
            predictions = asyncio.run(run_suite(args, gold, stream))
    else:
        predictions = asyncio.run(run_suite(args, gold, None))

    print(json.dumps(score(gold, predictions), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    backend_options(parser)

    output = parser.add_mutually_exclusive_group()
    output.add_argument("--out", type=Path)
    output.add_argument("--score", type=Path)

    try:
        main(parser.parse_args())
    except (ValueError, OSError, OpenAIError) as exc:
        parser.exit(1, f"Evaluation failed: {exc}\n")