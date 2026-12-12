from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rankrelay.example import demo, install_fixture, trial
from rankrelay.gateway.service import Workbench, invoke


class TestGateway(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.database = Path(folder.name) / "test.sqlite3"
        self.workbench = Workbench(self.database)

    def test_demo_delivers_ranked_result_and_capture(self):
        result = demo(self.database)
        self.assertEqual(result["ranking"]["items"][0]["key"], "steel")
        self.assertEqual(result["capture"]["counts"]["complete"], 8)
        self.assertEqual(demo(self.database)["ranking"], result["ranking"])

    def test_routes_expose_established_workflow(self):
        status, body = invoke(self.workbench, "GET", "/routes", {})
        self.assertEqual(status, 200)
        self.assertIn("/complete", [row["path"] for row in body["routes"]])

    def test_wrong_payload_returns_bad_request(self):
        status, body = invoke(self.workbench, "POST", "/complete", {"request": 11})
        self.assertEqual((status, body["error"]), (400, "invalid"))

    def test_capture_replay_preserves_durable_view(self):
        sample = trial()
        first = self.workbench.action("capture", sample)
        sample["deliveries"].extend(sample["deliveries"][:5])
        second = self.workbench.action("capture", sample)
        self.assertEqual(first["capture"], second["capture"])
        self.assertEqual(second["counts"]["deliveries"], 29)

    def test_reused_id_with_different_request_is_conflict(self):
        install_fixture(self.workbench, "stable")
        self.workbench.action("activate", {"release":"stable"})
        good = {"request":"q1","min_heads":2}
        self.workbench.action("accept", good)
        status, body = invoke(self.workbench, "POST", "/accept", good | {"top":1})
        self.assertEqual((status, body["error"]), (409, "conflict"))

    def test_completed_result_survives_new_release_and_restart(self):
        install_fixture(self.workbench, "stable")
        install_fixture(self.workbench, "canary", heads=("audio","visual"))
        self.workbench.action("activate", {"release":"stable"})
        self.workbench.action("accept", {"request":"q1","min_heads":2})
        first = self.workbench.action("complete", {"request":"q1"})
        self.workbench.action("activate", {"release":"canary"})
        after = Workbench(self.database)
        self.assertEqual(first, after.action("complete", {"request":"q1"}))
        after.action("accept", {"request":"q2","min_heads":2})
        self.assertEqual(after.action("complete", {"request":"q2"})["items"][0]["key"], "glass")

    def test_unknown_routes_are_not_actions(self):
        self.assertEqual(invoke(self.workbench, "POST", "/missing", {})[0], 404)

    def test_inspect_then_compare_captures(self):
        sample = trial()
        start = self.workbench.action("capture", sample)
        sample["deliveries"] = sample["deliveries"][1:]
        finish = self.workbench.action("capture", sample)
        result = self.workbench.action("observed_change", {"from":start["capture"],"to":finish["capture"]})
        self.assertEqual(result["changed"][0]["block"], "b0")
        self.assertEqual(result["changed"][0]["lost_heads"], ["audio"])
        two = self.workbench.action("inventory", {})["documents"]
        self.assertEqual(two, {"captures":2})
        page = self.workbench.action("records", {"namespace":"captures", "limit":1})
        self.assertIn(page["next"], {start["capture"],finish["capture"]})

    def test_switch_impact_does_not_activate_the_selected_plan(self):
        install_fixture(self.workbench, "stable")
        install_fixture(self.workbench, "canary", heads=("audio","visual"))
        self.workbench.action("activate", {"release":"stable"})
        impact = self.workbench.action("switch_impact", {"from":"stable","to":"canary",
                                                          "groups":["general"],"min_heads":3})
        state = self.workbench.action("active", {})["active"]
        self.assertEqual(state["serial"], 1)
        self.assertEqual(state["release"], "stable")
        self.assertTrue(impact["groups"][0]["would_stop"])
