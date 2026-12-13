from copy import deepcopy
import json
import sqlite3
import unittest
from unittest.mock import patch

import settings
from server import initialize, scan


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        self.draft = dict(revision=0, values=dict(pollSeconds=90, diskFreePercent=20))

    def test_reject_invalid_expired_modified_and_replayed_plans(self):
        for value in [True, 30.5, "30", 29, 601]:
            with self.assertRaises(ValueError):
                settings.preview(self.db, dict(revision=0, values=dict(pollSeconds=value, diskFreePercent=20)))
        with patch("settings.time.time", return_value=1):
            expired = settings.preview(self.db, self.draft)
        with self.assertRaisesRegex(ValueError, "expired"):
            settings.apply(self.db, expired)
        approval = settings.preview(self.db, self.draft)
        modified = deepcopy(approval)
        modified["plan"]["values"]["pollSeconds"] = 120
        with self.assertRaisesRegex(ValueError, "Invalid"):
            settings.apply(self.db, modified)
        self.assertEqual(settings.read(self.db)["revision"], 0)
        settings.apply(self.db, approval)
        with self.assertRaisesRegex(ValueError, "Stale"):
            settings.apply(self.db, approval)

    def test_live_threshold_and_approved_restore(self):
        probes = {"Windows": lambda: dict(resources=dict(total=100, free=40, cpu=5),
                                           disk=[dict(Name="D:", Size=100, FreeSpace=15)])}
        initial = json.loads(scan(self.db, probes))
        self.assertFalse(initial["incidents"])
        saved = settings.apply(self.db, settings.preview(self.db, self.draft))
        active = json.loads(scan(self.db, probes))
        self.assertEqual(active["effective"], self.draft["values"])
        self.assertIn("20%", active["incidents"][0]["symptom"])
        restore = dict(revision=saved["revision"], values=saved["previous"])
        settings.apply(self.db, settings.preview(self.db, restore))
        restored = json.loads(scan(self.db, probes))
        self.assertEqual(restored["effective"], initial["effective"])
        self.assertEqual(restored["revision"], 2)
        self.assertEqual(restored["incidents"][0]["outcome"], "Closed after threshold change")
