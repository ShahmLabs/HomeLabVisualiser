import sqlite3
import unittest
from unittest.mock import patch

import control
import settings


class WindowsPreferences(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        control.initialize(self.db)
        self.values = {"user": "false", "machine": None}
        self.key = "DOCKER_CLI_HINTS"
        self.draft = dict(target="user/"+self.key, version=0, observed="false", action="set", value="true")
        self.enterContext(patch.object(control, "stored", side_effect=lambda scope,key: self.values[scope] if key == self.key else None))
        self.fresh = self.enterContext(patch.object(control, "fresh_environment", side_effect=lambda: {
            self.key: self.values["user"] if self.values["user"] is not None else self.values["machine"]}))
        self.write = self.enterContext(patch.object(control, "write_user", side_effect=lambda k,v: self.values.update(user=v)))
        self.machine = self.enterContext(patch.object(control, "write_machine"))

    def test_allowlist_scope_and_approval_binding(self):
        for changes in [dict(target="user/PATH"),dict(target="machine/PYTHONUTF8"),
                        dict(value=True),dict(value="not-allowed"),dict(value="false"),dict(version=1)]:
            with self.assertRaises(ValueError):
                control.preview(self.db, {**self.draft,**changes})
        request = control.preview(self.db, self.draft)
        with self.assertRaises(ValueError):
            settings.apply(self.db, request)
        request["plan"]["after"] = None
        with self.assertRaises(ValueError):
            control.apply(self.db, request)
        self.write.assert_not_called()

    def test_drift_adopt_restore_and_replay(self):
        request = control.preview(self.db, self.draft)
        self.assertEqual(control.apply(self.db, request)["outcome"], "Verified")
        with self.assertRaises(ValueError):
            control.apply(self.db, request)
        row = control.registry(self.db)["rows"][0]
        self.assertEqual(row["restore"], "false")
        self.values["user"] = "false"
        self.assertTrue(control.registry(self.db)["rows"][0]["drift"])
        adopt = control.preview(self.db, dict(self.draft,version=1,action="adopt"))
        control.apply(self.db, adopt)
        self.assertFalse(control.registry(self.db)["rows"][0]["drift"])
        self.write.assert_called_once()

    def test_source_change_and_failed_verification(self):
        request = control.preview(self.db, self.draft)
        self.values["machine"] = "true"
        with self.assertRaisesRegex(ValueError, "changed"):
            control.apply(self.db, request)
        self.write.assert_not_called()
        self.values["machine"] = None
        self.fresh.side_effect = [{self.key:"false"}]*4
        with self.assertRaisesRegex(ValueError, "Rolled back"):
            control.apply(self.db, request)
        self.assertEqual(self.values["user"], "false")

    def test_machine_override_and_incomplete_recovery(self):
        request = control.preview(self.db, dict(self.draft,target="machine/"+self.key,observed=None))
        self.assertEqual(request["plan"]["effective"],"false")
        self.machine.side_effect = lambda p,h: self.values.update(machine="false")
        with self.assertRaisesRegex(ValueError, "Recovery required"):
            control.apply(self.db, request)
        self.write.assert_not_called()
        with self.assertRaisesRegex(ValueError, "interrupted"):
            control.preview(self.db, dict(self.draft,target="machine/"+self.key,version=1))
