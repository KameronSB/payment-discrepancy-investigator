"""Run the v2 benchmark or rescore its saved JSONL predictions offline."""
import argparse
import json
import os
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter

from . import agents, rules
from .cases import PAIRS, family, packets, render
from .score import assess, score

SYSTEMS = ("rules", "single", "multi")


def predict(packet, system, client, model, cap, api_errors=()):
    calls = []
    plan = None
    start = perf_counter()
    try:
        plan = (rules.select(packet) if system == "rules"
                else agents.select(packet, system, client, model, cap, calls))
        result = assess(packet, plan)
    except (ValueError, *api_errors) as exc:
        # Never put provider error text (possibly containing sensitive data) in logs.
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        result = {"status": "error", "reason": reason, "due": None}
    return dict(system=system, elapsed_ms=round((perf_counter() - start) * 1000, 3),
                plan=plan, result=result, calls=calls)


def unclear_cases(cases, seed):
    """Select a diagnostic subset from baseline predictions alone, before scoring."""
    subset = []
    for case, source in cases.items():
        packet, _ = render(source, seed, family(case))
        result = assess(packet, rules.select(packet))
        if result["reason"] == "unclear_advice":
            subset.append(case)
    return subset


def run(args):
    if args.score:
        with args.score.open(encoding="utf-8") as stream:
            manifest = json.loads(next(stream, "{}"))
            if manifest.get("format") != "pdi-v2.1":
                raise ValueError("Expected a v2 run manifest")
            return score(manifest, [json.loads(line) for line in stream if line.strip()])

    systems = SYSTEMS if args.system == "all" else [args.system]
    cases = dict(packets())
    paired = [case for pair in PAIRS for case in pair]
    if args.suite == "pairs":
        chosen = paired
    elif args.suite == "unclear":
        chosen = unclear_cases(cases, args.seed)
        if not chosen:
            raise ValueError("The rules referred no unclear advice")
    elif args.suite == "pilot":
        chosen = [case for case in cases if case not in paired]
    else:
        chosen = list(dict.fromkeys(args.case or cases))
    if not set(chosen) <= cases.keys():
        raise ValueError("Unknown case. Use two digits, e.g. --case 01")
    seeds = list(range(args.seed, args.seed + args.seeds))
    model = args.model if systems != ["rules"] else None
    manifest = dict(format="pdi-v2.1", suite=args.suite, systems=systems, cases=chosen, seeds=seeds,
                    repeat=args.repeat, model=model, output_cap=args.cap)
    rows = []
    with ExitStack() as stack:
        client = None
        api_errors = ()
        if model:
            if not os.environ.get("OPENAI_API_KEY"):
                raise ValueError("The model systems require OPENAI_API_KEY")
            from openai import OpenAI, OpenAIError

            client = stack.enter_context(OpenAI(timeout=60, max_retries=0))
            api_errors = (OpenAIError,)
        stream = None
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            stream = stack.enter_context(args.out.open("x", encoding="utf-8"))
            print(json.dumps(manifest), file=stream, flush=True)
        for repeat in range(args.repeat):
            for seed in seeds:
                for case in chosen:
                    packet, _ = render(cases[case], seed, family(case))
                    for system in systems:
                        prediction = predict(packet, system, client, model, args.cap, api_errors)
                        row = dict(case=case, seed=seed, repeat=repeat, **prediction)
                        rows.append(row)
                        if stream:
                            print(json.dumps(row), file=stream, flush=True)
    return score(manifest, rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system", choices=(*SYSTEMS, "all"), default="rules")
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument("--suite", choices=["pilot", "pairs", "unclear"], help="Default runs all 60 cases")
    subset.add_argument("--case", action="append", help="Repeatable two-digit case number")
    parser.add_argument("--model", default=os.environ.get("OPENAI_MODEL") or "gpt-6-luna")
    parser.add_argument("--cap", type=int, default=4096, help="Total output token cap per packet")
    parser.add_argument("--seed", type=int, default=0, help="First layout seed")
    parser.add_argument("--seeds", type=int, default=1, help="Number of layouts")
    parser.add_argument("--repeat", type=int, default=1, help="Identical trials per layout")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--out", type=Path, help="New JSONL file, never overwritten")
    group.add_argument("--score", type=Path, help="Rescore a previous run without model calls")
    args = parser.parse_args()
    if min(args.seeds, args.repeat) < 1 or args.cap < 2 or not args.model:
        parser.error("Use a model name, positive trial counts and a cap of at least 2")
    try:
        print(json.dumps(run(args), indent=2))
    except (OSError, ValueError, ImportError) as exc:
        parser.exit(1, f"Benchmark failed: {exc}\n")


if __name__ == "__main__":
    main()