"""Part B: evidence-governed cutover and restartable request commitments.

The chosen strategy is the restricted cutover: the canary generation's
variance evidence certifies only audio and visual (blend is anomalous at
variance 25 > cap 4); a single new restricted plan on the same alias activates
the canary two-head archive.  Three-head requests under that plan are explicitly
unavailable, while a three-head request accepted under the old certified stable
plan keeps its original ranking across the switch and process restarts.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rankrelay.custody.contracts import HistoricalCommitmentMissing
from rankrelay.example import candidates, trial
from rankrelay.gateway.service import Workbench, invoke
from rankrelay.ranking.service import rank as rank_now


class DeliveryCommitmentTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "delivery.sqlite3"
        self.wb = Workbench(self.db)
        self.stable_capture = self.wb.action("capture", trial("stable"))["capture"]
        self.canary_capture = self.wb.action("capture", trial("canary"))["capture"]
        self.stable_archive = self.wb.action("archive", candidates("stable"))
        self.canary_archive = self.wb.action("archive", candidates("canary"))
        self.stable_release = self.wb.action("release", {
            "id": "stable-three", "archive": self.stable_archive["digest"],
            "weights": {"audio": 1, "visual": 1, "blend": 1}})
        self.wb.action("activate", {"release": "stable-three"})

    def cutover_to_restricted_canary(self, workbench, previous_serial=1):
        report = workbench.action("variance_evidence",
                                   {"capture": self.canary_capture, "max_variance": 4})
        self.assertEqual(report["healthy_heads"], ["audio", "visual"])
        release = workbench.action("evidence_release", {
            "id": "canary-restricted", "evidence": report["digest"],
            "archive": self.canary_archive["digest"],
            "weights": {"audio": 1, "visual": 1}})
        activated = workbench.action("activate",
                                      {"release": "canary-restricted",
                                       "previous_serial": previous_serial})
        return report, release, activated

    def test_headline_cutover_pending_old_request_keeps_steel(self):
        # Accept a three-head query under the old plan and leave it incomplete.
        accepted = self.wb.action("accept", {"request": "old-three", "min_heads": 3})
        self.assertEqual(accepted["commitment"]["release"], "stable-three")
        self.assertEqual(accepted["commitment"]["heads"], ["audio", "blend", "visual"])

        # A fresh Workbench on the same database stands in for another process.
        other = Workbench(self.db)
        report, release, activated = self.cutover_to_restricted_canary(other)
        self.assertEqual(activated["serial"], 2)
        self.assertEqual(activated["release"], "canary-restricted")
        self.assertTrue(release["consistency"]["consistent"])
        checked = other.action("evidence_check", {
            "evidence": report["digest"], "archive": self.canary_archive["digest"],
            "release": "canary-restricted"})
        self.assertTrue(checked["consistent"])
        self.assertTrue(checked["checks"]["release_binds_evidence"])
        self.assertEqual(release["evidence_binding"]["evidence"], report["digest"])
        self.assertEqual(release["evidence_binding"]["healthy_heads"], ["audio", "visual"])

        # Complete the old pending request in the new process: it must rank with
        # the acceptance-time stable plan and its stable archive -> steel first.
        old_receipt = other.action("complete", {"request": "old-three"})
        self.assertEqual(old_receipt["status"], "served")
        self.assertEqual(old_receipt["items"][0]["key"], "steel")
        self.assertEqual(old_receipt["items"][0]["score"], "8")
        self.assertEqual(old_receipt["release"], "stable-three")
        self.assertEqual(old_receipt["generation"], "stable")
        self.assertEqual(old_receipt["heads"], ["audio", "blend", "visual"])
        self.assertIsNone(old_receipt["evidence"])

        # New two-head request under the restricted plan -> canary glass first.
        other.action("accept", {"request": "new-two", "min_heads": 2})
        two = other.action("complete", {"request": "new-two"})
        self.assertEqual(two["status"], "served")
        self.assertEqual([row["key"] for row in two["items"]], ["glass", "steel"])
        self.assertEqual(two["items"][0]["score"], "8.5")
        self.assertEqual(two["release"], "canary-restricted")
        self.assertEqual(two["generation"], "canary")
        self.assertEqual(two["heads"], ["audio", "visual"])
        self.assertEqual(two["evidence"]["evidence"], report["digest"])
        self.assertEqual(two["archive"], self.canary_archive["digest"])

        # New three-head request under the restricted two-head plan is explicit
        # unavailable, never silently downgraded and never ranked with blend.
        other.action("accept", {"request": "new-three", "min_heads": 3})
        three = other.action("complete", {"request": "new-three"})
        self.assertEqual(three["status"], "unavailable")
        self.assertEqual(three["items"], [])
        self.assertEqual(three["details"]["reason"], "not-enough-heads")
        self.assertEqual(three["details"]["required"], 3)
        self.assertEqual(three["details"]["available"], 2)
        self.assertEqual(three["details"]["available_heads"], ["audio", "visual"])

        # Restart again: receipts are stable and the alias is the only new plan.
        restarted = Workbench(self.db)
        self.assertEqual(restarted.action("complete", {"request": "old-three"}), old_receipt)
        self.assertEqual(restarted.action("receipt", {"request": "old-three"}), old_receipt)
        active = restarted.action("active", {})["active"]
        self.assertEqual((active["serial"], active["release"]), (2, "canary-restricted"))
        inventory = restarted.action("inventory", {})
        self.assertEqual(inventory["alias"]["release"], "canary-restricted")
        self.assertEqual(inventory["documents"]["releases"], 2)

        # Same request id + same payload replays the original commitment.
        replay = restarted.action("accept", {"request": "old-three", "min_heads": 3})
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["commitment"], accepted["commitment"])
        self.assertTrue(replay["completed"])

        # Same id with a conflicting payload is rejected over HTTP as 409.
        status, body = invoke(restarted, "POST", "/accept",
                              {"request": "old-three", "min_heads": 3, "top": 2})
        self.assertEqual((status, body["error"]), (409, "conflict"))

    def test_legal_rollback_honors_new_commitments_and_keeps_old_receipts(self):
        self.wb.action("accept", {"request": "old-three", "min_heads": 3})
        other = Workbench(self.db)
        self.cutover_to_restricted_canary(other)
        old = other.action("complete", {"request": "old-three"})
        self.assertEqual(old["items"][0]["key"], "steel")

        # Legal rollback of the alias to the certified old plan (serial 2 -> 3).
        rolled = other.action("activate", {"release": "stable-three", "previous_serial": 2})
        self.assertEqual(rolled["serial"], 3)
        self.assertEqual(other.action("active", {})["active"]["release"], "stable-three")

        other.action("accept", {"request": "rollback-three", "min_heads": 3})
        receipt = other.action("complete", {"request": "rollback-three"})
        self.assertEqual(receipt["items"][0]["key"], "steel")
        self.assertEqual(receipt["release"], "stable-three")
        # The earlier restricted-era receipt is untouched by the rollback.
        self.assertEqual(other.action("receipt", {"request": "old-three"})["items"][0]["key"],
                         "steel")

    def test_evidence_release_rejects_cross_generation_and_head_mismatch(self):
        canary_report = self.wb.action(
            "variance_evidence", {"capture": self.canary_capture, "max_variance": 4})
        stable_report = self.wb.action(
            "variance_evidence", {"capture": self.stable_capture, "max_variance": 4})

        # Evidence generation must match the candidate archive generation.
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.wb.action("evidence_release", {
                "id": "wrong-generation", "evidence": canary_report["digest"],
                "archive": self.stable_archive["digest"],
                "weights": {"audio": 1, "visual": 1}})

        # Release head set must equal the certified healthy set.
        with self.assertRaisesRegex(ValueError, "exactly the cap-passing"):
            self.wb.action("evidence_release", {
                "id": "mixed-heads", "evidence": canary_report["digest"],
                "archive": self.canary_archive["digest"],
                "weights": {"audio": 1, "visual": 1, "blend": 1}})

        # An incompatible/insufficient report can never bind a release.
        partial = [row for row in trial("canary")["deliveries"]
                   if int(row["block"][1:]) < 7]
        partial_capture = self.wb.action("capture",
                                           {"run": trial("canary")["run"],
                                            "deliveries": partial})["capture"]
        weak = self.wb.action("variance_evidence",
                               {"capture": partial_capture, "max_variance": 4})
        self.assertFalse(weak["releasable"])
        status, body = invoke(self.wb, "POST", "/evidence-release", {
            "id": "blocked", "evidence": weak["digest"],
            "archive": self.canary_archive["digest"], "weights": {"audio": 1}})
        self.assertEqual((status, body["error"]), (400, "invalid"))

        # The stable three-head evidence cross-checks against its archive even
        # though the manually created stable release predates evidence binding.
        check = self.wb.action("evidence_check", {
            "evidence": stable_report["digest"], "archive": self.stable_archive["digest"]})
        self.assertTrue(check["consistent"])
        self.assertTrue(check["checks"]["generation_matches_archive"])
        self.assertTrue(check["checks"]["healthy_heads_in_archive"])

    def test_both_qualified_heads_failing_blocks_new_plan(self):
        # Cap below the healthy audio/visual variance (1): every canary head fails.
        report = self.wb.action("variance_evidence",
                                {"capture": self.canary_capture, "max_variance": "0.5"})
        self.assertEqual(report["healthy_heads"], [])
        self.assertFalse(report["releasable"])
        with self.assertRaisesRegex(ValueError, "no cap-passing head"):
            self.wb.action("evidence_release", {
                "id": "nothing-healthy", "evidence": report["digest"],
                "archive": self.canary_archive["digest"]})

    def test_legacy_pending_request_is_reported_with_migration_path(self):
        # Simulate a database written by the previous application version:
        # requests namespace holds the bare normalized query, no commitment.
        legacy_query = {"request": "legacy-q", "min_heads": 3, "top": 3,
                        "group": None, "omit": []}
        with self.wb.storage.transaction() as writer:
            writer.save("requests", "legacy-q", legacy_query)

        with self.assertRaises(HistoricalCommitmentMissing) as caught:
            self.wb.action("complete", {"request": "legacy-q"})
        self.assertEqual(caught.exception.code, "historical-commitment-missing")
        self.assertIn("migrate_request", caught.exception.details["migration"])

        listing = self.wb.action("legacy_requests", {})
        self.assertEqual([item["request"] for item in listing["legacy_requests"]],
                         ["legacy-q"])
        self.assertEqual(listing["legacy_requests"][0]["state"], "pending-legacy")
        self.assertIn("migrate_request", listing["migration_strategy"])

        status, body = invoke(self.wb, "POST", "/complete", {"request": "legacy-q"})
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "historical-commitment-missing")

        # Explicit operator attestation binds the historical release; the system
        # never guessed it from the current alias.
        migrated = self.wb.action("migrate_request",
                                   {"request": "legacy-q",
                                    "release": "stable-three",
                                    "note": "operator attested from runbook"})
        self.assertTrue(migrated["migrated"])
        self.assertEqual(migrated["commitment"]["release"], "stable-three")
        self.assertTrue(migrated["commitment"]["migrated"])

        receipt = self.wb.action("complete", {"request": "legacy-q"})
        self.assertEqual(receipt["status"], "served")
        self.assertEqual(receipt["items"][0]["key"], "steel")

        commitment = self.wb.action("commitment", {"request": "legacy-q"})
        self.assertEqual(commitment["commitment"]["release"], "stable-three")
        self.assertTrue(commitment["receipt_present"])

        # Migrating an already-bound request is a no-op report, not a rewrite.
        again = self.wb.action("migrate_request",
                                {"request": "legacy-q", "release": "stable-three"})
        self.assertFalse(again["migrated"])

    def test_committed_filters_and_top_travel_with_the_acceptance(self):
        # Filtered request accepted under stable: omit glass, top 1, min_heads 2.
        self.wb.action("accept", {"request": "filtered-old", "min_heads": 2,
                                    "top": 1, "group": "general", "omit": ["glass"]})
        other = Workbench(self.db)
        self.cutover_to_restricted_canary(other)
        receipt = other.action("complete", {"request": "filtered-old"})
        # The commitment keeps the stable archive/plan and its filters, not the
        # new canary alias: only steel survives the omit and top limit.
        self.assertEqual(receipt["release"], "stable-three")
        self.assertEqual([row["key"] for row in receipt["items"]], ["steel"])
        self.assertEqual(receipt["details"]["exclusions"], {"omitted": 1})
        self.assertEqual(receipt["details"]["eligible"], 1)
        committed = other.action("commitment", {"request": "filtered-old"})
        self.assertEqual(committed["query"]["omit"], ["glass"])
        self.assertEqual(committed["query"]["top"], 1)

    def test_completed_receipt_from_old_schema_stays_readable(self):
        from rankrelay.common import fingerprint
        fixture = candidates("stable")
        from rankrelay.catalog.service import build
        from rankrelay.plans.service import prepare
        archive = build(fixture["archive"], fixture["heads"])
        release = prepare({"id": "stable-three", "archive": archive["digest"],
                           "weights": {"audio": 1, "visual": 1, "blend": 1}}, archive)
        outcome = rank_now({"request": "done-old", "min_heads": 2}, release, archive)
        # Simulate a receipt produced by the previous release: no evidence key
        # and a checksum over the old envelope shape.
        old_body = {key: value for key, value in outcome.items()
                    if key not in ("receipt", "evidence")}
        old_receipt = old_body | {"receipt": fingerprint(old_body)}
        self.assertNotIn("evidence", old_receipt)
        with self.wb.storage.transaction() as writer:
            writer.save("receipts", "done-old", old_receipt)
        self.assertEqual(self.wb.action("receipt", {"request": "done-old"}), old_receipt)
        self.assertEqual(self.wb.action("complete", {"request": "done-old"}), old_receipt)
        self.assertEqual(self.wb.action("complete", {"request": "done-old"})["items"][0]["key"],
                         "steel")


if __name__ == "__main__":
    unittest.main()
