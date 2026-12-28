"""Offline contract, arithmetic, mutation and adapter tests. No API key is used."""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

from .__main__ import predict
from .audit_v1 import RUNS, audit
from .audit_omissions import reference_plan
from .cases import family, packets, render
from .rules import select
from .score import assess, grade, score

CASES = dict(packets())
LABELS = json.loads(Path(__file__).with_name("gold.json").read_text(encoding="utf-8"))


def sample(case, seed=0):
    return render(CASES[case], seed, family(case))


class Replay:
    """Scripted transport to test messages and response handling only."""
    def __init__(self, plan, status="completed"):
        self.plan = plan
        self.requests = []
        self.responses = self
        self.status = status

    def create(self, **kwargs):
        self.requests.append(kwargs)
        fields = kwargs["text"]["format"]["schema"]["required"]
        output = {key: self.plan[key] for key in fields}
        return SimpleNamespace(status=self.status, output_text=json.dumps(output),
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))


class LegacyAuditTests(unittest.TestCase):
    def test_final_runs_replay(self):
        for run in RUNS:
            with self.subTest(run=run):
                data = audit(run)
                self.assertEqual((data["verified_exact"], data["raw_exact"]), (13, 12))
                self.assertEqual(data["raw_differences"],
                                 {"case-06-initial": {"extra": ["CN-130"], "missing": []}})

    def test_cite_all(self):
        result = audit("all")
        self.assertEqual((result["verified_exact"], result["raw_exact"]), (13, 7))


class EvaluationTests(unittest.TestCase):
    def test_every_label_reproduces_with_its_own_evidence(self):
        self.assertEqual(set(CASES), set(LABELS))
        for case, label in LABELS.items():
            with self.subTest(case=case):
                packet, mapping = sample(case)
                plan = reference_plan(label, packet, mapping)
                result = assess(packet, plan)
                row = dict(case=case, plan=plan, result=result)
                self.assertTrue(grade(row, label, mapping)["strict"])
                for field in ("status", "due", "reason"):
                    self.assertEqual(result[field], label[field])

    def test_rules_are_invariant_to_order_and_renaming(self):
        for case in CASES:
            reference = None
            for seed in (0, 1, 14, 187):
                packet, mapping = sample(case, seed)
                plan = select(packet)
                row = dict(case=case, plan=plan, result=assess(packet, plan))
                g = grade(row, LABELS[case], mapping)
                self.assertFalse(g["wrong_balances"] or g["false_resolutions"])
                if reference is None:
                    reference = (row["result"], g)
                self.assertEqual((row["result"], g), reference)

    def test_same_deposit_three_answers(self):
        answers = []
        for case in ("01", "02", "03"):
            packet, _ = sample(case)
            self.assertEqual(next(r["amount"] for r in packet.ledger
                                  if r["kind"] == "bank" and r["wire"] == "FT-116"), 117000)
            answers.append(assess(packet, select(packet))["due"])
        self.assertEqual(answers, [0, 3000, None])

    def test_invalid_remainders_require_review(self):
        packet = dict(packets())["02"]
        note = next(r for r in packet.documents if r["id"] == "A")

        for text in (
            "£30 to INV-1047. Remainder to INV-1042. Remainder to INV-1047.",
            "£30 to INV-1047. Remainder to INV-1047. Remainder to INV-1042.",
            "£1,300 to INV-1042. Remainder to PO-819.",
        ):
            with self.subTest(text=text):
                note["text"] = text

                self.assertEqual(assess(packet, select(packet)), {
                    "status": "review",
                    "reason": "unclear_advice",
                    "due": None
                })

    def test_omitted_contradiction_would_cause_false_resolution(self):
        packet, mapping = sample("34")
        plan = select(packet)
        self.assertEqual(assess(packet, plan)["reason"], "conflicting_advice")
        plan["shares"] = [v for v in plan["shares"] if v["id"] != mapping["J"]]
        self.assertEqual(assess(packet, plan)["reason"], "incomplete_evidence")
        row = dict(case="34", plan=plan, result=assess(packet, plan, check_completeness=False))
        self.assertEqual(row["result"]["status"], "paid")
        self.assertTrue(grade(row, LABELS["34"], mapping)["false_resolutions"])

    def test_same_balance_wrong_sources_fails(self):
        packet, mapping = sample("17")
        plan = select(packet)
        plan["ledger"].remove(mapping["E"])
        self.assertEqual(assess(packet, plan)["reason"], "incomplete_evidence")
        row = dict(case="17", plan=plan, result=assess(packet, plan, check_completeness=False))
        metrics = grade(row, LABELS["17"], mapping)
        self.assertTrue(metrics["outcome_exact"])
        self.assertFalse(metrics["strict"])

    def test_wrong_share_is_not_a_valid_resolution(self):
        packet, mapping = sample("02")
        plan = select(packet)
        plan["shares"][0].update(here=120000, elsewhere=0)
        row = dict(case="02", plan=plan, result=assess(packet, plan))
        self.assertTrue(grade(row, LABELS["02"], mapping)["wrong_balances"])

    def test_rejects_invalid_output_shapes_and_ids(self):
        packet, mapping = sample("01")
        for field, value in [("ledger", ["invented"]), ("reports", [mapping["A"]]),
                             ("ledger", [mapping["I"], mapping["I"]]),
                             ("shares", [{"id": mapping["A"], "here": True, "elsewhere": 0}]),
                             ("shares", [{"id": mapping["A"], "here": None, "elsewhere": 0}])]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                assess(packet, {**select(packet), field: value})

    def test_wrong_merchant_and_pending_fail_closed(self):
        packet, mapping = sample("01")
        for extra in ("d1", "d4", "d5"):
            plan = select(packet)
            plan["ledger"].append(mapping[extra])
            self.assertEqual(assess(packet, plan)["status"], "review")

    def test_rescore_rejects_missing_duplicate_and_modified_predictions(self):
        packet, _ = sample("01")
        manifest = dict(systems=["rules"], cases=["01"], seeds=[0], repeat=1)
        row = dict(case="01", seed=0, repeat=0, **predict(packet, "rules", None, None, 4096))
        self.assertEqual(score(manifest, [row])["rules"]["strict"], 1)
        altered = deepcopy(row)
        altered["result"]["due"] = 1
        for rows in ([], [row, row], [altered]):
            with self.assertRaises(ValueError):
                score(manifest, rows)


class AgentAdapterTests(unittest.TestCase):
    def test_both_adapters_serialize_and_replay_all_packets(self):
        for case in CASES:
            packet, _ = sample(case, 7)
            scripted = select(packet)
            for mode in ("single", "multi"):
                with self.subTest(case=case, mode=mode):
                    client = Replay(scripted)
                    row = predict(packet, mode, client, "offline", 4096)
                    self.assertEqual(row["plan"], scripted)
                    self.assertEqual(row["result"], assess(packet, scripted))
                    self.assertEqual(len(client.requests), 1 if mode == "single" else 2)
                    self.assertEqual(sum(r["max_output_tokens"] for r in client.requests), 4096)
                    for req in client.requests:
                        self.assertFalse(req["store"])
                        self.assertNotIn("case", json.loads(req["input"]))
                        self.assertNotIn("due", json.loads(req["input"]))
                    if mode == "multi":
                        handoff = json.loads(client.requests[1]["input"])
                        self.assertEqual({r["id"] for r in handoff["selected_ledger"]},
                                         set(scripted["ledger"]))
                        self.assertNotIn("ledger", handoff)

    def test_incomplete_and_bad_ledger_do_not_trigger_second_call(self):
        packet, _ = sample("01")
        for client in (Replay(select(packet), "incomplete"), Replay({"ledger": ["unknown"]})):
            row = predict(packet, "multi", client, "offline", 4096)
            self.assertEqual(row["result"]["status"], "error")
            self.assertEqual(len(client.requests), 1)


if __name__ == "__main__":
    unittest.main()