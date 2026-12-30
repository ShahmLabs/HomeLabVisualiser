"""Summary: Exercise Windows preferences and Compose approval flows.
Description: Exercise Windows preferences and Compose approval flows. Run this suite through unittest discovery.
Name: test_control.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Parameters: unittest selection flags, all cases by default
Dependencies: Python unittest and local visualiser modules
Permissions: Developer account
Inputs: Test fixtures for Windows preferences and Compose approval flows
Outputs: Test results
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Runs isolated test cases
Recovery: Correct the failing case and rerun the named module
Example: python -B -m unittest test_control
"""
import json
import sqlite3
from contextlib import nullcontext
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import control
import compose
import deployment
import settings
import connections
import qbittorrent
import seerr
import media
import registry
from server import restore_preview


class ComposeDeployment(unittest.TestCase):
    def test_notes_collector_versions_are_recognized_for_display_only(self):
        import verification
        for digest, expected in (
            ("cf0ea224076edb69544681621ba20d62133990959ff62b862d9ada3e62c7ffff","OpenCode path pending"),
            ("422a7b741e5b55279f79c5662e5498cfe33b3e21a4c786fbc93ba6931148cfbf","OpenCode path pending"),
            ("f702d0c3b046354a0a0a99905960c2d12978f9bceffad850436794d665376afa","Stack isolation"),
            ("0"*64,"Changed"),
        ):
            with self.subTest(digest=digest), patch.object(verification.network,"read_config",return_value=("",digest)):
                self.assertEqual(verification.guard_status(),expected)
                with self.assertRaisesRegex(ValueError,"Kuma collector changed"):
                    verification.taskage_layout()

    def test_draft_locations_never_echo_editor_contents(self):
        for kind,text,line in (("compose","services:\n  secret: {}\n  secret: {}",3),
                               ("compose",'{"services":\n secret}',2),
                               ("inputs","KEY=secret\nKEY=secret",2)):
            issue = deployment.draft_syntax(dict(kind=kind,text=text))
            self.assertEqual(issue["line"],line)
            self.assertNotIn("secret",str(issue))
        self.assertEqual(deployment.draft_syntax(dict(kind="compose",text="services:\n  redis:\n    image: redis:8")), {})

        services = {"one":{"ports":["8080:80"]},"two":{"ports":[{"published":8080,"target":81}]}}
        def issue():
            return deployment.draft_syntax(dict(kind="compose",text=json.dumps({"services":services})))
        self.assertIn("Duplicate host port",issue()["error"])
        services["two"]["ports"] = ["private:99999"]
        self.assertNotIn("private",issue()["error"])
        services["two"]["ports"] = [dict(published="127.0.0.1:8081",target=80)]
        self.assertIn("loopback",issue()["error"])
        services["two"]["ports"] = ["8081:80"]
        self.assertEqual(issue(),{})
        services["one"]["depends_on"] = ["two"]
        services["two"]["depends_on"] = ["one"]
        self.assertIn("cycle",issue()["error"])
        services["one"]["environment"] = ["TZ=UTC","TZ=private"]
        self.assertIn("Duplicate environment",issue()["error"])

    def test_preview_waits_for_managed_update_then_rechecks_all_locks_once(self):
        with patch.object(deployment.maintenance,"LOCKS",{"Coordinator":"first","Managed update":"second"}), \
                patch.object(deployment.maintenance,"lock_status") as status, patch.object(deployment.time,"sleep") as sleep:
            status.side_effect = ["Readable"]+["Sharing conflict"]*20+["Readable"]*3
            deployment.check_locks(preview=True)
            self.assertEqual([c.args[0] for c in status.call_args_list],["first"]+["second"]*21+["first","second"])
            self.assertEqual(sleep.call_count,20)
            sleep.reset_mock()
            status.side_effect = ["Readable"]+["Sharing conflict"]*25+["Readable","Sharing conflict"]
            with self.assertRaisesRegex(ValueError,"Sharing conflict"):
                deployment.check_locks(preview=True)
            self.assertEqual(sleep.call_count,25)
            sleep.reset_mock()
            status.side_effect = ["Sharing conflict","Sharing conflict","Sharing conflict","Absent"]
            for preview,reason in ((True,"Sharing conflict"),(False,"Sharing conflict"),(True,"Absent")):
                with self.assertRaisesRegex(ValueError,reason):
                    deployment.check_locks(preview=preview)
            self.assertEqual(sleep.call_count,1)

    def test_base_file_comparison_filters_unrecognized_and_duplicate_preferences(self):
        target = "compose/homelab-media/kavita"
        path = compose.ROOTS[0]/"homelab-media"/"compose.canonical.json"
        env = ["TZ=UTC","LANG=C","LANG=C","S6_VERBOSITY=unsupported","TOKEN=hidden"]
        doc = json.dumps(dict(services=dict(kavita=dict(environment=env))))
        item = dict(policy="ManualRegistry",owner=dict(state="Same files",files=[str(path)]),
                    observed=dict(TZ="Asia/Amman",LANG="C",S6_VERBOSITY="1"))
        with patch.object(compose,"registry",return_value={target:item}), patch("network.read_config",return_value=(doc,"")):
            row = deployment.compose_settings(None,[])[target]
        self.assertEqual(row["fileValues"],{"TZ":"UTC"})
        self.assertEqual(row["fileDifferences"],["TZ"])

    def test_shared_file_rechecks_each_service_and_restores_one_revision(self):
        import hashlib
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        path = compose.ROOTS[0]/"homelab-media"/"compose.canonical.json"
        rows,items = [],{}
        apps = ("sonarr","radarr")
        model = dict(name="homelab-media",services={app:dict(environment=dict(TZ="UTC")) for app in apps})
        original = data = json.dumps(model,indent=2).replace("\n","\r\n").encode()
        for app in apps:
            row = [app]+[None]*32
            row[4:8] = ["running","healthy","homelab-media",app]
            row[17],row[19] = False,"a"*64
            rows.append(row)
            items["compose/homelab-media/"+app] = dict(uid="container:"+app,source=app,observed=dict(TZ="UTC"),
                policy="ManualRegistry",owner=dict(state="Same files",files=[str(path)]))
        def read(p):
            return data.decode(),hashlib.sha256(data).hexdigest()
        def write(p,stamp,new):
            nonlocal data
            self.assertEqual((p,stamp),(path,read(path)[1]))
            data = new
        def digest(tz):
            return ("a" if tz=="UTC" else "b")*64
        def config(project,paths,**kwargs):
            result = json.loads(kwargs.get("replacement",data))
            if kwargs.get("hashes"):
                return {app:digest(spec["environment"]["TZ"]) for app,spec in result["services"].items()}
            return result
        def readiness(db,part,rows,paths,model,candidate,*args):
            return dict(peers=deployment.project_peers(rows,part["name"]),image=None,previous=digest(part["before"]["TZ"]),creation=next(
                row[19] for row in rows if row[7]==part["name"]),proposed=digest(part["after"]["TZ"]))
        calls = []
        def replace(part,paths,stamps,state,reverse=False):
            app = part["name"]
            self.assertEqual(deployment.project_peers(rows,app),part["recreate"]["peers"])
            self.assertEqual(stamps,[read(path)[1]])
            state["attempted"] = True
            calls.append((app,reverse))
            row = rows[apps.index(app)]
            row[0] += "x"
            tz = json.loads(data)["services"][app]["environment"]["TZ"]
            row[19] = digest(tz)
            item = items[part["serviceTarget"]]
            item.update(uid="container:"+row[0],observed=dict(TZ=tz))
            if len(calls)==2:
                raise ValueError("Unhealthy second replacement")
            return item["uid"]
        request = dict(override=json.dumps(dict(name=model["name"],services={
            app:dict(environment=dict(TZ="Asia/Amman")) for app in apps})))
        with (patch.object(deployment,"docker",return_value=rows),patch.object(deployment,"check_locks"),
              patch.object(deployment,"file_services",return_value=items),patch("pathlib.Path.stat",return_value=SimpleNamespace(st_nlink=1)),
              patch("network.read_config",read),patch("network.commit_config",side_effect=write) as save,
              patch.object(compose,"read_project",side_effect=lambda *args:(json.loads(data),{},0)),
              patch.object(compose,"project_config",config),patch.object(control,"protect_token",side_effect=lambda value,**kw:value)):
            def preview(restore=None):
                return dict(deployment.file_preview(db,None if restore else request,restore),confirm=model["name"])
            approval = preview()
            rows[1][5] = "unhealthy"
            with self.assertRaises(ValueError):
                deployment.file_apply(db,approval)
            save.assert_not_called()
            rows[1][5] = "healthy"
            self.assertEqual(deployment.file_apply(db,preview())["outcome"],"Verified")
            self.assertEqual(save.call_count,1)
            self.assertEqual(set(deployment.saved_media(db)),set(items))
            receipt = json.loads(control.latest(db,"config/homelab-media")[1])
            self.assertEqual(deployment.file_apply(db,preview(receipt))["outcome"],"Verified")
            self.assertEqual(data,original)
            self.assertFalse(deployment.saved_media(db))
            request["recreate"] = True
            with patch.object(deployment,"media_plan",readiness),patch.object(deployment,"recreate_media",replace):
                self.assertEqual(deployment.file_apply(db,preview())["outcome"],"Rolled back")
                self.assertEqual(data,original)
                self.assertEqual(calls,[("sonarr",False),("radarr",False),("radarr",True),("sonarr",True)])
                self.assertEqual(deployment.file_apply(db,preview())["outcome"],"Verified")
                receipt = json.loads(control.latest(db,"config/homelab-media")[1])
                self.assertEqual([m["appliedUid"] for m in receipt["members"]],[v["uid"] for v in items.values()])
                self.assertEqual(deployment.file_apply(db,preview(receipt))["outcome"],"Verified")
                self.assertEqual(data,original)
                self.assertEqual([row[19] for row in rows],[digest("UTC")]*2)
                import subprocess
                def interrupt(part,paths,stamps,state,reverse=False):
                    if part["name"]=="radarr":
                        state["attempted"] = True
                        raise subprocess.TimeoutExpired("compose",85)
                    return replace(part,paths,stamps,state)
                with patch.object(deployment,"recreate_media",interrupt):
                    result = deployment.file_apply(db,preview())
                self.assertEqual(result["outcome"],"Recovery required")
                db.execute("UPDATE control_changes SET plan=json_set(plan,'$.expires',0) WHERE id=?",(result["id"],))
                db.commit()
                recovery = dict(recoveryReceipt=result["id"],fingerprint=result["fingerprint"])
                with (patch.object(deployment,"media_sources"),patch.object(deployment,"media_check"),
                      patch.object(compose,"read_project",side_effect=lambda *args:(json.loads(data),config(None,None,hashes=True),0))):
                    approval = deployment.file_preview(db,recovery)
                    self.assertEqual(approval["plan"]["pendingServices"],["radarr"])
                    self.assertEqual(deployment.file_apply(db,dict(approval,confirm=model["name"]))["outcome"],"Verified")
                self.assertEqual(set(deployment.saved_media(db)),{"compose/homelab-media/radarr"})
                receipt = json.loads(control.latest(db,"config/homelab-media")[1])
                self.assertEqual(preview(receipt)["plan"]["recreate"]["order"],["sonarr"])
                self.assertEqual(deployment.file_apply(db,preview(receipt))["outcome"],"Verified")
                self.assertEqual(data,original)

    def test_saved_media_keeps_sibling_saves_only_across_verified_edits(self):
        import hashlib
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        path = compose.ROOTS[0]/"homelab-media"/"compose.canonical.json"
        services = {app:dict(environment=dict(TZ="UTC")) for app in ("sonarr","radarr")}
        services["lidarr"] = dict(restart="unless-stopped")
        services["prowlarr"] = dict(mem_limit="512m",memswap_limit="1024m")
        services["sonarr"]["healthcheck"] = dict(test=["CMD","check"],interval="60s",timeout="10s",start_period="90s",retries=3)
        data = json.dumps(dict(services=services),indent=2).replace("\n","\r\n").encode()
        def digest(content):
            return hashlib.sha256(content).hexdigest()
        for app,after in [("lidarr",dict(restart="always")),("prowlarr",dict(mem_limit="768m",memswap_limit="1024m")),
                          ("sonarr",dict(TZ="Asia/Amman")),("radarr",dict(TZ="Asia/Amman")),
                          ("sonarr",dict(TZ="Etc/UTC")),("sonarr",{})]:
            if not after:
                after.update(interval="45s",timeout="10s",start_period="90s",retries="3")
                with self.assertRaises(ValueError):
                    deployment.patch_preferences(data,app,dict(after,restart="no"))
            before,changed = deployment.patch_preferences(data,app,after)
            self.assertEqual(deployment.patch_preferences(changed,app,before)[1],data)
            running = dict(before)
            if "TZ" in running:
                running["TZ"] = "UTC"
            plan = dict(name=app,path=str(path),serviceTarget="compose/homelab-media/"+app,
                        uid=app,layers="same",sha256=digest(data),proposed=digest(changed),after=after,before=before,running=running)
            db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES('config/homelab-media',1,?,?,'test','Verified')""",(digest(data),json.dumps(plan)))
            data = changed
        with patch("network.read_config",return_value=(data.decode(),digest(data))) as read:
            pending = deployment.saved_media(db)
            self.assertEqual(set(pending),{"compose/homelab-media/"+app for app in services})
            rid,merged,_ = pending["compose/homelab-media/sonarr"]
            self.assertEqual(pending["compose/homelab-media/prowlarr"][1]["after"],dict(mem_limit="768m",memswap_limit="1024m"))
            self.assertEqual(pending["compose/homelab-media/lidarr"][1]["before"],dict(restart="unless-stopped"))
            self.assertEqual((rid,merged["savedReceipts"]),(6,[6,5,3]))
            self.assertEqual(merged["after"],dict(after,TZ="Etc/UTC"))
            self.assertEqual(merged["before"],dict(before,TZ="UTC"))
            _,restored = deployment.patch_preferences(data,"sonarr",merged["before"])
            self.assertEqual(json.loads(restored)["services"]["radarr"]["environment"]["TZ"],"Asia/Amman")
            self.assertEqual(deployment.patch_preferences(restored,"sonarr",merged["after"])[1],data)
            read.return_value = (data.decode()+" ",digest(data+b" "))
            self.assertFalse(deployment.saved_media(db))

    def test_photoprism_options_recheck_overrides_and_restore_exact_file(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        settings.initialize_settings(db)
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        path = root/"config"/"options.yml"
        path.parent.mkdir()
        original = b"# Keep\r\nThumbSize: 2560\r\nThumbSizeUncached: 3840\r\nNodeUUID: private\r\n"
        path.write_bytes(original)
        row = ["a"*64]+[None]*32
        row[1:8] = ["/photoprism",deployment.PHOTO_IMAGE,None,"running","healthy","standalone-migration","photoprism"]
        row[11] = [dict(Destination="/photoprism/storage",Source=str(root),Type="bind",RW=True)]
        row[17],row[19] = False,"b"*64
        item = dict(uid="container:"+row[0],source="version",observed=dict(
            PHOTOPRISM_THUMB_SIZE="1920",PHOTOPRISM_THUMB_SIZE_UNCACHED="7680"))
        self.enterContext(patch.object(deployment,"PHOTO_PATH",path))
        self.enterContext(patch.object(deployment,"docker",return_value=[row]))
        self.enterContext(patch.object(deployment,"file_services",return_value={deployment.PHOTO_SERVICE:item}))
        self.enterContext(patch.object(deployment,"check_locks"))
        check = self.enterContext(patch.object(deployment,"check_photo_options"))
        def preview():
            editor = deployment.photo_editor(db,[row],item)[0]
            return deployment.file_preview(db,dict(target=deployment.PHOTO_SERVICE,source=editor["source"],
                version=editor["version"],values={"ThumbSize":"1920"}))
        approval = dict(preview(),confirm="photoprism")
        self.assertNotIn("private",str(approval))
        path.write_bytes(original+b"# external change")
        with self.assertRaises(ValueError):
            deployment.file_apply(db,approval)
        path.write_bytes(original)
        result = deployment.file_apply(db,approval)
        self.assertEqual(result["outcome"],"Verified")
        self.assertEqual(path.read_bytes(),original.replace(b"2560",b"1920"))
        receipt = dict(id=result["id"],fingerprint=result["fingerprint"])
        restore = restore_preview(db,receipt,deployment.docker)
        self.assertEqual(deployment.file_apply(db,dict(restore,confirm="photoprism"))["outcome"],"Verified")
        self.assertEqual(path.read_bytes(),original)
        with self.assertRaises(ValueError):
            deployment.file_apply(db,approval)
        approval = dict(preview(),confirm="photoprism")
        check.side_effect = [None,ValueError("Configuration mismatch")]
        self.assertEqual(deployment.file_apply(db,approval)["outcome"],"Rolled back")
        self.assertEqual(path.read_bytes(),original)

    def test_compose_recovery_rechecks_approved_file_and_never_deploys(self):
        import hashlib
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        path = str(compose.ROOTS[0]/"homelab-media"/"compose.canonical.json")
        service = "compose/homelab-media/sonarr"
        plan = dict(name="sonarr",serviceTarget=service,uid="container:abc",path=path,expires=0,
                    layers=hashlib.sha256(json.dumps([[path],[]]).encode()).hexdigest(),fileChain="Same files",
                    sha256="old",proposed="new",running={"TZ":"UTC"},before={"TZ":"UTC"},after={"TZ":"Asia/Amman"},siblings=0)
        with db:
            rid = db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES('config/homelab-media',1,'original',?,'test','Recovery required')""",(json.dumps(plan),)).lastrowid
        row = ["abc"]+[None]*33
        row[4:8] = ["running","healthy","homelab-media","sonarr"]
        row[17],row[19] = False,"a"*64
        item = dict(uid=plan["uid"],owner=dict(files=[path]),observed=plan["running"])
        with (patch.object(deployment,"docker",return_value=[row]),patch.object(deployment,"check_locks"),
              patch.object(deployment,"file_services",return_value={service:item}),
              patch("pathlib.Path.stat",return_value=SimpleNamespace(st_nlink=1)),
              patch("network.read_config",return_value=("", "new")) as read,
              patch("network.commit_config") as write,patch.object(deployment,"recreate_media") as replace):
            approval = deployment.file_preview(db,dict(recoveryReceipt=rid,fingerprint="original"))
            approval["confirm"] = "sonarr"
            read.return_value = ("","old")
            with self.assertRaisesRegex(ValueError,"evidence changed"):
                deployment.file_apply(db,approval)
            read.return_value = ("","new")
            self.assertEqual(deployment.file_apply(db,approval)["outcome"],"Verified")
            with self.assertRaisesRegex(ValueError,"Refresh History"):
                deployment.file_apply(db,approval)
            write.assert_not_called()
            replace.assert_not_called()

    def test_recreation_requires_reviewed_service_matching_runtime_and_no_holds(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        plan = dict(name="prowlarr",serviceTarget="compose/homelab-media/prowlarr",fileChain="Same files",
                    before={"TZ":"Asia/Amman"},running={"TZ":"Asia/Amman"},after={"TZ":"UTC"})
        with patch.object(deployment.maintenance,"markers",return_value={"hold":{"state":"Present"}}):
            for changed in (dict(serviceTarget="compose/homelab-media/sonarr"),dict(fileChain="Different file chain"),
                            dict(running={"TZ":"UTC"}),dict(after={"restart":"always"})):
                with self.assertRaisesRegex(ValueError,"matching media service"):
                    deployment.media_plan(db,dict(plan,**changed),[],[],{},b"","hash")
            with self.assertRaisesRegex(ValueError,"maintenance"):
                deployment.media_plan(db,plan,[],[],{},b"","hash")
        with patch.object(deployment.maintenance,"markers",return_value={}):
            model = dict(services=dict(prowlarr=dict(environment={},image="other")),networks={})
            with self.assertRaisesRegex(ValueError,"reviewed application model"):
                deployment.media_plan(db,plan,[],[],model,b"","hash")

    def test_media_recreation_requires_an_empty_transfer_queue(self):
        for queue in ({"totalRecords":1,"records":[{}]},{"totalRecords":0,"records":[{}]},{}):
            with patch.object(media,"request",side_effect=[[],queue]), self.assertRaisesRegex(ValueError,"queue"):
                deployment.media_idle("sonarr",{})
        with patch.object(media,"request",side_effect=[[],dict(totalRecords=0,records=[])]):
            deployment.media_idle("radarr",{})

    def test_probe_edit_preserves_command_and_duration_units(self):
        check = dict(test=["CMD","private"],interval="60000000000ns",timeout="10s",start_period="90s",retries=3)
        raw = json.dumps(dict(services=dict(web=dict(healthcheck=check))),indent=2).replace("\n","\r\n").encode()
        values = dict(interval="30s",timeout="5s",start_period="60s",retries="4")
        prior,changed = deployment.patch_preferences(raw,"web",values)
        self.assertEqual(json.loads(changed)["services"]["web"]["healthcheck"],
                         dict(check,interval="30000000000ns",timeout="5s",start_period="60s",retries=4))
        self.assertNotIn("private",str(prior))
        self.assertEqual(deployment.patch_preferences(changed,"web",prior)[1],raw)
        for invalid in (dict(values,interval="15s",timeout="30s"),dict(values,retries="0"),dict(values,test="other")):
            with self.assertRaises(ValueError):
                deployment.patch_preferences(raw,"web",invalid)

    def test_compose_memory_pair_restores_without_changing_other_services(self):
        spec = dict(mem_limit="512m",memswap_limit="1024m",environment=["TZ=UTC"])
        raw = json.dumps(dict(services=dict(web=spec,worker=spec)),indent=2).replace("\n","\r\n").encode()
        values = dict(mem_limit="640m",memswap_limit="896m")
        prior,changed = deployment.patch_preferences(raw,"web",values)
        self.assertEqual(json.loads(changed)["services"],dict(web={**spec,**values},worker=spec))
        self.assertEqual(deployment.patch_preferences(changed,"web",prior)[1],raw)
        for bad in (dict(values,mem_limit="1024m"),dict(values,memswap_limit="-1"),
                    dict(values,TZ="UTC"),dict(mem_limit="640m")):
            with self.assertRaises(ValueError):
                deployment.patch_preferences(raw,"web",bad)

    def test_wud_limits_preserve_other_environment_and_reject_unreviewed_keys(self):
        key = "WUD_REGISTRY_HUB_PUBLIC_CONCURRENCY"
        text = 'services:\r\n  wud:\r\n    environment:\r\n      '+key+': "1"\r\n      OTHER: "1"\r\n'
        before,changed = deployment.wud_limits(text,{key:"4"})
        self.assertEqual(changed,text.replace('"1"','"4"',1).encode())
        self.assertEqual(deployment.wud_limits(changed.decode(),before)[1],text.encode())
        for values in ({"OTHER":"2"},{key:"5"},{key:"1"}):
            with self.assertRaises(ValueError):
                deployment.wud_limits(text,values)

    def test_layered_compose_rejects_second_file_conflict_without_partial_save(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()/"compose.yaml"
            layer = base.with_name("compose.security.yaml")
            base.write_bytes(b"restart: always\r\n")
            layer.write_bytes(b"mem_limit: 512m\r\n")
            changes = {p:(deployment.network.read_config(p)[1],data) for p,data in (
                (base,b"restart: unless-stopped\r\n"),(layer,b"mem_limit: 768m\r\n"))}
            layer.write_bytes(b"mem_limit: 1024m\r\n")
            with self.assertRaisesRegex(ValueError,"Configuration changed"):
                deployment.network.commit_configs(changes)
            self.assertEqual(base.read_bytes(),b"restart: always\r\n")
            self.assertEqual(layer.read_bytes(),b"mem_limit: 1024m\r\n")

    def test_mapped_probe_keeps_absent_grace_and_command(self):
        body = ("services:\n  redis:\n    healthcheck:\n      test: [CMD, redis-cli, ping]\n"
                "      interval: 10s\n      timeout: 5s\n      retries: 10  # keep\n")
        values = dict(interval="30s",timeout="5s",retries="4")
        options = {k:deployment.MAPPED_TIMINGS[k] for k in values}
        old,changed = deployment.mapped_values(body,"redis",values,options)
        self.assertEqual(changed,body.replace("10s","30s").replace("10  #","4  #").encode())
        self.assertEqual(deployment.mapped_values(changed.decode(),"redis",old,options)[1],body.encode())
        with self.assertRaises(ValueError):
            deployment.mapped_values(body,"redis",dict(values,test="other"),options)

    def test_proxy_probe_only_normalizes_timings(self):
        import hashlib
        body = ("services:\n  nginx-proxy-manager:\n    healthcheck:\n      test: [CMD, node, check]\n"
                "      interval: 30s\n      timeout: 10s\n      retries: 3\n      start_period: 60s\n")
        def digest(text):
            return hashlib.sha256(text.encode()).hexdigest()
        with patch.object(deployment,"PROXY_LAYERS",("ports",digest(body),"rename")), \
             patch.object(deployment.network,"read_config") as read:
            for text in (body.replace("30s","45s"),body.replace("30s","45s").replace("node","other")):
                read.return_value = text,digest(text)
                stamps = ["base","ports",digest(text),"rename"]
                if "other" in text:
                    with self.assertRaises(ValueError):
                        deployment.proxy_probe(range(4),stamps)
                else:
                    self.assertEqual(deployment.proxy_probe(range(4),stamps)["interval"],"45s")

    def test_mapped_limits_preserve_sibling_and_literal_format(self):
        text = ('services:\r\n  web:\r\n    mem_limit: 256m\r\n  redis:\r\n'
                '    memswap_limit: "512m"  # keep\r\n    mem_limit: 256m\r\n')
        values = dict(mem_limit="384m",memswap_limit="1024m")
        old,changed = deployment.mapped_values(text,"redis",values)
        self.assertEqual(changed,text.replace('"512m"','"1024m"').replace('keep\r\n    mem_limit: 256m','keep\r\n    mem_limit: 384m').encode())
        self.assertEqual(deployment.mapped_values(changed.decode(),"redis",old)[1],text.encode())

    def test_saved_restart_preserves_siblings_comments_and_unresolved_inputs(self):
        text = ("services:\r\n  postgres:\r\n    restart: always\r\n    environment:\r\n"
                "      PASSWORD: ${PASSWORD}\r\n  redis:\r\n    restart: always  # keep\r\n")
        old,changed = deployment.mapped_restart(text,"redis","no")
        self.assertEqual(changed,text.replace("always  #",'"no"  #').encode())
        self.assertEqual(deployment.mapped_restart(changed.decode(),"redis",old["restart"])[1],text.encode())
        raw = '{"services":{"watcher":{"restart":"always","labels":{"restart":"always"}}}}'
        self.assertEqual(deployment.mapped_restart(raw,"watcher","unless-stopped")[1],raw.replace("always","unless-stopped",1).encode())
        for invalid in (text+"    restart: always\r\n",text.replace("always  #","on-failure:5  #")):
            with self.assertRaises(ValueError):
                deployment.mapped_restart(invalid,"redis","no")

    def test_flare_alias_preserves_network_and_rejects_other_aliases(self):
        def document(networks):
            data = {"services":{"flaresolverr":{"networks":networks},"other":{"networks":["homelab-network"]}}}
            return json.dumps(data,indent=2).replace("\n","\r\n").encode()
        raw = document(["homelab-network"])
        values = {"flareAlias":"Included"}
        before,after = deployment.patch_preferences(raw,"flaresolverr",values)
        self.assertEqual(after,document({"homelab-network":{"aliases":["local-flaresolverr"]}}))
        self.assertEqual(deployment.patch_preferences(after,"flaresolverr",before)[1],raw)
        with self.assertRaises(ValueError):
            deployment.patch_preferences(document({"homelab-network":{"aliases":["custom"]}}),"flaresolverr",values)

    def test_kavita_alias_restores_empty_network_options_and_rejects_other_services(self):
        original = {"services":{"kavita":{"networks":{"homelab-network":{}}},"other":{"image":"unchanged"}}}
        raw = json.dumps(original,indent=2).replace("\n","\r\n").encode()
        values = {"kavitaAlias":"Included"}
        before,after = deployment.patch_preferences(raw,"kavita",values)
        original["services"]["kavita"]["networks"]["homelab-network"]["aliases"] = ["local-kavita"]
        self.assertEqual(json.loads(after),original)
        self.assertEqual(deployment.patch_preferences(after,"kavita",before)[1],raw)
        with self.assertRaises(ValueError):
            deployment.patch_preferences(raw,"other",values)
        with self.assertRaises(ValueError):
            deployment.patch_preferences(raw,"kavita",{"flareAlias":"Included"})

    def test_compose_restart_policy_is_separate_from_environment_and_reversible(self):
        spec = dict(restart="unless-stopped",environment={"restart":"unchanged","TZ":"UTC"})
        raw = json.dumps(dict(services=dict(web=spec,other=spec)),indent=2).replace("\n","\r\n").encode()
        prior,changed = deployment.patch_preferences(raw,"web",{"restart":"no"})
        self.assertEqual(changed,raw.replace(b"unless-stopped",b"no",1))
        self.assertEqual(deployment.patch_preferences(changed,"web",prior)[1],raw)
        for values in ({"restart":"on-failure:5"},{"restart":"always","TZ":"UTC"},{"restart":"unless-stopped"}):
            with self.assertRaises(ValueError):
                deployment.patch_preferences(raw,"web",values)

    def test_existing_override_binds_one_registered_service_without_ignoring_fields(self):
        target = "compose/homelab-media/sonarr"
        services = {target:dict(uid="container:sample",source="digest",version=7)}
        def parse(body,**args):
            return deployment.existing_override(dict(override="name: homelab-media\nservices:\n  sonarr: "+body,**args),services)
        self.assertEqual(parse("{environment: [TZ=UTC]}",recreate=True)[0],
                         dict(target=target,source="digest",version=7,values={"TZ":"UTC"},recreate=True))
        self.assertEqual(parse("{healthcheck: {interval: 30s, timeout: 5s, retries: 3}}")[0]["values"]["retries"],"3")
        for body in ("{image: redis, environment: {TZ: UTC}}","{environment: [TZ=UTC, TZ=UTC]}",
                     "{environment: {TZ: UTC, TZ: UTC}}","{environment: {TOKEN: private}}",
                     "{environment: {TZ: '${TZ}'}}","{healthcheck: {test: [CMD, true], interval: 30s, retries: 3}}",
                     "{restart: always}\n  other: {restart: always}","{restart: always, mem_limit: 512m}"):
            with self.assertRaises(ValueError):
                parse(body)
        with self.assertRaises(ValueError):
            parse("{restart: always}",target=target)
        with self.assertRaises(ValueError):
            deployment.existing_override(dict(override="name: other\nservices: {sonarr: {restart: always}}"),services)

    def test_canonical_file_changes_only_selected_existing_values(self):
        for env in ({"TZ":"UTC"},["TZ=UTC"]):
            doc = dict(services=dict(web=dict(environment=env),worker=dict(environment={"TZ":"UTC"})))
            raw = json.dumps(doc,indent=2).replace("\n","\r\n").encode()
            prior,changed = deployment.patch_preferences(raw,"web",{"TZ":"Asia/Amman"})
            self.assertEqual(changed,raw.replace(b"UTC",b"Asia/Amman",1))
            self.assertEqual(deployment.patch_preferences(changed,"web",prior)[1],raw)
            for values in ({"LANG":"C"},{"TZ":"invalid"},{"TOKEN":"UTC"}):
                with self.assertRaises(ValueError):
                    deployment.patch_preferences(raw,"web",values)
            with self.assertRaises(ValueError):
                deployment.patch_preferences(raw+b"\n","web",{"TZ":"Asia/Amman"})

    def test_flare_idle_resets_after_browser_activity_and_rejects_replacement(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        idle = deployment.FlareIdle()
        identity = dict(uid="container:"+"a"*64,image="pinned",script="reviewed")
        with patch.object(deployment,"idle_identity",return_value=identity) as current, \
                patch.object(deployment,"check_locks"),patch.object(deployment.time,"monotonic") as clock, \
                patch.object(deployment.subprocess,"run") as run:
            idle.tick(db)
            run.assert_not_called()
            request = dict(uid=identity["uid"],enabled=True)
            approval = deployment.idle_preview(db,request)
            deployment.idle_apply(db,approval)
            with self.assertRaises(ValueError):
                deployment.idle_apply(db,approval)
            for now,output,baseline in [(0,b"100 90000000 150000000 150000000","0"),(60,b"busy","0"),
                                         (120,b"200 90000000 150000000 150000000","0"),
                                         (180,b"300 90000000 150000000 150000000","0"),
                                         (240,b"trim 150000000 80000000","200")]:
                clock.return_value = now
                run.return_value.stdout = output
                idle.tick(db)
                self.assertEqual(run.call_args.args[0][-1],baseline)
                self.assertEqual(idle.status.get("reclaimableBytes"),None if output.startswith((b"busy",b"trim")) else 90000000)
            self.assertEqual(idle.status["afterBytes"],80000000)
            run.reset_mock()
            current.return_value = dict(identity,uid="container:"+"b"*64)
            idle.tick(db)
            self.assertEqual(idle.status["state"],"Suspended")
            deployment.idle_apply(db,deployment.idle_preview(db,dict(request,enabled=False)))
            idle.tick(db)
            self.assertEqual(idle.status["state"],"Off")
            run.assert_not_called()

    def test_restart_settings_require_matching_container_and_standard_policy(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        row = [None]*33
        row[:2] = ["a"*64,"/kavita"]
        row[4:8] = ["running","healthy","homelab-media","kavita"]
        row[17],row[19],row[22],row[31],row[32] = False,"b"*64,"always",0,False
        item = dict(uid="container:"+row[0],fileRestartPolicy="unless-stopped")
        def settings():
            result = []
            registry.restart_settings(db,[row],{"compose/homelab-media/kavita":item},
                                      lambda *args,**kw:result.append((args[-1],kw["status"])))
            return result
        self.assertEqual(settings()[0][1],"File differs")
        item["uid"] = "container:old"
        self.assertEqual(settings()[0][1],"Docker only")
        row[5] = "unhealthy"
        self.assertEqual(settings(),[(None,"Blocked")])
        row[5] = "healthy"
        for row[31],row[32] in ((5,False),(0,True)):
            self.assertEqual(settings(),[])

    def test_wud_runtime_only_accepts_verified_image_layers_and_unchanged_siblings(self):
        row = [None]*33
        row[1:8] = ["/databases-redis-1","sha256:"+"a"*64,"redis:8@sha256:"+"a"*64,
                    "running","healthy","local-databases","redis"]
        row[19] = "f"*64
        root = compose.OVERRIDES[0]/"managed-receipts"
        base = compose.REVIEW_PROJECTS[row[6]]
        selected = root/"one"/"candidate.json"
        other = root/"two"/"candidate.json"
        row[15] = f"{base},{selected}"
        project = dict(Directory=str(base.parent),Files=[str(base),str(selected),str(other)],Services=["redis","postgres"])
        docs = {selected:dict(services={"redis":dict(image=row[3])}),
                other:dict(services={"postgres":dict(image="postgres:19@sha256:"+"b"*64)}),
                selected.with_name("receipt.json"):dict(Status="Healthy",Container="databases-redis-1",Candidate=row[2]),
                other.with_name("receipt.json"):dict(Status="Healthy",Container="databases-postgres-1",Candidate="sha256:"+"b"*64)}
        def read(path):
            return json.dumps(docs.get(path,{})), "digest"
        self.enterContext(patch.object(compose,"read_config",side_effect=read))
        self.enterContext(patch.object(deployment.network,"read_config",side_effect=read))
        self.enterContext(patch.object(compose,"project_config",return_value={"redis":row[19]}))
        self.enterContext(patch.dict(deployment.WUD_BASES,{"local-databases":("digest",)}))
        def owner():
            deployment.runtime_hashes.cache_clear()
            return deployment.runtime_owner(row,{row[6]:project})
        self.assertTrue(owner())
        with patch.dict(deployment.WUD_BASES,{"local-databases":("changed",)}):
            self.assertIsNone(owner())
        with patch.dict(docs[other]["services"]["postgres"], command="override"):
            self.assertIsNone(owner())
        with patch.dict(docs[other],services=docs[selected]["services"]):
            self.assertIsNone(owner())
        with patch.dict(docs[selected.with_name("receipt.json")],Status="Failed"):
            self.assertIsNone(owner())
        with patch.dict(docs[selected.with_name("receipt.json")],Candidate="sha256:"+"b"*64):
            self.assertIsNone(owner())
        with patch.object(compose,"project_config",return_value={"redis":"different"}):
            self.assertIsNone(owner())
        row[8] = "dependency"
        self.assertIsNone(owner())

    def test_mapped_runtime_rejects_changed_files_and_dependencies_before_command(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        row = [None]*33
        row[:2] = ["a"*64,"/local-uptime-kuma"]
        row[4:8] = ["running","healthy","local-monitoring","uptime-kuma"]
        path = compose.ROOTS[0]/row[6]/"compose.yaml"
        row[15],row[17],row[19],row[22],row[31],row[32] = str(path),False,"b"*64,"always",0,False
        project = dict(Directory=str(path.parent),Files=[str(path)],Services=[row[7]])
        request = dict(uid="container:"+row[0],action="restart")
        self.enterContext(patch.object(deployment,"docker",return_value=[row]))
        self.enterContext(patch.object(deployment,"check_locks"))
        self.enterContext(patch.object(compose,"deployment_map",return_value={row[6]:project}))
        read = self.enterContext(patch.object(compose,"read_config",return_value=("","original")))
        command = self.enterContext(patch.object(deployment,"cli"))
        approval = dict(deployment.power_preview(db,request),confirm="local-uptime-kuma")
        read.return_value = ("","edited")
        with self.assertRaisesRegex(ValueError,"Stale"):
            deployment.power_apply(db,approval)
        row[8] = "db:service_healthy:false"
        with self.assertRaisesRegex(ValueError,"deployment"):
            deployment.restart_state(request["uid"])
        row[8],row[15] = "",str(path)+",override.yaml"
        with self.assertRaisesRegex(ValueError,"deployment"):
            deployment.power_preview(db,request)
        row[1],row[6],row[7],row[15] = "/open-webui","local-webui","open-webui",str(path)
        project["Services"] = [row[7]]
        with patch.object(compose,"deployment_map",return_value={row[6]:project}):
            self.assertTrue(deployment.restart_state(request["uid"])[2])
            with self.assertRaisesRegex(ValueError,"Only the Docker restart policy"):
                deployment.power_preview(db,request)
        command.assert_not_called()

    def test_live_memory_rechecks_usage_and_keeps_swap_distinct(self):
        uid = "container:"+"a"*64
        current = dict(mem_limit="512m",memswap_limit="1024m")
        smaller = dict(mem_limit="384m",memswap_limit="640m")
        def sample(*mib):
            return SimpleNamespace(stdout=" ".join(str(v*1048576) for v in mib).encode())
        with patch.object(deployment.subprocess,"run",side_effect=[
                sample(512,512,150,20),sample(512,512,350,20),sample(512,512,150,240),sample(512,1024,150,20)]):
            usage = deployment.memory_usage(uid,current,smaller)
            self.assertEqual(usage["swapBytes"],20*1048576)
            for reason in ("headroom","headroom","disagree"):
                with self.assertRaisesRegex(ValueError,reason):
                    deployment.memory_usage(uid,current,smaller)

    def test_restart_policy_rolls_back_health_failure_and_blocks_uncertain_writes(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        identity = dict(uid="container:"+"a"*64,name="web",target="restart/demo/web")
        initial = (identity,"unless-stopped",True)
        with patch.object(deployment,"check_locks"), patch.object(deployment,"restart_state",return_value=initial) as read, \
                patch.object(deployment,"cli") as command:
            draft = dict(uid=identity["uid"],policy="on-failure")
            approval = dict(deployment.restart_preview(db,draft),confirm="web")
            read.side_effect = [initial,(identity,"on-failure",False),initial]
            self.assertEqual(deployment.restart_apply(db,approval)["outcome"],"Rolled back")
            self.assertEqual([call.args[3] for call in command.call_args_list],["on-failure","unless-stopped"])
            read.side_effect = None
            with self.assertRaises(ValueError):
                deployment.restart_apply(db,approval)
            approval = dict(deployment.restart_preview(db,draft),confirm="web")
            command.side_effect = deployment.subprocess.TimeoutExpired("docker",8)
            self.assertEqual(deployment.restart_apply(db,approval)["outcome"],"Recovery required")
            with self.assertRaises(ValueError):
                deployment.restart_preview(db,draft)
            self.assertEqual(command.call_count,3)

    def test_container_restart_rejects_drift_and_blocks_retry_after_timeout(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        identity = dict(uid="container:"+"a"*64,name="web",target="restart/demo/web",started="first",restarts=0)
        request = dict(uid=identity["uid"],action="restart")
        with patch.object(deployment,"check_locks"), patch.object(deployment,"service_state") as read, \
                patch.object(deployment,"cli") as command:
            read.return_value = identity,"unless-stopped","running","healthy"
            approval = dict(deployment.power_preview(db,request),confirm="web")
            read.return_value = dict(identity,started="second"),"unless-stopped","running","healthy"
            with self.assertRaises(ValueError):
                deployment.power_apply(db,approval)
            command.assert_not_called()
            approval = dict(deployment.power_preview(db,request),confirm="web")
            command.side_effect = deployment.subprocess.TimeoutExpired("docker",35)
            self.assertEqual(deployment.power_apply(db,approval)["outcome"],"Recovery required")
            with self.assertRaises(ValueError):
                deployment.power_preview(db,request)
            command.assert_called_once_with("container","restart","--timeout","-1","a"*64,timeout=35)

    def test_service_edit_pins_images_and_limits_the_change_to_one_service(self):
        web = dict(image="local/web:1",id="pinned",environment={"TZ":"UTC","LANG":"C"})
        before = dict(web=web,worker=web)
        request = dict(service="web",version=2,values={"LANG":None,"TZ":"Asia/Amman","cpus":0.5})
        after = deployment.edit_service(before,request,2)
        self.assertEqual(after["web"],dict(web,environment={"TZ":"Asia/Amman"},cpus=0.5))
        self.assertEqual(after["worker"]["environment"],{"TZ":"UTC","LANG":"C"})
        for values in ({"image":"other:1"},{"TOKEN":"value"},{"TZ":"unknown"},{"volumes":[]}):
            with self.assertRaises(ValueError):
                deployment.edit_service(before,dict(request,values=values),2)
        with self.assertRaises(ValueError):
            deployment.edit_service(before,request,3)

    def test_deployment_profile_reaches_only_final_explicit_consumers(self):
        import environment
        import monitoring
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        monitoring.initialize(db)
        base = environment.save_profile(db,dict(name="shared",values={"TZ":"UTC","LANG":"C","LOG_LEVEL":"warn"}))[0]
        profile = environment.save_profile(db,dict(name="project",parent=base["id"],project="hv-test",
                                                   values={"TZ":"Asia/Amman"}))[-1]
        body = dict(name="hv-test",services={
            "web":dict(image="local/web:1",environment={"TZ":"${TZ:-UTC}","LANG":"${LANG}"}),
            "api":dict(image="local/web:1",environment={"TZ":"${TZ}"}),
            "other":dict(image="local/web:1",env_file=".env")})
        environment.save_profile(db,dict(name="other",project="hv-other",values={"TZ":"UTC"}))
        choices = deployment.project_profiles(db,dict(text=json.dumps(body),inputs='LANG="C.UTF-8" # local'))
        self.assertEqual(choices["profiles"],[base,profile])
        self.assertEqual(choices["values"],{"LANG":"C.UTF-8"})
        for invalid in ("LANG=unknown","LANG=C\nSECRET=private","TZ=Asia/Amman\nTZ=UTC"):
            result = deployment.project_profiles(db,dict(text="name: hv-test",inputs=invalid))
            self.assertNotIn("values",result)
            self.assertNotIn("private",str(result))
        request = dict(text=json.dumps(body),profileId=profile["id"],inputs="LANG=C.UTF-8",
                       override="services: {api: {environment: {TZ: UTC}}}")
        with (patch.object(deployment,"image_id",return_value="sha256:"+"b"*64),
              patch.object(deployment,"hashes",return_value={}),patch.object(deployment,"ready"),
              patch.object(deployment,"check_locks"),patch.object(deployment,"verify",return_value=dict(containers={})),
              patch.object(deployment,"transition") as transition):
            approval = deployment.preview(db,request)
            plan = approval["plan"]
            self.assertEqual(plan["profile"]["consumers"],{"web":["TZ"]})
            self.assertEqual(plan["after"]["web"]["environment"],{"TZ":"Asia/Amman","LANG":"C.UTF-8"})
            self.assertEqual(plan["after"]["api"]["environment"],{"TZ":"UTC"})
            self.assertEqual(plan["after"]["other"]["environment"],{"LANG":"C.UTF-8"})
            with self.assertRaisesRegex(ValueError,"No service uses"):
                deployment.preview(db,dict(request,inputs="TZ=UTC\nLANG=C"))
            with self.assertRaisesRegex(ValueError,"belonging"):
                deployment.preview(db,dict(request,text=json.dumps(dict(body,name="hv-other"))))
            environment.save_profile(db,dict(remove=profile["id"]))
            with self.assertRaisesRegex(ValueError,"current environment profile"):
                deployment.apply(db,dict(approval,confirm="hv-test"))
            transition.assert_not_called()

    def test_stack_origins_survive_edits_restore_and_rollback(self):
        import environment
        import monitoring
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        monitoring.initialize(db)
        base = environment.save_profile(db,dict(name="base",values={"TZ":"UTC"}))[0]
        child = environment.save_profile(db,dict(name="child",parent=base["id"],values={"LANG":"C"}))[-1]
        web = dict(image="local/web:1",env_file=".env",environment={"TZ":"${TZ}","LANG":"${LANG}","LOG_LEVEL":"${LOG_LEVEL:-info}"})
        request = dict(text=json.dumps(deployment.document("hv-web",dict(web=web,worker=web,cache=web))),profileId=child["id"],inputs="LANG=C")
        with (patch.object(deployment,"image_id",return_value="sha256:"+"b"*64),
              patch.object(deployment,"hashes",return_value={}),patch.object(deployment,"ready"),
              patch.object(deployment,"verify",return_value=dict(containers={})),patch.object(deployment,"check_locks"),
              patch.object(deployment,"transition",return_value=dict(containers={})) as transition):
            def deploy(req):
                a = deployment.preview(db,req)
                return deployment.apply(db,dict(a,confirm="hv-web"))
            def edit(version,**values):
                return deploy(dict(project="hv-web",service="web",version=version,values=values))
            uid = deploy(request)["id"]
            initial = deployment.projects(db)["projects"][0]["origins"]["web"]
            self.assertEqual(initial["TZ"],dict(source="Profile",profile="child",profileId=child["id"],inherited=True,layer="Compose"))
            self.assertEqual(initial["LANG"]["source"],"Inputs (.env)")
            self.assertEqual(initial["LOG_LEVEL"]["source"],"Default")
            batch = dict(project="hv-web",service="web",version=uid,values=dict(TZ="Asia/Amman",LANG=None,mem_limit="512m"))
            for invalid in (["web"],["worker","worker"],["unknown"],"worker"):
                with self.assertRaisesRegex(ValueError,"other services"):
                    deployment.preview(db,dict(batch,environmentPeers=invalid))
            plan = deployment.preview(db,dict(batch,environmentPeers=["worker"]))["plan"]
            self.assertEqual(plan["after"]["worker"]["environment"],plan["after"]["web"]["environment"])
            self.assertEqual(plan["after"]["worker"]["mem_limit"],plan["before"]["worker"]["mem_limit"])
            self.assertEqual(plan["after"]["cache"],plan["before"]["cache"])
            self.assertEqual(plan["origins"]["cache"],initial)
            self.assertEqual(plan["origins"]["worker"]["TZ"]["source"],"Service settings")
            self.assertNotIn("LANG",plan["origins"]["worker"])
            environment.save_profile(db,dict(remove=child["id"]))
            uid = edit(uid,mem_limit="512m")["id"]
            self.assertEqual(deployment.projects(db)["projects"][0]["origins"]["web"],initial)
            edit(uid,TZ="Asia/Amman",LANG=None)
            edited = deployment.projects(db)["projects"][0]["origins"]["web"]
            self.assertEqual(edited["TZ"]["source"],"Service settings")
            self.assertNotIn("LANG",edited)
            uid = deploy(dict(restore="hv-web"))["id"]
            self.assertEqual(deployment.projects(db)["projects"][0]["origins"]["web"],initial)
            transition.side_effect = [ValueError(),dict(containers={})]
            self.assertEqual(edit(uid,TZ="Asia/Amman")["outcome"],"Rolled back")
            self.assertEqual(deployment.projects(db)["projects"][0]["origins"]["web"],initial)

    def test_only_stateless_services_and_approved_inputs_reach_compose(self):
        body = "name: hv-test\nservices:\n  web:\n    image: local/web:1\n    environment: {TZ: '${TZ}'}"
        with patch.object(deployment,"image_id",return_value="sha256:"+"b"*64):
            name,services = deployment.parse(body,"services: {web: {mem_limit: 128m}}","TZ=UTC")
            model = json.loads(deployment.model(name,"owner",services))
            web = model["services"]["web"]
            self.assertEqual((web["environment"],web["mem_limit"],web["cap_drop"]),({"TZ":"UTC"},"128m",["ALL"]))
            self.assertTrue(web["read_only"] and model["networks"]["default"]["internal"])
            _,limits = deployment.parse(body,"services: {web: {mem_limit: 640m, memswap_limit: 1g}}","TZ=UTC")
            self.assertEqual(limits["web"]["memswap_limit"],"1024m")
            update = dict(service="web",version=1,values={"mem_limit":"2g"})
            with self.assertRaises(ValueError):
                deployment.edit_service(limits,update,1)
            update["values"]["memswap_limit"] = None
            edited = deployment.edit_service(limits,update,1)["web"]
            self.assertEqual(edited["mem_limit"],"2048m")
            self.assertNotIn("memswap_limit",edited)
            listed = body.replace("{TZ: '${TZ}'}", "['TZ=${TZ}', LANG=C]")
            override = "services: {web: {environment: [LANG=C.UTF-8]}}"
            _,specs = deployment.parse(listed,override,"TZ=UTC")
            self.assertEqual(specs["web"]["environment"],{"TZ":"UTC","LANG":"C.UTF-8"})
            shared = body.replace("{TZ: '${TZ}'}","{TZ: UTC}")+"\n    env_file: [./.env]"
            _,specs = deployment.parse(shared,override,"TZ=Asia/Amman\nLANG=C\nS6_VERBOSITY=2")
            self.assertEqual(specs["web"]["environment"],{"TZ":"UTC","LANG":"C.UTF-8","S6_VERBOSITY":"2"})
            self.assertNotIn("env_file",specs["web"])
            for invalid in ("","TZ=UTC\nTOKEN=private","TZ=private","TZ=UTC\nTZ=UTC"):
                with self.assertRaises(ValueError):
                    deployment.parse(shared,inputs=invalid)
            default = body.replace("${TZ}","${TZ:-UTC}")
            for inputs,expected in (("","UTC"),("TZ=","UTC"),("TZ=Asia/Amman","Asia/Amman")):
                self.assertEqual(deployment.parse(default,inputs=inputs)[1]["web"]["environment"]["TZ"],expected)
            for invalid in ("${LANG:-UTC}","${TZ:-private}","${TZ-UTC}"):
                with self.assertRaises(ValueError):
                    deployment.parse(body.replace("${TZ}",invalid),inputs="TZ=")
            for invalid in ("TZ","TZ=UTC, TZ=UTC","TOKEN=private","TZ=$HOST","null","TZ: UTC"):
                with self.assertRaises(ValueError):
                    deployment.parse(body.replace("{TZ: '${TZ}'}", "["+invalid+"]"))
            for field in ("privileged: true","command: anything","volumes: [data:/data]",
                          "ports: ['0.0.0.0:8080:80']","ports: ['127.0.0.1:8080:80','127.0.0.1:8080:81']",
                          "env_file: ../.env","build: ."):
                with self.assertRaises(ValueError):
                    deployment.parse(body+"\n    "+field,inputs="TZ=UTC")
            with self.assertRaises(ValueError):
                deployment.parse(body,inputs="TZ=UTC\nTOKEN=private")

    def test_service_probe_only_fills_missing_health_checks_with_local_commands(self):
        test = ["CMD","curl","-q","-fsS","-o","/dev/null","--noproxy","*","http://127.0.0.1:8080/health"]
        service = dict(image="local/web:1",user="999:999",healthcheck=dict(test=test))
        def parse(**changes):
            return deployment.parse(json.dumps(dict(name="hv-test",services=dict(web=dict(service,**changes)))))
        uid = "sha256:"+"b"*64
        with patch.object(deployment,"cli",return_value=json.dumps([uid,None,None])) as inspect:
            name,specs = parse()
            model = json.loads(deployment.model(name,"owner",specs))["services"]["web"]
            self.assertEqual(model["healthcheck"],dict(test=test,interval="5s",timeout="3s",retries=3))
            self.assertEqual(model["user"],"999:999")
            deployment.validate_saved(name,specs)
            node = ["CMD","node","-e","require('http').get(process.argv[1],r=>process.exit(r.statusCode===200?0:1)).on('error',()=>process.exit(1))",
                    "http://127.0.0.1:5055/api/v1/status/appdata"]
            deployment.validate_saved(*parse(healthcheck=dict(test=node)))
            with self.assertRaises(ValueError):
                parse(healthcheck=dict(test=node[:3]+["process.exit(0)",node[-1]]))
            for invalid in (dict(user="0:0"),dict(healthcheck=None),dict(healthcheck=dict(test=test,disable=True)),
                            dict(healthcheck=dict(test=["CMD-SHELL","anything"])),
                            dict(healthcheck=dict(test=test[:-1]+["http://example.com:8080/health"]))):
                with self.assertRaises(ValueError):
                    parse(**invalid)
            inspect.return_value = json.dumps([uid,None,{"Test":["CMD","check"]}])
            with self.assertRaisesRegex(ValueError,"Keep the image"):
                parse()

    def test_managed_timing_edits_keep_probe_and_health_dependencies(self):
        command = ["CMD","redis-cli","-e","-h","127.0.0.1","ping"]
        cache = dict(image="redis:8",healthcheck={"test":command})
        worker = dict(image="local/web:1",depends_on={"cache":{"condition":"service_healthy"}})
        def parse():
            return deployment.parse(json.dumps(dict(name="hv-test",services=dict(cache=cache,worker=worker))))
        with patch.object(deployment,"image_id",return_value="sha256:"+"b"*64):
            name,specs = parse()
            self.assertEqual(specs["worker"]["depends_on"],["cache"])
            request = dict(service="cache",version=1,values={"interval":"60s","timeout":"5s","retries":4})
            after = deployment.edit_service(specs,request,1)
            deployment.validate_saved(name,after)
            actual = json.loads(deployment.model(name,"owner",after))["services"]["cache"]["healthcheck"]
            self.assertEqual(actual,dict(test=command,start_period="15s",**request["values"]))
            self.assertEqual(specs["cache"]["healthcheck"],{"test":command})
            for invalid in ({"interval":"1s"},{"timeout":"10s"},{"retries":True},{"test":[]},{"start_period":"0s"}):
                with self.assertRaises(ValueError):
                    deployment.edit_service(specs,dict(request,values=invalid),1)
            worker["depends_on"]["cache"]["condition"] = "service_started"
            with self.assertRaises(ValueError):
                parse()

    def test_postgres_init_binds_credential_revision_and_image_without_serializing_password(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        service = {"image":"postgres:19","user":"999:999","x-homelab-init":"postgres",
                   "volumes":["store:/var/lib/postgresql"],"healthcheck":{"test":["CMD","pg_isready","-h","127.0.0.1"]}}
        text = json.dumps(deployment.document("hv-test",{"db":service}))
        with (patch.object(deployment,"image_id",return_value=deployment.POSTGRES19) as image,
              patch.object(deployment,"hashes",return_value={"db":"hash"}),
              patch.object(deployment,"verify",return_value={"containers":{},"network":""}),
              patch.object(deployment,"check_locks"), patch.object(deployment,"check_storage"),
              patch.object(deployment,"postgres_credential",return_value=("first","private-test-input")) as credential):
            preview = deployment.preview(db,dict(text=text))
            credential.assert_called_once_with("HomelabVisualizer/hv-test/db/store")
            self.assertNotIn("private-test-input",json.dumps(preview))
            credential.return_value = ("changed","new-test-input")
            with self.assertRaisesRegex(ValueError,"credential changed"):
                deployment.apply(db,dict(preview,confirm="hv-test"))
            self.assertIsNone(control.latest(db,"deploy/hv-test"))
            image.return_value = "sha256:"+"b"*64
            with self.assertRaisesRegex(ValueError,"reviewed postgres"):
                deployment.preview(db,dict(text=text))

    def test_storage_is_explicit_private_and_bound_to_its_image(self):
        doc = dict(name="hv-test",services={"web":dict(image="local/web:1",volumes=["store:/data"])},
                   volumes={"store":{}})
        inspected = json.dumps(["sha256:"+"b"*64,{"/data":{}},{"Test":["CMD","check"]}])
        with patch.object(deployment,"cli",return_value=inspected):
            name,specs = deployment.parse(json.dumps(doc))
            self.assertEqual(json.loads(deployment.model(name,"owner",specs))["volumes"],
                             {"store":{"name":"hv-test_store","external":True}})
            with self.assertRaises(ValueError):
                deployment.image_id("local/web:1")
            for bad in ({"external":True},{"driver_opts":{"device":"/"}}):
                with self.assertRaises(ValueError):
                    deployment.parse(json.dumps(dict(doc,volumes={"store":bad})))
            doc["services"]["other"] = doc["services"]["web"]
            with self.assertRaises(ValueError):
                deployment.parse(json.dumps(doc))

    def test_upgrade_isolates_original_data_and_rejects_mixed_changes(self):
        old = dict(image="local/web:1",id="old",volumes=["store:/data"])
        new = dict(old,image="local/web:2",id="new")
        storage = {"store":dict(created="first",service="web",path="/data",image="old")}
        with self.assertRaises(deployment.IdentityConflict):
            deployment.migration({"web":old},{"web":new},{})
        with self.assertRaises(ValueError):
            deployment.migration({"web":old},{"web":dict(new,cpus=1)},storage)
        copy = deployment.migration({"web":old},{"web":new},storage)
        self.assertEqual((copy["source"],old["volumes"]),("store",["store:/data"]))
        self.assertNotIn(copy["dest"],storage)
        self.assertEqual(new["volumes"],[copy["dest"]+":/data"])
        self.assertFalse(deployment.migration({"web":new},{"web":old},storage))

    def test_upgrade_checks_every_receipt_before_rebinding_volumes(self):
        old = dict(image="local/web:1",id="old",volumes=["store:/data","prefs:/config"])
        new = dict(old,image="local/web:2",id="new")
        storage = {"store":dict(created="first",service="web",path="/data",image="old")}
        with self.assertRaises(deployment.IdentityConflict):
            deployment.migration({"web":old},{"web":new},storage)
        self.assertEqual(new["volumes"],old["volumes"])
        storage["prefs"] = dict(storage["store"],path="/config")
        copies = deployment.migration({"web":old},{"web":new},storage)["copies"]
        self.assertEqual({copies[k]:v for k,v in deployment.mounts({"web":new}).items()},
                         deployment.mounts({"web":old}))
        self.assertTrue(storage.keys().isdisjoint(copies))
        self.assertFalse(deployment.migration({"web":new},{"web":old},storage))

    def test_storage_rejects_preexisting_replaced_and_shared_volumes(self):
        item = dict(binding="pin",service="web")
        plan = dict(name="hv-test",owner="owner",storage={"store":item},volumeActions={"store":"Create"})
        with patch.object(deployment,"cli",return_value="hv-test_store") as run:
            with self.assertRaises(deployment.IdentityConflict):
                deployment.check_storage(plan,{},create=True)
            self.assertEqual(run.call_count,1)
        item["created"] = "first"
        labels = {deployment.OWNER:"owner",deployment.OWNER+".binding":"pin"}
        for created,users in (("second",""),("first","unrelated")):
            with patch.object(deployment,"cli",side_effect=[json.dumps(["local",None,created,labels]),users]):
                with self.assertRaises(deployment.IdentityConflict):
                    deployment.check_storage(plan,{"web":"original"})

    def test_stack_waits_for_the_longest_chain_and_stops_dependents_first(self):
        services = dict(db={},cache=dict(healthcheck=dict(start_period="45s")),
                        api=dict(depends_on=["db","cache"]),worker=dict(depends_on=["api"]))
        self.assertEqual(deployment.stack_schedule(services),([["cache","db"],["api"],["worker"]],103))
        with self.assertRaisesRegex(ValueError,"cycle"):
            deployment.stack_schedule(dict(services,db=dict(depends_on=["worker"])))
        ids = {key:key+"-id" for key in services}
        plan = dict(name="hv-test",owner="owner",live=dict(containers=ids,network="net"),volumeActions={},
                    before=services,after={},oldHashes={},newHashes={})
        with (patch.object(deployment,"current",return_value=([],ids,"net")),
              patch.object(deployment,"cli") as cli,patch.object(deployment,"verify",return_value=dict(containers={}))):
            deployment.transition(plan)
            stops = [c.args[2:] for c in cli.call_args_list if c.args[:2]==("container","stop")]
            self.assertEqual(stops,[("--timeout","-1","worker-id"),("--timeout","-1","api-id"),
                                    ("--timeout","-1","cache-id","db-id")])

    def test_port_taken_after_preview_stops_before_compose_up(self):
        with deployment.socket.socket() as listener:
            listener.bind(("127.0.0.1",0))
            listener.listen()
            port = listener.getsockname()[1]
            service = dict(id="image",ports=[f"127.0.0.1:{port}:80"])
            plan = dict(name="hv-test",owner="owner",live=dict(containers={},network=None),volumeActions={},
                        before={},after={"web":service},oldHashes={},newHashes={"web":"hash"})
            with (patch.object(deployment,"current",return_value=([],{},None)),
                  patch.object(deployment,"hashes",return_value=plan["newHashes"]),patch.object(deployment,"compose") as run):
                with self.assertRaisesRegex(deployment.PortConflict,str(port)):
                    deployment.transition(plan)
                run.assert_not_called()
            deployment.check_ports(dict(plan,before=plan["after"]))

    def test_replaced_container_blocks_service_removal_after_compose_up(self):
        live = dict(containers={"web":"a","worker":"b"},network="net")
        plan = dict(name="hv-test",owner="owner",live=live,volumeActions={},before={"web":{},"worker":{}},
                    after={"web":{"id":"image"}},oldHashes={},newHashes={"web":"hash"})
        observations = [([],live["containers"],"net"),([],{"web":"a","worker":"changed"},"net")]
        with patch.object(deployment,"current",side_effect=observations), patch.object(deployment,"cli",return_value="web hash") as cli:
            with self.assertRaises(deployment.IdentityConflict):
                deployment.transition(plan)
            self.assertEqual([call.args[0] for call in cli.call_args_list],["compose","compose"])

    def test_recover_removed_stack_rechecks_network_and_preserves_interrupted_receipt(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        prior = dict(name="hv-test",target="deploy/hv-test",expires=0,owner="owner",volumeActions={},
                     before={"cache":{}},after={},oldHashes={"cache":"old"},newHashes={},
                     live=dict(network="old",containers={"cache":"id"}))
        db.execute("INSERT INTO control_changes(target,plan,outcome) VALUES(?,?,'Recovery required')",
                   (prior["target"],json.dumps(prior)))
        db.commit()
        request = dict(recover="hv-test",version=1)
        with patch.object(deployment,"current",return_value=([],{},"")) as current, patch.object(
                deployment,"check_locks"), patch.object(deployment,"transition") as transition:
            approval = dict(deployment.preview(db,request),confirm="hv-test")
            current.return_value = ([],{},"old")
            with self.assertRaises(ValueError):
                deployment.apply(db,approval)
            current.return_value = ([],{},"")
            self.assertEqual(deployment.apply(db,approval)["outcome"],"Verified")
            with self.assertRaises(ValueError):
                deployment.apply(db,approval)
            transition.assert_not_called()
        self.assertEqual(db.execute("SELECT outcome FROM control_changes ORDER BY id").fetchall(),
                         [("Recovery required",),("Verified",)])

    def test_compose_import_preserves_isolation_and_cannot_replace_a_saved_project(self):
        source = dict(version="3.8",services={"cache":dict(image="redis:8",
            deploy={"resources":{"limits":{"memory":"1G","cpus":"0.75"}}},
            ports=[{"published":"16381","target":6379},"16382:6379/tcp"],
            volumes=[dict(type="volume",source="data",target="/data")])},volumes={"data":{}})
        text = json.dumps(source)
        with patch.object(deployment,"image_id",return_value="local"):
            name,specs = deployment.parse(text)
            patch_ports = '{"services":{"cache":{"ports":["16383:6379"]}}}'
            with self.assertRaisesRegex(ValueError,"only one layer"):
                deployment.parse(text,patch_ports)
            base = json.loads(text)
            del base["services"]["cache"]["ports"]
            self.assertEqual(deployment.parse(json.dumps(base),patch_ports)[1]["cache"]["ports"],["127.0.0.1:16383:6379"])
            self.assertEqual(name,"hv-cache")
            self.assertEqual((specs["cache"]["mem_limit"],specs["cache"]["cpus"]),("1024m",0.75))
            with self.assertRaisesRegex(ValueError,"Only deploy"):
                deployment.parse(text,'{"services":{"cache":{"deploy":{"replicas":2}}}}')
            self.assertEqual(specs["cache"]["ports"],["127.0.0.1:16381:6379","127.0.0.1:16382:6379"])
            self.assertEqual(specs["cache"]["volumes"],["data:/data"])
            with patch.object(deployment,"state",return_value=(2,specs,{})):
                with self.assertRaisesRegex(ValueError,"cannot replace"):
                    deployment.preview(None,dict(text=text))
            source["services"]["cache"]["ports"][0]["host_ip"]="0.0.0.0"
            with self.assertRaises(ValueError):
                deployment.parse(json.dumps(source))

    def test_deployment_requires_project_confirmation_and_rejects_altered_plans(self):
        plan = dict(name="hv-test",after={})
        approval = dict(plan=plan,fingerprint=settings.sign({"deploy":plan}))
        with self.assertRaises(ValueError):
            deployment.apply(None,approval)
        plan["name"] = "hv-other"
        with self.assertRaises(ValueError):
            deployment.apply(None,dict(approval,confirm="hv-other"))


class ComposeOverrides(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        control.initialize(self.db)
        settings.initialize_settings(self.db)
        self.row = ["id","/web","image","tag","running",None,"stack","web",None,{}, {},[],
                    ["TZ","TOKEN",None],0,None,"D:/Docker/Compose/stack/compose.yaml",[],False,["TZ=UTC",None]]
        self.docker = lambda: [self.row]
        self.policy = dict(digest="version1",baseline="Matched",targets={
            "web":dict(project="stack",service="web",mode="ManualRegistry",excluded=False)})
        self.enterContext(patch("maintenance.policy",return_value=self.policy))
        self.read = self.enterContext(patch.object(compose,"read_config",return_value=("private","hash")))
        self.run = self.enterContext(patch.object(compose.subprocess,"run"))
        self.run.return_value.stdout = '{"services":{"web":{"environment":{"TZ":"Asia/Amman"}}}}'
        self.target = "compose/stack/web"
        source = compose.bindings(self.docker())[self.target]["source"]
        self.draft = dict(target=self.target,source=source,version=0,values={"TZ":"Asia/Amman"})

    def test_log_level_requires_known_service_and_image(self):
        self.row[12] = ["LOG_LEVEL"]
        self.row[18] = ["LOG_LEVEL=warn"]
        self.assertEqual(compose.container_preferences(self.row),{})
        self.row[1],self.row[3] = "/seerr","ghcr.io/seerr-team/seerr:latest"
        self.row[6:8] = ["homelab-media","seerr"]
        self.assertEqual(compose.container_preferences(self.row),{"LOG_LEVEL":"warn"})
        self.row[3] = "other:latest"
        self.assertEqual(compose.container_preferences(self.row),{})

    def test_wud_request_limits_require_the_reviewed_image_and_service(self):
        from environment import WUD_IMAGE
        key = "WUD_REGISTRY_HUB_PUBLIC_CONCURRENCY"
        self.row[1:4] = ["/wud",WUD_IMAGE,"local/wud-managed:v15"]
        self.row[6:8] = ["wud","wud"]
        self.row[12] = [key,"WUD_TRIGGER_COMMAND_MANAGEDUPDATE_AUTO",None]
        self.row[18] = [key+"=1","WUD_TRIGGER_COMMAND_MANAGEDUPDATE_AUTO=true",None]
        self.assertEqual(compose.container_preferences(self.row),{key:"1"})
        for index in (1,2,6,7):
            other = self.row.copy()
            other[index] = "different"
            self.assertEqual(compose.container_preferences(other),{})
        self.row[12].append(key)
        self.assertEqual(compose.container_preferences(self.row),{})

    def test_photo_options_require_the_service_and_unambiguous_worker_key(self):
        self.row[12][:0] = ["PHOTOPRISM_WORKERS","PHOTOPRISM_LOG_LEVEL"]
        self.row[18][:0] = ["PHOTOPRISM_WORKERS=2","PHOTOPRISM_LOG_LEVEL=info"]
        self.assertEqual(compose.container_preferences(self.row),{"TZ":"UTC"})
        self.row[1],self.row[3],self.row[7] = "/photoprism","photoprism/photoprism:latest","photoprism"
        self.assertEqual(compose.container_preferences(self.row)["PHOTOPRISM_WORKERS"],"2")
        self.row[12].append("PHOTOPRISM_INDEX_WORKERS")
        self.row[18].append("PHOTOPRISM_INDEX_WORKERS=3")
        self.assertEqual(compose.container_preferences(self.row),{"TZ":"UTC","PHOTOPRISM_LOG_LEVEL":"info"})

    def test_photo_config_separates_configured_values_from_docker(self):
        self.row[0],self.row[5] = "a"*64,"healthy"
        self.row[11] = [dict(Destination="/photoprism/storage",Type="bind",Source="D:/Docker/Volumes/photoprism")]
        item = dict(observed={"PHOTOPRISM_WORKERS":"2","PHOTOPRISM_LOG_LEVEL":"info","TZ":"UTC"})
        model = {"checks":{"Local image ID":False}}
        self.assertEqual(compose.photo_config(self.row,item,model)["status"],"Unavailable")
        self.run.assert_not_called()
        model["checks"]["Local image ID"] = True
        self.run.return_value.stdout = "index-workers\t3 (configured)\nlog-level\tinfo\ndebug\tfalse\ntrace\tfalse\n"
        report = compose.photo_config(self.row,item,model)
        self.assertEqual(report["differences"],["PHOTOPRISM_WORKERS"])
        self.assertEqual(report["values"]["PHOTOPRISM_WORKERS"],"3")
        item["observed"].update(PHOTOPRISM_INDEX_SCHEDULE="@every 15m",PHOTOPRISM_THUMB_SIZE="1920",
                                PHOTOPRISM_THUMB_SIZE_UNCACHED="7680",PHOTOPRISM_AUTO_INDEX="300",
                                PHOTOPRISM_THUMB_UNCACHED="true",PHOTOPRISM_RAW_PRESETS="false")
        self.run.return_value.stdout = ("index-workers\t2 (configured)\nlog-level\tprivate\ndebug\ttrue\ntrace\tfalse\n"
                                        "index-schedule\t@every 15m\nthumb-size\t2560\nthumb-size-uncached\t3840\n"
                                        "auto-index\t300\nthumb-uncached\ttrue\nraw-presets\tfalse\n")
        report = compose.photo_config(self.row,item,model)
        self.assertEqual(report["differences"],["PHOTOPRISM_THUMB_SIZE","PHOTOPRISM_THUMB_SIZE_UNCACHED"])
        self.assertEqual(report["values"]["PHOTOPRISM_INDEX_SCHEDULE"],"@every 15m")
        self.assertEqual(report["unknown"],["PHOTOPRISM_LOG_LEVEL"])
        self.run.return_value.stdout = "index-workers\t2 (configured)\nindex-schedule\tprivate\n"
        report = compose.photo_config(self.row,item,model)
        self.assertEqual(report["status"],"Partial")
        self.assertNotIn("private",str(report))
        self.run.side_effect = OSError("private")
        self.assertEqual(compose.photo_config(self.row,item,model)["status"],"Unavailable")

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

    def test_tracking_is_independent_of_drafts_and_rechecks_the_container(self):
        def service():
            return compose.registry(self.db,self.docker())[self.target]
        def preview(action="adopt"):
            item = service()
            return compose.preview(self.db,dict(target=self.target,action=action,source=item.get("source"),
                                                trackingVersion=item.get("trackingVersion",0)),self.docker)
        adopt = preview()
        self.assertEqual(adopt["plan"]["after"],{"TZ":"UTC"})
        self.assertNotIn("TOKEN",str(adopt))
        self.row[0] = "new"
        with self.assertRaisesRegex(ValueError,"Stale"):
            compose.apply(self.db,adopt,self.docker)
        self.row[0] = "id"
        pending = compose.preview(self.db,self.draft,self.docker)
        compose.apply(self.db,adopt,self.docker)
        with self.assertRaisesRegex(ValueError,"Stale Compose baseline"):
            compose.apply(self.db,pending,self.docker)
        self.assertEqual(service()["trackingStatus"],"Matches")
        with self.assertRaisesRegex(ValueError,"Stale"):
            compose.apply(self.db,adopt,self.docker)
        compose.apply(self.db,compose.preview(self.db,self.draft,self.docker),self.docker)
        self.assertEqual(service()["tracked"],{"TZ":"UTC"})
        self.assertEqual(service()["desired"],self.draft["values"])
        self.row[0] = "new"
        self.assertEqual(service()["trackingStatus"],"Replaced")
        self.row[18] = ["TZ=Etc/UTC",None]
        self.assertEqual(service()["trackingStatus"],"Drift")
        updated = preview()
        self.assertTrue(updated["plan"]["tracking"]["sourceChanged"])
        compose.apply(self.db,updated,self.docker)
        receipt = control.receipts(self.db,target="environment/stack/web")[0]
        self.assertEqual(receipt["tracking"],updated["plan"]["tracking"])
        self.assertEqual(service()["tracked"],{"TZ":"Etc/UTC"})
        self.row[4] = "stopped"
        self.assertEqual(service()["trackingStatus"],"Unavailable")
        with self.assertRaisesRegex(ValueError,"No supported"):
            preview()
        compose.apply(self.db,preview("external"),self.docker)
        self.assertNotIn("tracked",service())
        self.assertEqual(service()["desired"],self.draft["values"])

    def test_pinned_ollama_images_need_a_matching_repository(self):
        import subprocess
        image = "sha256:"+"a"*64
        self.run.reset_mock()
        self.assertTrue(compose.ollama_image(image,"ollama/ollama:latest@"+image))
        self.assertFalse(compose.ollama_image(image,"other/ollama:latest@"+image))
        self.assertFalse(compose.ollama_image(image,"sha256:"+"b"*64))
        self.run.assert_not_called()
        self.run.return_value = subprocess.CompletedProcess([],0,json.dumps(["ollama/ollama@"+image]))
        self.assertTrue(compose.ollama_image(image,image))
        self.assertEqual(self.run.call_args.args[0][-1],image)
        self.assertTrue(self.run.call_args.kwargs["creationflags"])
        for data in ("null","invalid",json.dumps(["other/ollama@"+image])):
            self.run.return_value = subprocess.CompletedProcess([],0,data)
            self.assertFalse(compose.ollama_image(image,image))
        self.run.side_effect = subprocess.TimeoutExpired("inspect",5)
        self.assertFalse(compose.ollama_image(image,image))

    def test_ollama_map_and_creation_tracking_stay_separate_from_compose_drafts(self):
        key = "OLLAMA_KEEP_ALIVE"
        target = "ollama/ollama-cpu"
        self.row[1],self.row[3] = "/ollama-cpu","ollama/ollama:latest"
        self.row[6:8] = ["ollama-dynamic-router","ollama-cpu"]
        self.row[12],self.row[18] = [key,"TOKEN"],[key+"=10m","TOKEN=private"]
        self.row[15] = "C:/outside/health.yaml"
        base = compose.ROOTS[0]/self.row[6]
        path = base/"compose.yaml"
        entry = dict(Services=[self.row[7]],Directory=str(base),Files=[str(path)])
        self.enterContext(patch.object(compose,"deployment_map",return_value={self.row[6]:entry}))
        self.read.return_value = ('{"services":{"ollama-cpu":{"environment":{"OLLAMA_KEEP_ALIVE":"5m","TOKEN":"private"}}}}',"stamp")
        def read():
            return compose.ollama_settings(self.db,self.docker())[target]
        def preview():
            return compose.preview(self.db,dict(target=target,source=read()["source"],action="adopt",trackingVersion=0),self.docker)
        self.read.reset_mock()
        service = read()
        self.read.assert_called_once_with(path)
        self.assertEqual(service["fileChain"],"Different paths")
        self.assertEqual(service["mapped"],{key:"5m"})
        self.assertEqual(service["observed"],{key:"10m"})
        self.assertEqual(set(service["overrideChoices"]),{key})
        for values in ({"TOKEN":"other"},{key:"unsupported"}):
            with self.assertRaises(ValueError):
                compose.runner_override(self.db,dict(target=target,source=service["source"],values=values),self.docker)
        with self.assertRaises(ValueError):
            compose.runner_override(self.db,dict(target=target,source="stale",values={key:"1m"}),self.docker)
        approval = preview()
        self.assertNotIn("private",json.dumps([service,approval]))
        self.assertNotIn(key,compose.PREFERENCES)
        self.assertFalse(compose.bindings(self.docker()))
        self.row[12].append(key)
        self.assertEqual(read()["observed"][key],"Masked")
        with self.assertRaises(ValueError):
            preview()
        with self.assertRaises(ValueError):
            compose.apply(self.db,approval,self.docker)
        self.row[12].pop()
        compose.apply(self.db,approval,self.docker)
        with self.assertRaises(ValueError):
            compose.apply(self.db,approval,self.docker)
        self.row[0] = "replacement"
        self.assertEqual(read()["trackingStatus"],"Replaced")
        self.row[18] = [key+"=15m"]
        self.assertEqual(read()["trackingStatus"],"Drift")
        self.read.return_value = ('{"services":{"ollama-cpu":{"environment":{"OLLAMA_KEEP_ALIVE":"private"}}}}',"stamp")
        self.assertEqual(read()["mapped"][key],"Masked")
        self.assertNotIn("private",json.dumps(control.receipts(self.db)))
        self.row[12].extend(["CUDA_VISIBLE_DEVICES","NVIDIA_VISIBLE_DEVICES"])
        self.row[18].extend(["CUDA_VISIBLE_DEVICES=-1","NVIDIA_VISIBLE_DEVICES=private"])
        masks = read()
        self.assertEqual(masks["observed"]["CUDA_VISIBLE_DEVICES"],"-1")
        self.assertEqual(masks["observed"]["NVIDIA_VISIBLE_DEVICES"],"Masked")
        self.assertFalse(masks["canTrack"])
        self.assertNotIn("private",json.dumps(masks))
        self.run.assert_not_called()

    def test_batch_is_atomic_and_can_be_reversed(self):
        other = self.row.copy()
        other[0],other[1],other[7] = "worker-id","/worker","worker"
        docker = lambda: [self.row,other]
        target = "compose/stack/worker"
        second = dict(self.draft,target=target,source=compose.bindings(docker())[target]["source"])
        self.run.side_effect = lambda *args,**kw: SimpleNamespace(stdout=kw["input"])
        with self.assertRaisesRegex(ValueError,"distinct"):
            compose.preview(self.db,dict(changes=[second,second]),docker)
        approval = compose.preview(self.db,dict(changes=[self.draft,second]),docker)
        other[2] = "updated-image"
        with self.assertRaisesRegex(ValueError,"Stale"):
            compose.apply(self.db,approval,docker)
        self.assertEqual(control.receipts(self.db),[])
        other[2] = "image"
        result = compose.apply(self.db,approval,docker)
        self.assertEqual([r["fingerprint"] for r in control.receipts(self.db)],[approval["fingerprint"]]*2)
        request = dict(id=result["receipts"][1]["id"],fingerprint=approval["fingerprint"])
        other[2] = "changed"
        with self.assertRaises(ValueError):
            restore_preview(self.db,request,docker)
        other[2] = "image"
        undo = restore_preview(self.db,request,docker)
        self.assertEqual(len(undo["plan"]["changes"]),2)
        compose.apply(self.db,undo,docker)
        with self.assertRaises(ValueError):
            restore_preview(self.db,request,docker)
        self.assertTrue(all(not row["desired"] for row in compose.registry(self.db,docker()).values()))
        with self.assertRaisesRegex(ValueError,"Stale"):
            compose.apply(self.db,approval,docker)

    def test_staging_rechecks_coordinator_policy(self):
        request = compose.preview(self.db,self.draft,self.docker)
        self.assertEqual(request["plan"]["policy"],"ManualRegistry")
        self.policy["targets"]["web"]["project"] = "other"
        self.policy["digest"] = "version2"
        with self.assertRaisesRegex(ValueError,"Stale"):
            compose.apply(self.db,request,self.docker)
        self.assertIn("mismatch",compose.bindings(self.docker())[self.target]["policy"])
        self.assertIsNone(control.latest(self.db,self.target))

    def test_network_aliases_compare_configured_names_on_each_network(self):
        spec = dict(container_name="app",networks={"a":dict(aliases=["api"]),"b":None})
        model = dict(services={"web":spec},networks={"a":{"name":"first"},"b":{"name":"second"}})
        self.row[9] = {"first":dict(Aliases=["app","web","WEB"],DNSNames=["api"]),
                       "second":dict(Aliases=["app","web","api"])}
        self.assertEqual(compose.alias_changes(self.row,model),[
            dict(network="first",alias="api",side="Map only"),dict(network="second",alias="api",side="Docker only")])
        self.row[9]["first"]["Aliases"].append("API")
        self.row[9]["second"]["Aliases"].remove("api")
        self.assertEqual(compose.alias_changes(self.row,model),[])
        self.row[9]["second"]["Aliases"] = None
        self.assertIsNone(compose.alias_changes(self.row,model))

    def test_recovery_requires_a_matching_receipt_runtime_and_artifacts(self):
        item = dict(uid="container:id",policy="ManualRegistry")
        receipt = dict(item,receipt="Healthy",runtime="Matches receipt",recovery="Previous image matched",archive="Checksum matched")
        last = dict(rows=[receipt],attempts=1)
        self.assertEqual(compose.recovery_evidence(last,item)[0],"Checked")
        receipt.update(name="open-webui",database="Unverified")
        self.assertEqual(compose.recovery_evidence(last,item)[0],"Unverified")
        receipt["database"]="Quick check passed"
        self.assertEqual(compose.recovery_evidence(last,item)[0],"Unverified")
        receipt["database"]="In-memory restore passed"
        self.assertEqual(compose.recovery_evidence(last,item)[0],"Checked")
        receipt["runtime"]="Different image"
        self.assertEqual(compose.recovery_evidence(last,item)[0],"Mismatch")
        receipt["uid"]="container:previous"
        self.assertEqual(compose.recovery_evidence(last,item),("Unknown",{}))

    def test_alias_export_requires_an_exact_merge_with_no_sibling_collision(self):
        spec = dict(container_name="web",networks={"app":None},environment={"TOKEN":"private"})
        model = dict(services={"web":spec,"worker":dict(networks={"app":None})},networks={"app":{"name":"shared"}})
        self.row[9] = {"shared":dict(Aliases=["web","old-name"])}
        changes = compose.alias_changes(self.row,model)
        def export():
            return compose.alias_draft(self.row,model,[],changes)
        merged = json.loads(json.dumps(model))
        merged["services"]["web"]["networks"]["app"] = dict(aliases=["old-name"])
        with patch("compose.project_config",return_value=merged):
            self.assertEqual(json.loads(export()),{"services":{"web":{"networks":{"app":{"aliases":["old-name"]}}}}})
            merged["services"]["worker"]["image"] = "different"
            self.assertIsNone(export())
        model["services"]["worker"]["networks"]["app"] = dict(aliases=["OLD-NAME"])
        self.assertIsNone(export())
        self.run.assert_not_called()

    def test_kuma_history_uses_only_reviewed_networks_and_limit_resets(self):
        first = compose.REVIEW_PROJECTS["local-monitoring"]
        paths = [first,first.with_name("compose.security.yaml")]
        stamp = "a"*64
        prior = dict(networks=["monitoring","whispersubs-worker"])
        limits = dict(environment={"TOKEN":"private"},ports=[])
        self.read.side_effect = lambda p:(json.dumps({"services":{"uptime-kuma":prior if p.suffix==".bak-20261123-183705" else limits}}),"hash")
        with patch.object(compose,"project_config",return_value={"uptime-kuma":stamp}) as render:
            self.assertEqual(compose.kuma_history(paths,stamp)["fields"],["mem_limit","memswap_limit","networks"])
            self.assertNotIn("private",str(render.call_args))
            self.assertTrue(render.call_args.kwargs["hashes"])
            prior["networks"].append("other")
            self.assertIsNone(compose.kuma_history(paths,stamp))
            self.assertEqual(render.call_count,1)

    def test_kuma_network_save_only_removes_the_service_attachment(self):
        text = "    networks:\n      - monitoring\n      - whispersubs-worker\n      - rustdesk_default\nnetworks:\n  whispersubs-worker:\n    external: true\n"
        saved = deployment.kuma_network_edit(text,False)
        self.assertEqual(saved,text.replace("      - whispersubs-worker\n",""))
        self.assertEqual(deployment.kuma_network_edit(saved,True),text)
        with self.assertRaises(ValueError):
            deployment.kuma_network_edit(text+text,False)

    def test_historical_hash_uses_only_bounded_fields(self):
        stage = compose.Path("stage-20261123-155616")
        spec = dict(container_name="web",networks={"app":{"aliases":["web"]}},mem_limit=1024)
        prior = dict(container_name="old",networks={"app":{"aliases":["old"]}},environment={"TOKEN":"private"})
        self.read.return_value = (json.dumps({"services":{"web":prior}}),"digest")
        stamp = "a"*64
        with patch.object(compose.Path,"glob",return_value=[stage]), patch.object(
                compose,"project_config",side_effect=[{},{"web":stamp}]) as render:
            match = compose.historical_match("stack",[compose.Path("current.json")],"web",spec,stamp)
            self.assertEqual(match["fields"],["mem_limit","container_name","networks"])
            self.assertNotIn("private",str(render.call_args_list))
            self.assertTrue(all(call.kwargs["hashes"] for call in render.call_args_list))
            prior["networks"]["app"]["aliases"] = ["${UNSAFE}"]
            self.read.return_value = (json.dumps({"services":{"web":prior}}),"digest")
            render.side_effect = [{}]
            self.assertIsNone(compose.historical_match("stack",[compose.Path("current.json")],"web",spec,stamp))

    def test_proxy_creation_check_uses_only_earlier_limits_from_the_backup(self):
        root = compose.ROOTS[0]/"nginx-proxy-manager"
        paths = [root/"compose.yaml",root/"compose.security.yaml",root/"compose.health.yaml"]
        self.read.return_value = ("services:\n  nginx-proxy-manager:\n    command: private\n","digest")
        spec = dict(mem_limit="512m",memswap_limit="1024m")
        stamp = "b"*64
        with patch.object(compose,"project_config",return_value={"nginx-proxy-manager":stamp}) as render:
            match = compose.historical_match("local-proxy",paths,"nginx-proxy-manager",spec,stamp)
        self.assertEqual(match["fields"],["mem_limit","memswap_limit"])
        self.assertEqual(render.call_args.args[1],paths)
        self.assertNotIn("private",str(render.call_args))

    def test_cpu_rename_review_limits_overlay_to_identity(self):
        project,service = "ollama-dynamic-router","ollama-cpu"
        folder = compose.Path("ollama-cpu-20261123-210417")
        stamp = "a"*64
        self.read.return_value = ("services:\n  ollama-cpu:\n    container_name: local-ollama-cpu\n"
                                  "    networks: [app]\n    command: private\n    mem_limit: 4G","digest")
        spec = dict(container_name=service,networks={"app":{"aliases":[service]}})
        with patch.object(compose.Path,"glob",return_value=[folder]), patch.object(
                compose,"project_config",return_value={service:stamp}) as render:
            match = compose.historical_match(project,[compose.REVIEW_PROJECTS[project]],service,spec,stamp)
        self.assertEqual(match["fields"],["container_name","networks"])
        self.assertEqual(match["snapshot"],folder.name)
        self.assertNotIn("private",str(render.call_args))
        self.assertNotIn("mem_limit",str(render.call_args))

    def test_yaml_review_keeps_interpolation_unresolved_and_checks_inherited_values(self):
        project = "local-webui"
        path = compose.ROOTS[0]/"open-webui"/"compose.yaml"
        self.read.return_value = ("services:\n  web:\n    image: tag\n    environment:\n      TOKEN: ${PRIVATE}\n","hash")
        self.row[6] = project
        image = self.row[2] = "sha256:"+"a"*64
        self.row[10] = {"80/tcp":[dict(HostIp="127.0.0.1",HostPort="8080")]}
        self.row.extend(["stamp",2**30,2**31,"no"])
        item = dict(owner=dict(files=[str(path)]),observed=dict(TZ="UTC"))
        spec = dict(image="tag",container_name="web",mem_limit="1g",ports=[dict(target=80,published="8080",protocol="tcp")])
        spec["healthcheck"] = dict(interval="1m30s",timeout="5s",start_period="60s",retries=3)
        self.row.extend([None]*10+[[90000000000,5000000000,None,4]])
        def config(env):
            return SimpleNamespace(stdout=json.dumps(dict(name=project,services=dict(web=dict(spec,environment=env)))),stderr="")
        self.run.side_effect = [config({"TOKEN":"${PRIVATE}"}),SimpleNamespace(returncode=0,stdout=image),
                                config(["TOKEN=${PRIVATE}","TZ=Asia/Amman"])]
        with patch.object(compose,"image_defaults",return_value={image:{"TZ":"UTC","TOKEN":"Masked"}}):
            result = compose.compare_project(self.row,item,dict(TZ="Asia/Amman"))
        self.assertEqual(result["inherited"],{"TZ":"UTC"})
        self.assertEqual(result["changed"],["TZ"])
        self.assertTrue(result["checks"]["Supported values"])
        self.assertEqual(result["portChanges"],{"80/tcp":"Map omits address"})
        self.assertIs(result["checks"]["Probe interval"],True)
        self.assertIsNone(result["checks"]["Probe start period"])
        self.assertIs(result["checks"]["Probe retries"],False)
        self.assertIn("Docker reports 2048 MiB for RAM and swap combined",result["reason"])
        for key in ("Compose hash","Published ports","Memory limits"):
            self.assertIsNone(result["checks"][key])
        self.assertNotIn("PRIVATE",json.dumps(result))
        for call in self.run.call_args_list[::2]:
            self.assertIn("--no-interpolate",call.args[0])
            self.assertIn("--no-env-resolution",call.args[0])

    def test_implicit_swap_needs_matching_hash_and_docker_default(self):
        self.row[6] = "whispersubs-worker"
        self.row.extend(["a"*64,2**31,2**32,"no"])
        path = compose.ROOTS[0]/self.row[6]/"compose.yaml"
        item = dict(owner=dict(files=[str(path)]),observed={})
        spec = dict(image="tag",container_name="web",mem_limit="2g",environment={"TZ":"UTC","TOKEN":"masked"})
        base = dict(services=dict(web=spec))
        def review():
            return compose.compare_project(self.row,item,{},cache={(path,):(base,{"web":"a"*64},0)})
        result = review()
        self.assertIs(result["checks"]["Memory limits"],True)
        self.assertIn("4096 MiB",result["memoryDefault"])
        self.row[19] = "b"*64
        self.assertIsNone(review()["checks"]["Memory limits"])
        self.row[19],self.row[21] = "a"*64,2**33
        self.assertIsNone(review()["checks"]["Memory limits"])

    def test_webui_project_input_is_only_used_for_a_bounded_hash_check(self):
        path = compose.ROOTS[0]/"open-webui"/"compose.yaml"
        def check(**kwargs):
            return compose.project_config("local-webui",[path],webui_input=True,**kwargs)
        self.enterContext(patch.dict(compose.os.environ))
        compose.os.environ.pop("WEBUI_SECRET_KEY",None)
        line = "WEBUI_SECRET_KEY=example-value\n"
        self.read.return_value = (line,"stamp")
        with self.assertRaises(ValueError):
            check()
        with self.assertRaises(ValueError):
            check(hashes=True,overlay={"services":{}})
        with patch.dict(compose.os.environ,WEBUI_SECRET_KEY="other"), self.assertRaises(ValueError):
            check(hashes=True)
        self.read.return_value = (line+"COMPOSE_FILE=other\n","stamp")
        with self.assertRaises(ValueError):
            check(hashes=True)
        self.run.assert_not_called()
        self.read.return_value = (line,"stamp")
        self.run.return_value = SimpleNamespace(stdout="open-webui "+"a"*64+"\n",stderr="")
        self.assertEqual(check(hashes=True),{"open-webui":"a"*64})
        args = self.run.call_args.args[0]
        self.assertEqual(args[-2:],["--hash","open-webui"])
        self.assertEqual(args[args.index("--env-file")+1],str(path.parent/".env"))
        self.assertNotIn("example-value"," ".join(args))
        self.assertNotIn("WEBUI_SECRET_KEY",self.run.call_args.kwargs["env"])
        self.read.side_effect = [(line,"stamp"),(line,"changed")]
        with self.assertRaises(ValueError):
            check(hashes=True)

    def test_yaml_review_rejects_ambiguous_layers_before_compose(self):
        path = compose.ROOTS[0]/"open-webui"/"compose.yaml"
        for fields in ("image: first\n    image: second","env_file: .env","extends: other","ports: !override []",
                       "image: &name tag","environment:\n      TZ: ${UNSUPPORTED:-UTC}"):
            self.read.return_value = ("services:\n  web:\n    "+fields,"hash")
            with self.assertRaises(ValueError):
                compose.read_project("local-webui",[path])
        self.run.assert_not_called()

    def test_source_layers_compare_positions_without_opening_label_paths(self):
        base = compose.ROOTS[0]/"stack"
        first = base/"compose.yaml"
        override = base/"current"/"web.yaml"
        owner = dict(Project="stack",Services=["web"],Directory=str(base),Files=[str(first),str(override)])
        self.row[15] = ",".join(map(str,[first,base/"old"/"web.yaml",base/"last.yaml"]))
        def compare():
            self.read.reset_mock()
            self.read.return_value = (json.dumps([owner]),"digest")
            result = compose.source_layers(self.docker())[0]
            self.read.assert_called_once_with(compose.MAP)
            self.assertNotIn("Compose",json.dumps(result))
            return result
        layers = compare()["layers"]
        self.assertEqual([r["status"] for r in layers],["Same path","Different","Docker only"])
        self.assertNotEqual(layers[1]["mapped"]["fileId"],layers[1]["docker"]["fileId"])
        self.row[15] = str(first)
        self.assertEqual(compare()["layers"][1]["status"],"Map only")
        owner["Files"] = [str(first),str(base/".."/"unexpected.yaml")]
        self.assertEqual(compare()["layers"],[])
        owner["Services"] = ["other"]
        self.assertEqual(compare()["status"],"Service not listed")

    def test_dashboarr_review_keeps_required_secrets_unresolved_and_runtime_file_read_only(self):
        path = compose.REVIEW_PROJECTS["dashboarr"]
        self.row[1],self.row[6],self.row[7] = "/dashboarr-backend","dashboarr","dashboarr-backend"
        self.row[15] = str(path)
        target = "compose/dashboarr/dashboarr-backend"
        self.enterContext(patch("compose.deployment_map",return_value={}))
        item = compose.bindings(self.docker(),review=True)[target]
        self.assertEqual(item["owner"],{"state":"Runtime file only"})
        self.assertEqual(item["observed"],{})
        self.read.return_value = ('services:\n  dashboarr-backend:\n    environment:\n      WEB_UI_PASSWORD: "${WEB_UI_PASSWORD:?required}"\n',"hash")
        with patch("compose.project_config",return_value={"name":"dashboarr"}) as render:
            _,hashes,unresolved = compose.read_project("dashboarr",(path,))
            self.assertEqual((hashes,unresolved),({},1))
            render.assert_called_once_with("dashboarr",(path,))
        self.row[15] = str(path.with_name("other.yaml"))
        self.assertNotEqual(compose.bindings(self.docker(),review=True)[target]["owner"]["state"],"Runtime file only")

    def test_unread_env_file_cannot_confirm_extra_keys_or_hide_missing_explicit_keys(self):
        self.row.extend(["hash",0,0,"no"])
        spec = dict(image="tag",environment={"TZ":"UTC"},env_file=["unread.env"])
        model = dict(services={"web":spec})
        checks = compose.compare_model(self.row,model,{},{})[0]
        self.assertIsNone(checks["Environment keys"])
        spec["environment"]["REQUIRED"] = "yes"
        self.assertFalse(compose.compare_model(self.row,model,{},{})[0]["Environment keys"])

    def test_gateway_project_comparison_never_reads_or_approves_external_override(self):
        base = compose.REVIEW_PROJECTS["local-ai"]
        external = compose.Path("C:/Private/compose.native-relay-image.yaml")
        self.row[1],self.row[6],self.row[7] = "/awac-gateway","local-ai","awac-gateway"
        self.row[15] = str(base)+","+str(external)
        self.row.extend(["hash",0,0,"no"])
        entry = dict(Project="local-ai",Services=["ollama"],Directory=str(base.parent),Files=[str(base)])
        self.enterContext(patch("compose.deployment_map",return_value={"local-ai":entry}))
        self.enterContext(patch("maintenance.saved",return_value={}))
        target = compose.source_layers(self.docker())[0]["reviewTarget"]
        self.assertNotIn(target,compose.bindings(self.docker()))
        self.read.reset_mock()
        model = dict(name="local-ai",services={"awac-gateway":dict(image="tag",container_name="awac-gateway")})
        with patch("compose.read_project",return_value=(model,{"awac-gateway":"hash"},0)):
            report = compose.review(self.db,dict(target=target,inspect=True,uid="container:id"),self.docker)
        self.assertEqual(report["fileChain"],"Project only")
        self.assertTrue(report["readOnly"])
        self.assertNotEqual(report["status"],"Matches")
        self.assertNotIn("Private",json.dumps(report))
        self.assertEqual(report["runtimeFileIds"][-1],compose.file_identity(external)["fileId"])
        self.assertTrue(all(call.args==(base,) for call in self.read.call_args_list))
        with self.assertRaises(ValueError):
            compose.review(self.db,dict(target=target,inspect=True,uid="container:other"),self.docker)
        with self.assertRaises(ValueError):
            compose.preview(self.db,dict(target=target,source=report["source"],version=0,values={"TZ":"UTC"}),self.docker)
        self.row[2] = self.row[3] = compose.RELAY_BASE
        item = compose.bindings(self.docker(),review=True)[target]
        cache = {(base,):(model,{},0)}
        reconstructed = dict(model,services={"awac-gateway":dict(image=compose.RELAY_BASE,container_name="awac-gateway")})
        self.row[12] = [None]
        self.run.return_value = SimpleNamespace(returncode=0,stdout=compose.RELAY_BASE)
        with (patch("compose.relay_model",return_value=reconstructed) as relay,
              patch("compose.check_probe") as probe):
            bulk = compose.safe_comparison(self.row,item,{},cache)
        relay.assert_called_once()
        probe.assert_not_called()
        self.assertTrue(bulk["relayHashReproduced"])
        self.assertTrue(all(bulk["checks"].values()))
        self.assertIs(cache[(base,)][0],model)
        self.row[15] = str(base)+",C:/Private/unknown.yaml"
        self.assertNotIn(target,compose.bindings(self.docker(),review=True))

    def test_probe_export_requires_isolated_merge_and_passing_command(self):
        row = ["id",None,None,None,None,None,"local-ai","awac-gateway"]
        base = {"services":{"awac-gateway":{"image":"original"}}}
        result = {}
        with patch("compose.relay_model") as render, patch("compose.subprocess.run") as run:
            def check(image,code):
                run.return_value.returncode = code
                render.side_effect = lambda r,p,probe: {"services":{"awac-gateway":dict(image=image,healthcheck=probe)}}
                compose.check_probe(result,row,base,(),["python","-I","-B","-c","test"])
            check("changed",0)
            run.assert_not_called()
            self.assertEqual(result["probeCheck"],"Merge unverified")
            check("original",1)
            self.assertEqual(result["probeCheck"],"Failed")
            self.assertNotIn("probeDraft",result)
            check("original",0)
            service = json.loads(result["probeDraft"])["services"]["awac-gateway"]
            self.assertEqual(set(service),{"healthcheck"})
            self.assertEqual(service["healthcheck"]["test"][1:],run.call_args.args[0][5:])
            instruction = result["imageProbe"].splitlines()[-1]
            self.assertTrue(instruction.startswith("HEALTHCHECK --interval=60s --timeout=5s --start-period=60s --retries=3 CMD "))
            self.assertEqual(json.loads(instruction.split(" CMD ",1)[1]),service["healthcheck"]["test"][1:])

    def test_pocketrisu_replacement_requires_idle_clients_and_empty_backup_folder(self):
        row = self.row
        row[1:8] = ["/local-pocketrisu",compose.POCKET_CURRENT_IMAGE,"image","running",None,"pocketrisu","pocketrisu"]
        row[9] = {"homelab-network":{},"pocketrisu_default":{}}
        row[10] = {"6001/tcp":[{"HostIp":"127.0.0.1","HostPort":"6001"}]}
        row[11] = [dict(Destination="/app/save",RW=True)]
        row[15] = str(compose.REVIEW_PROJECTS["pocketrisu"])
        original = deployment.POCKET_HASH["Absent"]
        row.extend([original,0,0,"always",0,0,0,0,"",False,0,[],0,False,None])
        storage = dict(storage="Container only",archives=1,temporary=0)
        with patch.object(compose,"pocketrisu_source",return_value=row), \
             patch.object(compose,"pocketrisu_backups",return_value=storage),patch.object(deployment,"cli") as cli:
            cli.return_value = "A /app/other-data"
            with self.assertRaisesRegex(ValueError,"container-local"):
                deployment.pocket_runtime([row],original,idle=True)
            cli.return_value = "C /app/dist/index.html"
            with self.assertRaisesRegex(ValueError,"backup directory"):
                deployment.pocket_runtime([row],original,idle=True)
            storage["archives"] = 0
            cli.side_effect = ["",deployment.subprocess.CalledProcessError(1,"busy")]
            with self.assertRaisesRegex(ValueError,"clients"):
                deployment.pocket_runtime([row],original,idle=True)
            cli.side_effect = None
            self.assertIs(deployment.pocket_runtime([row],original,idle=True),row)
            row[5],row[19],row[33] = "healthy",deployment.POCKET_HASH["Enabled"],[60*10**9,5*10**9,60*10**9,3]
            cli.return_value = '["CMD","wrong"]'
            with self.assertRaisesRegex(ValueError,"command changed"):
                deployment.pocket_runtime([row],row[19])
            cli.return_value = json.dumps(compose.POCKET_CHECK["test"])
            self.assertIs(deployment.pocket_runtime([row],row[19]),row)

    def test_save_volume_does_not_protect_pocketrisu_server_backups(self):
        self.row[11] = [dict(Type="volume",Name="pocketrisu_risuai-save",Destination="/app/save")]
        self.run.return_value = SimpleNamespace(returncode=0,stdout="[2,1]")
        self.assertEqual(compose.pocketrisu_backups(self.row),
                         dict(saveVolume=True,storage="Container only",archives=2,temporary=1,restore="Unverified"))
        self.row[11].append(dict(Type="bind",Destination="/app/backups"))
        self.assertEqual(compose.pocketrisu_backups(self.row)["storage"],"Mounted")
        self.run.return_value.returncode = 1
        self.assertEqual(compose.pocketrisu_backups(self.row),dict(saveVolume=True,storage="Unknown",restore="Unverified"))

    def test_pocketrisu_script_pair_is_pinned_to_the_reviewed_image(self):
        image = compose.POCKET_CURRENT_IMAGE
        scripts = list(compose.POCKET_UPDATED_SCRIPTS)
        self.assertEqual(compose.reviewed_scripts(image,scripts),scripts)
        with self.assertRaises(ValueError):
            compose.reviewed_scripts(next(key for key in compose.POCKETRISU_IMAGES if key!=image),scripts)
        with self.assertRaises(ValueError):
            compose.reviewed_scripts(image,[scripts[0],"f"*64])

    def test_pocketrisu_review_checks_both_scripts_and_rejects_changed_inputs(self):
        names = ("scene-memory.cjs","webview-scroll.cjs")
        folder = compose.REVIEW_PROJECTS["pocketrisu"].parent
        self.row[11] = [dict(Type="bind",Source=str(folder/name),Destination="/app/"+name,RW=False) for name in names]
        self.read.return_value = ("","a"*64)
        self.run.return_value = SimpleNamespace(returncode=0,stdout="".join("a"*64+"  /app/"+n+"\n" for n in names))
        self.assertTrue(compose.pocketrisu_scripts(self.row))
        self.run.return_value.stdout = self.run.return_value.stdout.replace("a"*64,"b"*64,1)
        self.assertFalse(compose.pocketrisu_scripts(self.row))
        self.read.side_effect = [("","a"*64)]*3+[("","b"*64)]
        self.assertIsNone(compose.pocketrisu_scripts(self.row))
        self.row[11][1]["RW"] = True
        self.run.reset_mock()
        self.assertIsNone(compose.pocketrisu_scripts(self.row))
        self.run.assert_not_called()

    def test_volume_check_is_bound_to_the_reviewed_save_mount_and_container(self):
        self.row[1:3] = ["/local-pocketrisu","sha256:7709b3f2300ddd17ef79e079aae99117a4efefd08230a3a18879b8e083ed03ee"]
        self.row[6:8] = ["pocketrisu","pocketrisu"]
        save = dict(Type="volume",Destination="/app/save",Name="other")
        self.row[11] = [save,dict(Destination="/app/scene-memory.cjs"),dict(Destination="/app/webview-scroll.cjs")]
        request = dict(uid="container:id")
        with patch.object(compose,"pocketrisu_scripts",return_value=True):
            with self.assertRaises(ValueError):
                compose.check_save_volume(request,self.docker)
            self.run.assert_not_called()
            save["Name"] = "pocketrisu_risuai-save"
            self.run.return_value = SimpleNamespace(returncode=0,stdout='"Unverified"')
            self.assertEqual(compose.check_save_volume(request,self.docker)["status"],"Unverified")
            args = self.run.call_args.args[0]
            self.assertEqual(args[args.index("--volumes-from")+1],"id:ro")
            self.assertIn("--network=none",args)
            self.assertIn("--read-only",args)
            self.assertIn("--rm",args)
            checked = dict(files=12,bytes=4096,databases=4,manifest="a"*64,scripts=list(compose.POCKETRISU_IMAGES[self.row[2]]))
            for marker,expected in ((b"Verified","Passed"),(b"","Unverified")):
                self.run.side_effect = [SimpleNamespace(returncode=0,stdout=json.dumps(checked)),
                                        SimpleNamespace(returncode=0,stdout=marker)]
                result = compose.check_save_volume(request,self.docker)
                self.assertEqual((result["status"],result["startup"]),("Passed",expected))
                self.assertNotIn("manifest",result)
                startup = self.run.call_args.args[0]
                self.assertIn(self.row[2],startup)
                self.assertIn("--network=none",startup)
                self.assertIn("id:ro",startup)

    def test_read_only_kuma_review_exposes_network_gap_without_enabling_drafts(self):
        path = compose.REVIEW_PROJECTS["local-monitoring"]
        self.row[6:8] = ["local-monitoring","uptime-kuma"]
        self.row[12],self.row[15],self.row[18] = ["TOKEN",None],str(path),[None]
        self.row.extend(["hash",0,0,"no"])
        target = "compose/local-monitoring/uptime-kuma"
        owner = dict(Project=self.row[6],Services=[self.row[7]],Directory=str(path.parent),Files=[str(path)])
        spec = dict(image="tag",container_name="web",environment={"TOKEN":"private"},networks={"extra":{}},
                    build=dict(context="./Year-Badges",dockerfile="Dockerfile"))
        model = dict(name=self.row[6],services={self.row[7]:spec},networks=dict(extra=dict(name="worker_net")))
        self.read.side_effect = lambda p:(json.dumps([owner]),"map") if p==compose.MAP else (json.dumps(model),"hash")
        self.assertNotIn(target,compose.registry(self.db,self.docker()))
        self.enterContext(patch("maintenance.saved",return_value={}))
        with patch("compose.project_config",side_effect=[model,{"uptime-kuma":"hash"}]*2):
            fleet = compose.survey(self.db,self.docker)["rows"][0]
            result = compose.review(self.db,fleet["draft"],self.docker)
        self.assertEqual(result["model"]["networkChanges"],[dict(network="worker_net",side="Map only")])
        self.assertTrue(result["readOnly"])
        self.assertIsNone(result["template"])
        self.assertNotIn("Supported values",result["model"]["checks"])
        self.assertNotIn("private",json.dumps([result,fleet]))
        with self.assertRaises(ValueError):
            compose.review(self.db,dict(fleet["draft"],values={"LANG":"C"}),self.docker)
        with self.assertRaises(ValueError):
            compose.preview(self.db,dict(fleet["draft"],values={"LANG":"C"},version=0),self.docker)
        spec["build"]["context"] = "elsewhere"
        with self.assertRaises(ValueError):
            compose.read_project(self.row[6],[path])

    def test_owner_review_limits_merge_redacts_output_and_rejects_map_drift(self):
        project = "homelab-media"
        directory = compose.ROOTS[0]/project
        first = str(directory/"compose.canonical.json")
        second = str(compose.OVERRIDES[0]/"normalization"/"web.json")
        files = [first,second]
        self.row[6],self.row[15] = project,first
        self.row.extend(["label",0,0,"no"])
        self.policy["targets"]["web"]["project"] = project
        target = "compose/"+project+"/web"
        owner = dict(Project=project,Services=["web","other"],Directory=str(directory),Files=files)
        model = dict(name=project,services=dict(web=dict(container_name="web",image="tag",
            environment=dict(TZ="UTC",TOKEN="private")),other=dict(image="other")))
        inputs = {first:(json.dumps(model),"one"),second:('{"services":{"other":{"image":"other"}}}',"two")}
        self.read.side_effect = lambda p: (json.dumps([owner]),"map") if p == compose.MAP else inputs[str(p)]
        review = dict(checked=compose.time.time(),rows=[dict(uid="container:old",policy="ManualRegistry",receipt="Healthy")],
                      tasks=dict(busy=[]),markers={"Test marker":dict(state="Unknown")})
        saved = self.enterContext(patch("maintenance.saved",return_value=review))
        item = compose.registry(self.db,self.docker())[target]
        self.assertEqual(item["owner"]["state"],"Map has additional layers")
        draft = dict(self.draft,target=target,source=item["source"])
        approval = compose.preview(self.db,draft,self.docker)
        merged = json.loads(json.dumps(model))
        merged["services"]["web"]["environment"]["TZ"] = "Asia/Amman"
        with patch("compose.project_config",side_effect=[model,{"web":"different"},merged]):
            report = compose.review(self.db,draft,self.docker)
        self.assertEqual(report["model"]["changed"],["TZ"])
        self.assertNotIn("receipt",report["maintenance"])
        self.assertEqual(report["maintenance"]["unknownMarkers"],["Test marker"])
        saved.return_value = {}
        self.assertFalse(report["model"]["checks"]["Compose hash"])
        self.assertNotEqual(report["status"],"Hash only")
        self.assertFalse(report["deployable"])
        self.assertEqual(json.loads(report["override"]),compose.document(target,draft["values"]))
        self.assertEqual([s for s in report["template"].splitlines() if not s.startswith("#")],["TZ=UTC"])
        self.assertNotIn("private",json.dumps(report))
        with patch("compose.project_config",side_effect=[model,{"web":"different"}]):
            fleet = compose.survey(self.db,self.docker)
        self.assertEqual(fleet["rows"][0]["model"]["checks"],report["model"]["checks"])
        self.assertNotIn("private",json.dumps(fleet))
        with patch("compose.project_config",side_effect=[model,{"web":"different"}]):
            stale = compose.survey(self.db,iter([self.docker(),[]]).__next__)["rows"][0]
        self.assertNotIn("draft",stale)
        self.assertNotIn("checks",stale["model"])
        self.assertEqual(stale["status"],"Unverified")
        with patch("compose.project_config",side_effect=ValueError("private")):
            error = compose.review(self.db,draft,self.docker)
        self.assertIn("reason",error["model"])
        self.assertNotIn("private",json.dumps(error))
        merged["services"]["other"]["image"] = "replacement"
        with patch("compose.project_config",side_effect=[json.loads(inputs[first][0]),{},merged]):
            unsafe = compose.review(self.db,draft,self.docker)
        self.assertIn("outside",unsafe["model"]["reason"])
        self.assertIsNone(unsafe["override"])
        inputs[second] = (inputs[second][0],"edited")
        with self.assertRaisesRegex(ValueError,"Stale"):
            compose.apply(self.db,approval,self.docker)
        self.assertIsNone(control.latest(self.db,target))

    def test_direct_compose_links_separate_runtime_and_map(self):
        self.row[8] = "db:service_healthy:false"
        consumer = self.row.copy()
        consumer[7:9] = ["jobs","web:service_started:false"]
        other = consumer.copy()
        other[6:8] = ["other","unrelated"]
        rows = [self.row,consumer,other]
        model = dict(requires=["db"],usedBy=["extra"])
        links = compose.service_links(rows,self.row,model)
        self.assertEqual([(s["service"],s["docker"],s["mapped"],s["instances"]) for s in links],
                         [("db",True,True,0),("extra",False,True,0),("jobs",True,False,1)])
        self.assertTrue(all(s["mapped"] is None for s in compose.service_links(rows,self.row,{})))
        consumer[8] = "private=unsafe"
        self.assertIsNone(compose.service_links(rows,self.row,model))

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


class SearchPath(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        control.initialize(self.db)
        settings.initialize_settings(self.db)
        self.machine = r"C:\Tools"
        self.user = self.original = r"C:\Tools;D:\Private;C:\Tools;C:\tools;D:\Private;C:\Tools"
        self.kind = control.winreg.REG_SZ
        handles = self.enterContext(patch.object(control.winreg,"OpenKey"))
        handles.side_effect = lambda *scope: nullcontext(scope)
        self.enterContext(patch.object(control.winreg,"QueryValueEx",side_effect=lambda scope,key:
            (self.user,self.kind) if scope==control.SCOPES["user"] else (self.machine,control.winreg.REG_SZ)))
        def write(key,value,kind):
            self.user,self.kind = value,kind
        self.write = self.enterContext(patch.object(control,"write_user",side_effect=write))
        self.fresh = self.enterContext(patch.object(control,"fresh_environment",side_effect=lambda **kw:self.machine+";"+self.user.removesuffix(";")))
        report = control.path_report(self.db,inspect=False)
        self.draft = dict(target="user/PATH",version=0,user=report["user"],machine=report["machine"],action="set")

    def test_literal_expandable_path_preserves_type_and_delimiter(self):
        self.kind = control.winreg.REG_EXPAND_SZ
        self.user += ";"
        report = control.path_report(self.db,inspect=False)
        self.assertEqual(report["user"]["count"],6)
        request = control.preview(self.db,dict(self.draft,user=report["user"]))
        self.kind = control.winreg.REG_SZ
        with self.assertRaises(ValueError):
            control.apply(self.db,request)
        self.write.assert_not_called()
        self.kind = control.winreg.REG_EXPAND_SZ
        result = control.apply(self.db,request)
        self.assertEqual(self.user,r"C:\Tools;D:\Private;C:\tools;")
        self.assertEqual(self.kind,control.winreg.REG_EXPAND_SZ)
        reverse = restore_preview(self.db,dict(id=result["id"],fingerprint=result["fingerprint"]),None)
        self.assertEqual(control.apply(self.db,reverse)["outcome"],"Verified")
        self.assertEqual(self.user,self.original+";")
        for suffix in (";;",";%USERPROFILE%"):
            self.user = self.original+suffix
            self.assertEqual(control.path_report(self.db,inspect=False)["status"],"Unavailable")

    def test_append_folder_and_restore_without_touching_duplicates(self):
        state = self.enterContext(patch.object(control,"path_folder",return_value="Folder"))
        self.enterContext(patch.object(control,"folder_tools",return_value=["git.exe"]))
        for invalid in (r"C:\TOOLS", "d:\\private\\", r"C:\one;D:\two", r"C:\..\bad", r"\\host\share", None):
            with self.assertRaises(ValueError):
                control.preview(self.db,dict(self.draft,addFolder=invalid))
        folder = r"D:\New Tools"
        request = control.preview(self.db,dict(self.draft,addFolder=folder))
        state.return_value = "Linked"
        with self.assertRaisesRegex(ValueError,"changed"):
            control.apply(self.db,request)
        self.write.assert_not_called()
        state.return_value = "Folder"
        result = control.apply(self.db,request)
        self.assertEqual(self.user,self.original+";"+folder)
        self.assertNotIn("New Tools",str(request)+control.latest(self.db,"user/PATH")[1])
        reverse = restore_preview(self.db,dict(id=result["id"],fingerprint=result["fingerprint"]),None)
        self.assertEqual(control.apply(self.db,reverse)["outcome"],"Verified")
        self.assertEqual(self.user,self.original)

    def test_move_rechecks_tool_order_and_restores_without_cleanup(self):
        self.enterContext(patch.object(control,"path_folder",return_value="Folder"))
        tools = self.enterContext(patch.object(control,"path_tools",return_value=[]))
        draft = dict(self.draft,moveFrom=2,moveTo=1)
        with self.assertRaises(ValueError):
            control.preview(self.db,dict(draft,moveTo=True))
        request = control.preview(self.db,draft)
        tools.return_value = [dict(name="python.exe",hits=[dict(position=1),dict(position=2)])]
        with self.assertRaisesRegex(ValueError,"precedence"):
            control.apply(self.db,request)
        self.write.assert_not_called()
        request = control.preview(self.db,draft)
        self.assertEqual(request["plan"]["userTools"],[dict(name="python.exe",before=1,after=2)])
        result = control.apply(self.db,request)
        self.assertEqual(self.user,r"D:\Private;C:\Tools;C:\Tools;C:\tools;D:\Private;C:\Tools")
        receipt = control.receipts(self.db)[0]
        self.assertEqual((receipt["moveFrom"],receipt["moveTo"]),(2,1))
        self.assertNotIn("Private",str(request)+str(receipt))
        reverse = restore_preview(self.db,dict(id=result["id"],fingerprint=result["fingerprint"]),None)
        self.assertEqual(control.apply(self.db,reverse)["outcome"],"Verified")
        self.assertEqual(self.user,self.original)

    def test_preserve_order_and_restore_from_positions(self):
        request = control.preview(self.db,self.draft)
        result = control.apply(self.db,request)
        self.assertEqual(self.user,r"C:\Tools;D:\Private;C:\tools")
        self.assertNotIn("Private",control.latest(self.db,"user/PATH")[1])
        reverse = restore_preview(self.db,dict(id=result["id"],fingerprint=result["fingerprint"]),None)
        self.assertEqual(control.apply(self.db,reverse)["outcome"],"Verified")
        self.assertEqual(self.user,self.original)
        with self.assertRaises(ValueError):
            control.apply(self.db,request)
        self.assertEqual(self.write.call_count,2)

    def test_existing_folder_rechecks_tools_and_restores_exact_entry(self):
        state = self.enterContext(patch.object(control,"path_folder",return_value="Folder"))
        tools = self.enterContext(patch.object(control,"folder_tools",return_value=["python.exe"]))
        draft = dict(self.draft,removeFolder=2)
        for position in (True,0,7):
            with self.assertRaises(ValueError):
                control.preview(self.db,dict(draft,removeFolder=position))
        request = control.preview(self.db,draft)
        tools.return_value = []
        with self.assertRaisesRegex(ValueError,"tools changed"):
            control.apply(self.db,request)
        self.write.assert_not_called()
        tools.return_value = ["python.exe"]
        result = control.apply(self.db,request)
        self.assertEqual(self.user,self.original.replace("D:\\Private;","",1))
        self.assertEqual(control.receipts(self.db)[0]["folderPosition"],2)
        receipt = dict(id=result["id"],fingerprint=result["fingerprint"])
        state.return_value = "Linked"
        with self.assertRaisesRegex(ValueError,"existing local"):
            restore_preview(self.db,receipt,None)
        state.return_value = "Folder"
        reverse = restore_preview(self.db,receipt,None)
        self.assertNotIn("Private",str(request)+str(reverse)+str(control.receipts(self.db)))
        self.assertEqual(control.apply(self.db,reverse)["outcome"],"Verified")
        self.assertEqual(self.user,self.original)

    def test_one_missing_folder_is_protected_and_rechecked_before_removal_and_restore(self):
        folder = r"D:\Private Path\Tools"
        self.user = self.original = r"C:\Existing;"+folder+r";C:\Other"
        state = self.enterContext(patch.object(control,"path_folder",side_effect=lambda p:"Missing" if p==folder else "Folder"))
        report = control.path_report(self.db)
        self.assertEqual(report["missingPositions"],[2])
        draft = dict(self.draft,user=report["user"],removeMissing=2)
        for position in (True,1,3,4):
            with self.assertRaisesRegex(ValueError,"unique missing"):
                control.preview(self.db,dict(draft,removeMissing=position))
        request = control.preview(self.db,draft)
        self.assertNotIn("Private",str(request))
        check = state.side_effect
        state.side_effect = lambda p:"Linked"
        with self.assertRaisesRegex(ValueError,"confirmed missing"):
            control.apply(self.db,request)
        self.write.assert_not_called()
        state.side_effect = check
        result = control.apply(self.db,request)
        self.assertEqual(self.user,r"C:\Existing;C:\Other")
        self.assertNotIn("Private",control.latest(self.db,"user/PATH")[1])
        receipt = dict(id=result["id"],fingerprint=result["fingerprint"])
        reverse = restore_preview(self.db,receipt,None)
        self.assertEqual(control.receipts(self.db)[0]["missingPosition"],2)
        self.assertNotIn("sealedEntry",str(reverse)+str(control.receipts(self.db)))
        state.side_effect = lambda p:"Folder"
        with self.assertRaisesRegex(ValueError,"confirmed missing"):
            control.apply(self.db,reverse)
        state.side_effect = check
        self.assertEqual(control.apply(self.db,reverse)["outcome"],"Verified")
        self.assertEqual(self.user,self.original)

    def test_combined_cleanup_round_trips_original_positions_in_one_write(self):
        self.user = self.original = r"C:\A;C:\A;D:\Missing;C:\B;C:\B;C:\A"
        self.enterContext(patch.object(control,"path_folder",side_effect=lambda p:"Missing" if "Missing" in p else "Folder"))
        draft = dict(self.draft,user=control.path_identity(self.user),removeMissing=3,removeDuplicates=True)
        result = control.apply(self.db,control.preview(self.db,draft))
        self.assertEqual(self.user,r"C:\A;C:\B")
        self.write.assert_called_once()
        for expected in (self.original,r"C:\A;C:\B"):
            reverse = restore_preview(self.db,dict(id=result["id"],fingerprint=result["fingerprint"]),None)
            result = control.apply(self.db,reverse)
            self.assertEqual(self.user,expected)
            self.assertEqual(control.receipts(self.db)[0]["missingPosition"],3)

    def test_reject_custom_edits_drift_and_unverified_write(self):
        with self.assertRaises(ValueError):
            control.preview(self.db,dict(self.draft,positions=[]))
        request = control.preview(self.db,self.draft)
        self.machine += r";C:\Other"
        with self.assertRaises(ValueError):
            control.apply(self.db,request)
        self.write.assert_not_called()
        self.machine = r"C:\Tools"
        self.fresh.side_effect = lambda **kw:self.machine+";"+self.original
        with self.assertRaisesRegex(ValueError,"Rolled back"):
            control.apply(self.db,request)
        self.assertEqual(self.user,self.original)


class WindowsPreferences(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        control.initialize(self.db)
        self.values = {"user": "false", "machine": None}
        self.key = "DOCKER_CLI_HINTS"
        self.draft = dict(target="user/"+self.key, version=0, observed="false", action="set", value="true")
        self.enterContext(patch.object(control, "stored", side_effect=lambda scope,key: self.values[scope] if key == self.key else None))
        self.fresh = self.enterContext(patch.object(control, "fresh_environment", side_effect=lambda path_only=False,comparison=None: None if path_only else {
            self.key: self.values["user"] if self.values["user"] is not None else self.values["machine"]}))
        self.write = self.enterContext(patch.object(control, "write_user", side_effect=lambda k,v: self.values.update(user=v)))
        self.machine = self.enterContext(patch.object(control, "write_machine"))

    def test_task_age_rechecks_registration_and_restores_only_minutes(self):
        import tempfile
        from pathlib import Path
        import discovery
        import verification
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root/"monitors.json"
        self.enterContext(patch.object(discovery,"PUSH_CONFIG",path))
        script = root/"Collect-KumaHealth.ps1"
        script.write_bytes(b"fixture")
        self.enterContext(patch.object(verification,"COLLECTOR_SHA256",verification.network.read_config(script)[1]))
        task = verification.TASK_AGE_LIMITS[93][0]
        item = dict(kind="task",target=task,max_age_hours=0.25,monitor_id=93,push_token="private")
        original = json.dumps(dict(monitors=[item]),indent=2).replace("\n","\r\n").encode("utf-8-sig")
        path.write_bytes(original)
        batch = dict(rows=[dict(id=93,type="push",name="Watchdog")],pushBindings={})
        self.enterContext(patch.object(discovery,"kuma",return_value=batch))
        settings.initialize_settings(self.db)
        draft = dict(uid="monitor:93",version=0,sha256=verification.taskage_layout()[2],values=dict(maxAgeMinutes=30))
        binding = verification.network.push_key("task",task)
        batch["pushBindings"][93] = binding
        approval = verification.taskage_preview(self.db,draft)
        self.assertNotIn("private",str(approval))
        batch["pushBindings"].clear()
        with self.assertRaises(ValueError):
            verification.taskage_apply(self.db,approval)
        batch["pushBindings"][93] = binding
        saved = verification.taskage_apply(self.db,approval)
        self.assertEqual(saved["outcome"],"Verified")
        self.assertEqual(path.read_bytes(),original.replace(b"0.25",b"0.5"))
        self.assertNotIn("private",str(control.receipts(self.db)))
        restore = restore_preview(self.db,dict(id=saved["id"],fingerprint=saved["fingerprint"]),None)
        self.assertEqual(verification.taskage_apply(self.db,restore)["outcome"],"Verified")
        self.assertEqual(path.read_bytes(),original)

        changed = original.replace(b"0.25",b"0.5")
        path.write_bytes(changed)
        version = control.latest(self.db,saved["target"])[0]
        tracking = dict(draft,version=version,sha256=verification.taskage_layout()[2],action="adopt")
        approval = verification.taskage_preview(self.db,tracking)
        self.assertEqual(approval["plan"]["tracking"]["before"],dict(maxAgeMinutes=15))
        with patch.object(verification.network,"commit_config",side_effect=AssertionError("unexpected file write")):
            self.assertEqual(verification.taskage_apply(self.db,approval)["outcome"],"Adopted")
        self.assertEqual(path.read_bytes(),changed)

    def test_wsl_tracking_after_interruption_never_writes_the_file(self):
        import tempfile
        from pathlib import Path
        import verification
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))/".wslconfig"
        self.enterContext(patch.object(verification,"WSL_CONFIG",path))
        self.enterContext(patch.object(verification.network,"commit_config",side_effect=AssertionError("unexpected write")))
        path.write_bytes(b"[wsl2]\nmemory=8GB\nkernel=private\n")
        target = verification.WSL_TARGET
        with self.db:
            rid = self.db.execute("""INSERT INTO control_changes(target,approved,fingerprint,plan,actor,outcome)
                VALUES(?,0,'prior','{"expires":0}','tester','Recovery required')""",(target,)).lastrowid
        def editor():
            items = []
            registry.wsl_settings(self.db,lambda *args,**kw:items.append(args[7]))
            return items[0]
        def preview(action):
            current = editor()
            return verification.wsl_preview(self.db,dict(action=action,**{k:current[k] for k in ("version","sha256","values")}))
        adopt = preview("adopt")
        self.assertEqual(adopt["plan"]["tracking"]["recoveryReceipt"],rid)
        self.assertNotIn("private",str(adopt))
        self.assertEqual(verification.wsl_apply(self.db,adopt)["outcome"],"Adopted")
        release = preview("external")
        path.write_bytes(b"[wsl2]\nmemory=9GB\n")
        with self.assertRaises(ValueError):
            verification.wsl_apply(self.db,release)
        self.assertTrue(editor()["drift"])
        self.assertEqual(editor()["desired"],dict(memory="8GB",processors="Default"))
        self.assertEqual(verification.wsl_apply(self.db,preview("external"))["outcome"],"External")
        self.assertNotIn("desired",editor())

    def test_wsl_processor_reset_and_restore(self):
        import tempfile
        from pathlib import Path
        import verification
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))/".wslconfig"
        self.enterContext(patch.object(verification,"WSL_CONFIG",path))
        settings.initialize_settings(self.db)
        original = b"[wsl2]\nmemory=8GB\n  Processors = 1"
        path.write_bytes(original)
        def preview(value):
            rows = []
            registry.wsl_settings(self.db,lambda *args,**kw: rows.append(args[7]))
            editor = rows[0]
            return verification.wsl_preview(self.db,dict(version=0,sha256=editor["sha256"],
                                                         values=dict(editor["values"],processors=value)))
        with self.assertRaises(ValueError):
            preview("0")
        saved = verification.wsl_apply(self.db,preview("Default"))
        self.assertEqual(path.read_bytes(),b"[wsl2]\nmemory=8GB\n")
        restore = restore_preview(self.db,dict(id=saved["id"],fingerprint=saved["fingerprint"]),None)
        self.assertEqual(verification.wsl_apply(self.db,restore)["outcome"],"Verified")
        self.assertEqual(path.read_bytes(),original)

    def test_wsl_resources_preserve_private_lines_and_restore_exact_bytes(self):
        import tempfile
        from pathlib import Path
        import verification
        root = self.enterContext(tempfile.TemporaryDirectory())
        settings.initialize_settings(self.db)
        path = Path(root)/".wslconfig"
        self.enterContext(patch.object(verification,"WSL_CONFIG",path))
        original = (b"\xef\xbb\xbf[wsl2]\r\nkernel=private\r\nmemory = 10GB # custom\r\nswap=4GB\r\n"
                    b"[experimental]\r\nautoMemoryReclaim=dropCache\r\n")
        path.write_bytes(original)
        rows = []
        registry.wsl_settings(self.db,lambda *args,**kw: rows.append(args[7]))
        editor = rows[0]
        draft = dict(version=0,sha256=editor["sha256"],values=dict(editor["values"],memory="8GB",processors="1"))
        with self.assertRaises(ValueError):
            verification.wsl_preview(self.db,dict(draft,values=dict(draft["values"],kernel="other")))
        with self.assertRaises(ValueError):
            verification.wsl_layout(original.decode("utf-8-sig").replace("swap","MEMORY=8GB\nswap"))
        approval = verification.wsl_preview(self.db,draft)
        self.assertNotIn("private",str(approval))
        path.write_bytes(original+b"# edit")
        with self.assertRaises(ValueError):
            verification.wsl_apply(self.db,approval)
        path.write_bytes(original)
        saved = verification.wsl_apply(self.db,approval)
        self.assertEqual(saved["outcome"],"Verified")
        self.assertEqual(path.read_bytes(),original.replace(b"10GB",b"8GB").replace(b"kernel=",b"processors=1\r\nkernel="))
        receipt, = control.receipts(self.db)
        self.assertNotIn("private",str(receipt))
        self.assertEqual(receipt["after"],draft["values"])
        restore = restore_preview(self.db,dict(id=saved["id"],fingerprint=saved["fingerprint"]),None)
        self.assertEqual(verification.wsl_apply(self.db,restore)["outcome"],"Verified")
        self.assertEqual(path.read_bytes(),original)
        with self.assertRaises(ValueError):
            verification.wsl_apply(self.db,approval)

    def test_allowlist_scope_and_approval_binding(self):
        for changes in [dict(target="user/PATH"),dict(target="machine/PYTHONUTF8"),
                        dict(target="machine/NO_COLOR",observed=None,value="1"),
                        dict(target="user/NO_COLOR",observed=None,value="0"),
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

    def test_python_startup_failure_after_write_restores_user_value(self):
        self.key = "PYTHONUNBUFFERED"
        self.values["user"] = "0"
        request = control.preview(self.db,dict(self.draft,target="user/"+self.key,observed="0",value="1"))
        check = request["plan"]["pythonStartup"]
        self.assertEqual((check["before"],check["after"]),("Off","On"))
        probe = control.python_flag
        def startup(key,value):
            if self.values["user"]=="1":
                raise ValueError("Startup check failed")
            return probe(key,value)
        with patch.object(control,"python_flag",side_effect=startup):
            with self.assertRaisesRegex(ValueError,"Rolled back"):
                control.apply(self.db,request)
        self.assertEqual(self.values["user"],"0")

    def test_user_group_restore_and_conditional_recovery(self):
        settings.initialize_settings(self.db)
        values = {self.key:"false"}
        self.fresh.side_effect = lambda: dict(values)
        self.write.side_effect = lambda key,value: values.update({key:value})
        second = dict(self.draft,target="user/PYTHONUTF8",observed=None,value="1")
        draft = dict(changes=[self.draft,second])
        with patch.object(control,"stored",side_effect=lambda s,k: values.get(k) if s=="user" else None):
            for invalid in [self.draft,dict(second,action="adopt"),dict(second,target="machine/"+self.key)]:
                with self.assertRaises(ValueError):
                    control.preview(self.db,dict(changes=[self.draft,invalid]))
            request = control.preview(self.db,draft)
            values["PYTHONUTF8"] = "0"
            with self.assertRaisesRegex(ValueError,"changed"):
                control.apply(self.db,request)
            self.write.assert_not_called()
            self.assertFalse(control.receipts(self.db))
            values.pop("PYTHONUTF8")
            result = control.apply(self.db,request)
            self.assertEqual(values,{self.key:"true","PYTHONUTF8":"1"})
            undo = dict(id=result["receipts"][1]["id"],fingerprint=result["fingerprint"])
            other = dict(undo,id=result["receipts"][0]["id"])
            self.assertEqual(len(restore_preview(self.db,other,None)["plan"]["changes"]),2)
            control.apply(self.db,restore_preview(self.db,undo,None))
            self.assertEqual(values,{self.key:"false","PYTHONUTF8":None})
            with self.assertRaises(ValueError):
                restore_preview(self.db,undo,None)

            def fail_second(key,value):
                if key=="PYTHONUTF8":
                    raise OSError
                values[key] = value
            self.write.side_effect = fail_second
            def reviewed():
                return control.preview(self.db,dict(changes=[
                    dict(i,version=control.latest(self.db,i["target"])[0]) for i in draft["changes"]]))
            with self.assertRaisesRegex(ValueError,"Rolled back"):
                control.apply(self.db,reviewed())
            self.assertEqual(values[self.key],"false")
            def concurrent_change(key,value):
                if key=="PYTHONUTF8":
                    values[self.key] = None
                fail_second(key,value)
            self.write.side_effect = concurrent_change
            with self.assertRaisesRegex(ValueError,"Recovery required"):
                control.apply(self.db,reviewed())
            self.assertIsNone(values[self.key])
            with self.assertRaisesRegex(ValueError,"interrupted"):
                reviewed()

    def test_trial_restores_without_displacing_previous_rollback(self):
        settings.initialize_settings(self.db)
        original = control.apply(self.db,control.preview(self.db,self.draft))
        trial = control.preview(self.db,dict(self.draft,version=original["id"],observed="true",value=None,testAndRestore=True))
        receipt = control.apply(self.db,trial)
        self.assertEqual(receipt["outcome"],"Tested and restored")
        self.assertEqual(self.values["user"],"true")
        with self.assertRaisesRegex(ValueError,"already submitted"):
            control.apply(self.db,trial)
        undo = restore_preview(self.db,dict(id=original["id"],fingerprint=original["fingerprint"]),None)
        self.assertEqual(undo["plan"]["after"],"false")

    def test_trial_keeps_conflicting_edit_and_flags_recovery(self):
        request = control.preview(self.db,dict(self.draft,testAndRestore=True))
        verify = control.verify
        def conflict(*args):
            if self.values["user"]=="true":
                self.values["user"] = None
            return verify(*args)
        with patch.object(control,"verify",side_effect=conflict),self.assertRaisesRegex(ValueError,"Recovery required"):
            control.apply(self.db,request)
        self.assertIsNone(self.values["user"])
        self.write.assert_called_once()

    def test_drift_adopt_restore_and_replay(self):
        settings.initialize_settings(self.db)
        request = control.preview(self.db, self.draft)
        self.assertEqual(control.apply(self.db, request)["outcome"], "Verified")
        with self.assertRaises(ValueError):
            control.apply(self.db, request)
        row = control.registry(self.db)["rows"][0]
        self.assertEqual(row["restore"], "false")
        selected = dict(id=1,fingerprint=request["fingerprint"])
        self.assertEqual(restore_preview(self.db,selected,None)["plan"]["after"],"false")
        with patch.dict(self.values,machine="true"),self.assertRaises(ValueError):
            restore_preview(self.db,selected,None)
        self.values["user"] = "false"
        self.assertTrue(control.registry(self.db)["rows"][0]["drift"])
        adopt = control.preview(self.db, dict(self.draft,version=1,action="adopt"))
        self.assertEqual(adopt["plan"]["tracking"],dict(before={self.key:"true"},after={self.key:"false"}))
        control.apply(self.db, adopt)
        self.assertFalse(control.registry(self.db)["rows"][0]["drift"])
        self.assertEqual(control.receipts(self.db)[0]["tracking"],adopt["plan"]["tracking"])
        with self.assertRaisesRegex(ValueError,"No tracking change"):
            control.preview(self.db,dict(self.draft,version=2,action="adopt"))
        self.write.assert_called_once()

    def test_target_history_and_restore_survive_unrelated_receipts(self):
        settings.initialize_settings(self.db)
        approval = control.preview(self.db,self.draft)
        control.apply(self.db,approval)
        self.db.executemany("""INSERT INTO control_changes(target,approved,plan,outcome)
            VALUES('other',?,'{}','Unchanged')""",[(approval["plan"]["expires"]+i,) for i in range(51)])
        self.db.commit()
        self.assertTrue(all(r["targetKey"]=="other" for r in control.receipts(self.db)))
        receipt, = control.receipts(self.db,target=self.draft["target"])
        request = dict(id=receipt["id"],fingerprint=receipt["fingerprint"])
        self.assertEqual(restore_preview(self.db,request,None)["plan"]["after"],"false")
        with self.assertRaises(ValueError):
            restore_preview(self.db,dict(request,fingerprint="wrong"),None)
        control.apply(self.db,control.preview(self.db,dict(self.draft,version=1,action="external",observed="true")))
        with self.assertRaises(ValueError):
            restore_preview(self.db,request,None)

    def test_unset_is_tracked_and_failed_tracking_readback_rolls_back_the_receipt(self):
        self.values["user"] = None
        draft = dict(self.draft,observed=None,action="adopt")
        approval = control.preview(self.db,draft)
        self.assertEqual(approval["plan"]["tracking"],dict(before={},after={self.key:None}))
        control.apply(self.db,approval)
        stop = control.preview(self.db,dict(draft,action="external",version=1))
        self.assertEqual(stop["plan"]["tracking"],dict(before={self.key:None},after={}))
        self.db.execute("""CREATE TRIGGER ignore_updates BEFORE UPDATE ON control_changes
                          BEGIN SELECT RAISE(IGNORE); END""")
        with self.assertRaisesRegex(ValueError,"readback"):
            control.apply(self.db,stop)
        self.assertEqual(control.latest(self.db,draft["target"])[2],"Adopted")
        self.db.execute("DROP TRIGGER ignore_updates")
        control.apply(self.db,stop)
        self.assertNotIn("desired",control.registry(self.db)["rows"][0])
        self.write.assert_not_called()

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

    def test_index_distinguishes_drift_unset_and_inherited_values_during_outage(self):
        settings.initialize_settings(self.db)
        control.apply(self.db,control.preview(self.db,self.draft))
        self.values.update(user=None,machine="false")
        service = dict(app="jellyfin",supported=False,trackingOnly=True,source="file",version="12.4.0",
                       observed=1,stored={"MinResumePct":2},values={"MinResumePct":2})
        with patch.object(control,"startup_state",side_effect=ValueError("private")), patch.object(
                media,"jellyfin_row",return_value=service):
            report = registry.read(self.db,unittest.mock.Mock(side_effect=OSError("private")),{})
        self.assertEqual(set(report["missing"]),{"Docker","Startup"})
        item = next(r for r in report["rows"] if r["target"]=="media/jellyfin")
        self.assertEqual((item["stored"],item["access"]),(2,"Tracking only"))
        self.assertEqual(item["connectionAction"],"Connect")
        self.assertEqual(set(report["mediaConnections"]["jellyfin"]),{"app","connection"})
        self.assertNotIn("effective",item)
        self.assertNotIn("private",json.dumps(report))
        row = next(r for r in report["rows"] if r["target"] == self.draft["target"])
        self.assertIsNone(row["stored"])
        self.assertEqual((row["effective"],row["desired"],row["lastApplied"]),("false","true","true"))
        self.assertEqual(row["status"],"Drift")
        self.assertTrue(row["review"])
        self.assertEqual(self.write.call_count,1)

    def test_windows_precedence_distinguishes_unset_override_and_unexplained_readback(self):
        settings.initialize_settings(self.db)
        def read():
            with patch("control.startup_state",return_value={"rows":[],"broker":False}), patch("compose.registry",return_value={}):
                report = registry.read(self.db,lambda:[],{},variables_only=True)
            return {r["scope"]:r for r in report["rows"] if r["key"]==self.key}
        self.assertEqual(read()["Machine"]["status"],"Unset")
        self.values["machine"] = "true"
        self.assertEqual(read()["Machine"]["status"],"Overridden")
        plan = control.preview(self.db,dict(self.draft,value=None))["plan"]
        self.assertEqual((plan["effectiveBefore"],plan["effective"],plan["originAfter"]),("false","true","Machine"))
        self.values["user"] = None
        self.assertEqual(read()["User"]["status"],"Inherited")
        self.fresh.side_effect = lambda comparison=None: {self.key:"false"}
        unexpected = read()["User"]
        self.assertEqual((unexpected["effectiveSource"],unexpected["access"]),("Unverified","Read only"))
        self.assertTrue(unexpected["review"])
        with self.assertRaisesRegex(ValueError,"another override"):
            control.preview(self.db,dict(self.draft,observed=None))
        self.write.assert_not_called()

    def test_empty_directory_override_rechecks_both_scopes_and_restores_empty(self):
        settings.initialize_settings(self.db)
        key = "ANDROID_HOME"
        draft = dict(target="user/"+key,removeEmpty=True)
        with self.assertRaises(ValueError):
            control.preview(self.db,dict(draft,target="user/PATH"))
        state = dict(machine="Empty",user="Empty")
        def write(name,value):
            self.assertEqual(name,key)
            self.assertIn(value,("",None))
            state["user"] = "Absent" if value is None else "Empty"
        self.write.side_effect = write
        with patch.object(control,"override_scopes",side_effect=lambda k:state.copy()):
            preview = control.preview(self.db,draft)
            state["machine"] = "Present"
            with self.assertRaises(ValueError):
                control.apply(self.db,preview)
            self.write.assert_not_called()
            state["machine"] = "Empty"
            receipt = control.apply(self.db,preview)
            self.assertEqual(state["user"],"Absent")
            request = dict(id=receipt["id"],fingerprint=receipt["fingerprint"])
            restore = restore_preview(self.db,request,None)
            state["user"] = "Present"
            with self.assertRaises(ValueError):
                control.apply(self.db,restore)
            state["user"] = "Absent"
            self.assertEqual(control.apply(self.db,restore)["outcome"],"Verified")
            self.assertEqual(state["user"],"Empty")
            self.fresh.side_effect = lambda:{key:"Present"}
            with self.assertRaises(ValueError):
                control.preview(self.db,draft)

    def test_empty_group_rollback_and_restore_require_current_members(self):
        settings.initialize_settings(self.db)
        keys = ["FLUTTER_ROOT","NPU_GIT_MODEL"]
        targets = ["user/"+k for k in keys]
        state = dict.fromkeys(keys,"Empty")
        self.enterContext(patch.object(control,"override_scopes",side_effect=lambda k:dict(machine="Absent",user=state[k])))
        def write(key,value):
            if key==keys[1] and value is None and self.write.call_count==2:
                raise OSError()
            state[key] = "Absent" if value is None else "Empty"
        self.write.side_effect = write
        draft = dict(removeEmpty=targets)
        with self.assertRaises(ValueError):
            control.preview(self.db,dict(removeEmpty=targets*2))
        with self.assertRaisesRegex(ValueError,"Rolled back"):
            control.apply(self.db,control.preview(self.db,draft))
        self.assertEqual(state,dict.fromkeys(keys,"Empty"))
        result = control.apply(self.db,control.preview(self.db,draft))
        self.assertEqual(state,dict.fromkeys(keys,"Absent"))
        request = dict(id=result["receipts"][1]["id"],fingerprint=result["fingerprint"])
        restore = restore_preview(self.db,request,None)
        restored = control.apply(self.db,restore)
        self.assertEqual(state,dict.fromkeys(keys,"Empty"))
        request = dict(id=restored["receipts"][1]["id"],fingerprint=restored["fingerprint"])
        control.apply(self.db,control.preview(self.db,dict(target=targets[0],removeEmpty=True)))
        with self.assertRaises(ValueError):
            restore_preview(self.db,request,None)

    def test_windows_scopes_merge_case_and_keep_untyped_values_private(self):
        def fresh(*,comparison):
            comparison.update(PATH="Differs",TOKEN="Matches",BLANK="Session only")
            return {self.key:"false","PATH":"Present","TOKEN":"private","BLANK":"Empty"}
        self.fresh.side_effect = fresh
        observed = control.registry(self.db,include_session=True)
        self.assertNotIn("private",str(observed))
        windows = dict(environment=dict(machine=["Path"],user=["PATH"],process=["path","TOKEN"]))
        index = dict(rows=[dict(row,adapter="windows",scope=row["scope"].title(),access="Edit")
                           for row in observed["rows"]],session=observed["session"],collectorComparison=observed["collectorComparison"])
        rows = registry.windows_scopes(windows,index,False)
        path, = [r for r in rows if r["key"]=="PATH"]
        self.assertEqual([path[k] for k in ("user","machine","session","probe")],["Present"]*4)
        self.assertEqual(path["collectorComparison"],"Differs")
        self.assertEqual(next(r for r in rows if r["key"]=="BLANK")["session"],"Empty")
        self.assertEqual(next(r for r in rows if r["key"]==self.key)["status"],"User")
        stale = next(r for r in registry.windows_scopes(windows,index,True) if r["key"]=="PATH")
        self.assertEqual((stale["probe"],stale["machine"],stale["session"]),("Unknown","Unknown","Present"))

    @patch.object(control,"machine_ready",return_value=False)
    def test_machine_override_and_incomplete_recovery(self,ready):
        draft = dict(self.draft,target="machine/"+self.key,observed=None)
        offline = control.preview(self.db,draft)
        self.assertNotIn("fingerprint",offline)
        ready.return_value = True
        with self.assertRaisesRegex(ValueError,"Preview only"):
            control.apply(self.db,offline)
        request = control.preview(self.db,draft)
        ready.return_value = False
        with self.assertRaisesRegex(ValueError,"broker"):
            control.apply(self.db,request)
        self.machine.assert_not_called()
        self.assertIsNone(control.latest(self.db,draft["target"]))
        ready.return_value = True
        self.assertEqual(request["plan"]["effective"],"false")
        self.assertEqual((request["plan"]["originBefore"],request["plan"]["originAfter"]),("User","User"))
        self.machine.side_effect = lambda p,h: self.values.update(machine="false")
        with self.assertRaisesRegex(ValueError, "Recovery required"):
            control.apply(self.db, request)
        self.write.assert_not_called()
        with self.assertRaisesRegex(ValueError, "interrupted"):
            control.preview(self.db, dict(self.draft,target="machine/"+self.key,version=1))

    def test_interrupted_approval_requires_fresh_adoption(self):
        settings.initialize_settings(self.db)
        request = control.preview(self.db,self.draft)
        def interrupted(key,value):
            self.values["user"] = value
            raise RuntimeError
        self.write.side_effect = interrupted
        with self.assertRaises(RuntimeError):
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


    def test_wud_times_need_schedule_broker_and_verified_next_start(self):
        settings.initialize_settings(self.db)
        task = dict(key="wudLater",name="WUD",publisher="V19",path="runner",delay="07:12 / 19:12",requiresRunner27=True,
                    idle=True,nextMatches=True,binding="A"*64,enabled=False)
        state = dict(rows=[task],broker=True,serviceBroker=True)
        self.enterContext(patch.object(control,"startup_state",return_value=state))
        draft = dict(target="startup/wudLater",version=0,action="set",observed=False,value=True,binding=task["binding"])
        offline = control.startup_preview(self.db,draft)
        self.assertTrue(offline["plan"]["previewOnly"])
        self.assertTrue(offline["plan"]["requiresRunner27"])
        state["wudBroker"] = True
        reviewed = control.startup_preview(self.db,draft)
        self.assertEqual(reviewed["plan"]["times"]["late"],["10:32:30","22:32:30"])
        with patch.dict(task,nextMatches=False), self.assertRaises(ValueError):
            control.apply(self.db,reviewed)
        self.machine.assert_not_called()
        self.machine.side_effect = lambda p,h: task.update(enabled=p["after"])
        result = control.apply(self.db,reviewed)
        self.assertEqual(result["outcome"],"Verified")
        self.assertIs(control.startup_registry(self.db)["rows"][0]["restore"],False)

    def test_service_delay_requires_fresh_preview_and_capable_broker(self):
        settings.initialize_settings(self.db)
        service = dict(key="jellyfinDelay", name="JellyfinServer", publisher="test", path="test",
                       delay="Next boot", idle=True, binding="A"*64, enabled=False)
        state = dict(rows=[service], broker=True)
        self.enterContext(patch.object(control,"startup_state",return_value=state))
        draft = dict(target="startup/jellyfinDelay",version=0,action="set",observed=False,value=True,
                     binding=service["binding"])
        offline = control.startup_preview(self.db,draft)
        self.assertEqual(offline["plan"]["setting"],"delayed")
        state["serviceBroker"] = True
        with self.assertRaisesRegex(ValueError,"Preview only"):
            control.apply(self.db,offline)
        reviewed = control.startup_preview(self.db,draft)
        with patch.dict(state,serviceBroker=False), self.assertRaisesRegex(ValueError,"broker"):
            control.apply(self.db,reviewed)
        self.machine.assert_not_called()
        self.machine.side_effect = lambda p,h: service.update(enabled=p["after"])
        result = control.apply(self.db,reviewed)
        receipt = dict(id=result["id"],fingerprint=result["fingerprint"])
        with patch.dict(state,serviceBroker=False):
            self.assertNotIn("fingerprint",restore_preview(self.db,receipt,None))
        control.apply(self.db,restore_preview(self.db,receipt,None))
        self.assertFalse(service["enabled"])

    def test_startup_binding_running_approval_and_verified_reversal(self):
        settings.initialize_settings(self.db)
        task = dict(key="toolbox", name="test", publisher="test", path="test", delay="PT2M",
                    idle=True, binding="A"*64, enabled=False)
        state = dict(rows=[task], broker=True)
        self.enterContext(patch.object(control, "startup_state", return_value=state))
        draft = dict(target="startup/toolbox", version=0, action="set", observed=False, value=True,
                     binding=task["binding"])
        request = control.startup_preview(self.db,draft)
        for override in [dict(idle=False),dict(binding="B"*64),dict(enabled=True),dict(unavailable=True)]:
            with patch.dict(task,override), self.assertRaises(ValueError):
                control.apply(self.db,request)
        with patch.dict(state,broker=False), self.assertRaisesRegex(ValueError,"broker"):
            control.apply(self.db,request)
        self.machine.assert_not_called()
        self.machine.side_effect = lambda p,h: task.update(enabled=p["after"])
        self.assertEqual(control.apply(self.db,request)["outcome"],"Verified")
        self.assertIs(control.startup_registry(self.db)["rows"][0]["restore"], False)
        receipt = dict(id=1,fingerprint=request["fingerprint"])
        with patch.dict(state,broker=False):
            self.assertNotIn("fingerprint",restore_preview(self.db,receipt,None))
        rollback = restore_preview(self.db,receipt,None)
        control.apply(self.db,rollback)
        self.assertFalse(task["enabled"])
        with self.assertRaisesRegex(ValueError,"Stale"):
            control.apply(self.db,request)
        self.assertEqual(self.machine.call_count,2)
        with patch.dict(task,binding="B"*64), self.assertRaisesRegex(ValueError,"Tracked source changed"):
            control.startup_preview(self.db,dict(draft,version=2,binding=task["binding"]))
        self.machine.side_effect = control.BrokerUncertain("timeout")
        with self.assertRaisesRegex(ValueError,"Recovery required"):
            control.apply(self.db,control.startup_preview(self.db,dict(draft,version=2)))
        with self.assertRaisesRegex(ValueError,"interrupted"):
            control.startup_preview(self.db,dict(draft,version=3))


class TransferSettings(unittest.TestCase):
    def test_api_key_scope_live_limits_and_verified_restore(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        self.addCleanup(connections.pending.clear)
        control.initialize(db)
        settings.initialize_settings(db)
        docker = lambda: [["id","/qbittorrent","image","lscr.io/linuxserver/qbittorrent@sha256:"+"a"*64,
                            "running",None,None,None,None,{},{"9432/tcp":[{"HostIp":"127.0.0.1","HostPort":"9432"}]},
                            [{"Destination":"/config","Type":"bind","Source":str(qbittorrent.ROOT)}]]]
        saved = dict(dl_limit=120,up_limit=40,alt_dl_limit=5,alt_up_limit=0)
        queue = dict(downloads=15,uploads=10,active=25,queue=True)
        key = "qbt_"+"X"*28
        writes = []
        def respond(binding,token,path,values=None):
            self.assertEqual(token,key)
            if path=="app/preferences":
                return json.dumps({qbittorrent.QUEUE[k]:v for k,v in queue.items()} | {"other":"private-preference"})
            if path=="app/setPreferences":
                self.assertEqual(set(values),{"downloads"})
                queue.update(values)
                return ""
            if values:
                self.assertEqual(path,"transfer/setSpeedLimits")
                saved.update(values)
                writes.append(values)
                if len(writes)==1:
                    raise TimeoutError
                return ""
            return {"app/version":"v5.3.1","app/webapiVersion":"2.16.2","transfer/speedLimitsMode":"0",
                    "transfer/getSpeedLimits":json.dumps({k:v*1024 for k,v in saved.items()}),
                    "transfer/info":json.dumps(dict(dl_rate_limit=saved["dl_limit"]*1024,up_rate_limit=40960,
                                                    dl_info_speed=0,up_info_speed=0))}[path]
        self.enterContext(patch.object(qbittorrent,"stored",side_effect=lambda:{**saved,**queue}))
        self.enterContext(patch.object(qbittorrent,"request",side_effect=respond))
        self.assertFalse(media.transfer_row(db,docker(),docker)[0]["supported"])
        draft = dict(action="connect",version=0,key=key,days=1)
        connect = connections.preview(db,qbittorrent,draft,docker)
        with self.assertRaises(ValueError):
            connections.apply(db,seerr,connect,docker)
        connections.apply(db,qbittorrent,connect,docker)
        row,_ = media.verified_read(db,"qbittorrent",docker)
        change = dict(app="qbittorrent",source=row["source"],revision=0,action="set",values=dict(saved,dl_limit=100))
        with self.assertRaisesRegex(ValueError,"Rolled back"):
            media.apply(db,media.preview(db,change,docker),docker)
        self.assertEqual(saved["dl_limit"],120)
        change["revision"] = control.latest(db,"media/qbittorrent")[0]
        approved = media.preview(db,change,docker)
        self.assertEqual(media.apply(db,approved,docker)["outcome"],"Verified")
        renewed = dict(row,connection=dict(row["connection"],version=2),alternative=not row["alternative"])
        self.assertFalse(media.owner_changed(approved["plan"],renewed))
        self.assertNotEqual(media.instance(renewed),approved["plan"]["instance"])
        current,_ = media.verified_read(db,"qbittorrent",docker,"queue")
        draft = dict(app="qbittorrent",section="queue",action="set",source=current["source"],revision=0,
                     values=dict(queue,downloads=12))
        plan = media.preview(db,draft,docker)
        queue["active"] = 24
        with self.assertRaisesRegex(ValueError,"Stale"):
            media.apply(db,plan,docker)
        queue["active"] = 25
        receipt = media.apply(db,plan,docker)
        self.assertEqual(queue["downloads"],12)
        current,_ = media.verified_read(db,"qbittorrent",docker,"queue")
        draft.update(source=current["source"],revision=receipt["id"],values=plan["plan"]["before"])
        self.assertEqual(media.apply(db,media.preview(db,draft,docker),docker)["outcome"],"Verified")
        self.assertEqual(queue["downloads"],15)
        self.assertNotIn(b"private-preference",db.serialize())
        self.assertEqual(saved["dl_limit"],100)
        self.assertNotIn(key.encode(),db.serialize())


class SeerrSettings(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        control.initialize(self.db)
        settings.initialize_settings(self.db)
        self.row = ["runtime","/seerr","image","ghcr.io/seerr-team/seerr:latest","running",
                    None,None,None,None,{},{"5055/tcp":[{"HostIp":"127.0.0.1","HostPort":"9535"}]},
                    [{"Destination":"/app/config","Type":"volume","Name":"local-seerr-data"}]]
        self.docker = lambda: [self.row]
        self.values = dict(hideAvailable=False,hideRequested=False,hideBlocklisted=True)
        self.writes = []
        self.key = "private-seerr-fixture"
        self.enterContext(patch.object(seerr,"request",side_effect=self.respond))
        self.addCleanup(connections.pending.clear)

    def respond(self,binding,resource,token=None,changes=None):
        if resource == "status?checkUpdateAvailable=false":
            return dict(version="3.5.2")
        if resource == "settings/public":
            return dict(self.values,initialized=True)
        self.assertEqual(resource,"settings/main")
        self.assertEqual(token,self.key)
        if changes:
            self.writes.append(changes)
            self.values.update(changes)
        return dict(self.values,apiKey=self.key,extra="private")

    def test_renewal_checks_expiry_and_instance_and_reopens_expired_alert(self):
        import monitoring
        monitoring.initialize(self.db)
        def preview(**draft):
            return connections.preview(self.db,seerr,draft,self.docker)
        def apply(approval):
            return connections.apply(self.db,seerr,approval,self.docker)
        def alerts(at):
            with self.db:
                monitoring.connection_alerts(self.db,at)
            return self.db.execute("SELECT symptom,outcome FROM incidents ORDER BY id").fetchall()
        first = preview(action="connect",version=0,days=30,key=self.key)
        apply(first)
        end = first["plan"]["deadline"]
        self.assertFalse(alerts(end-4*86400))
        self.assertEqual(alerts(end-3600),[("Local API access expires soon",None)])
        self.assertEqual(len(alerts(end-1800)),1)
        renewal = preview(action="renew",version=1,days=90)
        self.assertNotIn(self.key,str(renewal))
        self.row[0] = "replacement"
        with self.assertRaises(ValueError):
            apply(renewal)
        self.row[0] = "runtime"
        with patch("connections.time.time",return_value=end):
            with self.assertRaises(ValueError):
                preview(action="renew",version=1,days=90)
        renewal = preview(action="renew",version=1,days=90)
        apply(renewal)
        self.assertEqual(alerts(end-600)[0][1],"Recovered")
        self.assertEqual(alerts(renewal["plan"]["deadline"]-60)[-1][0],"Local API access expires soon")
        warning = monitoring.history(self.db)["incidents"][0]
        monitoring.acknowledge(self.db,dict(id=warning["id"],opened=warning["opened"]))
        self.assertEqual(alerts(renewal["plan"]["deadline"])[-2:],
                         [("Local API access expires soon","Expired"),("Local API access expired",None)])
        self.assertIsNone(monitoring.history(self.db)["incidents"][0]["acknowledged"])
        self.assertEqual(connections.connection(self.db,seerr)["version"],2)
        self.assertNotIn(self.key.encode(),self.db.serialize())
        self.assertFalse(self.writes)

    def test_saved_key_can_drop_its_expiry_only_via_a_verified_renewal(self):
        first = connections.preview(self.db,seerr,dict(action="connect",version=0,key=self.key,days=1),self.docker)
        connections.apply(self.db,seerr,first,self.docker)
        renewal = connections.preview(self.db,seerr,dict(action="renew",version=1,days=0),self.docker)
        self.assertTrue(renewal["plan"]["noExpiry"])
        self.assertFalse(connections.connection(self.db,seerr)["noExpiry"])
        connections.apply(self.db,seerr,renewal,self.docker)
        with patch("connections.time.time",return_value=first["plan"]["deadline"]+1):
            self.assertTrue(media.seerr_row(self.db,self.docker())[0]["supported"])
            self.assertTrue(connections.connection(self.db,seerr)["noExpiry"])
            with self.assertRaises(ValueError):
                connections.preview(self.db,seerr,dict(action="renew",version=2,days=90),self.docker)
        limit = connections.preview(self.db,seerr,dict(action="limit",version=2,days=7),self.docker)
        connections.apply(self.db,seerr,limit,self.docker)
        saved = connections.connection(self.db,seerr)
        self.assertEqual(saved["deadline"],limit["plan"]["deadline"])
        self.assertLessEqual(saved["linkedAt"],saved["changedAt"])
        with self.assertRaises(ValueError):
            connections.preview(self.db,seerr,dict(action="connect",version=3,key="invalid-replacement",days=7),self.docker)
        self.assertEqual(saved,connections.connection(self.db,seerr))
        self.assertNotIn(self.key.encode(),self.db.serialize())

    def test_seerr_reference_only_opens_after_approval_and_stays_bound(self):
        self.row[0],self.row[2] = "a"*64,seerr.LOCAL_IMAGE
        draft = dict(action="local",version=0,days=30)
        with patch.object(seerr,"run",return_value="b"*64) as execute:
            request = connections.preview(self.db,seerr,draft,self.docker)
            execute.assert_not_called()
            self.row[0] = "c"*64
            with self.assertRaises(ValueError):
                connections.apply(self.db,seerr,request,self.docker)
            execute.assert_not_called()
            approval = connections.preview(self.db,seerr,draft,self.docker)
            connections.apply(self.db,seerr,approval,self.docker)
            row = media.seerr_row(self.db,self.docker())[0]
            self.assertTrue(row["connection"]["containerKey"])
            self.assertNotIn("b"*64,str(control.receipts(self.db))+str(row))
            execute.return_value = "d"*64
            with self.assertRaises(ValueError):
                media.verified_read(self.db,"seerr",self.docker)
            with self.assertRaises(ValueError):
                connections.preview(self.db,seerr,dict(draft,version=1),self.docker)
            relink = dict(draft,action="relink",version=1,days=0)
            execute.reset_mock()
            retry = connections.preview(self.db,seerr,relink,self.docker)
            execute.assert_not_called()
            execute.side_effect = ["d"*64,"e"*64]
            with self.assertRaises(ValueError):
                connections.apply(self.db,seerr,retry,self.docker)
            self.assertEqual(connections.connection(self.db,seerr)["version"],1)
            execute.side_effect = None
            retry = connections.preview(self.db,seerr,relink,self.docker)
            connections.apply(self.db,seerr,retry,self.docker)
            current = connections.connection(self.db,seerr)
            self.assertTrue(current["containerKey"])
            self.assertTrue(current["noExpiry"])
            with patch("connections.time.time",return_value=4102444800):
                media.verified_read(self.db,"seerr",self.docker)
                execute.return_value = "f"*64
                with self.assertRaises(ValueError):
                    media.verified_read(self.db,"seerr",self.docker)
            self.assertEqual(current["version"],2)
            self.assertNotIn("d"*64,str(control.receipts(self.db))+str(retry))
            with self.assertRaises(ValueError):
                connections.preview(self.db,seerr,dict(action="disconnect",version=1),self.docker)

    def test_scoped_connection_expiry_replacement_and_disconnect(self):
        draft = dict(action="connect",days=1,version=0,key=self.key)
        approval = connections.preview(self.db,seerr,draft,self.docker)
        self.assertNotIn(self.key,str(approval))
        self.assertFalse(media.seerr_row(self.db,self.docker())[0]["supported"])
        connections.apply(self.db,seerr,approval,self.docker)
        with self.assertRaises(ValueError):
            connections.apply(self.db,seerr,approval,self.docker)
        self.assertNotIn(self.key.encode(),self.db.serialize())
        with self.assertRaises(ValueError):
            connections.preview(self.db,seerr,dict(action="relink",version=1,days=30),self.docker)
        self.assertNotIn("private",str(control.receipts(self.db)))
        with patch("connections.time.time",return_value=approval["plan"]["deadline"]):
            self.assertFalse(media.seerr_row(self.db,self.docker())[0]["supported"])
            with self.assertRaises(ValueError):
                media.verified_read(self.db,"seerr",self.docker)
        self.row[0] = "replaced"
        self.assertFalse(media.seerr_row(self.db,self.docker())[0]["supported"])
        retry = connections.preview(self.db,seerr,dict(draft,version=1),self.docker)
        self.row[0] = "different"
        with self.assertRaises(ValueError):
            connections.apply(self.db,seerr,retry,self.docker)
        self.assertEqual(connections.connection(self.db,seerr)["version"],1)
        self.key += "-rotated"
        retry = connections.preview(self.db,seerr,dict(draft,version=1,key=self.key),self.docker)
        connections.apply(self.db,seerr,retry,self.docker)
        self.assertEqual(connections.connection(self.db,seerr)["version"],2)
        offline = lambda: []
        remove = connections.preview(self.db,seerr,dict(action="disconnect",version=2),offline)
        connections.apply(self.db,seerr,remove,offline)
        self.assertIsNone(self.db.execute("SELECT sealed FROM connections").fetchone()[0])
        self.assertFalse(self.writes)

    def test_partial_update_and_conditional_rollback(self):
        approval = connections.preview(self.db,seerr,dict(action="connect",version=0,key=self.key,days=30),self.docker)
        connections.apply(self.db,seerr,approval,self.docker)
        row = media.seerr_row(self.db,self.docker())[0]
        values = dict(row["values"],hideRequested=True)
        draft = dict(app="seerr",source=row["source"],revision=0,action="set",values=values)
        with self.assertRaises(ValueError):
            media.preview(self.db,dict(draft,values=dict(values,hideBlocklisted=False)),self.docker)
        approved = media.preview(self.db,draft,self.docker)
        self.assertNotIn("private",str(approved))
        def interrupted(*args):
            result = self.respond(*args)
            if len(self.writes) == 1 and len(args) == 4:
                raise TimeoutError()
            return result
        with patch.object(seerr,"request",side_effect=interrupted),self.assertRaisesRegex(ValueError,"Rolled back"):
            media.apply(self.db,approved,self.docker)
        self.assertEqual(self.writes,[{"hideRequested":True},{"hideRequested":False}])
        self.assertTrue(self.values["hideBlocklisted"])
        self.assertNotIn("private",str(control.receipts(self.db)))


class NativeMediaRequest(unittest.TestCase):
    def test_everything_requires_current_broker_and_same_binary_and_pid(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        service = dict(name="Everything",state="Running",pid=12,binding="original")
        state = dict(rows=[service],jellyfinBroker=True)
        request = dict(service="Everything",action="restart")
        with patch.object(control,"startup_state",return_value=state), patch.object(control,"write_machine") as write:
            with self.assertRaises(ValueError):
                media.service_preview(db,dict(request,service="Other"))
            self.assertNotIn("fingerprint",media.service_preview(db,request))
            state["everythingBroker"] = True
            approval = media.service_preview(db,request)
            for change in [dict(binding="replacement"),dict(pid=13)]:
                with patch.dict(service,change), self.assertRaises(ValueError):
                    media.service_apply(db,approval)
            write.assert_not_called()
            write.side_effect = lambda plan,fp: service.update(pid=14)
            self.assertEqual(media.service_apply(db,approval)["outcome"],"Verified")
            self.assertEqual(write.call_args.args[0]["key"],"everythingService")
            service.update(name="WSearch")
            request.update(service="WSearch")
            self.assertNotIn("fingerprint",media.service_preview(db,request))
            state["searchBroker"] = True
            approval = media.service_preview(db,request)
            write.side_effect = lambda plan,fp: service.update(pid=15)
            self.assertEqual(media.service_apply(db,approval)["outcome"],"Verified")
            self.assertEqual(write.call_args.args[0]["key"],"searchService")

    def test_jellyfin_service_rechecks_playback_and_pid_and_does_not_retry_failed_start(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        service = dict(key="jellyfinDelay",state="Running",pid=123,name="JellyfinServer",binding="build")
        state = dict(rows=[service],jellyfinBroker=True)
        item = dict(source="source",binding={},stored={},runtime={},playback=0)
        with patch.object(control,"startup_state",return_value=state), patch.object(control,"write_machine") as write, \
                patch.object(media,"jellyfin_row",return_value=item), patch.object(media,"jellyfin_live"), \
                patch.object(connections,"connection",return_value=dict(state="Configured",version=4)):
            approval = media.service_preview(db,{"action":"restart"})
            item["playback"] = 1
            with self.assertRaisesRegex(ValueError,"Playback"):
                media.service_apply(db,approval)
            item["playback"] = 0
            service["pid"] = 124
            with self.assertRaisesRegex(ValueError,"state changed"):
                media.service_apply(db,approval)
            write.assert_not_called()
            service.update(pid=0,state="Stopped")
            approval = media.service_preview(db,{"action":"start"})
            write.side_effect = control.BrokerUncertain()
            with self.assertRaises(control.BrokerUncertain):
                media.service_apply(db,approval)
            self.assertEqual(control.latest(db,"service/JellyfinServer")[2],"Recovery required")
            with self.assertRaises(ValueError):
                media.service_apply(db,approval)
            write.assert_called_once()

    def test_jellyfin_restart_rechecks_authenticated_preferences_after_start(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        service = dict(name="JellyfinServer",state="Running",pid=123,binding="build")
        item = dict(source="source",binding={},stored={},runtime={},playback=0)
        def restart(*args):
            service.update(pid=124)
            item.update(runtime={"MinResumePct":5})
        with patch.object(control,"startup_state",return_value=dict(rows=[service],jellyfinBroker=True)), \
                patch.object(control,"write_machine",side_effect=restart) as write, \
                patch.object(media,"jellyfin_row",return_value=item), patch.object(media,"jellyfin_live") as live, \
                patch.object(connections,"connection",return_value=dict(state="Configured",version=4)):
            approval = media.service_preview(db,{"action":"restart"})
            self.assertEqual(media.service_apply(db,approval)["outcome"],"Recovery required")
            self.assertEqual(live.call_count,3)
            write.assert_called_once()

    def test_jellyfin_start_needs_both_windows_and_public_server_verification(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        service = dict(key="jellyfinDelay",state="Stopped",pid=0,name="JellyfinServer",binding="build")
        state = dict(rows=[service],jellyfinBroker=False)
        with patch.object(control,"startup_state",return_value=state), patch.object(control,"write_machine") as write, \
                patch.object(media,"jellyfin_row",return_value=dict(source="source")):
            request = {"action":"start"}
            self.assertNotIn("fingerprint",media.service_preview(db,request))
            state["jellyfinBroker"] = True
            approval = media.service_preview(db,request)
            write.side_effect = lambda *args: service.update(pid=123,state="Running")
            self.assertEqual(media.service_apply(db,approval)["outcome"],"Verified")
            with self.assertRaises(ValueError):
                media.service_apply(db,approval)
            write.assert_called_once()

    def test_jellyfin_live_review_rejects_unknown_owner_and_discards_session_details(self):
        stored = dict.fromkeys(media.JELLYFIN_FIELDS,5)
        binding = {"service":"test"}
        with patch("media.http.client.HTTPConnection") as client, patch("media.run") as owner, \
             patch.object(media.Jellyfin,"endpoint",return_value=binding):
            conn = client.return_value
            conn.sock.getsockname.return_value = ("127.0.0.1",12345)
            owner.return_value = ""
            with self.assertRaises(ValueError):
                media.Jellyfin.authenticate(binding,stored,"private")
            conn.request.assert_not_called()
            owner.return_value = "Verified"
            reply = conn.getresponse.return_value
            reply.status = 200
            reply.headers.get_content_type.return_value = "application/json"
            reply.read.side_effect = [json.dumps(dict(stored,extra="private")).encode(),
                                      b'[{"Id":"private","NowPlayingItem":{"Name":"private"}}]']
            result = media.Jellyfin.authenticate(binding,stored,"private")
            self.assertEqual(result["runtime"],stored)
            self.assertEqual((result["sessions"],result["playback"]),(1,1))
            self.assertNotIn("private",str(result))
            self.assertIn('Token="private"',conn.request.call_args.kwargs["headers"]["Authorization"])
            payload = json.dumps(stored).encode()
            for status in (200,204):
                reply.read.side_effect = [payload,b'[]',payload]
                conn.getresponse.side_effect = [reply,reply,reply,type("Write",(),{"status":status})()]
                media.Jellyfin.authenticate(binding,stored,"private",change=(stored,stored,None,"resume"))
                self.assertIn('Token="private"',conn.request.call_args.args[-1]["Authorization"])

    def test_jellyfin_sections_recheck_playback_preserve_other_settings_and_restore(self):
        import time
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        settings.initialize_settings(db)
        config = dict.fromkeys(media.JELLYFIN_FIELDS,5)
        config.update(MaxResumePct=95,Other="private")
        sessions = []
        def public():
            stored = {k:config[k] for k in media.JELLYFIN_FIELDS}
            return dict(app="jellyfin",version="12.4.0",stored=stored,binding={"service":"test"})
        self.enterContext(patch.object(media,"jellyfin_row",side_effect=public))
        self.enterContext(patch.object(connections,"connection",return_value=dict(state="Configured",version=1,deadline=time.time()+3600)))
        self.enterContext(patch.object(connections,"verified_key",return_value="private"))
        self.enterContext(patch("media.run",return_value="Verified"))
        conn = self.enterContext(patch("media.http.client.HTTPConnection")).return_value
        conn.sock.getsockname.return_value = ("127.0.0.1",12345)
        reply = conn.getresponse.return_value
        reply.headers.get_content_type.return_value = "application/json"
        def request(method,path,body=None,headers=None):
            reply.status = 200
            if method=="POST":
                self.assertEqual(path,"/System/Configuration")
                config.clear()
                config.update(json.loads(body))
                reply.status = 204
            reply.read.return_value = json.dumps(sessions if path=="/Sessions" else config).encode()
        conn.request.side_effect = request
        item,_ = media.verified_read(db,"jellyfin",None,"resume")
        draft = dict(action="set",app="jellyfin",section="resume",source=item["source"],revision=0,
                     values=dict(item["values"],MinResumePct=8))
        with self.assertRaises(ValueError):
            media.preview(db,dict(draft,values=dict(draft["values"],MaxResumePct=7)),None)
        approval = media.preview(db,draft,None)
        sessions.append({"Id":"private","NowPlayingItem":{}})
        with self.assertRaises(ValueError):
            media.apply(db,approval,None)
        sessions.clear()
        config["Other"]="changed"
        with self.assertRaises(ValueError):
            media.apply(db,approval,None)
        self.assertFalse(any(c.args[0]=="POST" for c in conn.request.call_args_list))
        config["Other"]="private"
        result = media.apply(db,approval,None)
        self.assertEqual((result["outcome"],config["MinResumePct"],config["Other"]),("Verified",8,"private"))
        reverse = restore_preview(db,dict(id=result["id"],fingerprint=result["fingerprint"]),None)
        self.assertEqual(media.apply(db,reverse,None)["outcome"],"Verified")
        self.assertEqual(config["MinResumePct"],5)
        library,_ = media.verified_read(db,"jellyfin",None,"library")
        values = dict(library["values"],LibraryMonitorDelay=60,ActivityLogRetentionDays=30)
        draft = dict(draft,section="library",source=library["source"],values=values)
        for invalid in (dict(values,LogFileRetentionDays=0),dict(values,MinResumePct=7)):
            with self.assertRaises(ValueError):
                media.preview(db,dict(draft,values=invalid),None)
        approval = media.preview(db,draft,None)
        result = media.apply(db,approval,None)
        self.assertEqual((result["outcome"],config["ActivityLogRetentionDays"],config["MinResumePct"]),("Verified",30,5))
        reverse = restore_preview(db,dict(id=result["id"],fingerprint=result["fingerprint"]),None)
        self.assertEqual(media.apply(db,reverse,None)["outcome"],"Verified")
        self.assertEqual((config["LibraryMonitorDelay"],config["ActivityLogRetentionDays"]),(5,5))
        self.assertNotIn("private",json.dumps([item,approval,reverse,control.receipts(db)]))

    def test_jellyfin_tracks_only_reviewed_numeric_values_and_rechecks_the_file(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        control.initialize(db)
        settings.initialize_settings(db)
        body = "<ServerConfiguration>"+"".join(f"<{key}>5</{key}>" for key in media.JELLYFIN_FIELDS)
        body += "<Other>private</Other></ServerConfiguration>"
        file = self.enterContext(patch.object(media,"jellyfin_file",return_value=(body,"first")))
        client = self.enterContext(patch("media.http.client.HTTPConnection"))
        reply = client.return_value.getresponse.return_value
        reply.status = 200
        reply.headers.get_content_type.return_value = "application/json"
        reply.read.return_value = json.dumps(dict(ProductName="Jellyfin Server",Version="12.4.0",
            StartupWizardCompleted=True,Id="a"*32)).encode()
        item = media.jellyfin_row()
        self.assertFalse(item["supported"])
        draft = dict(action="adopt",app="jellyfin",revision=0,source=item["source"])
        with self.assertRaises(ValueError):
            media.preview(db,dict(draft,action="set",values=item["stored"]),None)
        approved = media.preview(db,draft,None)
        file.return_value = (body,"second")
        with self.assertRaisesRegex(ValueError,"Stale"):
            media.apply(db,approved,None)
        file.return_value = (body,"first")
        receipt = media.apply(db,approved,None)
        self.assertEqual(receipt["outcome"],"Adopted")
        self.assertEqual(media.desired_values(db,"media/jellyfin"),item["stored"])
        stop = dict(draft,action="external",revision=receipt["id"])
        media.apply(db,media.preview(db,stop,None),None)
        self.assertIsNone(media.desired_values(db,"media/jellyfin"))
        self.assertNotIn("private",json.dumps([item,approved,control.receipts(db)]))
        self.assertTrue(all(call.args==("GET","/System/Info/Public") for call in client.return_value.request.call_args_list))
        file.return_value = (body.replace("<Other>","<MinResumePct>7</MinResumePct><Other>"),"other")
        with self.assertRaises(ValueError):
            media.jellyfin_row()

    def test_accepted_response_is_only_valid_for_writes(self):
        with patch("media.credential",return_value="test"), patch("media.http.client.HTTPConnection") as client:
            response = client.return_value.getresponse.return_value
            response.status = 202
            response.headers.get_content_type.return_value = "application/json"
            response.read.return_value = b'{"id":1}'
            self.assertEqual(media.request("sonarr",dict(port=8989,api=3),"config/indexer/1",dict(id=1)),dict(id=1))
            with self.assertRaises(ValueError):
                media.request("sonarr",dict(port=8989,api=3),"config/indexer")


class MediaSettings(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(media,"jellyfin_file",side_effect=OSError))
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
        if path.startswith("config/mediamanagement"):
            if body:
                self.assertEqual(path,"config/mediamanagement/1")
                self.writes.append(body)
                self.imports = body.copy()
            return self.imports.copy()
        if path.startswith("config/downloadclient"):
            if body:
                self.assertEqual(path,"config/downloadclient/1")
                self.writes.append(body)
                self.download = body.copy()
            return self.download.copy()
        if path == "system/task":
            return [dict(taskName="RssSync",id=11,interval=self.interval,
                         lastExecution="2026-12-13T10:00:00Z",nextExecution="2026-12-13T12:00:00Z")]
        if path.startswith("config/indexer"):
            if body:
                self.assertEqual(path,"config/indexer/1")
                self.writes.append(body)
                self.indexer = body.copy()
                self.interval = body["rssSyncInterval"]
            return self.indexer.copy()
        if body:
            self.assertEqual(path,"config/ui/1")
            self.writes.append(body)
            self.config = body.copy()
        if path == "system/status":
            return self.status
        if path == "health":
            return self.health
        return self.config.copy()

    def display_group(self):
        settings.initialize_settings(self.db)
        self.updates = self.enterContext(patch.object(media,"check_updates"))
        other = self.container.copy()
        other[:4] = ["second","/local-prowlarr","image2","lscr.io/linuxserver/prowlarr:latest"]
        other[10] = {"9696/tcp":[{"HostIp":"127.0.0.1","HostPort":"9696"}]}
        other[11] = [dict(Type="bind",Destination="/config",Source=str(media.CONFIG/"prowlarr"))]
        self.docker = lambda:[self.container,other]
        self.configs = {"sonarr":self.config.copy(),"prowlarr":dict(self.config,theme="light")}
        self.failure = None
        def respond(app,binding,path,body=None):
            if path=="system/status":
                return dict(appName=app,version=media.APPS[app][2],isDocker=True)
            if path=="health":
                return []
            if body:
                self.assertEqual(path,"config/ui/1")
                self.writes.append(app)
                self.configs[app] = body.copy()
                if self.failure and app=="prowlarr" and body["theme"]=="dark":
                    if self.failure=="conflict":
                        self.configs["sonarr"]["uiLanguage"] = 2
                    raise TimeoutError
            return self.configs[app].copy()
        media.request.side_effect = respond
        changes = []
        for app in self.configs:
            row,_ = media.verified_read(self.db,app,self.docker)
            changes.append(dict(app=app,source=row["source"],revision=0,action="set",values=dict(row["values"],theme="dark")))
        return dict(changes=changes)

    def test_display_group_restore_and_stale_member(self):
        draft = self.display_group()
        with self.assertRaises(ValueError):
            media.preview(self.db,dict(changes=[draft["changes"][0]]*2),self.docker)
        approval = media.preview(self.db,draft,self.docker)
        self.configs["prowlarr"]["uiLanguage"] = 2
        with self.assertRaises(ValueError):
            media.apply(self.db,approval,self.docker)
        self.assertFalse(self.writes)
        self.configs["prowlarr"]["uiLanguage"] = 1
        result = media.apply(self.db,approval,self.docker)
        self.assertEqual([r["outcome"] for r in result["receipts"]],["Verified"]*2)
        with self.assertRaises(ValueError):
            media.apply(self.db,approval,self.docker)
        receipt = dict(id=result["receipts"][1]["id"],fingerprint=approval["fingerprint"])
        self.configs["sonarr"]["uiLanguage"] = 2
        with self.assertRaises(ValueError):
            restore_preview(self.db,receipt,self.docker)
        self.configs["sonarr"]["uiLanguage"] = 1
        undo = restore_preview(self.db,receipt,self.docker)
        self.assertNotEqual(undo["fingerprint"],approval["fingerprint"])
        media.apply(self.db,undo,self.docker)
        self.assertEqual([c["theme"] for c in self.configs.values()],["auto","light"])

    def test_display_group_partial_write_and_concurrent_change(self):
        draft = self.display_group()
        approval = media.preview(self.db,draft,self.docker)
        self.failure = "conflict"
        with self.assertRaisesRegex(ValueError,"Recovery required.*Rolled back"):
            media.apply(self.db,approval,self.docker)
        self.assertEqual(self.writes,["sonarr","prowlarr","prowlarr"])
        self.assertEqual(self.configs["sonarr"]["uiLanguage"],2)
        self.assertEqual(self.configs["prowlarr"]["theme"],"light")
        self.assertIsNone(control.tracked_plan(self.db,"media/sonarr"))

    def test_display_group_reverses_timed_out_write_in_reverse_order(self):
        approval = media.preview(self.db,self.display_group(),self.docker)
        self.failure = "timeout"
        with self.assertRaisesRegex(ValueError,"Rolled back.*Rolled back"):
            media.apply(self.db,approval,self.docker)
        self.assertEqual(self.writes,["sonarr","prowlarr","prowlarr","sonarr"])
        self.assertEqual([c["theme"] for c in self.configs.values()],["auto","light"])

    def test_maintenance_gate_distinguishes_sharing_conflict_from_missing_file(self):
        import _winapi
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            path = Path(folder).resolve()/"update.lock"
            with patch.dict(media.maintenance.LOCKS,{"Coordinator":path,"Managed update":path}):
                with self.assertRaisesRegex(ValueError,"Absent"):
                    media.check_updates()
                path.touch()
                handle = _winapi.CreateFile(str(path),_winapi.GENERIC_READ,0,0,_winapi.OPEN_EXISTING,0,0)
                try:
                    with self.assertRaisesRegex(ValueError,"Sharing conflict"):
                        media.check_updates()
                finally:
                    _winapi.CloseHandle(handle)
                media.check_updates()

    def test_display_group_busy_maintenance_blocks_writes_and_unsafe_rollback(self):
        draft = self.display_group()
        self.updates.side_effect = ValueError("WUD coordinator lock · Access denied. Check read permissions with the owner. Preview again.")
        blocked = media.preview(self.db,draft,self.docker)
        self.assertTrue(blocked["plan"]["previewOnly"])
        self.assertNotIn("fingerprint",blocked)
        self.assertEqual([i["after"]["theme"] for i in blocked["plan"]["changes"]],["dark","dark"])
        self.updates.side_effect = None
        with self.assertRaisesRegex(ValueError,"Preview only"):
            media.apply(self.db,blocked,self.docker)
        self.assertFalse(self.writes)
        approval = media.preview(self.db,draft,self.docker)
        self.updates.side_effect = [None,None,None,ValueError(),ValueError()]
        with self.assertRaisesRegex(ValueError,"Recovery required.*Cancelled before write"):
            media.apply(self.db,approval,self.docker)
        self.assertEqual(self.writes,["sonarr"])
        self.assertIsNone(control.tracked_plan(self.db,"media/sonarr"))
        control.check_recovery(control.latest(self.db,"media/prowlarr"),"set")
        with self.assertRaises(ValueError):
            control.check_recovery(control.latest(self.db,"media/sonarr"),"set")

    def indexer_group(self):
        settings.initialize_settings(self.db)
        self.enterContext(patch.object(media,"check_updates"))
        other = self.container.copy()
        other[:4] = ["music","/local-lidarr","image2","lscr.io/linuxserver/lidarr:latest"]
        other[10] = {"8686/tcp":[{"HostIp":"127.0.0.1","HostPort":"8686"}]}
        other[11] = [dict(Type="bind",Destination="/config",Source=str(media.CONFIG/"lidarr"))]
        docker = lambda:[self.container,other]
        intervals = {"sonarr":120,"lidarr":15}
        configs = {app:dict(id=1,minimumAge=3,maximumSize=0,retention=5,rssSyncInterval=n) for app,n in intervals.items()}
        self.lag = False
        def respond(app,binding,path,body=None):
            if path=="system/status":
                return dict(appName=app,version=media.APPS[app][2],isDocker=True)
            if path=="system/task":
                self.interval = intervals[app]
                return self.respond(app,binding,path)
            if path=="health":
                return []
            if path.startswith("config/downloadclient"):
                if body:
                    self.assertEqual(path,"config/downloadclient/1")
                    self.writes.append(app)
                    configs[app] = body.copy()
                return configs[app].copy()
            if body:
                self.assertEqual(path,"config/indexer/1")
                self.writes.append(app)
                configs[app] = body.copy()
                if not (self.lag and app=="lidarr" and body["rssSyncInterval"]==60):
                    intervals[app] = body["rssSyncInterval"]
            return configs[app].copy()
        media.request.side_effect = respond
        return docker,intervals,configs

    def test_retry_group_preserves_interactive_policy_and_rolls_back_in_reverse(self):
        docker,_,configs = self.indexer_group()
        changes = []
        for app in configs:
            configs[app] = dict(id=1,downloadClientWorkingFolders="",enableCompletedDownloadHandling=True,
                                autoRedownloadFailed=True,autoRedownloadFailedFromInteractiveSearch=app=="sonarr")
            row,_ = media.verified_read(self.db,app,docker,"retries")
            changes.append(dict(app=app,section="retries",action="set",source=row["source"],revision=0,
                                values=dict(row["values"],autoRedownloadFailed=False)))
        before = configs.copy()
        approval = media.preview(self.db,dict(changes=changes),docker)
        with patch("media.check_errors",side_effect=[None,ValueError,None,None]):
            with self.assertRaisesRegex(ValueError,"Rolled back.*Rolled back"):
                media.apply(self.db,approval,docker)
        self.assertEqual(self.writes,["sonarr","lidarr","lidarr","sonarr"])
        self.assertEqual(configs,before)

    def test_release_group_preserves_intervals_and_restores_individual_limits(self):
        docker,intervals,configs = self.indexer_group()
        configs["lidarr"].update(minimumAge=10,retention=90)
        before = {app:config.copy() for app,config in configs.items()}
        changes = []
        for app in intervals:
            row,_ = media.verified_read(self.db,app,docker,"limits")
            changes.append(dict(app=app,action="set",section="limits",revision=0,source=row["source"],
                                values=dict(row["values"],retention=30)))
        with self.assertRaisesRegex(ValueError,"separate plans"):
            media.preview(self.db,dict(changes=[changes[0],dict(changes[1],section="rss")]),docker)
        approval = media.preview(self.db,dict(changes=changes),docker)
        result = media.apply(self.db,approval,docker)
        self.assertEqual(configs,{app:dict(config,retention=30) for app,config in before.items()})
        receipt = dict(id=result["receipts"][0]["id"],fingerprint=approval["fingerprint"])
        undo = restore_preview(self.db,receipt,docker)
        configs["lidarr"]["rssSyncInterval"] = intervals["lidarr"] = 45
        with self.assertRaises(ValueError):
            media.apply(self.db,undo,docker)
        self.assertEqual(self.writes,["sonarr","lidarr"])
        configs["lidarr"]["rssSyncInterval"] = intervals["lidarr"] = 15
        media.apply(self.db,undo,docker)
        self.assertEqual(configs,before)

    def test_rss_group_restores_distinct_intervals_and_reverses_scheduler_lag(self):
        docker,intervals,configs = self.indexer_group()
        def preview():
            changes = []
            for app in intervals:
                row,_ = media.verified_read(self.db,app,docker,"rss")
                last = control.latest(self.db,"media/"+app+"/rss")
                changes.append(dict(app=app,action="set",section="rss",revision=last[0] if last else 0,
                                    source=row["source"],values=dict(rssSyncInterval=60)))
            return media.preview(self.db,dict(changes=changes),docker)
        approval = preview()
        with patch("media.other_indexer_change",return_value=(7,"{}","Verified")), self.assertRaisesRegex(ValueError,"Related indexer"):
            media.apply(self.db,approval,docker)
        self.assertFalse(self.writes)
        result = media.apply(self.db,approval,docker)
        self.assertEqual(intervals,{"sonarr":60,"lidarr":60})
        undo = restore_preview(self.db,dict(id=result["receipts"][1]["id"],fingerprint=approval["fingerprint"]),docker)
        media.apply(self.db,undo,docker)
        self.assertEqual(intervals,{"sonarr":120,"lidarr":15})
        self.assertTrue(all(c["retention"]==5 for c in configs.values()))
        self.lag = True
        self.writes.clear()
        with patch("media.time.sleep",side_effect=TimeoutError), self.assertRaisesRegex(ValueError,"Rolled back.*Rolled back"):
            media.apply(self.db,preview(),docker)
        self.assertEqual(self.writes,["sonarr","lidarr","lidarr","sonarr"])
        self.assertEqual({app:c["rssSyncInterval"] for app,c in configs.items()},intervals)

    def test_import_reserve_preserves_private_fields_and_checks_full_resource(self):
        settings.initialize_settings(self.db)
        self.imports = dict(id=1,minimumFreeSpaceWhenImporting=100,skipFreeSpaceCheckWhenImporting=False,
            autoUnmonitorPreviouslyDownloadedEpisodes=True,recycleBin="private",recycleBinCleanupDays=7,
            downloadPropersAndRepacks="preferAndUpgrade",createEmptySeriesFolders=True,deleteEmptyFolders=True,
            fileDate="none",rescanAfterRefresh="always",setPermissionsLinux=False,chmodFolder="755",chownGroup="",
            episodeTitleRequired="always",copyUsingHardlinks=True,useScriptImport=False,scriptImportPath="",
            importExtraFiles=False,extraFileExtensions="srt",enableMediaInfo=True)
        row,_ = media.verified_read(self.db,"sonarr",self.docker,"imports")
        draft = dict(self.draft,section="imports",source=row["source"],values=dict(minimumFreeSpaceWhenImporting=2048))
        check = self.enterContext(patch("media.check_updates",side_effect=ValueError("Busy")))
        self.assertNotIn("fingerprint",media.preview(self.db,draft,self.docker))
        check.side_effect = None
        approval = media.preview(self.db,draft,self.docker)
        self.assertNotIn("private",json.dumps(approval))
        self.imports["recycleBin"] = "changed"
        with self.assertRaises(ValueError):
            media.apply(self.db,approval,self.docker)
        self.imports["recycleBin"] = "private"
        self.imports["skipFreeSpaceCheckWhenImporting"] = True
        with self.assertRaises(ValueError):
            media.apply(self.db,approval,self.docker)
        self.assertFalse(self.writes)
        self.imports["skipFreeSpaceCheckWhenImporting"] = False
        original = self.imports.copy()
        result = media.apply(self.db,approval,self.docker)
        self.assertEqual(self.imports,{**original,**draft["values"]})
        undo = restore_preview(self.db,dict(id=result["id"],fingerprint=result["fingerprint"]),self.docker)
        restored = media.apply(self.db,undo,self.docker)
        self.assertEqual(self.imports,original)
        draft.update(revision=restored["id"],values=dict(row["values"],copyUsingHardlinks=False))
        change = media.preview(self.db,draft,self.docker)
        media.apply(self.db,change,self.docker)
        self.assertEqual(self.imports,{**original,"copyUsingHardlinks":False})
        self.imports["useScriptImport"] = True
        current,_ = media.verified_read(self.db,"sonarr",self.docker,"imports")
        with self.assertRaisesRegex(ValueError,"Custom import"):
            media.preview(self.db,dict(draft,revision=control.latest(self.db,"media/sonarr/imports")[0],
                source=current["source"],values=row["values"]),self.docker)

    def test_download_retries_preserve_unrelated_fields_and_reject_changed_source(self):
        self.download = dict(id=1,downloadClientWorkingFolders="private",enableCompletedDownloadHandling=True,
                             autoRedownloadFailed=True,autoRedownloadFailedFromInteractiveSearch=True)
        row,_ = media.verified_read(self.db,"sonarr",self.docker,"retries")
        draft = dict(self.draft,section="retries",source=row["source"],values=dict(row["values"],autoRedownloadFailed=False))
        approval = media.preview(self.db,draft,self.docker)
        self.assertNotIn("private",json.dumps(approval))
        self.download["enableCompletedDownloadHandling"] = False
        with self.assertRaises(ValueError):
            media.apply(self.db,approval,self.docker)
        self.assertFalse(self.writes)
        self.download["enableCompletedDownloadHandling"] = True
        with patch("media.check_errors",side_effect=[ValueError,None]):
            with self.assertRaisesRegex(ValueError,"Rolled back"):
                media.apply(self.db,approval,self.docker)
        self.assertEqual([w["autoRedownloadFailed"] for w in self.writes],[False,True])
        self.assertTrue(all(w["downloadClientWorkingFolders"]=="private" for w in self.writes))

    def test_rss_interval_checks_scheduler_and_restores_only_matching_config(self):
        self.interval = 120
        self.indexer = dict(id=1,minimumAge=3,maximumSize=0,retention=0,rssSyncInterval=120)
        row,_ = media.verified_read(self.db,"sonarr",self.docker,"rss")
        draft = dict(self.draft,section="rss",source=row["source"],values=dict(rssSyncInterval=60))
        for invalid in (0,121,False):
            with self.assertRaises(ValueError):
                media.preview(self.db,dict(draft,values=dict(rssSyncInterval=invalid)),self.docker)
        approval = media.preview(self.db,draft,self.docker)
        self.interval = 90
        with self.assertRaises(ValueError):
            media.apply(self.db,approval,self.docker)
        self.assertFalse(self.writes)
        self.interval = 120
        self.assertEqual(media.apply(self.db,approval,self.docker)["outcome"],"Verified")
        self.assertEqual((self.interval,self.indexer["minimumAge"]),(60,3))
        self.assertIsNone(control.latest(self.db,"media/sonarr"))
        row = media.registry(self.db,self.docker())["apps"][0]["rss"]
        undo = dict(draft,source=row["source"],revision=row["revision"],values=row["restore"])
        with patch("media.wait_for_interval",side_effect=[ValueError,None]):
            with self.assertRaisesRegex(ValueError,"Rolled back"):
                media.apply(self.db,media.preview(self.db,undo,self.docker),self.docker)
        self.assertEqual(self.interval,60)
        self.indexer["futureField"] = True
        with self.assertRaises(ValueError):
            media.verified_read(self.db,"sonarr",self.docker,"rss")

    def test_release_limits_preserve_schedule_and_share_recovery_gate(self):
        settings.initialize_settings(self.db)
        self.interval = 120
        self.indexer = dict(id=1,minimumAge=0,maximumSize=0,retention=30,rssSyncInterval=120)
        original = self.indexer.copy()
        app = media.registry(self.db,self.docker())["apps"][0]
        limits = dict(self.draft,section="limits",source=app["limits"]["source"],values=dict(minimumAge=15,retention=365,maximumSize=4096))
        rss = dict(self.draft,section="rss",source=app["rss"]["source"],values=dict(rssSyncInterval=60))
        for invalid in [dict(minimumAge=True),dict(maximumSize=-1),dict(retention=-1),dict(minimumAge=2**31)]:
            with self.assertRaises(ValueError):
                media.preview(self.db,dict(limits,values={**limits["values"],**invalid}),self.docker)
        stale = media.preview(self.db,rss,self.docker)
        approved = media.preview(self.db,limits,self.docker)
        receipt = media.apply(self.db,approved,self.docker)
        self.assertEqual(self.indexer,dict(original,**limits["values"]))
        undo = restore_preview(self.db,dict(id=receipt["id"],fingerprint=receipt["fingerprint"]),self.docker)
        media.apply(self.db,undo,self.docker)
        self.assertEqual(self.indexer,original)
        with self.assertRaisesRegex(ValueError,"Related indexer"):
            media.apply(self.db,stale,self.docker)
        self.assertEqual(len(self.writes),2)
        with patch.object(media,"health",side_effect=[[],[],ValueError,[]]), self.assertRaisesRegex(ValueError,"Rolled back"):
            media.apply(self.db,media.preview(self.db,rss,self.docker),self.docker)
        self.assertEqual(self.indexer,original)
        # An ambiguous native result must block the other editor even after restart.
        def interrupted(db,app,binding,before,after,*args,**kwargs):
            self.indexer = dict(after,retention=60)
            raise TimeoutError
        with patch.object(media,"write",side_effect=interrupted), self.assertRaisesRegex(ValueError,"Recovery required"):
            media.apply(self.db,media.preview(self.db,dict(limits,revision=2),self.docker),self.docker)
        blocked = media.registry(self.db,self.docker())["apps"][0]["rss"]
        self.assertFalse(blocked["supported"])
        with self.assertRaisesRegex(ValueError,"indexer receipt"):
            media.preview(self.db,dict(rss,revision=blocked["revision"],source=blocked["source"]),self.docker)

    def test_radarr_options_preserve_subtitle_tags_and_older_receipts(self):
        settings.initialize_settings(self.db)
        self.enterContext(patch.object(media,"check_updates"))
        self.enterContext(patch.object(media,"endpoint",return_value={"api":3}))
        self.status.update(appName="Radarr",version=media.APPS["radarr"][2])
        self.interval = 120
        self.indexer = dict(id=1,minimumAge=0,maximumSize=0,retention=30,rssSyncInterval=120,
                            preferIndexerFlags=False,availabilityDelay=0,allowHardcodedSubs=False,
                            whitelistedHardcodedSubs="private")
        with patch.dict(media.RADARR_OPTIONS,clear=True):
            row,_ = media.verified_read(self.db,"radarr",self.docker,"limits")
            draft = dict(app="radarr",section="limits",source=row["source"],action="set",revision=0,
                         values=dict(row["values"],retention=90))
            receipt = media.apply(self.db,media.preview(self.db,draft,self.docker),self.docker)
        self.indexer["availabilityDelay"] = -14
        undo = restore_preview(self.db,dict(id=receipt["id"],fingerprint=receipt["fingerprint"]),self.docker)
        self.assertEqual(undo["plan"]["after"]["availabilityDelay"],-14)
        row,_ = media.verified_read(self.db,"radarr",self.docker,"limits")
        draft.update(source=row["source"],revision=receipt["id"])
        for key,value in (("preferIndexerFlags",1),("availabilityDelay",True),("availabilityDelay",-366)):
            with self.assertRaises(ValueError):
                media.preview(self.db,dict(draft,values={**row["values"],key:value}),self.docker)
        original = self.indexer.copy()
        draft["values"] = dict(row["values"],availabilityDelay=7,preferIndexerFlags=True,allowHardcodedSubs=True)
        approval = media.preview(self.db,draft,self.docker)
        self.assertNotIn("private",str(approval))
        receipt = media.apply(self.db,approval,self.docker)
        self.assertEqual(self.indexer,dict(original,**draft["values"]))
        undo = restore_preview(self.db,dict(id=receipt["id"],fingerprint=receipt["fingerprint"]),self.docker)
        media.apply(self.db,undo,self.docker)
        self.assertEqual(self.indexer,original)

    def test_previous_limits_do_not_own_retention(self):
        settings.initialize_settings(self.db)
        self.interval = 120
        self.indexer = dict(id=1,minimumAge=0,maximumSize=0,retention=30,rssSyncInterval=120)
        with patch.dict(media.INDEXER_FIELDS,limits={"minimumAge":range(2**31),"maximumSize":range(2**31)}):
            prior,_ = media.verified_read(self.db,"sonarr",self.docker,"limits")
            draft = dict(self.draft,section="limits",source=prior["source"],values=dict(minimumAge=15,maximumSize=0))
            receipt = media.apply(self.db,media.preview(self.db,draft,self.docker),self.docker)
        self.indexer["retention"] = 90
        limits = media.registry(self.db,self.docker())["apps"][0]["limits"]
        self.assertFalse(limits["drift"])
        self.assertNotIn("retention",limits["desired"])
        undo = restore_preview(self.db,dict(id=receipt["id"],fingerprint=receipt["fingerprint"]),self.docker)
        self.assertEqual(undo["plan"]["after"],dict(minimumAge=0,retention=90,maximumSize=0))

    def test_concurrent_edit_before_write_is_never_reverted(self):
        approval = media.preview(self.db,self.draft,self.docker)
        def concurrent():
            if control.latest(self.db,"media/sonarr"):
                self.config["theme"] = "dark"
            return self.docker()
        with self.assertRaisesRegex(ValueError,"No write attempted"):
            media.apply(self.db,approval,concurrent)
        self.assertFalse(self.writes)
        self.assertEqual(control.latest(self.db,"media/sonarr")[2],"Cancelled before write")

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
        receipt = dict(id=control.receipts(self.db)[0]["id"],fingerprint=request["fingerprint"])
        self.assertEqual(restore_preview(self.db,receipt,self.docker)["plan"]["after"]["theme"],"auto")
        self.container[0]="replacement"
        with self.assertRaisesRegex(ValueError,"identity"):
            restore_preview(self.db,receipt,self.docker)
        row = self.media.read("sonarr",self.docker())[0]
        update = dict(self.draft,source=row["source"],revision=1,values=dict(row["values"],theme="auto"))
        with patch.object(media,"seerr_row",side_effect=OSError),patch.object(media,"transfer_row",side_effect=OSError):
            app = next(a for a in media.registry(self.db,self.docker())["apps"] if a["app"]=="sonarr")
        self.assertTrue(app["sourceChanged"])
        self.assertNotIn("restore",app)
        with self.assertRaisesRegex(ValueError,"Tracked source changed"):
            self.media.preview(self.db,update,self.docker)
        adopt = self.media.preview(self.db,dict(update,action="adopt"),self.docker)
        self.assertTrue(adopt["plan"]["tracking"]["sourceChanged"])
        self.media.apply(self.db,adopt,self.docker)
        self.assertEqual(len(self.writes),1)
        self.media.preview(self.db,dict(update,revision=2),self.docker)

    def test_display_formats_preserve_custom_values_and_restore_only_tracked_fields(self):
        settings.initialize_settings(self.db)
        self.config.update(shortDateFormat="private",longDateFormat="dddd, MMMM D YYYY",calendarWeekColumnHeader="ddd D/M")
        row = media.read("sonarr",self.docker())[0]
        self.assertEqual(row["customFormats"],["shortDateFormat"])
        self.assertNotIn("private",str(row))
        draft = dict(self.draft,source=row["source"],values=dict(row["values"],timeFormat="h(:mm)a"))
        for key,value in (("timeFormat","invalid"),("movieRuntimeFormat","minutes"),("shortDateFormat","DD/MM/YYYY")):
            with self.assertRaises(ValueError):
                media.preview(self.db,dict(draft,values={**draft["values"],key:value}),self.docker)
        approval = media.preview(self.db,draft,self.docker)
        result = media.apply(self.db,approval,self.docker)
        self.assertEqual(self.config["shortDateFormat"],"private")
        self.assertEqual(self.config["timeFormat"],"h(:mm)a")
        self.config["shortDateFormat"] = "YYYY-MM-DD"
        undo = restore_preview(self.db,dict(id=result["id"],fingerprint=approval["fingerprint"]),self.docker)
        self.assertEqual(undo["plan"]["after"]["shortDateFormat"],"YYYY-MM-DD")
        self.assertEqual(undo["plan"]["after"]["timeFormat"],"HH:mm")
        self.assertNotIn("private",str(control.receipts(self.db)))

    def test_tracking_reviews_media_baseline_without_contacting_the_write_endpoint(self):
        observed = dict(self.draft,action="adopt")
        approved = self.media.preview(self.db,observed,self.docker)
        self.assertEqual(approved["plan"]["tracking"]["after"]["theme"],"auto")
        self.media.apply(self.db,approved,self.docker)
        self.config["theme"] = "dark"
        current = self.media.read("sonarr",self.docker())[0]
        review = self.media.preview(self.db,dict(observed,revision=1,source=current["source"]),self.docker)
        self.assertEqual(review["plan"]["tracking"]["before"]["theme"],"auto")
        self.assertEqual(review["plan"]["tracking"]["after"]["theme"],"dark")
        review["plan"]["tracking"]["before"].clear()
        with self.assertRaisesRegex(ValueError,"Invalid application approval"):
            self.media.apply(self.db,review,self.docker)
        self.assertEqual(self.media.desired_values(self.db,"media/sonarr")["theme"],"auto")
        self.assertFalse(self.writes)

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

    def test_indexer_warning_exposes_only_an_exact_id_and_separate_cooldown_evidence(self):
        health = [dict(type="warning",source="IndexerStatusCheck",message="Indexers unavailable due to failures: private")]
        index = dict(id=7,name="private",fields=["secret"])
        basic = dict(level="warning",check="Indexer status")
        with patch.object(media,"request",side_effect=[health,[index],[],health,[index,index],health,[index],OSError,health]):
            self.assertEqual(media.health("prowlarr",{},details=True),[dict(basic,indexerId=7,cooldownListed=False)])
            self.assertEqual(media.health("prowlarr",{},details=True),[basic])
            self.assertEqual(media.health("prowlarr",{},details=True),[dict(basic,indexerId=7)])
            self.assertEqual(media.health("prowlarr",{}),[basic])

    def test_health_is_redacted_and_bound_to_approval(self):
        self.health = [dict(type="warning",source="IndexerStatusCheck",message="private",wikiUrl="private"),
                       dict(type="notice",source="private")]
        row = media.read("sonarr",self.docker(),details=True)[0]
        self.assertEqual(row["health"],[dict(level="warning",check="Indexer status"),dict(level="notice",check="Other check")])
        request = media.preview(self.db,self.draft,self.docker)
        self.assertEqual(request["plan"]["health"],row["health"])
        self.assertNotIn("private",str([request,row]))
        self.health = None
        with self.assertRaisesRegex(ValueError,"health unavailable"):
            media.preview(self.db,self.draft,self.docker)
        self.health = []
        with self.assertRaisesRegex(ValueError,"No write attempted"):
            media.apply(self.db,request,self.docker)
        self.assertFalse(self.writes)

    def test_failed_follow_up_restores_original_config(self):
        self.health = [dict(type="warning",source="IndexerStatusCheck")]
        request = self.media.preview(self.db,self.draft,self.docker)
        before = self.config.copy()
        baseline = request["plan"]["health"]
        errors = baseline+[dict(level="error",check="Download client")]
        with patch.object(media,"health",side_effect=[baseline,errors,baseline]), self.assertRaisesRegex(ValueError, "Rolled back"):
            self.media.apply(self.db,request,self.docker)
        self.assertEqual(self.config,before)
        self.assertEqual(len(self.writes),2)
        request = media.preview(self.db,dict(self.draft,revision=1),self.docker)
        with patch.object(media,"health",side_effect=[baseline,errors,errors]), self.assertRaisesRegex(ValueError,"Recovery required"):
            media.apply(self.db,request,self.docker)
