import unittest

from rankrelay.catalog.service import build
from rankrelay.example import candidates
from rankrelay.plans.service import capabilities, prepare, preview, transition


class TestPlans(unittest.TestCase):
    def setUp(self):
        first = candidates("stable")
        self.archive = build(first["archive"], first["heads"])
        self.raw = {"id":"stable", "archive":self.archive["digest"],
                    "weights":{"blend":2, "audio":1, "visual":1}}

    def test_capabilities_report_actual_head_set(self):
        body = prepare(self.raw, self.archive)
        self.assertEqual(capabilities(body, 3)["heads"], ["audio","blend","visual"])
        self.assertFalse(capabilities(body, 4)["available"])

    def test_invalid_weight_rejected(self):
        self.raw["weights"]["audio"] = -1
        with self.assertRaisesRegex(ValueError, "strictly positive"):
            prepare(self.raw, self.archive)

    def test_reject_plan_for_other_archive(self):
        self.raw["archive"] = "other"
        with self.assertRaisesRegex(ValueError, "different archive"):
            prepare(self.raw, self.archive)

    def test_preview_reflects_entered_and_removed_head(self):
        body = prepare(self.raw, self.archive)
        new = prepare(self.raw | {"id":"changed", "weights":{"audio":1,"visual":1}}, self.archive)
        result = preview(body, new)
        self.assertEqual(result["exited_heads"], ["blend"])
        self.assertEqual(result["relative_weight_shift"], "1")

    def test_previous_serial_compares_exact_current_alias(self):
        body = prepare(self.raw, self.archive)
        current = transition(None, {"release":"stable", "previous_serial":0}, body)
        with self.assertRaisesRegex(ValueError, "serial changed"):
            transition(current, {"release":"stable", "previous_serial":0}, body)

    def test_correct_transition_advances_once(self):
        body = prepare(self.raw, self.archive)
        current = transition(None, {"release":"stable"}, body)
        next_state = transition(current, {"release":"stable", "previous_serial":1}, body)
        self.assertEqual(next_state["serial"], 2)
        self.assertEqual(next_state["digest"], current["digest"])

    def test_group_impact_counts_actual_release_availability(self):
        from rankrelay.plans.service import simulate_switch
        left = prepare(self.raw, self.archive)
        changed = candidates("canary")
        changed["archive"]["items"][0]["group"] = "special"
        right_archive = build(changed["archive"], changed["heads"])
        right = prepare({"id":"new","archive":right_archive["digest"],
                         "weights":{"audio":1,"visual":1}}, right_archive)
        full = simulate_switch(left, right, self.archive, right_archive, ["general","special"], 3)
        scoped = simulate_switch(left, right, self.archive, right_archive, ["general","special"], 2)
        self.assertTrue(full["groups"][0]["would_stop"])
        self.assertFalse(full["groups"][1]["would_start"])
        self.assertFalse(scoped["groups"][0]["would_stop"])
        self.assertTrue(scoped["groups"][1]["would_start"])

    def test_preview_archive_with_no_eligible_candidates_rejected(self):
        fixture = candidates("stable")
        for row in fixture["archive"]["items"]:
            row["hold"] = True
        obsolete = build(fixture["archive"], fixture["heads"])
        candidate = self.raw | {"id":"obsolete","archive":obsolete["digest"]}
        with self.assertRaisesRegex(ValueError, "cannot rank"):
            prepare(candidate, obsolete)
        self.assertEqual(obsolete["summary"]["holds"], {"general":2})

    def test_switch_impact_normalizes_repeated_group_requests(self):
        from rankrelay.plans.service import simulate_switch
        left = prepare(self.raw, self.archive)
        right = prepare(self.raw | {"id":"new"}, self.archive)
        result = simulate_switch(left, right, self.archive, self.archive, ["general","general"], 2)
        self.assertEqual(len(result["groups"]), 1)
        self.assertEqual(result["groups"][0], {"group":"general", "before":2,
                                               "after":2, "would_stop":False, "would_start":False})
