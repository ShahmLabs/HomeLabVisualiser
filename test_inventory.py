import json
import sqlite3
import unittest

from server import initialize, scan


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)

    def collect(self, probe):
        return json.loads(scan(self.db, {"Docker": probe}))

    def test_replacement_and_failure(self):
        row = ["first", "/api", "sha256:abc", "api:v1", "running", None,
               "stack", "api", "db:service_healthy:false", {}, {}, [], ["PORT", None], 0, "2026-01-01"]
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

    def test_incident_deduplication_gap_recovery_and_removal(self):
        row = ["first", "/api", "sha256:abc", "api:v1", "running", "unhealthy",
               "stack", "api", "", {}, {}, [], [], 2, "2026-01-01"]
        self.collect(lambda: [row])
        repeated = self.collect(lambda: [row])
        self.assertEqual(len(repeated["incidents"]), 1)

        def missing():
            raise TimeoutError()

        gap = self.collect(missing)
        self.assertEqual(len(gap["incidents"]), 2)
        self.assertTrue(all(not item["ended"] for item in gap["incidents"]))
        row[5] = "starting"
        starting = self.collect(lambda: [row])
        self.assertEqual(starting["incidents"][0]["uid"], "container:first")
        self.assertIsNone(starting["incidents"][0]["ended"])
        row[5] = "healthy"
        recovered = self.collect(lambda: [row])
        self.assertEqual([i["outcome"] for i in recovered["incidents"]], ["Recovered"] * 2)
        row[5] = "unhealthy"
        self.collect(lambda: [row])
        removed = self.collect(lambda: [])
        self.assertEqual(removed["incidents"][0]["outcome"], "No longer observed")

    def test_stats_gap_does_not_duplicate_a_stale_sample(self):
        samples = {"container:id": {"cpu": 220, "memory": 95}}
        snapshot = json.loads(scan(self.db, {"Stats": lambda: samples}))
        self.assertFalse(snapshot["incidents"])
        self.assertEqual(snapshot["trends"]["container:id"][0][1:], [220, 95])

        def missing():
            raise TimeoutError()

        failed = json.loads(scan(self.db, {"Stats": missing}))
        self.assertEqual(snapshot["trends"], failed["trends"])
        self.db.execute("UPDATE samples SET observed=1")
        json.loads(scan(self.db, {"Stats": lambda: {}}))
        self.assertEqual(self.db.execute("SELECT count(*) FROM samples").fetchone()[0], 0)

    def test_kuma_gaps_and_maintenance_do_not_clear_outage(self):
        import time
        now = int(time.time())
        row = dict(id=4, name="Proxy", type="http", active=1, parent=3, status=0,
                   interval=60, heartbeat=now, ping=12, url="sensitive")
        group = dict(row, id=3, name="Web", type="group", parent=None)

        def collect():
            return json.loads(scan(self.db, {"Kuma": lambda: [group, row]}))

        first = collect()
        self.assertNotIn("sensitive", str(first))
        self.assertEqual(len(first["incidents"]), 1)
        self.assertEqual(first["sources"]["Kuma"]["edges"][0]["b"], "group:3")
        for status, active, heartbeat, state in [
            (1, 1, now - 180, "stale"), (1, 1, now + 180, "stale"),
            (1, 1, None, "unknown"), (3, 1, now, "maintenance"),
            (1, 0, now, "disabled"), (2, 1, now, "pending")
        ]:
            row.update(status=status, active=active, heartbeat=heartbeat)
            result = collect()
            self.assertEqual(result["sources"]["Kuma"]["nodes"]["monitor:4"]["state"], state)
            self.assertIsNone(result["incidents"][0]["ended"])
        row.update(status=1, active=1, heartbeat=now)
        self.assertEqual(collect()["incidents"][0]["outcome"], "Recovered")
