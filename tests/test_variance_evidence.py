"""Part A: independent per-head variance attribution and its release gates."""
from itertools import product
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest

from rankrelay.evidence.service import capture
from rankrelay.evidence.variance import (evaluate, population_variance,
                                         report_digest)
from rankrelay.example import trial
from rankrelay.gateway.service import Workbench, invoke


def signed_trial(generation="synthetic", heads=("audio", "visual", "blend"),
                 magnitudes=(1, 1, 1), common_scale=10**12):
    """Build the same eight-block full-factorial case as rankrelay.example."""
    run = {"generation": generation, "capture": f"{generation}-r1",
           "protocol": "shadow-paired", "heads": list(heads)}
    deliveries = []
    for number, signs in enumerate(product((-1, 1), repeat=3)):
        for head, sign, magnitude in zip(heads, signs, magnitudes):
            deliveries.append({
                "capture": run["capture"], "block": f"b{number}", "head": head,
                "revision": 1,
                "value": number * common_scale + sign * magnitude})
    return run, deliveries


class TestIndependentVariance(unittest.TestCase):
    def report(self, generation="canary", cap="4", **kwargs):
        sample = trial(generation)
        view = capture(sample["run"], sample["deliveries"])
        return evaluate(view, cap, **kwargs), view

    def test_fixture_separates_common_block_difficulty_from_independent_noise(self):
        stable, stable_view = self.report("stable")
        self.assertEqual(stable["identity"]["aligned_block_count"], 8)
        self.assertEqual(stable["verdict"], "compatible")
        self.assertTrue(stable["evidence_valid"])
        self.assertEqual(
            {head: item["variance"] for head, item in stable["variances"].items()},
            {"audio": "1", "blend": "1", "visual": "1"})
        self.assertEqual(stable["healthy_heads"], ["audio", "blend", "visual"])
        self.assertTrue(stable["releasable"])

        canary, canary_view = self.report("canary")
        self.assertEqual(canary["identity"]["capture"], canary_view["digest"])
        self.assertEqual(canary["verdict"], "compatible")
        self.assertEqual(
            {head: item["variance"] for head, item in canary["variances"].items()},
            {"audio": "1", "blend": "25", "visual": "1"})
        # The huge per-block common offset (number * 10**12) must not count as
        # the new head's independent variance.
        self.assertEqual(canary["healthy_heads"], ["audio", "visual"])
        self.assertEqual([item["head"] for item in canary["blocked_heads"]], ["blend"])
        self.assertEqual(canary["blocked_heads"][0]["variance"], "25")
        self.assertEqual(canary["eligible_heads"], ["audio", "visual"])
        self.assertEqual(canary["available_heads"], ["audio", "visual"])
        self.assertTrue(canary["releasable"])
        self.assertEqual(canary["pairwise_variances"],
                         {"audio~blend": "26", "audio~visual": "2", "blend~visual": "26"})

    def test_cap_equality_still_passes(self):
        run, rows = signed_trial(magnitudes=(2, 1, 1))
        view = capture(run, rows)
        at_cap = evaluate(view, "4")
        self.assertEqual(at_cap["variances"]["audio"]["variance"], "4")
        self.assertEqual(at_cap["healthy_heads"], ["audio", "blend", "visual"])
        just_over = evaluate(view, "3.999")
        self.assertEqual(just_over["healthy_heads"], ["blend", "visual"])
        self.assertEqual(just_over["blocked_heads"][0]["head"], "audio")
        zero_run, zero_rows = signed_trial(magnitudes=(0, 0, 0))
        zero_cap = evaluate(capture(zero_run, zero_rows), "0")
        self.assertEqual(zero_cap["healthy_heads"], ["audio", "blend", "visual"])
        self.assertTrue(all(item["variance"] == "0" for item in zero_cap["variances"].values()))

    def test_any_common_translation_including_huge_ints_is_invariant(self):
        base, _ = self.report("canary")
        sample = trial("canary")
        global_shift = [row | {"value": row["value"] + 10**150}
                        for row in sample["deliveries"]]
        shifted_global = evaluate(capture(sample["run"], global_shift), 4)
        self.assertEqual(shifted_global["variances"], base["variances"])
        self.assertEqual(shifted_global["pairwise_variances"], base["pairwise_variances"])

        per_block_shift = [
            row | {"value": row["value"] + (int(row["block"][1:]) + 1) * 10**140}
            for row in sample["deliveries"]]
        shifted_block = evaluate(capture(sample["run"], per_block_shift), 4)
        self.assertEqual(shifted_block["variances"], base["variances"])
        self.assertEqual(shifted_block["pairwise_variances"], base["pairwise_variances"])

    def test_shuffled_and_replayed_segments_keep_evidence_identity(self):
        sample = trial("canary")
        baseline_view = capture(sample["run"], sample["deliveries"])
        baseline = evaluate(baseline_view, 4)
        shuffled = list(sample["deliveries"])
        random.Random(20261212).shuffle(shuffled)
        shuffled.extend(sample["deliveries"][:9])
        reordered_view = capture(sample["run"], shuffled)
        reordered = evaluate(reordered_view, 4)
        self.assertEqual(reordered_view["digest"], baseline_view["digest"])
        self.assertEqual(reordered["digest"], baseline["digest"])
        self.assertEqual(report_digest(reordered), reordered["digest"])

    def test_fewer_than_eight_complete_blocks_is_explicitly_insufficient(self):
        sample = trial("stable")
        partial = [row for row in sample["deliveries"] if int(row["block"][1:]) < 7]
        view = capture(sample["run"], partial)
        self.assertEqual(view["counts"]["complete"], 7)
        report = evaluate(view, 4)
        self.assertEqual(report["verdict"], "insufficient-blocks")
        self.assertFalse(report["evidence_valid"])
        self.assertFalse(report["releasable"])
        self.assertEqual(report["healthy_heads"], [])
        self.assertEqual(report["reasons"][0]["code"], "not-enough-complete-blocks")
        self.assertEqual(report["reasons"][0]["observed"], 7)

    def test_latest_withdrawal_or_conflict_removes_alignment(self):
        sample = trial("canary")
        target = next(row for row in sample["deliveries"]
                       if row["block"] == "b7" and row["head"] == "blend")
        withdrawn = target | {"verdict": "withdrawn", "value": None, "revision": 2}
        view = capture(sample["run"], sample["deliveries"] + [withdrawn])
        self.assertEqual(view["counts"]["complete"], 7)
        report = evaluate(view, 4)
        self.assertEqual(report["verdict"], "insufficient-blocks")

        conflict = target | {"value": 99}  # same revision, different body -> conflict
        conflict_view = capture(sample["run"], sample["deliveries"] + [conflict])
        self.assertEqual(conflict_view["counts"]["complete"], 7)
        self.assertEqual(evaluate(conflict_view, 4)["verdict"], "insufficient-blocks")

    def test_negative_estimate_is_incompatible_and_never_clamped(self):
        heads = ("a", "b", "c")
        run = {"generation": "correlated", "capture": "corr-r1",
               "protocol": "shadow-paired", "heads": list(heads)}
        x_sequence = (-1, 1, -1, 1, -1, 1, -1, 1)
        deliveries = []
        for block, x in enumerate(x_sequence):
            offset = block * 10**12
            for head, disturbance in (("a", 0), ("b", x), ("c", -x)):
                deliveries.append({"capture": run["capture"], "block": f"b{block}",
                                   "head": head, "revision": 1,
                                   "value": offset + disturbance})
        view = capture(run, deliveries)
        report = evaluate(view, 4)
        self.assertEqual(report["verdict"], "incompatible")
        self.assertFalse(report["evidence_valid"])
        self.assertFalse(report["releasable"])
        self.assertEqual(report["healthy_heads"], [])
        self.assertEqual(report["variances"]["a"]["variance"], "-1")
        self.assertTrue(any(item["code"] == "negative-independent-variance"
                            for item in report["reasons"]))
        # The raw moment math itself is exact population variance.
        from fractions import Fraction
        self.assertEqual(population_variance([Fraction(v) for v in (-1, 1, -1, 1)]), 1)

    def test_generations_are_conclusions_but_not_merged(self):
        stable = evaluate(capture(trial("stable")["run"], trial("stable")["deliveries"]), 4)
        canary = evaluate(capture(trial("canary")["run"], trial("canary")["deliveries"]), 4)
        self.assertNotEqual(stable["identity"]["generation"], canary["identity"]["generation"])
        self.assertNotEqual(stable["digest"], canary["digest"])
        self.assertEqual(stable["identity"]["protocol"], canary["identity"]["protocol"])
        # Each report only lists its own aligned blocks.
        self.assertEqual(stable["identity"]["aligned_blocks"],
                         [f"b{i}" for i in range(8)])

    def test_http_route_alias_persistence_and_bad_cap(self):
        with TemporaryDirectory() as folder:
            workbench = Workbench(Path(folder) / "evidence.sqlite3")
            sample = trial("canary")
            capture_id = workbench.action("capture", sample)["capture"]
            status, body = invoke(workbench, "POST", "/variance-evidence",
                                  {"capture": capture_id, "max_variance": 4})
            self.assertEqual(status, 200)
            self.assertEqual(body["verdict"], "compatible")
            self.assertEqual(body["healthy_heads"], ["audio", "visual"])

            routes = invoke(workbench, "GET", "/routes", {})[1]["routes"]
            paths = {route["path"] for route in routes}
            self.assertIn("/variance-evidence", paths)
            self.assertIn("/evidence-release", paths)
            self.assertIn("/legacy-requests", paths)

            alias_status, alias_body = invoke(workbench, "POST", "/independent-variance",
                                              {"capture": capture_id, "max_variance": "4"})
            self.assertEqual(alias_status, 200)
            self.assertEqual(alias_body["digest"], body["digest"])

            via_limits = workbench.action(
                "variance_attribution",
                {"capture": capture_id,
                 "limits": {"minimum": 8, "allowed_variance": "4"}})
            self.assertEqual(via_limits["digest"], body["digest"])

            bad_status, bad_body = invoke(workbench, "POST", "/variance-evidence",
                                          {"capture": capture_id, "max_variance": -1})
            self.assertEqual((bad_status, bad_body["error"]), (400, "invalid"))
            missing_status, missing_body = invoke(workbench, "POST", "/variance-evidence",
                                                  {"capture": "nope", "max_variance": 4})
            self.assertEqual((missing_status, missing_body["error"]), (404, "missing"))
            inventory = workbench.action("inventory", {})["documents"]
            self.assertEqual(inventory["variance_evidence"], 1)


class TestRouteSurface(unittest.TestCase):
    def test_every_registered_action_has_a_workbench_handler(self):
        from rankrelay.gateway.contracts import ENDPOINTS, ROUTES
        workbench = Workbench(":memory:")
        for route in ENDPOINTS:
            handler = getattr(workbench, route.action, None)
            self.assertTrue(callable(handler), f"missing handler for action {route.action}")
        route_keys = [(route.method, route.path) for route in ENDPOINTS]
        self.assertEqual(len(route_keys), len(set(route_keys)))
        self.assertEqual(len(ROUTES), len(ENDPOINTS))
        paths = {route.path for route in ENDPOINTS}
        for required in ("/variance-evidence", "/evidence-release", "/evidence-check",
                         "/commitment", "/legacy-requests", "/migrate-request"):
            self.assertIn(required, paths)


if __name__ == "__main__":
    unittest.main()
