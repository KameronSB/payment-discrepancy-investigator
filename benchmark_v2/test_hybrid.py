"""Offline regression tests against the reviewed seed-0 predictions."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from .hybrid import evaluate, route, trial

RUN = Path(__file__).with_name("runs") / "full-01.jsonl"


class HybridTests(unittest.TestCase):
    def setUp(self):
        with RUN.open(encoding="utf-8") as stream:
            self.manifest = json.loads(next(stream))
            self.rows = [json.loads(line) for line in stream]
        self.rules = [row for row in self.rows if row["system"] == "rules"]
        self.single = {trial(row): row for row in self.rows if row["system"] == "single"}

    def test_route_without_labels_or_outcome_filtering(self):
        with patch.object(Path, "read_text", side_effect=AssertionError("Read labels")):
            routed = route(self.rules, self.single, "rules_single")
        expected = "16 23 25 26 28 36 39 51 52 53 54 57 58".split()
        self.assertEqual([row["case"] for row in routed if row["calls"]], expected)
        for base, row in zip(self.rules, routed, strict=True):
            if base["case"] in expected:
                # Includes 54, where replacing a correct review worsens the score.
                agent = self.single[trial(base)]
                self.assertEqual(row["plan"], agent["plan"])
                self.assertEqual(row["result"], agent["result"])
                self.assertAlmostEqual(row["elapsed_ms"], base["elapsed_ms"] + agent["elapsed_ms"])
            else:
                self.assertEqual(row, dict(base, system="rules_single"))

    def test_match_seed_and_repetition(self):
        base = next(row for row in self.rules if row["case"] == "23")
        agent = self.single[trial(base)]
        other = dict(agent, seed=1, repeat=2, elapsed_ms=123)
        predictions = {trial(agent): agent, trial(other): other}
        routed = route([dict(base, seed=1, repeat=2)], predictions, "rules_single")
        self.assertAlmostEqual(routed[0]["elapsed_ms"], base["elapsed_ms"] + 123)
        for seed, repeat in [(1, 0), (0, 2)]:
            with self.assertRaisesRegex(ValueError, "Missing"):
                route([dict(base, seed=seed, repeat=repeat)], predictions, "rules_single")

    def test_missing_or_duplicate_predictions(self):
        for bad in [self.rows[:-1], self.rows + self.rows[:1]]:
            with self.assertRaisesRegex(ValueError, "exactly one prediction"):
                evaluate(self.manifest, bad)

    def test_verifier_rejects_tampered_result(self):
        self.single["23", 0, 0]["result"]["due"] = 0
        with self.assertRaisesRegex(ValueError, "differs from replay"):
            evaluate(self.manifest, self.rows)

    def test_saved_comparison(self):
        results = evaluate(self.manifest, self.rows)["retrospective_simulations"]
        for name, failures, pairs, requests, inputs, outputs in [
            ("rules_single", ["54", "58"], 8, 13, 24216, 4260),
            ("rules_multi", ["26", "53", "54"], 9, 26, 28506, 4984),
        ]:
            result = results[name]
            self.assertEqual(result["failed_cases"], failures)
            self.assertEqual(result["strict"], 60 - len(failures))
            self.assertEqual(result["unnecessary_reviews"], len(failures) - 1)
            self.assertEqual(result["wrong_balances"], 0)
            self.assertEqual(result["false_resolutions"], 0)
            self.assertEqual(result["both_correct"], pairs)
            self.assertEqual(result["fallbacks"], 13)
            self.assertEqual(result["model_requests"], requests)
            self.assertEqual(result["input_tokens_reported"], inputs)
            self.assertEqual(result["output_tokens_reported"], outputs)
            self.assertEqual(len(result["recovered"]), 10 - len(failures))
            self.assertEqual(result["regressions"], [dict(case="54", seed=0, repeat=0)])
