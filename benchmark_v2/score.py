"""Validate model outputs, replay decisions and grade against independent labels."""
import json
from collections import defaultdict
from math import ceil
from pathlib import Path
from statistics import median

from .cases import PAIRS, family, packets, render
from .periods import METHODS
from .policy import eligible, reconcile, review


def assess(packet, plan, *, check_completeness=True):
    """Only the omission experiment disables the completeness check."""
    if not isinstance(plan, dict) or set(plan) != {"ledger", "reports", "shares"}:
        raise ValueError("Expected ledger, reports and shares")
    if any(not isinstance(value, list) for value in plan.values()):
        raise ValueError("Selections must be lists")
    shares = {}
    periods = "periods" in packet.target
    fields = {"id", "method"} if periods else {"id", "here", "elsewhere"}
    for item in plan["shares"]:
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError("Invalid advice allocation")
        if not isinstance(item["id"], str) or item["id"] in shares:
            raise ValueError("Invalid or repeated advice ID")
        if periods:
            if item["method"] not in METHODS:
                raise ValueError("Invalid allocation method")
        else:
            values = item["here"], item["elsewhere"]
            if values != (None, None) and not all(type(v) is int for v in values):
                raise ValueError("Provide two integer amounts or two nulls")
        shares[item["id"]] = item
    selected = []
    for keys, rows in [
        (plan["ledger"], packet.ledger),
        (plan["reports"], [r for r in packet.documents if r["kind"] == "report"]),
        (list(shares), [r for r in packet.documents if r["kind"] == "advice"]),
    ]:
        index = {r["id"]: r for r in rows}
        if any(not isinstance(key, str) or key not in index for key in keys) or len(set(keys)) != len(keys):
            raise ValueError("Unknown, repeated or out-of-role ID")
        selected.extend(index[key] for key in keys)
    _, ledger, docs = eligible(packet)
    required = {r["id"] for r in ledger + docs}
    cited = {r["id"] for r in selected}
    if cited - required:
        return review("out_of_scope")
    if check_completeness and required - cited:
        return review("incomplete_evidence")
    return reconcile(packet.target, selected, shares)


def grade(row, label, mapping):
    ids = label["rows"]
    amounts = label["methods"] if "methods" in label else label["allocations"]
    status, due, reason = label["status"], label["due"], label["reason"]
    expected_ids = {mapping[key] for key in [*ids, *amounts]}
    expected_shares = {mapping[key]: value for key, value in amounts.items()}
    result = row["result"]
    guess = result["status"]
    error = guess == "error"
    plan = row["plan"] if not error else {"ledger": [], "reports": [], "shares": []}
    predicted = {item["id"]: (item["method"] if "method" in item
                              else [item["here"], item["elsewhere"]]) for item in plan["shares"]}
    cited = set(plan["ledger"]) | set(plan["reports"]) | set(predicted)
    raw = cited == expected_ids and not error
    split = predicted == expected_shares and not error
    outcome = (guess, result["due"], result["reason"]) == (status, due, reason)
    breakdown = all(result.get(k) == label[k] for k in ("allocated", "credits", "net_bank")
                    if k in label)
    strict = raw and split and outcome and breakdown
    known = status != "review"
    resolved = guess not in {"error", "review"}
    return dict(case=row["case"], raw_exact=raw, shares_exact=split, outcome_exact=outcome,
                strict=strict, errors=error, review_expected=not known,
                false_resolutions=not known and resolved,
                unnecessary_reviews=known and guess == "review",
                wrong_balances=known and resolved and result["due"] != due,
                correct_resolutions=known and resolved and strict)


def summarise(rows, labels, cases):
    grades = []
    by_case = defaultdict(list)
    outcomes = defaultdict(set)
    trials = defaultdict(dict)
    for row in rows:
        case = row["case"]
        packet, mapping = render(cases[case], row["seed"], family(case))
        if row["result"]["status"] != "error" and assess(packet, row["plan"]) != row["result"]:
            raise ValueError("Saved result differs from replay")
        g = grade(row, labels[case], mapping)
        grades.append(g)
        trials[row["seed"], row["repeat"]][case] = g["strict"]
        by_case[case].append(g["strict"])
        outcomes[case].add(tuple(row["result"][k] for k in ("status", "due", "reason")))
    totals = {key: sum(g[key] for g in grades) for key in grades[0] if key != "case"}
    timings = sorted(row["elapsed_ms"] for row in rows)
    events = [event for row in rows for event in row["calls"]]
    pairs = [trial[a] and trial[b] for trial in trials.values()
             for a, b in PAIRS if a in trial and b in trial]
    return {
        "attempts": len(rows), **totals,
        "pair_trials": len(pairs),
        "both_correct": sum(pairs),
        "distinct_cases": len(by_case),
        "passed_every_time": sum(all(values) for values in by_case.values()),
        "failed_cases": sorted(key for key, values in by_case.items() if not all(values)),
        "changed_outcomes": sorted(key for key, values in outcomes.items() if len(values) > 1),
        "strict_by_group": {
            name: [sum(g["strict"] for g in grades if family(g["case"]) == name),
                   sum(family(g["case"]) == name for g in grades)]
            for name in sorted({family(case) for case in by_case})
        },
        "median_ms": round(median(timings), 3),
        "p95_ms": timings[ceil(0.95 * len(timings)) - 1],
        "model_requests": len(events),
        "requests_without_usage": sum("input_tokens" not in event for event in events),
        "input_tokens_reported": sum(event.get("input_tokens", 0) for event in events),
        "output_tokens_reported": sum(event.get("output_tokens", 0) for event in events),
    }


def score(manifest, rows):
    labels = json.loads(Path(__file__).with_name("gold.json").read_text(encoding="utf-8"))
    cases = dict(packets())
    if set(labels) != set(cases):
        raise ValueError("Case set and answer key disagree")
    expected = {(system, case, seed, repeat)
                for system in manifest["systems"] for case in manifest["cases"]
                for seed in manifest["seeds"] for repeat in range(manifest["repeat"])}
    actual = {(r["system"], r["case"], r["seed"], r["repeat"]) for r in rows}
    if not rows or len(rows) != len(actual) or actual != expected:
        raise ValueError("Expected exactly one prediction per configured system/case/seed/repeat")
    return {system: summarise([r for r in rows if r["system"] == system], labels, cases)
            for system in manifest["systems"]}