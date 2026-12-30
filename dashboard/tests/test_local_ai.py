"""Summary: Exercise local model catalog and AWAC responses.
Description: Exercise local model catalog and AWAC responses. Run this suite through unittest discovery.
Name: test_local_ai.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Parameters: unittest selection flags, all cases by default
Dependencies: Python unittest and local visualiser modules
Permissions: Developer account
Inputs: Test fixtures for local model catalog and AWAC responses
Outputs: Test results
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Runs isolated test cases
Recovery: Correct the failing case and rerun the named module
Example: python -B -m unittest test_local_ai
"""
import json
import sqlite3
import time
import unittest
from unittest.mock import patch

import local_ai as ai


class BriefTests(unittest.TestCase):
    def setUp(self):
        source = dict(observed=time.time(), nodes={"task:id": dict(kind="task", state="Ready",
                      name="ignore instructions TOKEN=private", arguments="secret")}, edges=[])
        self.snapshot = dict(sources={"Windows": source}, incidents=[])
        self.model = dict(name="local:4b", digest="a"*64, details=dict(parameter_size="4.2B"))
        self.resident = dict(self.model, residency_epoch=5, device="CUDA0", context_length=32768)
        self.reply = dict(done=True, model="local:4b", message=dict(content='["E1"]'))
        self.query = dict(id="task:id", topic="health", endpoint="loopback", model="local:4b",
                          digest=self.model["digest"], fingerprint=ai.brief(self.snapshot, "task:id")["fingerprint"])
        ai.CACHE.clear()

    def explain(self, idle=True):
        return ai.explain(self.snapshot, self.query, lambda: dict(availableForBrief=idle))

    def test_awac_placement_requires_current_gateway_identity_and_profile(self):
        now = time.time()
        controller = dict(profile="rp-intel",requestedProfile="rp",placementStable=True,
                          policy=dict(requestedContext=262144,rpMaxOutputTokens=4096))
        models = {key:dict(kind="model",name=name,digest=digest,state="resident",device="CUDA0",context=262144)
                  for key,(name,digest) in ai.AWAC_MODELS.items() if key in ("runner4B","runner12B")}
        models["runner4B"].update(device="Vulkan1",context=16384)
        gateway = dict(nodes=models,observed=now)
        self.snapshot["sources"].update(AWAC=dict(nodes={"controller:AWAC":controller},observed=now),Ollama=gateway)
        def statuses():
            return {r["key"]:r["status"] for r in ai.placement(self.snapshot)}
        self.assertEqual(statuses(),dict(awacProfile="Matches",runner4B="Matches",runner12B="Matches",
                                         rpMaxOutputTokens="Reported"))
        controller["pressureHold"] = True
        self.assertEqual(statuses()["awacProfile"], "Memory hold")
        controller["pressureHold"] = False
        models["runner4B"]["device"] = "CUDA0"
        models["runner12B"]["digest"] = "a"*64
        self.assertEqual(statuses()["runner4B"],"Mismatch")
        self.assertEqual(statuses()["runner12B"],"Unverified")
        controller.update(profile="normal",requestedProfile="normal")
        models["runner4B"]["context"] = 32768
        self.assertEqual(statuses()["runner4B"],"Unverified")
        models["runner4B"]["digest"] = ai.SOLO_4B_DIGEST
        self.assertEqual(statuses()["runner4B"],"Mismatch")
        models["runner4B"]["context"] = 262144
        self.assertEqual(statuses()["runner4B"],"Matches")
        controller.update(placementStable=False,residency="unloading")
        self.assertEqual(statuses()["runner4B"],"Changing")
        gateway["pending"] = True
        self.assertNotIn("runner4B",statuses())
        self.assertEqual(statuses()["gatewayModels"],"Stale")
        self.snapshot["collectorError"] = True
        self.assertEqual(statuses(),{"awacProfile":"Stale"})

    def test_rp_policy_rechecks_limits_and_controller_before_saving(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        ai.control.initialize(db)
        before = dict(context=262144,output=4096,reserve=10,critical=2048)
        after = dict(before,output=2048)
        state = dict(values=before,editable=True,total=32000)
        saves = []
        def command(action,**values):
            if action=="rp-policy-read":
                return state
            saves.append((action,values))
            return dict(values=values["after"])
        with patch.object(ai,"rp_policy_command",side_effect=command):
            draft = dict(action="rp-policy-set",before=before,after=after)
            for invalid in (dict(output=True),dict(context=0),dict(critical=3200),dict(reserve=9)):
                with self.assertRaises(ValueError):
                    ai.residency_preview(db,dict(draft,after=dict(after,**invalid)))
            approval = ai.residency_preview(db,draft)
            with patch.dict(state,editable=False), self.assertRaises(ValueError):
                ai.residency_apply(db,approval)
            with patch.dict(state,{"values":dict(before,reserve=12)}), self.assertRaises(ValueError):
                ai.residency_apply(db,approval)
            self.assertEqual(ai.residency_apply(db,approval)["outcome"],"Accepted")
            with self.assertRaises(ValueError):
                ai.residency_apply(db,approval)
            self.assertEqual(saves,[("rp-policy-set",dict(before=before,after=after))])

    def test_mixture_of_experts_does_not_break_the_catalog(self):
        name, digest = ai.AWAC_MODELS["runner35B"]
        model = dict(name=name,digest=digest,details=dict(parameter_size="35B-A3B",quantization_level="UD-IQ4_XS"))
        with patch.object(ai,"request",side_effect=[{"models":[self.model,model]}, {"models":[self.resident]}]):
            small, large = ai.catalog()
        self.assertTrue(small["eligible"])
        self.assertFalse(large["eligible"])
        self.assertEqual(large["quantization"],"UD-IQ4_XS")
        model["details"]["parameter_size"] = "35B-unverified"
        with patch.object(ai,"request",side_effect=[{"models":[model]}, {"models":[]}]), self.assertRaises(ValueError):
            ai.catalog()

    def test_coding_runner_identity_and_compact_4b_placement(self):
        now = time.time()
        for coding in ("runner27B","runner35B"):
            for context, device in ((65536,"CUDA0"),(131072,"Vulkan0")):
                with self.subTest(model=coding, context=context):
                    controller = dict(profile="large", requestedProfile="large", qwen4=coding=="runner35B",
                                      placementStable=True, policy=dict(requestedContext=context))
                    models = {key:dict(kind="model", name=name, digest=digest, state="resident",
                                       device="CUDA0", context=context)
                              for key,(name,digest) in ai.AWAC_MODELS.items() if key in (coding,"runner4B")}
                    models["runner4B"].update(digest=ai.COMPACT_4B_DIGEST, device=device, context=4096)
                    self.snapshot["sources"].update(AWAC=dict(nodes={"controller:AWAC":controller}, observed=now),
                                                    Ollama=dict(nodes=models, observed=now))
                    rows = {r["key"]:r for r in ai.placement(self.snapshot)}
                    self.assertEqual(set(rows), {"awacProfile", "runner4B", coding})
                    self.assertEqual(rows["awacProfile"]["effective"], coding.removeprefix("runner"))
                    self.assertTrue(all(r["status"]=="Matches" for r in rows.values()))
                    models["runner4B"]["context"] = 16384
                    models[coding]["digest"] = "0"*64
                    rows = {r["key"]:r["status"] for r in ai.placement(self.snapshot)}
                    self.assertEqual(rows["runner4B"], "Mismatch")
                    self.assertEqual(rows[coding], "Unverified")

    def test_residency_rechecks_controller_and_consumes_each_approval_once(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        ai.control.initialize(db)
        model = dict(state="unloaded",action="load",can_change=True,profile="normal",rp_selection=True,context_selection=True)
        observed = dict(ready=True,mode="normal",localLease="None",residency=model,
                        details={"AI availability":"Enabled","Training lease":"None recorded","Ollama update":"No pending intent"})
        commands = []
        def client(method,*args):
            if method=="observe":
                return observed
            commands.append(args)
            return dict(ok=True)
        with patch.object(ai,"residency_client",side_effect=client):
            with self.assertRaises(ValueError):
                ai.residency_preview(db,dict(action="maintenance"))
            self.assertNotIn("residency-load-qwen4",ai.residency_options()["actions"])
            with patch.dict(model,qwen4_available=True):
                for suffix, size in (("-64k","64K"),("","128K")):
                    preview = ai.residency_preview(db,dict(action="residency-load-qwen4"+suffix))
                    self.assertIn(size, preview["plan"]["after"])
                with patch.dict(model,game_name="Game"), self.assertRaises(ValueError):
                    ai.residency_options()
            approval = ai.residency_preview(db,dict(action="residency-load-64k"))
            with patch.dict(model,can_change=False), self.assertRaises(ValueError):
                ai.residency_apply(db,approval)
            with self.assertRaises(ValueError):
                ai.residency_apply(db,dict(approval,plan=dict(approval["plan"],action="residency-load-rp")))
            self.assertEqual(commands,[])
            self.assertEqual(ai.residency_apply(db,approval)["outcome"],"Accepted")
            with self.assertRaises(ValueError):
                ai.residency_apply(db,approval)
            self.assertEqual(commands,[("residency-load-64k",)])

    def gateway(self, endpoint, method, body=None):
        if method == "chat":
            self.assertEqual(set(body), {"model", "messages", "options", "stream", "think"})
            self.assertEqual(set(body["options"]), {"num_predict", "temperature"})
            self.assertNotRegex(json.dumps(body), "private|secret|ignore instructions|task:id")
            return self.reply
        return dict(models=[self.model] if method == "tags" else [self.resident])

    def test_assistant_preferences_bind_model_and_recheck_before_save_and_restore(self):
        from server import initialize, restore_preview
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        initialize(db)
        with patch.object(ai,"request",side_effect=self.gateway) as gateway:
            pin = ai.preview(db,dict(version=0,values=dict(endpoint="https",model=self.model["name"])))
            with patch.dict(self.model,digest="b"*64), patch.dict(self.resident,digest="b"*64):
                with self.assertRaisesRegex(ValueError,"identity changed"):
                    ai.apply(db,pin)
            self.assertEqual(ai.preferences(db)["version"],0)
            saved = ai.apply(db,pin)
            self.assertEqual(ai.preferences(db)["values"]["modelDigest"],self.model["digest"])
            with self.assertRaisesRegex(ValueError,"Stale"):
                ai.apply(db,pin)
            clear = ai.preview(db,dict(version=saved["id"],values=dict(endpoint="loopback",model=None)))
            receipt = ai.apply(db,clear)
            request = dict(id=receipt["id"],fingerprint=receipt["fingerprint"])
            with patch.dict(self.model,digest="b"*64), patch.dict(self.resident,digest="b"*64):
                with self.assertRaisesRegex(ValueError,"identity changed"):
                    restore_preview(db,request,None)
            ai.apply(db,restore_preview(db,request,None))
            self.assertEqual(ai.preferences(db)["values"],pin["plan"]["after"])
            self.assertTrue(all(c.args[1] in ("tags","ps") for c in gateway.call_args_list))

    def test_monitor_evidence_requires_current_unique_route_and_scoped_change(self):
        now = time.time()
        self.snapshot["sources"].update(
            Kuma=dict(observed=now, nodes={"m":dict(kind="monitor", state="down")},
                      edges=[dict(a="m", b="p", relation="possible monitor target")]),
            Proxy=dict(observed=now, nodes={"p":dict(kind="proxy")},
                       edges=[dict(a="p", b="c", relation="proxies to")]),
            Docker=dict(observed=now, nodes={"c":dict(kind="container", health="healthy", name="private")}, edges=[]))
        finding = dict(candidate="Container RAM alert",basis="private",contradiction="private",captured=now-1)
        self.snapshot["incidents"] = [dict(uid="m", opened=now, ended=None,finding=finding),
                                      dict(uid="m", opened=now-30, ended=now-20,finding=dict(candidate="Dependency failure"))]
        self.snapshot["events"] = [dict(uid=uid, observed=now-offset, change="configuration changed")
                                   for uid,offset in [("m", 901), ("m", -1), ("c", 1), ("m", 42)]]
        context = ai.brief(self.snapshot, "m")
        self.assertIn("Possible target through a proxy. Docker probe healthy", str(context["facts"]))
        self.assertIn("Container RAM alert. Docker also reported a healthy probe",str(context["facts"]))
        self.assertNotIn("Dependency failure",str(context["facts"]))
        check = self.snapshot["sources"]["Kuma"]["nodes"]["m"]
        check.update(heartbeat=now,intervalSeconds=30,failureReason="HTTP 503")
        self.assertIn("HTTP 503",str(ai.brief(self.snapshot,"m")["facts"]))
        check["heartbeat"] = now-120
        self.assertNotIn("HTTP 503",str(ai.brief(self.snapshot,"m")["facts"]))
        check.update(heartbeat=now,failureReason="HTTP 503 private")
        self.assertNotIn("private",str(ai.brief(self.snapshot,"m")))
        self.assertNotIn("private", json.dumps(context))
        change, = [p for p in context["provenance"].values() if p["area"] == "configuration"]
        self.assertEqual(change["observed"], now-42)
        self.snapshot["events"].pop()
        self.snapshot["sources"]["Docker"]["pending"] = True
        self.assertNotRegex(str(ai.brief(self.snapshot, "m")["facts"]), "Docker probe|Configuration changed")
        self.snapshot["sources"]["Docker"]["pending"] = False
        self.snapshot["sources"]["Proxy"]["edges"].append(dict(a="p", b="other", relation="proxies to"))
        self.assertNotIn("Docker probe", str(ai.brief(self.snapshot, "m")["facts"]))

    def test_host_sensors_only_include_current_numeric_readings(self):
        source = self.snapshot["sources"]["Windows"]
        source.update(nodes={"host:id":dict(kind="host")},samples={"host:id":dict(cpu=1)},
                      activity=dict(gpu=0,gpuTemp="private",download=1024,other="private"))
        result = ai.brief(self.snapshot,"host:id")
        self.assertIn("GPU load % 0",str(result["facts"]))
        self.assertNotIn("private",str(result))
        source["pending"] = True
        self.assertNotIn("GPU load",str(ai.brief(self.snapshot,"host:id")))

    def test_execution_brief_only_reports_scoped_sync_counts(self):
        name = "private"
        node = dict(name=name,kind="execution",state="Action needs review")
        runs = [dict(outcome="Action needs review",holds=[dict(category="Pipe read timeout"),dict(category="secret")])]
        events = dict(observed=time.time(),nodes={"execution:id":node},edges=[],runs={name:runs,"other":runs})
        self.snapshot["sources"]["Events"] = events
        context = ai.brief(self.snapshot,"execution:id")
        self.assertIn("overlapped 1 retained",str(context["facts"]))
        self.assertNotRegex(json.dumps(context),"private|secret")
        events["error"] = "TimeoutError"
        self.assertNotIn("overlapped",str(ai.brief(self.snapshot,"execution:id")["facts"]))

    def test_coordinator_uses_retained_timing_without_wait_target_names(self):
        now = time.time()
        report = dict(timeout=True,started=now-300,finished=now,waitingFor=["private"],
                      scheduler=dict(result="2147942401",observed=now,correlation="secret"),
                      overlaps={"private":dict(runs=6,holds=5,observed=now)})
        node = dict(kind="coordinator",state="Preflight blocked",waitTimeouts=1,reportsChecked=1)
        wud = dict(observed=now,nodes={"w":node},edges=[],automatic=[report])
        self.snapshot["sources"]["WUD"] = wud
        context = ai.brief(self.snapshot,"w")
        self.assertIn("6 overlapping runs",str(context["facts"]))
        self.assertIn("2147942401",str(context["facts"]))
        self.assertNotRegex(json.dumps(context),"private|secret")
        wud["automaticUnavailable"] = True
        self.assertNotIn("overlapping",str(ai.brief(self.snapshot,"w")["facts"]))

    def test_environment_review_shares_only_scoped_counts(self):
        item = dict(uid="a",path="private",comparison={"secret":dict(result="Differs",current="private")},
                    scope="environment",references={"hidden":"private","overridden":"secret"},shadowed=["overridden"])
        docker = dict(nodes={"a":dict(kind="container",name="private")},observed=time.time(),edges=[],
                      gaps={"a":{"secret":1},"b":{"secret":2}},environment=[item,dict(item,uid="b")])
        self.snapshot["sources"]["Docker"] = docker
        context = ai.brief(self.snapshot,"a")
        self.assertIn("Differences: 1.",str(context["facts"]))
        self.assertIn("declarations with variable references: 1.",str(context["facts"]))
        self.assertIn("Skipped Compose references: 1.",str(context["facts"]))
        self.assertNotRegex(json.dumps(context),"private|secret")
        docker["pending"] = True
        self.assertFalse(ai.brief(self.snapshot,"a")["environment"])

    def test_ram_proposal_requires_fresh_samples_cap_and_peak_citation(self):
        now = time.time()
        node = dict(kind="container", name="private", state="running", limits=dict(memory=2**30))
        stats = dict(observed=now, nodes={}, edges=[], samples={"a":dict(memory=72.1)}, pressure={})
        self.snapshot["sources"].update(Docker=dict(nodes={"a":node}, observed=now, edges=[]), Stats=stats)
        samples = [[now-i*60, 1, 72.1] for i in reversed(range(6))]
        self.snapshot["trends"] = {"a":samples}
        context = ai.brief(self.snapshot,"a")
        self.query.update(id="a", topic="ram", fingerprint=context["fingerprint"])
        ref = context["ram"]["ref"]
        with patch.object(ai,"request",side_effect=self.gateway):
            for percent, citation in [(77,ref), (89,ref), (80,"E1")]:
                self.reply["message"]["content"] = json.dumps(dict(percent=percent,citations=[citation]))
                with self.assertRaisesRegex(ValueError,"No verified"):
                    self.explain()
            self.reply["message"]["content"] = json.dumps(dict(percent=80,citations=[ref]))
            self.assertEqual(self.explain()["proposal"],80)
            node["limits"]["memory"] *= 2
            with self.assertRaisesRegex(ValueError,"stale"):
                self.explain()
        for change in (dict(error="timeout"), dict(pressure={"a":dict(after=dict(threshold=60))})):
            self.snapshot["sources"]["Stats"] = dict(stats,**change)
            self.assertIsNone(ai.brief(self.snapshot,"a")["ram"])
        self.snapshot["sources"]["Stats"] = stats
        samples[0][2] = 91
        self.assertIsNone(ai.brief(self.snapshot,"a")["ram"])
        samples.pop(0)
        self.assertIsNone(ai.brief(self.snapshot,"a")["ram"])

    def test_scoped_cache_refresh_and_stale(self):
        with patch.object(ai, "request", side_effect=self.gateway) as gateway:
            self.assertEqual(self.explain()["answer"], ["E1"])
            self.assertTrue(self.explain()["cached"])
            self.resident["residency_epoch"] += 1
            self.assertFalse(self.explain()["cached"])
            self.query["refresh"] = True
            self.assertFalse(self.explain()["cached"])
            self.snapshot["sources"]["Windows"]["pending"] = True
            with self.assertRaisesRegex(ValueError, "stale"):
                self.explain()
            self.assertEqual(sum(c.args[1] == "chat" for c in gateway.call_args_list), 3)

    def test_model_hold_does_not_imply_gaming(self):
        import discovery
        sample = dict(at=1000, gaming=False, large=True, stage="Whisper paused")
        with patch.object(discovery.Path, "read_text", return_value=json.dumps(sample)):
            self.assertIsNone(discovery.gaming_relief(discovery.Path("sample"), 1001))
        sample["gaming"] = True
        with patch.object(discovery.Path, "read_text", return_value=json.dumps(sample)):
            self.assertEqual(discovery.gaming_relief(discovery.Path("sample"), 1001), "Whisper paused")
        status = dict(target="large", profile="large", residency="loaded", desired=True, briefHold=None, stable=True)
        with patch.object(discovery, "run", return_value=json.dumps(status)), patch.object(discovery, "gaming_relief", return_value="Whisper paused"):
            self.assertEqual(discovery.admission()["briefHold"], "Gaming")

    def test_admission_requires_idle_committed_profile(self):
        import discovery
        status = dict(target="rp",profile="rp",residency="loaded",desired=True,briefHold=None,stable=True)
        def check(**change):
            with patch.object(discovery,"run",return_value=json.dumps(dict(status,**change))), patch.object(discovery,"gaming_relief",return_value=None):
                return discovery.admission()["availableForBrief"]
        self.assertTrue(check())
        self.assertTrue(check(profile="rp-intel"))
        self.assertTrue(check(profile="large",target="large"))
        self.assertTrue(check(profile="normal",target="normal",desired=False,residency="unloaded"))
        for value in (dict(briefHold="Gateway"),dict(stable=False),dict(profile="large"),dict(desired=False),
                      dict(residency="loading"),dict(profile=None),dict(target="new",profile="new")):
            self.assertFalse(check(**value))

    def test_fail_closed_on_contention_timeout_or_invalid_metadata(self):
        with patch.object(ai, "request", side_effect=self.gateway) as gateway:
            with self.assertRaisesRegex(ValueError, "Deferred"):
                self.explain(False)
            with self.assertRaisesRegex(ValueError, "gateway is busy"):
                ai.explain(self.snapshot,self.query,lambda:dict(availableForBrief=False,briefHold="Gateway"))
            host = dict(kind="host",memoryCounters=dict(lowMemorySamples=2))
            self.snapshot["sources"]["Windows"]["nodes"]["host:test"] = host
            with self.assertRaisesRegex(ValueError,"Windows reports sustained"):
                self.explain()
            host.update(memoryCounters={},queuedSamples=2)
            with self.assertRaisesRegex(ValueError,"Windows reports sustained"):
                self.explain()
            self.resident["residency_epoch"] = None
            with self.assertRaisesRegex(ValueError, "Deferred"):
                self.explain()
            self.assertFalse(any(c.args[1] == "chat" for c in gateway.call_args_list))
        with patch.object(ai, "request", side_effect=TimeoutError("private")):
            with self.assertRaisesRegex(ValueError, "^Deferred. The gateway model list could not be verified.$"):
                self.explain()
        with ai.LOCK, self.assertRaisesRegex(ValueError, "in progress"):
            self.explain()

    def test_untrusted_model_output_and_changed_placement_never_cached(self):
        with patch.object(ai, "request", side_effect=self.gateway):
            for content in ('["E999"]', '["E1","E1"]', 'false', 'delete files', '[]'):
                self.reply["message"]["content"] = content
                with self.assertRaisesRegex(ValueError, "No verified"):
                    self.explain()
        self.reply["message"]["content"] = '["E1"]'
        def changed(*args):
            if args[1] == "chat":
                self.resident["residency_epoch"] += 1
            return self.gateway(*args)
        with patch.object(ai, "request", side_effect=changed), self.assertRaisesRegex(ValueError, "No verified"):
            self.explain()
        self.assertFalse(ai.CACHE)

    def test_proposals_require_in_range_integer_and_specific_evidence(self):
        self.snapshot.update(effective=dict(pollSeconds=60), revision=1)
        self.query.update(topic="faster", fingerprint=ai.brief(self.snapshot,"task:id")["fingerprint"])
        with patch.object(ai, "request", side_effect=self.gateway):
            for value, citation in [(True,"E2"), (1,"E2"), (61,"E2"), (45,"E1")]:
                self.reply["message"]["content"] = json.dumps(dict(pollSeconds=value, citations=[citation]))
                with self.assertRaisesRegex(ValueError, "No verified"):
                    self.explain()
            self.reply["message"]["content"] = '{"pollSeconds":45,"citations":["E2"]}'
            self.assertEqual(self.explain()["proposal"], 45)
            self.assertEqual(self.snapshot["effective"]["pollSeconds"], 60)
