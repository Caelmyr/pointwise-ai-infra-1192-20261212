from copy import deepcopy
import unittest

from rankrelay.catalog.service import build
from rankrelay.example import HEADS, candidates
from rankrelay.plans.service import prepare
from rankrelay.ranking.contracts import validate_receipt
from rankrelay.ranking.service import contrast, item, rank


class TestRanking(unittest.TestCase):
    def case(self, generation, heads=HEADS):
        fixture = candidates(generation)
        archive = build(fixture["archive"], fixture["heads"])
        release = prepare({"id":generation, "archive":archive["digest"], "weights":dict.fromkeys(heads,1)},
                          archive)
        return release, archive

    def test_actual_scores_are_weighted(self):
        result = rank({"request":"job", "min_heads":2}, *self.case("stable"))
        self.assertEqual(result["items"][0]["score"], "8")
        self.assertEqual(item(result, "steel")["head_contributions"]["blend"], "7/3")

    def test_capacity_failure_has_no_results(self):
        result = rank({"request":"job", "min_heads":3}, *self.case("canary", ("audio","visual")))
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["items"], [])

    def test_exact_ties_use_identifier(self):
        release, archive = self.case("stable")
        tied = deepcopy(archive)
        tied["items"][1]["scores"] = tied["items"][0]["scores"]
        result = rank({"request":"job", "min_heads":2}, release, tied)
        self.assertEqual([row["key"] for row in result["items"]], ["glass","steel"])

    def test_plan_and_archive_must_match(self):
        release, _ = self.case("stable")
        _, archive = self.case("canary")
        with self.assertRaisesRegex(ValueError, "do not match"):
            rank({"request":"job", "min_heads":2}, release, archive)

    def test_compare_observes_actual_rank_moves(self):
        request = {"request":"job", "min_heads":2}
        old = rank(request, *self.case("stable"))
        new = rank(request, *self.case("canary", ("audio","visual")))
        result = contrast(old, new)
        self.assertEqual([row["key"] for row in result["moves"]], ["glass","steel"])

    def test_checksum_protects_delivered_rankings(self):
        result = rank({"request":"job", "min_heads":2}, *self.case("stable"))
        result["items"][0]["score"] = "0"
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            validate_receipt(result)

    def test_comparison_explains_different_weights_for_common_item(self):
        from rankrelay.ranking.service import compare_scores, contributors
        query = {"request":"same", "min_heads":2}
        before = rank(query, *self.case("stable"))
        after = rank(query, *self.case("canary", ("audio","visual")))
        result = compare_scores(before, after)
        self.assertEqual(result["from_generation"], "stable")
        self.assertEqual(result["to_generation"], "canary")
        self.assertEqual(result["score_changes"][0]["key"], "glass")
        self.assertEqual(result["score_changes"][0]["delta"], "9/2")
        self.assertEqual(contributors(before, "steel")["score"], "8")
        self.assertEqual(contributors(after, "glass")["score"], "17/2")

    def test_rollup_counts_unique_receipts_and_explicit_unavailability(self):
        from rankrelay.ranking.service import batch_receipts
        old = rank({"request":"q-a", "min_heads":2}, *self.case("stable"))
        reduced = self.case("canary", ("audio","visual"))
        valid = rank({"request":"q-b", "min_heads":2}, *reduced)
        missed = rank({"request":"q-c", "min_heads":3}, *reduced)
        result = batch_receipts([old, valid, old, missed, valid])
        self.assertEqual(result["observed"], 3)
        self.assertEqual(result["by_generation"], {"stable":1,"canary":2})
        self.assertEqual(result["by_status"], {"served":2,"unavailable":1})

    def test_receipts_with_different_top_count_are_not_comparable(self):
        case = self.case("stable")
        first = rank({"request":"q1", "min_heads":2, "top":1}, *case)
        second = rank({"request":"q2", "min_heads":2, "top":2}, *case)
        with self.assertRaisesRegex(ValueError,"top parameters"):
            contrast(first, second)
        self.assertEqual(len(second["items"]), 2)
        self.assertEqual(len(first["items"]), 1)
