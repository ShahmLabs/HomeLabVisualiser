import sqlite3
import unittest
from unittest.mock import patch

import control
import compose
import settings


class ComposeOverrides(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        control.initialize(self.db)
        settings.initialize_settings(self.db)
        self.row = ["id","/web","image","tag","running",None,"stack","web",None,{}, {},[],
                    ["TZ","TOKEN",None],0,None,"D:/Docker/Compose/stack/compose.yaml",[],False,["TZ=UTC",None]]
        self.docker = lambda: [self.row]
        self.read = self.enterContext(patch.object(compose,"read_config",return_value=("private","hash")))
        self.run = self.enterContext(patch.object(compose.subprocess,"run"))
        self.run.return_value.stdout = '{"services":{"web":{"environment":{"TZ":"Asia/Amman"}}}}'
        self.target = "compose/stack/web"
        source = compose.bindings(self.docker())[self.target]["source"]
        self.draft = dict(target=self.target,source=source,version=0,values={"TZ":"Asia/Amman"})

    def test_stage_clear_and_detect_drift(self):
        request = compose.preview(self.db,self.draft,self.docker)
        result = compose.apply(self.db,request,self.docker)
        current = compose.registry(self.db,self.docker())[self.target]
        self.assertEqual(current["override"], {"services":{"web":{"environment":self.draft["values"]}}})
        self.assertEqual(current["differences"], ["TZ"])
        with self.assertRaisesRegex(ValueError,"Stale"):
            compose.apply(self.db,request,self.docker)
        self.read.return_value = ("private","modified")
        current = compose.registry(self.db,self.docker())[self.target]
        self.assertTrue(current["sourceChanged"])
        self.assertNotIn("override",current)
        clear = dict(self.draft,source=current["source"],version=result["id"],values=current["previous"])
        compose.apply(self.db,compose.preview(self.db,clear,self.docker),self.docker)
        receipts = control.receipts(self.db)
        self.assertEqual([r["outcome"] for r in receipts],["Cleared","Staged"])
        self.assertNotIn("private",str(receipts))

    def test_unsupported_keys_duplicates_and_replacements(self):
        for values in ({"TOKEN":"private"},{"TZ":"private"},{"LANG":"C"}):
            with self.assertRaises(ValueError):
                compose.preview(self.db,dict(self.draft,values=values),self.docker)
        self.assertFalse(compose.bindings([self.row,self.row]))
        self.run.assert_not_called()
        request = compose.preview(self.db,self.draft,self.docker)
        self.row[0] = "new"
        with self.assertRaisesRegex(ValueError,"Stale"):
            compose.apply(self.db,request,self.docker)
        self.assertIsNone(control.latest(self.db,self.target))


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

    def test_interrupted_approval_requires_fresh_adoption(self):
        settings.initialize_settings(self.db)
        request = control.preview(self.db,self.draft)
        with patch.object(control,"finish",side_effect=RuntimeError), self.assertRaises(RuntimeError):
            control.apply(self.db,request)
        adopt = dict(self.draft,observed="true",action="adopt",version=1)
        with self.assertRaisesRegex(ValueError,"progress"):
            control.preview(self.db,adopt)
        control.reconcile(self.db)
        with self.assertRaisesRegex(ValueError,"expires"):
            control.preview(self.db,adopt)
        with patch("control.time.time",return_value=request["plan"]["expires"]+1):
            control.apply(self.db,control.preview(self.db,adopt))
        receipts = control.receipts(self.db)
        self.assertEqual([r["outcome"] for r in receipts],["Adopted","Recovery required"])
        self.assertEqual(receipts[1]["after"],"true")
        self.write.assert_called_once()


class MediaSettings(unittest.TestCase):
    def setUp(self):
        import media
        self.media = media
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        control.initialize(self.db)
        self.container = ["runtime", "/local-sonarr", "image", "lscr.io/linuxserver/sonarr:latest", "running",
                          None,None,None,None,{},{"8989/tcp":[{"HostIp":"127.0.0.1","HostPort":"8989"}]},
                          [{"Type":"bind","Destination":"/config","Source":str(media.CONFIG/"sonarr")}]]
        self.docker = lambda: [self.container]
        self.config = dict(id=1,theme="auto",showRelativeDates=True,enableColorImpairedMode=False,
                           firstDayOfWeek=0,uiLanguage=1,calendarWeekColumnHeader="ddd",shortDateFormat="MM/DD",
                           longDateFormat="MMMM DD",timeFormat="HH:mm")
        self.status = dict(appName="Sonarr",version=media.APPS["sonarr"][2],isDocker=True)
        self.health = []
        self.writes = []
        self.enterContext(patch.object(media,"request",side_effect=self.respond))
        row = media.read("sonarr",self.docker())[0]
        self.draft = dict(action="set",app="sonarr",values=dict(row["values"],theme="dark"),source=row["source"],revision=0)

    def respond(self,app,binding,path,body=None):
        if body:
            self.assertEqual(path,"config/ui/1")
            self.writes.append(body)
            self.config = body.copy()
        if path == "system/status":
            return self.status
        if path == "health":
            return self.health
        return self.config.copy()

    def test_roundtrip_preserves_unrelated_fields_and_rejects_replay(self):
        request = self.media.preview(self.db,self.draft,self.docker)
        before = self.config.copy()
        self.assertEqual(self.media.apply(self.db,request,self.docker)["outcome"],"Verified")
        self.assertEqual(self.config,dict(before,theme="dark"))
        with self.assertRaises(ValueError):
            self.media.apply(self.db,request,self.docker)
        self.assertEqual(len(self.writes),1)
        settings.initialize_settings(self.db)
        self.assertNotIn("calendarWeekColumnHeader",str(control.receipts(self.db)))

    def test_reject_version_host_binding_and_external_edits(self):
        request = self.media.preview(self.db,self.draft,self.docker)
        self.config["shortDateFormat"] = "DD/MM"
        with self.assertRaises(ValueError):
            self.media.apply(self.db,request,self.docker)
        self.status["version"] = "99.1.2.3"
        with self.assertRaises(ValueError):
            self.media.preview(self.db,self.draft,self.docker)
        self.container[10]["8989/tcp"][0]["HostIp"] = "0.0.0.0"
        with self.assertRaises(ValueError):
            self.media.endpoint("sonarr",self.docker())
        self.assertFalse(self.writes)

    def test_failed_follow_up_restores_original_config(self):
        request = self.media.preview(self.db,self.draft,self.docker)
        before = self.config.copy()
        self.health = None
        with self.assertRaisesRegex(ValueError, "Rolled back"):
            self.media.apply(self.db,request,self.docker)
        self.assertEqual(self.config,before)
        self.assertEqual(len(self.writes),2)
