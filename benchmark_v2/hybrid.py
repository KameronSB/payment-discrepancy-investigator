"""Retrospectively simulate rules with agent fallback from a saved v2 run."""
import argparse
import json
from pathlib import Path

from .cases import family, packets, render
from .score import grade, score


def trial(row):
    return row["case"], row["seed"], row["repeat"]


def route(baseline, predictions, system):
    """Choose before grading. A fallback replaces the entire plan and result."""
    routed = []
    for row in baseline:
        chosen = row
        if row["result"]["reason"] == "unclear_advice":
            key = trial(row)
            if key not in predictions:
                raise ValueError(f"Missing {system} prediction for {key}")
            agent = predictions[key]
            chosen = dict(agent, elapsed_ms=round(row["elapsed_ms"] + agent["elapsed_ms"], 3))
        routed.append(dict(chosen, system=system))
    return routed


def evaluate(manifest, rows):
    systems = ("rules", "single", "multi")
    if manifest.get("format") != "pdi-v2.1" or set(manifest["systems"]) != set(systems):
        raise ValueError("Expected a v2 run with rules, single and multi predictions")

    baseline = [row for row in rows if row["system"] == "rules"]
    hybrids = {}
    for agent in systems[1:]:
        predictions = {trial(row): row for row in rows if row["system"] == agent}
        name = f"rules_{agent}"
        hybrids[name] = route(baseline, predictions, name)

    # Validate the entire source grid, including unused predictions, and replay all plans.
    combined = rows + [row for group in hybrids.values() for row in group]
    summaries = score(dict(manifest, systems=[*systems, *hybrids]), combined)
    labels = json.loads(Path(__file__).with_name("gold.json").read_text(encoding="utf-8"))
    cases = dict(packets())
    for name, routed in hybrids.items():
        summary = summaries[name]
        for field in ("median_ms", "p95_ms"):
            summary[f"estimated_{field}"] = summary.pop(field)
        summary["fallbacks"] = 0
        summary["recovered"] = []
        summary["regressions"] = []
        for base, chosen in zip(baseline, routed, strict=True):
            if base["result"]["reason"] != "unclear_advice":
                continue
            summary["fallbacks"] += 1
            case, seed, repeat = trial(base)
            _, mapping = render(cases[case], seed, family(case))
            before = grade(base, labels[case], mapping)["strict"]
            after = grade(chosen, labels[case], mapping)["strict"]
            if before != after:
                summary["recovered" if after else "regressions"].append(
                    dict(case=case, seed=seed, repeat=repeat)
                )
    return {"retrospective_simulations": {name: summaries[name] for name in hybrids}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    try:
        with args.run.open(encoding="utf-8") as stream:
            manifest = json.loads(next(stream, "{}"))
            rows = [json.loads(line) for line in stream if line.strip()]
        print(json.dumps(evaluate(manifest, rows), indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Simulation failed: {exc}\n")


if __name__ == "__main__":
    main()
