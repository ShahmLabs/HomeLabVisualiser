import json
import sqlite3
import unittest

from server import scan


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE snapshot(source TEXT PRIMARY KEY,body TEXT);
            CREATE TABLE changes(observed REAL,name TEXT,change TEXT);
        """)

    def collect(self, probe):
        return json.loads(scan(self.db, {"Docker": probe}))

    def test_replacement_and_failure(self):
        row = ["first", "/api", "sha256:abc", "api:v1", "running", None,
               "stack", "api", "db:service_healthy:false", {}, {}, [], ["PORT", None]]
        initial = self.collect(lambda: [row])

        def unavailable():
            raise TimeoutError("sensitive stderr")

        failed = self.collect(unavailable)
        self.assertEqual(failed["sources"]["Docker"]["error"], "TimeoutError")
        self.assertNotIn("sensitive stderr", str(failed))
        self.assertEqual(initial["sources"]["Docker"]["observed"], failed["sources"]["Docker"]["observed"])
        self.assertEqual(failed["changes"], [])
        row[0] = "replacement"
        result = self.collect(lambda: [row])
        graph = result["sources"]["Docker"]
        self.assertNotIn("container:first", graph["nodes"])
        self.assertIn("compose:stack/api", graph["nodes"])
        self.assertIn("compose:stack/db", graph["nodes"])
        self.assertCountEqual([e[2] for e in result["changes"]], ["removed", "added"])
