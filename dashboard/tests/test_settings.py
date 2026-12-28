"""Summary: Exercise settings and environment profiles.
Description: Exercise settings and environment profiles. Run this suite through unittest discovery.
Name: test_settings.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Parameters: unittest selection flags, all cases by default
Dependencies: Python unittest and local visualiser modules
Permissions: Developer account
Inputs: Test fixtures for settings and environment profiles
Outputs: Test results
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Runs isolated test cases
Recovery: Correct the failing case and rerun the named module
Example: python -B -m unittest test_settings
"""
from copy import deepcopy
import json
import sqlite3
import unittest
from unittest.mock import patch

import control
import settings
from server import initialize, scan, restore_preview


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        self.draft = dict(revision=0, values=dict(settings.read(self.db)["values"], pollSeconds=90, diskFreePercent=20))

    def test_history_detects_external_edits_and_rejects_rollback_from_altered_receipts(self):
        import verification
        db = self.db
        audit = control.ReceiptAudit(db)
        audit.writer(db)
        settings.apply(db,settings.preview(db,self.draft))
        with db:
            db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                          VALUES('assistant',1,'first','{}','operator','Pending')""")
        control.reconcile(db)
        self.assertEqual(audit.history(db)["integrity"],"Verified")
        with self.assertRaises(sqlite3.IntegrityError), db:
            db.execute("UPDATE control_changes SET outcome='Verified'")
        copy = sqlite3.connect(":memory:")
        self.addCleanup(copy.close)
        db.backup(copy)
        self.assertTrue(control.ReceiptAudit(copy).valid(copy))
        for sql in ("UPDATE control_changes SET actor='other'", "DELETE FROM control_changes",
                    "UPDATE scan_settings SET previous='{}'", "DELETE FROM receipt_audit"):
            with self.subTest(sql=sql):
                with copy:
                    copy.execute(sql)
                self.assertEqual(audit.history(copy)["receipts"],[])
                with self.assertRaises(ValueError):
                    audit.writer(copy)
                self.assertEqual(verification.rehearse(copy),dict(status="Failed",stage="Recovery journal"))
                db.backup(copy)

    def test_event_checkpoint_rejects_a_valid_older_database(self):
        audit = control.ReceiptAudit(self.db)
        audit.writer(self.db)
        older = sqlite3.connect(":memory:")
        self.addCleanup(older.close)
        self.db.backup(older)
        settings.apply(self.db,settings.preview(self.db,self.draft))
        events = []
        with patch.object(control.ReceiptAudit,"read_anchor",side_effect=lambda:events[-1] if events else ""), \
                patch.object(control.ReceiptAudit,"log_anchor",side_effect=events.append):
            audit.checkpoint_history(self.db)
            audit.checkpoint_history(self.db,refresh=True)
            self.assertEqual(audit.checkpoint,"Verified")
            recovered = control.ReceiptAudit(older)
            self.assertTrue(recovered.valid(older))
            recovered.checkpoint_history(older)
            self.assertEqual(recovered.checkpoint,"Rollback detected")
            with self.assertRaises(ValueError):
                recovered.writer(older)
            self.assertEqual(len(events),1)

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

    def test_history_limits_preview_expire_and_restore_without_recovering_deleted_rows(self):
        import control
        from server import cached_snapshot
        now = 3600000
        db = self.db
        with patch("settings.time.time",return_value=now):
            scan(db,{"Docker":lambda:[]})
            with db:
                db.execute("INSERT INTO samples VALUES(?,?,1,2)",(now-3601,"old"))
                db.execute("INSERT INTO hardware VALUES(?,?)",(now-3601,'{"gpu":0}'))
                db.execute("INSERT INTO containerIo(observed,uid) VALUES(?,?)",(now-3601,b"expired"))
                db.executemany("INSERT INTO heartbeats VALUES(?,?,1,'up')",
                               [(uid,now-i) for uid in ("a","b","c") for i in range(334)])
                db.execute("INSERT INTO hourly VALUES(?, 'old','cpu',1,1)",(now//3600-25,))
                db.executemany("INSERT INTO incidents(id,source,uid,opened,ended) VALUES(?,'Stats',?,1,?)",
                               [(i,str(i),i if i else None) for i in range(27)])
                db.executemany("INSERT INTO acknowledgments VALUES(?,1,2)",[(0,),(1,),(26,)])
                db.executemany("INSERT INTO events(observed) VALUES(?)",[(i,) for i in range(27)])
            limits = dict(historyHours=1,historyThousands=1,historyDays=1,historyIncidents=25,historyChanges=25)
            approval = settings.preview(db,dict(revision=0,values=limits))
            self.assertEqual(approval["plan"]["historyExpiry"]["rows"],
                             dict(samples=1,heartbeats=3,hardware=1,containerIo=1,hourly=1,incidents=1,events=2,changes=0))
            self.assertEqual(db.execute("SELECT count(*) FROM heartbeats").fetchone()[0],1002)
            settings.apply(db,approval)
            cached_snapshot(db)
            self.assertEqual(db.execute("SELECT count(*) FROM incidents").fetchone()[0],27)
            active = json.loads(scan(db,{"Docker":lambda:[]}))
            self.assertEqual(active["effective"]["historyIncidents"],25)
            self.assertEqual(len(active["incidents"]),26)
            self.assertEqual(db.execute("SELECT count(*) FROM containerIo").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT incident FROM acknowledgments ORDER BY incident").fetchall(),[(0,),(26,)])
            self.assertFalse(any(settings.history_expiry(db,active["effective"])["rows"].values()))
            receipt = control.receipts(db)[0]
            self.assertEqual(receipt["after"]["historyHours"],1)
            undo = restore_preview(db,dict(id=receipt["id"],fingerprint=receipt["fingerprint"]),None)
            self.assertEqual(settings.apply(db,undo)["values"]["historyHours"],24)
            self.assertEqual(db.execute("SELECT count(*) FROM heartbeats").fetchone()[0],999)

    def test_scan_cannot_expire_rows_under_superseded_limits(self):
        self.draft["values"]["historyHours"] = 1
        approval = settings.preview(self.db,self.draft)
        settings.apply(self.db,approval)
        old = json.loads(self.db.execute("SELECT desired FROM visualizer_revisions").fetchone()[0])
        old["pollSeconds"] = 100
        self.assertEqual(settings.preview(self.db,dict(revision=1,values=old))["plan"]["values"]["historyHours"],1)
        prior = json.loads(scan(self.db,{"Docker":lambda:[]}))
        self.db.execute("INSERT INTO samples VALUES(unixepoch()-7200,'host:a',1,2)")
        self.db.commit()
        settings.apply(self.db,approval["rollback"])
        scan(self.db,{"Docker":lambda:[]},prior)
        self.assertEqual(settings.read(self.db)["revision"],2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM samples").fetchone()[0],1)

    def test_network_interval_preserves_observation_and_retries_failures(self):
        import control, network
        from unittest.mock import Mock
        rows = dict(interfaces=[],routes=[],listeners=[],states=[])
        probe = Mock(side_effect=[rows,rows,OSError(),rows,rows])
        def collect(routine=True):
            return json.loads(scan(self.db, {"Network":probe,"Stats":lambda:{}},routine=routine))
        self.draft["values"]["networkMinutes"] = 10
        approval = settings.preview(self.db,self.draft)
        settings.apply(self.db,approval)
        self.assertEqual(control.receipts(self.db)[0]["after"]["networkMinutes"],10)
        previous = json.loads(self.db.execute("SELECT desired FROM monitoring_history").fetchone()[0])
        self.assertNotIn("networkMinutes",previous)
        previous["pollSeconds"] = 120
        self.assertEqual(settings.preview(self.db,dict(revision=1,values=previous))["plan"]["values"]["networkMinutes"],10)
        with patch("server.time.time",return_value=10000) as clock:
            collect(False)
            clock.return_value = 10599
            snapshot = collect()
            sample = snapshot["sources"]["Network"]
            self.assertEqual((sample["observed"],sample["reused"],probe.call_count),(10000,True,1))
            self.assertTrue(network.fresh(snapshot,sample))
            self.assertEqual(snapshot["sources"]["Stats"]["observed"],10599)
            clock.return_value = 10600
            self.assertNotIn("reused",collect()["sources"]["Network"])
            self.assertIn("error",collect(False)["sources"]["Network"])
            self.assertNotIn("reused",collect()["sources"]["Network"])
            self.assertEqual(probe.call_count,4)
            clock.return_value = 11500
            self.assertFalse(network.fresh(snapshot,sample))
        settings.apply(self.db,approval["rollback"])
        self.assertEqual(collect()["effective"]["networkMinutes"],0)
        self.assertEqual(probe.call_count,5)

    def test_collector_cpu_counts_child_work_once_and_skips_unmeasured_intervals(self):
        from probe import CollectorMeter
        from monitoring import trend
        meter = CollectorMeter()
        with (patch("probe.time.process_time",side_effect=[1,2,3,4]), patch("probe.os.cpu_count",return_value=4),
              patch("server.time.time",return_value=10000) as clock):
            initial = json.loads(scan(self.db,{},meter=meter))
            self.assertIsNone(initial["trends"]["visualizer:collector"][0][1])
            meter.children.append(1_000_000_000)
            scan(self.db,{},initial,meter=meter)
            clock.return_value += 50
            with patch("probe.time.monotonic",return_value=meter.previous[0]+50):
                scan(self.db,{},meter=meter)
            meter.children.append(None)
            clock.return_value += 60
            with patch("probe.time.monotonic",return_value=meter.previous[0]+60):
                scan(self.db,{},meter=meter)
            clock.return_value += 600
            with patch("probe.time.monotonic",return_value=meter.previous[0]+600):
                scan(self.db,{},meter=meter)
            points = trend(self.db,dict(uid="visualizer:collector",seconds=900))["points"]
        self.assertEqual([row[1] for row in points],[None,1.0,None,None])
        self.assertTrue(all(row[2]>0 for row in points))

    def test_pressure_requires_continuous_samples_and_survives_gaps_until_recovery(self):
        resources = dict(total=100, free=40, cpu=91)
        def poll():
            result = json.loads(scan(self.db, {"Windows":lambda: dict(resources=resources)}))
            return [i for i in result["incidents"] if not i["ended"] and i["uid"].startswith("host:")]
        poll()
        self.draft["values"].update(cpuPercent=90, memoryPercent=80, highSamples=2)
        change = settings.preview(self.db,self.draft)
        settings.apply(self.db,change)
        self.assertFalse(poll())
        scan(self.db, {"Windows":lambda: {}})
        self.assertFalse(poll())
        incident = poll()[0]
        self.assertIn("CPU",incident["symptom"])
        resources["cpu"] = None
        resources.update(logicalCpus=2,readyThreads=1)
        self.assertEqual(poll()[0]["last_seen"],incident["last_seen"])
        self.assertEqual(self.db.execute("SELECT cpu,memory FROM samples ORDER BY observed DESC LIMIT 1").fetchone(),(None,60))
        resources["cpu"] = 86
        self.assertTrue(poll())
        resources["cpu"] = 84
        self.assertFalse(poll())
        resources["free"] = 18
        self.assertFalse(poll())
        self.assertIn("Memory",poll()[0]["symptom"])
        settings.apply(self.db,change["rollback"])
        self.assertFalse(poll())

    def test_ram_group_rechecks_caps_and_restores_each_prior_rule(self):
        import control
        from server import restore_preview
        rows = [[str(i),"/app"+str(i),"img","tag","running"]+[None]*15+[i*1024] for i in (1,2)]
        def docker():
            return rows
        drafts = [dict(uid="container:"+r[0],limit=r[20],version=0,percent=85,required=3) for r in rows]
        prior = control.ram_preview(self.db,dict(drafts[0],percent=60),docker)
        drafts[0]["version"] = control.ram_apply(self.db,prior,docker)["version"]
        with self.assertRaises(ValueError):
            control.ram_preview(self.db,dict(changes=drafts*2),docker)
        approval = control.ram_preview(self.db,dict(changes=drafts),docker)
        rows[1][20] = 1
        with self.assertRaises(ValueError):
            control.ram_apply(self.db,approval,docker)
        self.assertEqual(control.ram_policy(self.db,drafts[0]["uid"])["after"]["threshold"],60)
        rows[1][20] = drafts[1]["limit"]
        saved = control.ram_apply(self.db,approval,docker)["receipts"]
        with self.assertRaises(ValueError):
            control.ram_apply(self.db,approval,docker)
        undo = restore_preview(self.db,dict(id=saved[1]["id"],fingerprint=approval["fingerprint"]),docker)
        control.ram_apply(self.db,undo,docker)
        self.assertEqual(control.ram_policy(self.db,drafts[0]["uid"])["after"]["threshold"],60)
        self.assertIsNone(control.ram_policy(self.db,drafts[1]["uid"])["after"])

    def test_container_ram_alert_is_bound_to_cap_and_identity(self):
        import control
        row = ["id","/web","img","tag","running",None,None,None,None,{}, {},[],[],0,"start",
               None,[],False,[],None,1024,2048,"no",0,0,0,0,"",False,None]
        uid = "container:id"
        def docker():
            return [row]
        def poll(value):
            samples = {} if value is None else {"container:"+row[0]:dict(cpu=0,memory=value)}
            result = json.loads(scan(self.db,{"Stats":lambda:samples,"Docker":docker}))
            return [i for i in result["incidents"] if not i["ended"]]
        draft = dict(version=0,uid=uid,limit=1024,percent=85,required=2)
        approval = control.ram_preview(self.db,draft,docker)
        row[20] = 512
        with self.assertRaises(ValueError):
            control.ram_apply(self.db,approval,docker)
        row[20] = 1024
        saved = control.ram_apply(self.db,approval,docker)
        with self.assertRaises(ValueError):
            control.ram_apply(self.db,approval,docker)
        self.assertFalse(poll(87))
        self.assertFalse(poll(None))
        self.assertFalse(poll(86))
        incident = poll(88)[0]["id"]
        self.assertEqual(poll(None)[0]["id"],incident)
        self.assertEqual(poll(80)[0]["id"],incident)
        self.assertFalse(poll(79))
        poll(88)
        next_id = poll(89)[0]["id"]
        row[20] = 512
        self.assertFalse(poll(99))
        self.assertFalse(poll(99))
        self.assertEqual(self.db.execute("SELECT outcome FROM incidents WHERE id=?",(next_id,)).fetchone()[0],"RAM limit changed")
        row[20],row[0] = 1024,"replacement"
        self.assertFalse(poll(95))
        self.assertFalse(poll(95))
        row[0] = "id"
        undo = restore_preview(self.db,dict(id=saved["version"],fingerprint=approval["fingerprint"]),docker)
        self.assertIsNone(control.ram_apply(self.db,undo,docker)["after"])
        self.assertEqual(control.receipts(self.db)[0]["before"],saved["after"])

    def test_ram_registry_distinguishes_saved_rules_from_current_measurements(self):
        import control, registry
        uid = "container:id"
        row = ["id","/web","img","tag","running",None,None,None,None,{}, {},[],[],0,"start",
               None,[],False,[],None,1024,2048,"no",0,0,0,0,"",False,None]
        docker = lambda: [row]
        probes = {"Docker":docker, "Stats":lambda:{uid:dict(cpu=0,memory=89)}}
        snapshot = json.loads(scan(self.db,probes))
        def read():
            with patch("control.registry",return_value={"rows":[]}), patch("control.startup_state",return_value={"rows":[],"broker":False}), \
                    patch("compose.registry",return_value={}), patch("media.registry",return_value={"apps":[]}):
                index = registry.read(self.db,docker,snapshot)
            field, = [r for r in index["rows"] if r["adapter"]=="ram"]
            self.assertEqual(index["editors"][field["target"]]["uid"],field["containerUid"])
            return field
        self.assertEqual(read()["status"],"Default")
        draft = dict(version=0,uid=uid,limit=1024,percent=85,required=2)
        control.ram_apply(self.db,control.ram_preview(self.db,draft,docker),docker)
        self.assertEqual(read()["status"],"Awaiting scan")
        snapshot = json.loads(scan(self.db,probes))
        first = read()
        self.assertEqual((first["status"],first["consecutive"],first["effective"]["threshold"]),("Counting",1,85))
        snapshot = json.loads(scan(self.db,probes))
        self.assertEqual(read()["status"],"Alert")
        snapshot["sources"]["Stats"]["error"] = "TimeoutError"
        self.assertNotIn("effective",read())
        row[20] = 512
        paused = read()
        self.assertEqual((paused["status"],paused["stored"]["limit"],paused["review"]),("Cap changed",1024,True))
        self.assertNotIn("effective",paused)

    def test_old_revisions_and_legacy_clients_preserve_thresholds(self):
        import control
        body = json.dumps(dict(pollSeconds=90,diskFreePercent=12))
        self.db.execute("INSERT INTO settings VALUES(1,0,'old',?,?,'test')",(body,body))
        self.db.commit()
        self.assertEqual(settings.read(self.db)["values"]["memoryPercent"],0)
        self.draft.update(revision=1)
        self.draft["values"]["memoryPercent"] = 85
        self.draft["values"]["restartCount"] = 3
        settings.apply(self.db,settings.preview(self.db,self.draft))
        base = self.db.execute("SELECT desired FROM settings WHERE revision=2").fetchone()[0]
        self.assertEqual(json.loads(base),dict(pollSeconds=90,diskFreePercent=20))
        self.assertEqual(control.receipts(self.db)[0]["after"]["memoryPercent"],85)
        old = settings.preview(self.db,dict(revision=2,values=json.loads(body)))
        self.assertEqual(old["plan"]["values"]["memoryPercent"],85)
        previous = json.loads(self.db.execute("SELECT desired FROM collector_revisions WHERE revision=2").fetchone()[0])
        self.assertNotIn("restartCount",previous)
        previous["pollSeconds"] = 60
        self.assertEqual(settings.preview(self.db,dict(revision=2,values=previous))["plan"]["values"]["restartCount"],3)
        self.assertEqual(control.receipts(self.db)[0]["after"]["restartCount"],3)

    def test_rollback_only_applies_to_its_exact_parent(self):
        with patch("settings.time.time", return_value=100):
            first = settings.preview(self.db,self.draft)
            with self.assertRaisesRegex(ValueError,"Stale"):
                settings.apply(self.db, first["rollback"])
        with patch("settings.time.time", return_value=101):
            second = settings.preview(self.db,self.draft)
            settings.apply(self.db,second)
            selected = dict(id=1,fingerprint=second["fingerprint"])
            self.assertEqual(restore_preview(self.db,selected,None)["plan"]["values"],first["plan"]["before"])
            with self.assertRaisesRegex(ValueError,"Stale"):
                settings.apply(self.db,first["rollback"])
            restored = settings.apply(self.db,second["rollback"])
            with self.assertRaises(ValueError):
                restore_preview(self.db,selected,None)
            self.assertEqual(restored["values"],first["plan"]["before"])
            with self.assertRaisesRegex(ValueError,"Stale"):
                settings.apply(self.db,second["rollback"])

class EnvironmentTests(unittest.TestCase):
    def test_stack_preferences_follow_the_verified_container_and_rollback(self):
        import registry
        from time import time
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        initialize(db)
        spec = dict(id="image",environment={"LOG_LEVEL":"info","TZ":"UTC"})
        plan = dict(before={"web":spec},after={"web":dict(spec,environment={})},
                    beforeOrigins={"web":{"TZ":dict(source="Profile",profile="former",profileId=88)}},
                    oldHashes={"web":"original"},newHashes={"web":"changed"},verified={"containers":{"web":"id"}})
        db.execute("""INSERT INTO control_changes(target,approved,plan,outcome)
                      VALUES('deploy/hv-test',1,?,'Rolled back')""",(json.dumps(plan),))
        live = ["id","/web","image",None,None,None,"hv-test","web"]+[None]*4+[
            ["LOG_LEVEL","TOKEN"],None,None,None,None,False,["LOG_LEVEL=info","TOKEN=private"],"original"]
        node = dict(kind="container",name="web",environment=live[12])
        from environment import compose_inventory
        live[15] = "-"
        _,gaps,files = compose_inventory([live])
        self.assertEqual(gaps,{"container:id":{"Standard input":1}})
        docker = dict(nodes={"container:id":node},observed=time(),gaps=gaps,environmentFiles=files)
        index = dict(missing=[],rows=[],editors={},broker=False)
        def read():
            data = registry.environment(dict(sources={"Docker":docker}),index,registry.managed_environment(db,[live]))
            return {r["key"]:r for r in data["rows"]}
        rows = read()
        self.assertEqual((rows["LOG_LEVEL"]["status"],rows["LOG_LEVEL"]["access"]),("Matches","Edit"))
        self.assertEqual((rows["TZ"]["status"],rows["TZ"]["observed"]),("Differs","Absent"))
        self.assertTrue(rows["TZ"]["review"])
        self.assertFalse(rows["TZ"]["stackOrigin"]["available"])
        self.assertFalse(rows["TZ"]["gaps"])
        self.assertNotIn("stackOrigin",rows["LOG_LEVEL"])
        self.assertEqual(rows["TOKEN"]["access"],"Read only")
        self.assertNotIn("private",str(rows))
        docker["pending"] = True
        self.assertNotIn("stack",read()["LOG_LEVEL"])
        docker["pending"] = False
        live[19] = "changed"
        self.assertNotIn("stack",read()["LOG_LEVEL"])
        db.execute("UPDATE control_changes SET outcome='Verified'")
        self.assertEqual(read()["TOKEN"]["stackService"],"web")
        self.assertNotIn("TZ",read())
        live[0] = "replacement"
        self.assertNotIn("stack",read()["TOKEN"])

    def test_ollama_image_defaults_stay_scoped_when_another_container_shares_the_image(self):
        import discovery
        import registry
        from time import time
        image = "sha256:"+"a"*64
        key = "NVIDIA_VISIBLE_DEVICES"
        nodes = {uid:dict(kind="container",name=uid,environment=[key]) for uid in ("ollama","other")}
        docker = dict(nodes=nodes,observed=time(),edges=[dict(a=uid,b="image:"+image,relation="uses image") for uid in nodes])
        snapshot = dict(sources={"Docker":docker,"Windows":{"observed":time()}})
        reading = dict(adapter="ollama",containerUid="ollama",key=key,creation="all",status="Unverified",
                       mapped="No declaration",target="ollama/ollama",access="Tracking only",mappedFile=None,
                       fileChain="Same files",observedAt=time())
        index = dict(missing=[],editors={},rows=[reading],broker=False)
        output = '"'+image+'",["'+key+'",null],[null],["'+key+'=all",null]'
        self.addCleanup(discovery.image_defaults.cache_clear)
        with patch("discovery.run",return_value=output):
            rows = {r["uid"]:r for r in registry.environment(snapshot,index)["rows"]}
            self.assertEqual(rows["ollama"]["imageComparison"],"Matches image")
            self.assertEqual(rows["ollama"]["mapStatus"],"Unverified")
            self.assertEqual(rows["other"]["imageDefault"],"Masked")
            docker["gaps"] = {uid:{"Outside allowed roots":1} for uid in nodes}
            rows = {r["uid"]:r for r in registry.environment(snapshot,index)["rows"]}
            self.assertEqual((rows["ollama"]["status"],rows["ollama"]["comparison"]),("Partial","Matches image"))
            self.assertEqual(rows["other"]["comparison"],"Not compared")
            reading.update(status="Mismatch",mapped="none")
            self.assertEqual(registry.environment(snapshot,index)["rows"][0]["comparison"],"Map differs")
            docker["pending"] = True
            self.assertNotIn("comparison",registry.environment(snapshot,index)["rows"][0])
            self.assertTrue(all(r["imageDefault"]=="Masked" for r in registry.environment(snapshot,index)["rows"]))

    def test_image_defaults_are_scoped_masked_and_separate_from_file_comparisons(self):
        import discovery
        import registry
        from time import time
        image = "sha256:"+"1"*64
        uid = "container:one"
        node = dict(kind="container",name="web",environment=["TZ","TOKEN","LANG","BLANK","EXTRA"],emptyKeys=["BLANK"])
        source = dict(uid=uid,path="app.env",scope="env_file",keys={"TZ":"UTC"},shadowed=[])
        docker = dict(nodes={uid:node},preferences={uid:{"TZ":"UTC"}},observed=time(),environment=[source],
                      edges=[dict(a=uid,b="image:"+image,relation="uses image")])
        snapshot = dict(sources={"Docker":docker,"Windows":{"observed":time()}})
        index = dict(missing=[],editors={},rows=[],broker=False)
        def read():
            return {r["key"]:r for r in registry.environment(snapshot,index)["rows"]}
        self.addCleanup(discovery.image_defaults.cache_clear)
        output = '"'+image+'",["TZ","TOKEN","LANG","LANG","BLANK","REMOVED",null],["BLANK",null],["TZ=Etc/UTC","LANG=C","TOKEN=private",null]'
        with patch("discovery.run",return_value=output) as inspect:
            rows = read()
            self.assertEqual(rows["TZ"]["status"],"Matches")
            self.assertEqual(rows["TZ"]["imageComparison"],"Overrides image")
            self.assertEqual(rows["BLANK"]["status"],"Matches image")
            self.assertEqual(rows["EXTRA"]["status"],"Added at creation")
            self.assertEqual(rows["REMOVED"]["status"],"Image only")
            self.assertEqual(rows["LANG"]["imageDefault"],"Masked")
            self.assertEqual(rows["TOKEN"]["status"],"Masked")
            self.assertNotIn("private",str(rows))
            read()
            inspect.assert_called_once()
            docker["edges"][0]["b"]="image:sha256:"+"2"*64
            inspect.side_effect=OSError
            self.assertNotIn("imageDefault",read()["TZ"])

    def test_environment_rows_bind_to_owner_and_keep_uncertain_values_masked(self):
        import registry
        from time import time
        uid = "container:one"
        node = dict(kind="container",name="web",environment=["TZ","TOKEN","BLANK"],emptyKeys=["BLANK"])
        base = dict(uid=uid,path="app.env",scope="env_file",keys={"TZ":"UTC","TOKEN":"private"},shadowed=["TZ"])
        docker = dict(nodes={uid:node},preferences={uid:{"TZ":"UTC","TOKEN":"private"}},observed=time(),
                      environment=[base,dict(base,scope="environment",keys={"TZ":"Asia/Amman","BLANK":"empty"},shadowed=[]),
                                   dict(base,scope="interpolation candidate",keys={"OTHER":"private"})])
        snapshot = dict(sources={"Docker":docker,"Windows":{"observed":time()}})
        target = "compose/test/web"
        entry = dict(adapter="compose",target=target,access="Draft",status="Staged",key="TZ",desired="Etc/UTC",effective="UTC")
        index = dict(missing=[],editors={target:dict(uid=uid)},rows=[entry],broker=False)
        def read():
            return {r["key"]:r for r in registry.environment(snapshot,index)["rows"]}
        rows = read()
        self.assertNotIn("private",str(rows))
        self.assertEqual(rows["TZ"]["status"],"Differs")
        self.assertEqual(rows["TZ"]["desired"],"Etc/UTC")
        self.assertEqual(rows["TOKEN"]["status"],"Masked")
        self.assertEqual(rows["BLANK"]["status"],"Both empty")
        self.assertEqual(rows["OTHER"]["status"],"Candidate")
        index["editors"][target]["uid"] = "container:replacement"
        docker["gaps"] = {uid:{"Missing env_file":1}}
        self.assertEqual(read()["TZ"]["access"],"Read only")
        self.assertEqual(read()["TZ"]["status"],"Partial")
        docker["pending"] = True
        self.assertEqual(read()["TZ"]["status"],"Stale")

    def test_profile_scope_and_explicit_overrides(self):
        from environment import save_profile
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        initialize(db)
        base = save_profile(db,dict(name="General",values={"TZ":"UTC","LANG":"C"}))[0]
        child = dict(name="Local",project="media",parent=base["id"],values={"TZ":"Asia/Amman"})
        saved = save_profile(db,child)[1]
        self.assertEqual(saved["effective"],{"TZ":"Asia/Amman","LANG":"C"})
        for bad in [dict(remove=base["id"]),dict(child,name="Other",project="another",parent=saved["id"]),
                    dict(child,name="Self",parent=saved["id"]+1),dict(name="Unsafe",values={"TOKEN":"secret"})]:
            with self.assertRaises(ValueError):
                save_profile(db,bad)
        save_profile(db,dict(remove=saved["id"]))
        self.assertEqual(save_profile(db,dict(remove=base["id"])),[])

    def test_only_unique_exact_preference_matches_leave_docker(self):
        from environment import preferences
        keys = ["TZ","TZ","LANG","S6_VERBOSITY","TOKEN"]
        matches = ["TZ=UTC","LANG=private","S6_VERBOSITY=0","TOKEN=private",None]
        self.assertEqual(preferences(keys,matches),{"S6_VERBOSITY":"0"})

    def test_masked_compose_declarations_and_empty_values(self):
        from environment import compose_document, declarations, service_block
        self.assertEqual(declarations(["TOKEN=private", "EMPTY=", "PASS"]),
                         {"TOKEN": "masked", "EMPTY": "empty", "PASS": "unresolved"})
        with self.assertRaises(ValueError):
            declarations(['TOKEN="abc', 'private', 'end"'])
        keys, files = service_block(compose_document("""services:
  web:
    env_file: app.env
    environment:
      TOKEN: private
      EMPTY: ""
  worker:
    environment:
      OTHER: private"""), "web")
        self.assertEqual(files, ["app.env"])
        self.assertEqual(keys, {"TOKEN": "masked", "EMPTY": "empty"})
        keys, _ = service_block(compose_document('{"services":{"db":{"environment":{"TOKEN":"secret","PASS":null}}}}'), "db")
        self.assertEqual(keys, {"TOKEN": "masked", "PASS": "null"})

    def test_compose_inventory_reads_flow_maps_and_rejects_ambiguous_sources(self):
        from environment import compose_document, service_block
        text = """services:
    'web':
        environment: {TZ: UTC, TOKEN: private, S6_VERBOSITY: 0, EMPTY: "", LANG: null}
        env_file: [first.env, second.env]
"""
        keys, files = service_block(compose_document(text),"web")
        self.assertEqual(keys,dict(TZ="UTC",TOKEN="masked",S6_VERBOSITY="0",EMPTY="empty",LANG="null"))
        self.assertEqual(files,["first.env","second.env"])
        ports = text+"        ports: !override []\n"
        self.assertEqual(service_block(compose_document(ports),"web"),(keys,files))
        with self.assertRaises(ValueError):
            compose_document("services:\n  web:\n    environment: !override []")
        for data in ('{"services":{}, "services":{}}', "services:\n  web: &alias {}",
                     "services:\n  web:\n    environment:\n      TZ: UTC\n      TZ: Etc/UTC"):
            with self.assertRaises(ValueError):
                compose_document(data)

    def test_outside_roots_and_traversal(self):
        from environment import compose_inventory
        row = ["id"] + [None]*6 + ["service"] + [None]*7 + ["D:/Docker/Compose/../other.yml,C:/other.json"]
        with patch("environment.read_config") as read:
            entries, gaps, sources = compose_inventory([row])
            self.assertEqual((entries,gaps), ([], {"container:id":{"Outside allowed roots":2}}))
            self.assertEqual([s["role"] for s in sources],["Base","Override 1"])
            self.assertNotIn("D:/",json.dumps(sources).replace("\\\\","/"))
            read.assert_not_called()

    def test_only_known_environment_literals_are_comparable(self):
        from environment import compose_document, declarations, service_block
        self.assertEqual(declarations(["TZ='UTC'", "TOKEN=UTC", 'LANG=${LOCALE}', "AIO_LOG_LEVEL=private"]),
                         dict(TZ="UTC", TOKEN="masked", LANG="masked", AIO_LOG_LEVEL="masked"))
        keys, _ = service_block(compose_document('services:\n  web:\n    environment:\n      - "S6_VERBOSITY=0"\n      - TZ="UTC"'), "web")
        self.assertEqual(keys, dict(S6_VERBOSITY="0", TZ="masked"))
        with self.assertRaises(ValueError):
            declarations(["TZ=UTC", "TZ=other"])

    def test_compose_pass_through_keeps_null_and_bare_distinct_from_empty(self):
        import registry
        from environment import compose_inventory
        from time import time
        files = {"compose.yaml":"services:\n  web:\n    environment: {ZONE: null, EMPTY: ''}\n    env_file: app.env",
                 "override.yaml":"services:\n  web:\n    environment: [REGION]",
                 ".env":"ZONE= # literal value\nREGION=",
                 "app.env":"OTHER\nTZ='UTC' # note\nLANG=C # note\nTOKEN='private # text' # note"}
        root = "D:/Docker/Compose/web/"
        row = ["id"] + [None]*6 + ["web"] + [None]*7 + [root+"compose.yaml,"+root+"override.yaml"]
        with patch("environment.read_config", side_effect=lambda p: (files[p.name], "")):
            entries, gaps, _ = compose_inventory([row])
        self.assertFalse(gaps)
        self.assertEqual(entries[1]["keys"],dict(OTHER="unresolved",TZ="UTC",LANG="C",TOKEN="masked"))
        node = dict(kind="container",name="web",environment=["ZONE","EMPTY"])
        docker = dict(nodes={"container:id":node},environment=entries,observed=time())
        result = registry.environment(dict(sources={"Docker":docker,"Windows":{"observed":time()}}),
                                      dict(missing=[],rows=[],editors={},broker=False))
        self.assertEqual([(i["input"],i["rule"],i["candidate"]) for i in result["inputs"]],
                         [("ZONE","Pass through","Listed"),("REGION","Pass through","Empty")])
        values = {r["key"]:r["declared"] for r in result["rows"] if "declared" in r}
        self.assertEqual((values["ZONE"],values["REGION"],values["EMPTY"]),("null","unresolved","empty"))
        self.assertNotIn("private",str(result))

    def test_compose_references_keep_only_input_names_and_preserve_rank(self):
        import registry
        from environment import compose_inventory
        from time import time
        files = {
            "compose.yaml": """services:
  web:
    env_file: app.env
    environment:
      TZ: "${ZONE:-private}"
      TOKEN: ${ACCESS:?private}
      ROUTE: "https://${HOST}:${PORT:-private}/private/${HOST}"
      COMMENT: private # ${COMMENT_INPUT}
      QUOTED: '${PROJECT_INPUT}'
      BARE: $UNBRACED
      ESCAPED: $${LITERAL}
      NESTED: ${VAR:-${OTHER}}
""",
            "app.env": "TZ=${OLD_ZONE}\nLANG=${LOCALE}\nTEXT='${LITERAL}'",
            ".env": "ZONE=private",
        }
        row = ["id"] + [None]*6 + ["web"] + [None]*7 + ["D:/Docker/Compose/web/compose.yaml"]
        with patch("environment.read_config", side_effect=lambda p: (files[p.name], "")):
            entries, gaps, sources = compose_inventory([row])
        self.assertFalse(gaps)
        self.assertNotIn("private",str(entries))
        self.assertEqual([e["references"] for e in entries],[
            {"TZ":"ZONE","TOKEN":"ACCESS","ROUTE":["HOST","PORT"],"QUOTED":"PROJECT_INPUT","BARE":"UNBRACED"},
            {"TZ":"OLD_ZONE","LANG":"LOCALE"},{}])
        node = dict(kind="container",name="web",environment=["TZ","LANG"])
        docker = dict(nodes={"container:id":node},environment=entries,observed=time())
        snapshot = dict(sources={"Docker":docker,"Windows":{"observed":time()}})
        index = dict(missing=[],rows=[],editors={},broker=False)
        result = registry.environment(snapshot,index)
        rows = {r["key"]:r for r in result["rows"]}
        self.assertEqual({i["owner"] for i in result["inputs"]},{"web"})
        self.assertEqual([(i["input"],i["rule"],i["candidate"],i["rank"]) for i in result["inputs"]],[
            ("ZONE","Default if unset or empty","Listed","Highest observed"),
            ("ACCESS","Must be nonempty","No entry","Highest observed"),
            ("HOST","Direct","No entry","Highest observed"),
            ("PORT","Default if unset or empty","No entry","Highest observed"),
            ("PROJECT_INPUT","Direct","No entry","Highest observed"),
            ("UNBRACED","Direct","No entry","Highest observed"),
            ("OLD_ZONE","Direct","No entry","Overridden"),
            ("LOCALE","Direct","No entry","Highest observed")])
        self.assertNotIn("private",str(result))
        self.assertEqual(rows["TZ"]["reference"],"ZONE")
        self.assertEqual(rows["ROUTE"]["inputs"],["HOST","PORT"])
        self.assertEqual(rows["ROUTE"]["declarations"][0]["inputs"],["HOST","PORT"])
        self.assertNotIn("private",str(rows))
        self.assertEqual(rows["TZ"]["status"],"Masked")
        self.assertEqual(rows["TZ"]["declarations"][1]["rank"],"Overridden")
        self.assertEqual(rows["ZONE"]["status"],"Candidate")
        self.assertNotIn("LOCALE",rows)
        self.assertEqual(result["inputs"][0]["windowsSession"],"Unknown")
        index["session"] = {"ZONE":"Present"}
        node["emptyKeys"] = ["TZ"]
        links = registry.environment(snapshot,index)["inputs"]
        self.assertEqual((links[0]["windowsSession"],links[0]["containerValue"]),("Present","Empty"))
        self.assertEqual((links[1]["windowsSession"],links[1]["containerValue"],links[1]["review"]),("Absent","Absent",True))
        self.assertEqual([r["preview"] for r in links[:4]],["Windows session","Required input missing","Unset","Use default"])
        node["environment"].append("TOKEN")
        index["session"]={"ACCESS":"Present"}
        self.assertFalse(registry.environment(snapshot,index)["inputs"][1]["review"])
        index["session"]={"ACCESS":"Empty"}
        self.assertTrue(registry.environment(snapshot,index)["inputs"][1]["review"])
        entries[-1]["references"]={"ZONE":["LEFT","RIGHT"],"RIGHT":"ZONE"}
        self.assertEqual(registry.environment(snapshot,index)["inputs"][0]["inputChain"],["ZONE","RIGHT","ZONE"])
        del entries[-1]["references"]["RIGHT"]
        branch = registry.environment(snapshot,index)["inputs"][0]
        self.assertEqual((branch["inputChain"],branch["branches"]),(["ZONE"],["LEFT","RIGHT"]))
        entries[-1]["references"]={"ZONE":"BASE","BASE":"ZONE"}
        index["session"]={"ZONE":"Empty"}
        self.assertEqual(registry.environment(snapshot,index)["inputs"][0]["preview"],"Use default")
        index["session"]={}
        cycle = registry.environment(snapshot,index)["inputs"][0]
        self.assertEqual((cycle["preview"],cycle["inputChain"]),("Possible cycle",["ZONE","BASE","ZONE"]))
        self.assertTrue(cycle["review"])
        docker["gaps"]={"container:id":{"Missing env_file":1}}
        partial = registry.environment(snapshot,index)["inputs"]
        self.assertEqual((partial[1]["coverage"],partial[1]["candidate"]),("Partial","Unknown"))
        self.assertEqual(partial[0]["candidate"],"Listed")

    def test_long_env_file_keeps_raw_values_literal_and_optional_absence_distinct(self):
        from environment import compose_inventory
        files = {"compose.yaml":"""services:
  web:
    env_file:
      - first.env
      - {path: optional.env, required: false}
      - {path: raw.env, format: raw}
    environment: {LANG: C}
""", "first.env":"TZ=UTC","raw.env":"TZ='UTC'\nLANG=C.UTF-8\nKEY=${PRIVATE}\nOTHER=$SECRET"}
        row = ["id"]+[None]*6+["web"]+[None]*7+["D:/Docker/Compose/web/compose.yaml"]
        def read(path):
            if path.name not in files:
                raise FileNotFoundError
            return files[path.name],""
        with patch("environment.read_config",side_effect=read):
            entries,gaps,sources = compose_inventory([row])
            self.assertFalse(gaps)
            self.assertEqual(sources[2]["status"],"Optional file absent")
            self.assertFalse(sources[2]["review"])
            self.assertEqual([e["shadowed"] for e in entries],[[],["TZ"],["LANG"]])
            self.assertEqual(entries[-1]["keys"]["TZ"],"masked")
            self.assertNotIn("PRIVATE",str(entries))
            self.assertNotIn("SECRET",str(entries))
            files["compose.yaml"] = files["compose.yaml"].replace("required: false","required: true")
            self.assertEqual(compose_inventory([row])[1],{"container:id":{"Missing env_file":1}})

    def test_override_order_and_absolute_env_file(self):
        from environment import compose_inventory
        files = {
            "compose.json": '{"services":{"web":{"environment":{"A":"hidden"},"env_file":["D:/Docker/Compose/web/app.env","D:/other.env"]}}}',
            "app.env": "A=hidden\nB=hidden",
            "web.rename.json": '{"services":{"web":{"environment":{"A":""}}}}',
            ".env": "B=hidden",
        }
        paths = "D:/Docker/Compose/web/compose.json,D:/Docker/Maintenance/Container-Renames/overrides/web.rename.json"
        row = ["id"] + [None]*6 + ["web"] + [None]*7 + [paths]
        with patch("environment.read_config", side_effect=lambda p: (files[p.name], "")):
            entries, gaps, sources = compose_inventory([row])
        self.assertEqual(gaps, {"container:id":{"Unsupported env_file path":1}})
        self.assertEqual([s["role"] for s in sources if s["review"]],["Env file"])
        self.assertEqual([s["keys"] for s in sources if not s["review"]],[1,2,1,1])
        self.assertNotIn("hidden",str(sources))
        self.assertEqual([item.get("shadowed") for item in entries], [["A"], ["A"], None, []])
        self.assertTrue(entries[-1]["partial"])
        self.assertNotIn("hidden", str(entries))

    def test_override_replaces_only_its_environment_layer(self):
        from environment import compose_inventory
        paths = "D:/Docker/Compose/web/base.yaml,D:/Docker/Compose/web/change.yaml"
        row = ["id"] + [None]*6 + ["web"] + [None]*7 + [paths]
        files = {"base.yaml":"services:\n  web:\n    env_file: app.env\n    environment: {TZ: UTC, BASE: hidden}",
                 "app.env":"TZ=Asia/Amman\nFILE=hidden", ".env":""}
        for field,expected in (("environment: !override {NEW: hidden}",{"TZ","FILE","NEW"}),
                               ("environment: !reset null",{"TZ","FILE"}),
                               ("env_file: !reset []",{"TZ","BASE"})):
            files["change.yaml"] = "services:\n  web:\n    "+field
            with patch("environment.read_config",side_effect=lambda p:(files[p.name],"")):
                entries,gaps,_ = compose_inventory([row])
            self.assertFalse(gaps)
            visible = {k:v for e in entries for k,v in e["keys"].items() if k not in e["shadowed"]}
            self.assertEqual(set(visible),expected)
            self.assertEqual(visible["TZ"],"UTC" if field.startswith("env_file") else "Asia/Amman")
            self.assertNotIn("hidden",str(entries))

    def test_bad_env_file_preserves_later_evidence_and_partial_status(self):
        from environment import compose_inventory
        files = {"compose.yaml":"services:\n  web:\n    env_file:\n      - bad.env\n      - later.env",
                 "bad.env":"TOKEN=private\nTOKEN=other","later.env":"TZ=UTC",".env":"TZ=Etc/UTC"}
        row = ["id"] + [None]*6 + ["web"] + [None]*7 + ["D:/Docker/Compose/web/compose.yaml"]
        with patch("environment.read_config",side_effect=lambda p:(files[p.name],"")):
            entries,gaps,sources = compose_inventory([row])
        self.assertEqual([s["name"] for s in sources if s["review"]],["bad.env"])
        self.assertEqual(entries[0]["keys"],{"TZ":"UTC"})
        self.assertTrue(entries[0]["partial"])
        self.assertNotIn("private",str(sources))

    def test_compare_only_ranked_literals_and_report_uncertainty(self):
        from environment import compare_settings
        base = dict(uid="a",keys={"TZ":"UTC","TOKEN":"masked"},scope="environment",shadowed=[],partial=False)
        entries = [base,dict(base,shadowed=["TZ"]),dict(base,scope="interpolation candidate"),
                   dict(base,partial=True),dict(base,keys={"TZ":"masked"})]
        nodes = {"a":dict(environment=["TZ"],emptyKeys=[])}
        compare_settings(entries,nodes,{"a":{"TZ":"Asia/Amman"}})
        self.assertEqual([e["comparison"]["TZ"]["result"] for e in entries if "comparison" in e],
                         ["Differs","Partial coverage","Unknown"])
        self.assertNotIn("TOKEN",base["comparison"])
        compare_settings([base],nodes,{"a":{}})
        self.assertEqual(base["comparison"]["TZ"]["result"],"Unknown")
