import unittest

from rankrelay.evidence.service import append, capture, describe_block
from rankrelay.example import trial


class TestEvidence(unittest.TestCase):
    def setUp(self):
        sample = trial()
        self.run = sample["run"]
        self.rows = sample["deliveries"]

    def test_complete_blocks_are_counted(self):
        self.assertEqual(capture(self.run, self.rows)["counts"]["complete"], 8)

    def test_transport_duplicates_leave_capture_identity(self):
        baseline = capture(self.run, self.rows)
        replay = capture(self.run, self.rows[15:] + self.rows[:15] + self.rows[:3])
        self.assertEqual(baseline["digest"], replay["digest"])
        self.assertNotEqual(baseline["counts"]["deliveries"], replay["counts"]["deliveries"])

    def test_latest_withdrawal_prevents_false_completion(self):
        withdrawal = self.rows[0] | {"verdict":"withdrawn", "value":None, "revision":2}
        view = capture(self.run, self.rows + [withdrawal])
        outcome = describe_block(view, "b0")
        self.assertEqual(outcome["excluded"]["audio"]["reason"], "withdrawn")
        self.assertFalse(outcome["complete"])

    def test_conflict_at_latest_revision(self):
        changed = self.rows[0] | {"value":99}
        view = capture(self.run, self.rows + [changed])
        self.assertEqual(describe_block(view, "b0")["excluded"]["audio"]["reason"], "conflict")

    def test_conflict_at_superseded_revision_does_not_poison_view(self):
        changed = self.rows[0] | {"value":99}
        replacement = changed | {"value":11, "revision":2}
        view = capture(self.run, self.rows + [changed, replacement])
        self.assertEqual(describe_block(view, "b0")["accepted"]["audio"]["value"], "11")

    def test_wrong_capture_rejected(self):
        with self.assertRaisesRegex(ValueError, "not part of this run"):
            capture(self.run, [self.rows[0] | {"capture":"other"}])

    def test_append_normalizes_values(self):
        owner = {"run": self.run, "deliveries": self.rows[:2]}
        merged = append(owner, [self.rows[2] | {"value":"-1.00"}])
        self.assertEqual(merged["deliveries"][2]["value"], "-1")
        self.assertEqual(len(owner["deliveries"]), 2)

    def test_return_partial_block_with_explicit_missing_heads(self):
        raw = [row for row in self.rows if row["block"] == "b0" and row["head"] != "blend"]
        result = capture(self.run, raw)
        view = describe_block(result, "b0")
        self.assertFalse(view["complete"])
        self.assertEqual(view["missing"], ["blend"])
        self.assertEqual(view["excluded"], {})
        self.assertEqual(sorted(view["accepted"]), ["audio","visual"])
        self.assertEqual(result["counts"]["expected_missing"], 1)

    def test_provenance_diff_shows_removed_and_gained_heads(self):
        from rankrelay.evidence.service import differences
        before = capture(self.run, self.rows)
        change = self.rows[2] | {"value":None,"revision":7,"verdict":"withdrawn"}
        extra = self.rows[1] | {"block":"last"}
        after = capture(self.run, self.rows[1:] + [change, extra])
        result = differences(before, after)
        self.assertEqual(result["added_blocks"], ["last"])
        self.assertEqual(len(result["changed"]), 1)
        self.assertEqual(result["changed"][0]["lost_heads"], ["audio","blend"])
        self.assertFalse(result["changed"][0]["complete"])

    def test_distinct_legacy_revision_does_not_affect_final_digest(self):
        newest = self.rows[0] | {"value":"2.5e2","revision":12}
        subset = [newest] + self.rows[1:]
        first = capture(self.run, subset)
        all_rows = list(reversed(subset + [self.rows[0]]))
        second = capture(self.run, all_rows)
        self.assertEqual(first["digest"], second["digest"])
        self.assertEqual(describe_block(second, "b0")["accepted"]["audio"]["value"], "250")
