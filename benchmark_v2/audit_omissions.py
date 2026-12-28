"""Remove one citation from each labelled plan and compare two verification policies.

This intentionally uses the answer key. Neither agents nor the rules backend call
this module. The experiment isolates the verifier, not investigator accuracy.
"""
import json
from copy import deepcopy
from pathlib import Path

from .cases import family, packets, render
from .score import assess, grade


def reference_plan(label, packet, mapping):
    ledger_ids = {row["id"] for row in packet.ledger}
    ids = [mapping[key] for key in label["rows"]]
    if "methods" in label:
        shares = [dict(id=mapping[key], method=method) for key, method in label["methods"].items()]
    else:
        shares = [dict(id=mapping[key], here=v[0], elsewhere=v[1])
                  for key, v in label["allocations"].items()]
    return dict(ledger=[k for k in ids if k in ledger_ids],
                reports=[k for k in ids if k not in ledger_ids], shares=shares)


def drop_one(plan):
    for field, values in plan.items():
        for i in range(len(values)):
            partial = deepcopy(plan)
            removed = partial[field].pop(i)
            yield removed["id"] if field == "shares" else removed, partial


def audit(seed=0):
    labels = json.loads(Path(__file__).with_name("gold.json").read_text(encoding="utf-8"))
    counts = {name: dict(false_resolutions=0, wrong_balances=0, same_balance=0, reviews=0)
              for name in ("selected_only", "complete")}
    total = 0
    unsafe = []
    for case, source in packets():
        packet, mapping = render(source, seed, family(case))
        label = labels[case]
        plan = reference_plan(label, packet, mapping)
        result = assess(packet, plan)
        if not grade(dict(case=case, result=result, plan=plan), label, mapping)["strict"]:
            raise ValueError(f"Case {case} fails with its full reference plan")
        keys = {value: key for key, value in mapping.items()}
        for omitted, partial in drop_one(plan):
            total += 1
            for name, tally in counts.items():
                result = assess(packet, partial, check_completeness=name == "complete")
                if result["status"] == "review":
                    tally["reviews"] += 1
                elif label["due"] == result["due"]:
                    tally["same_balance"] += 1
                else:
                    kind = "false_resolutions" if label["status"] == "review" else "wrong_balances"
                    tally[kind] += 1
                    unsafe.append(dict(policy=name, case=case, omitted=keys[omitted],
                                       expected_due=label["due"], predicted_due=result["due"]))
    return dict(omissions=total, **counts, unsafe_examples=unsafe)


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))