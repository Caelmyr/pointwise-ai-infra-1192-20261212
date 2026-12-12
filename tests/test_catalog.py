import unittest

from rankrelay.catalog.service import build, selection, validate_document
from rankrelay.example import candidates


class TestCatalog(unittest.TestCase):
    def setUp(self):
        self.fixture = candidates("stable")
        self.request = {"request":"q0", "min_heads":2}

    def test_normalization_stabilizes_container_order(self):
        original = build(self.fixture["archive"], self.fixture["heads"])
        self.fixture["archive"]["items"].reverse()
        rebuilt = build(self.fixture["archive"], list(reversed(self.fixture["heads"])))
        self.assertEqual(original["digest"], rebuilt["digest"])

    def test_detect_duplicate_identity(self):
        self.fixture["archive"]["items"].append(self.fixture["archive"]["items"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build(self.fixture["archive"], self.fixture["heads"])

    def test_selection_reports_actual_hold(self):
        self.fixture["archive"]["items"][0]["hold"] = True
        doc = build(self.fixture["archive"], self.fixture["heads"])
        _, result, counts, _ = selection(doc, self.request, self.fixture["heads"])
        self.assertEqual([item.key for item in result], ["glass"])
        self.assertEqual(counts, {"held": 1})

    def test_filter_to_group(self):
        self.fixture["archive"]["items"][1]["group"] = "special"
        doc = build(self.fixture["archive"], self.fixture["heads"])
        _, result, counts, _ = selection(doc, self.request | {"group":"special"}, self.fixture["heads"])
        self.assertEqual([item.key for item in result], ["glass"])
        self.assertEqual(counts, {"different-group": 1})

    def test_explicitly_omit_one(self):
        doc = build(self.fixture["archive"], self.fixture["heads"])
        _, rows, _, excluded = selection(doc, self.request | {"omit":["glass", "glass"]}, self.fixture["heads"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(excluded["glass"], "omitted")

    def test_detect_changed_archive_documents(self):
        doc = build(self.fixture["archive"], self.fixture["heads"])
        doc["items"][0]["scores"]["blend"] = "100"
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            validate_document(doc)

    def test_compare_candidate_changes_checks_state_and_actual_scores(self):
        from rankrelay.catalog.service import differences
        left = build(self.fixture["archive"], self.fixture["heads"])
        self.fixture["archive"]["items"][0]["scores"]["blend"] = 100
        self.fixture["archive"]["items"][0]["group"] = "steel-group"
        self.fixture["archive"]["items"][1]["hold"] = True
        right = build(self.fixture["archive"], self.fixture["heads"])
        result = differences(left, right)
        self.assertEqual(result["score_changes"], {"steel":["blend"]})
        self.assertEqual(result["group_changes"], ["steel"])
        self.assertEqual(result["hold_changes"], ["glass"])
        self.assertNotEqual(result["from"], result["to"])

    def test_archive_rejects_foreign_head_scores(self):
        unknown = {"key":"foreign","scores":{"mystery": 3}}
        self.fixture["archive"]["items"].append(unknown)
        with self.assertRaisesRegex(ValueError, "unknown head"):
            build(self.fixture["archive"], self.fixture["heads"])
        self.fixture["archive"]["items"].pop()
        self.fixture["archive"]["items"][0]["scores"].pop("audio")
        archive = build(self.fixture["archive"], self.fixture["heads"])
        _, kept, counts, _ = selection(archive, self.request, self.fixture["heads"])
        self.assertEqual(kept[0].key, "glass")
        self.assertEqual(counts, {"missing-score":1})

    def test_selection_keeps_exact_decimal_score_with_leading_zeroed_key(self):
        raw = self.fixture["archive"]["items"][0]
        raw["key"] = "0009"
        raw["scores"]["audio"] = "9007199254740992.01"
        result = build(self.fixture["archive"], self.fixture["heads"])
        _, rows, _, _ = selection(result, self.request, self.fixture["heads"])
        scored = {row.key: dict(row.scores) for row in rows}
        self.assertIn("0009", scored)
        self.assertEqual(scored["0009"]["audio"], "9007199254740992.01")
