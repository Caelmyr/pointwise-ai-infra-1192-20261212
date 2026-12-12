import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rankrelay.custody.contracts import Conflict
from rankrelay.custody.service import active, log, lookup
from rankrelay.custody.storage import Storage


class TestCustody(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.storage = Storage(self.path)
        self.document = {"score":"0.25"}

    def test_stored_records_reopen(self):
        with self.storage.transaction() as write:
            write.save("archive", "one", self.document)
        self.assertEqual(lookup(Storage(self.path), "archive", "one"), self.document)

    def test_commit_exception_rolls_back_document_and_log(self):
        with self.assertRaises(ZeroDivisionError):
            with self.storage.transaction() as write:
                write.save("archive", "one", self.document)
                raise ZeroDivisionError()
        self.assertEqual(log(self.storage)["events"], [])
        with self.assertRaises(KeyError):
            lookup(self.storage, "archive", "one")

    def test_identical_replay_does_not_advance_log(self):
        with self.storage.transaction() as write:
            write.save("archive", "one", self.document)
            write.save("archive", "one", self.document)
        self.assertEqual(len(log(self.storage)["events"]), 1)

    def test_duplicate_key_conflict(self):
        with self.storage.transaction() as write:
            write.save("archive", "one", self.document)
        with self.assertRaises(Conflict):
            with self.storage.transaction() as write:
                write.save("archive", "one", {"score":"0.7"})
        self.assertEqual(lookup(self.storage, "archive", "one"), self.document)

    def test_alias_serial_does_not_jump(self):
        with self.storage.transaction() as write:
            write.activate({"serial":1,"release":"old"})
        with self.assertRaises(Conflict):
            with self.storage.transaction() as write:
                write.activate({"serial":3,"release":"new"})
        self.assertEqual(active(self.storage)["release"], "old")

    def test_checksum_detects_invalid_external_state(self):
        with self.storage.transaction() as write:
            write.save("archive", "one", self.document)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE documents SET body = 'null'")
        with self.assertRaisesRegex(Conflict, "checksum"):
            lookup(self.storage, "archive", "one")

    def test_log_uses_exclusive_cursor(self):
        with self.storage.transaction() as write:
            for key in ("one","two","three"):
                write.save("archive", key, self.document)
        first = log(self.storage, limit=2)
        self.assertEqual(first["next"], 2)
        next_page = log(self.storage, after=first["next"])
        self.assertEqual([row["key"] for row in next_page["events"]], ["archive/three"])

    def test_inventory_shows_alias_and_distinct_namespace_sizes(self):
        from rankrelay.custody.service import inventory
        with self.storage.transaction() as write:
            write.save("archives", "a", {"key":"a"})
            write.save("archives", "b", {"key":"b"})
            write.save("requests", "a", {"key":"a"})
            write.activate({"serial":1,"release":"old"})
        result = inventory(self.storage)
        self.assertEqual(result["last_event"], 4)
        self.assertEqual(result["alias"]["release"], "old")
        self.assertEqual(result["documents"], {"archives":2,"requests":1})

    def test_list_document_records_does_not_leak_other_namespace(self):
        from rankrelay.custody.service import paginate
        with self.storage.transaction() as write:
            for key in ("bd","ab","bb"):
                write.save("archive", key, {"a":4})
                write.save("capture", key, {"a":99})
        first = paginate(self.storage, "capture", limit=2)
        self.assertEqual(first["namespace"], "capture")
        self.assertEqual([row["key"] for row in first["records"]], ["ab","bb"])
        final = paginate(self.storage, "capture", first["next"], limit=2)
        self.assertEqual([row["key"] for row in final["records"]], ["bd"])
        self.assertEqual(final["records"][0]["digest"], first["records"][0]["digest"])
        self.assertEqual(final["next"], "bd")

    def test_page_beyond_end_preserves_cursor(self):
        from rankrelay.custody.service import paginate
        with self.storage.transaction() as write:
            write.save("archive", "test-end", {"value":"1"})
        result = paginate(self.storage, "archive", "test-end", 2)
        self.assertEqual(result["records"], [])
        self.assertEqual(result["namespace"], "archive")
        self.assertEqual(result["next"], "test-end")
