"""Contract tests for matched variants and single-citation omissions."""
import unittest
from dataclasses import asdict

from .__main__ import predict, unclear_cases
from .audit_omissions import audit, reference_plan
from .cases import PAIRS
from .rules import select
from .score import assess, grade, score
from .test_pilot import CASES, LABELS, sample


def differences(left, right):
    """Count changed leaf values. Also catch accidental row reordering."""
    if isinstance(left, dict):
        if left.keys() != right.keys():
            raise AssertionError("Different input fields")
        return sum(differences(v, right[k]) for k, v in left.items())
    if isinstance(left, list):
        return sum(differences(a, b) for a, b in zip(left, right, strict=True))
    return int(left != right)


class PairTests(unittest.TestCase):
    def test_each_pair_changes_one_fact_and_the_expected_decision(self):
        for seed in (0, 1, 23):
            for a, b in PAIRS:
                with self.subTest(pair=a, seed=seed):
                    first, _ = sample(a, seed)
                    second, _ = sample(b, seed)
                    self.assertEqual(differences(asdict(first), asdict(second)), 1)
                    self.assertNotEqual(LABELS[a]["due"], LABELS[b]["due"])

    def test_credit_cutoff_is_inclusive_and_backdating_does_not_override_it(self):
        for case, amount, applied in [("43", 0, 90000), ("44", 3000, 87000)]:
            packet, mapping = sample(case)
            plan = select(packet)
            self.assertEqual(mapping["C"] in plan["ledger"], case == "43")
            result = assess(packet, plan)
            self.assertEqual((result["due"], result["allocated"]), (amount, applied))
            self.assertEqual(result["net_bank"], 117000)
            self.assertEqual(result["credits"], 0)

    def test_missing_priority_does_not_allocate_unavailable_funds(self):
        packet, _ = sample("42")
        self.assertEqual(assess(packet, select(packet))["reason"], "total_mismatch")

    def test_wrong_interpretation_passes_cash_checks_but_fails_grading(self):
        packet, mapping = sample("51")
        plan = reference_plan(LABELS["51"], packet, mapping)
        plan["shares"][0]["method"] = "newer_first"
        result = assess(packet, plan)
        self.assertEqual(result["due"], 0)
        row = dict(case="51", plan=plan, result=result)
        g = grade(row, LABELS["51"], mapping)
        self.assertTrue(g["raw_exact"] and g["wrong_balances"])
        self.assertFalse(g["strict"] or g["shares_exact"])

    def test_bad_period_method_or_numeric_share_is_rejected(self):
        packet, mapping = sample("41")
        for value in (dict(method="guess"), dict(here=90000, elsewhere=30000)):
            plan = select(packet)
            plan["shares"] = [dict(id=mapping["A"], **value)]
            with self.assertRaises(ValueError):
                assess(packet, plan)

    def test_quote_requires_acceptance(self):
        for case, due in [("53", 20000), ("54", None)]:
            packet, mapping = sample(case)
            plan = reference_plan(LABELS[case], packet, mapping)
            self.assertEqual(assess(packet, plan)["due"], due)

    def test_pair_requires_two_strict_passes_in_the_same_trial(self):
        cases = ["43", "44", "51", "52", "59"]
        manifest = dict(systems=["rules"], cases=cases, seeds=[0, 1], repeat=2)
        rows = [dict(case=k, seed=s, repeat=r,
                     **predict(sample(k, s)[0], "rules", None, None, 4096))
                for k in cases for s in manifest["seeds"] for r in range(2)]
        results = score(manifest, rows)["rules"]
        self.assertEqual((results["pair_trials"], results["both_correct"]), (8, 4))
        self.assertEqual(results["distinct_cases"], 5)

    def test_unclear_subset_includes_both_answerable_and_review_cases(self):
        subset = unclear_cases(CASES, 0)
        self.assertEqual(subset, unclear_cases(CASES, 23))
        self.assertIn("53", subset)
        self.assertIn("54", subset)
        self.assertNotIn("50", subset)

    def test_omission_experiment_is_invariant_and_requires_complete_evidence(self):
        result = audit()
        self.assertEqual(result, audit(seed=11))
        self.assertGreater(result["selected_only"]["false_resolutions"], 0)
        self.assertGreater(result["selected_only"]["wrong_balances"], 0)
        self.assertEqual(result["complete"]["reviews"], result["omissions"])
        self.assertTrue(all(x["policy"] == "selected_only" for x in result["unsafe_examples"]))


if __name__ == "__main__":
    unittest.main()