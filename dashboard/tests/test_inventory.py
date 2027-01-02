"""Summary: Exercise inventory snapshots, Docker and maintenance evidence.
Description: Exercise inventory snapshots, Docker and maintenance evidence. Run this suite through unittest discovery.
Name: test_inventory.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Parameters: unittest selection flags, all cases by default
Dependencies: Python unittest and local visualiser modules
Permissions: Developer account
Inputs: Test fixtures for inventory snapshots, Docker and maintenance evidence
Outputs: Test results
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Runs isolated test cases
Recovery: Correct the failing case and rerun the named module
Example: python -B -m unittest test_inventory
"""
import json
import sqlite3
import unittest

from server import alert_feed, cached_snapshot, initialize, scan


class InventoryTests(unittest.TestCase):
    def test_originals_backup_scope_respects_folder_boundaries(self):
        import network
        docker = dict(nodes={"app":dict(kind="container",name="photoprism"),
                            "data":dict(kind="bind",name=r"D:\files")},
                      edges=[dict(a="app",relation="mounts",b="data",destination="/photoprism/originals")])
        copies = {key:dict(kind="backup",originals=True,sourceFolder="d:\\"+key,path="F:\\copy")
                  for key in ("files","files\\Photos","files-old")}
        windows = dict(nodes={"disk:"+letter:dict(kind="disk",name=letter,driveId=drive)
                              for letter,drive in (("D:","one"),("E:","one"),("F:","two"))},edges=[])
        copies["files"]["path"] = r"E:\copy"
        network.correlate({"Backups":dict(nodes=copies,edges=[]),"Docker":docker,"Windows":windows})
        self.assertEqual(copies["files"]["copyDisks"],"Same")
        self.assertEqual(copies["files\\Photos"]["copyDisks"],"Different")
        self.assertEqual(copies["files"]["coverage"],"Root matches")
        self.assertEqual(copies["files\\Photos"]["state"],"Partial")
        self.assertNotIn("coverage",copies["files-old"])

    def test_photo_job_receipts_and_live_sql_comparison_are_separate(self):
        import discovery
        import verification
        from unittest.mock import patch
        start = "=== BACKUP STARTED ===\n"
        verified = "Verifying external SHA256 checksums.\n2026-12-14 23:45:56 | Verified 4814 files.\n"
        end = "2026-12-14 23:46:01 | SUCCESS: F:\\Backups\\PhotoPrism\\auto-20261214-234506\n=== BACKUP FINISHED ==="
        self.assertFalse(discovery.photo_receipts(start+verified+start+end))
        name = "auto-20261214-234506"
        receipt = discovery.photo_receipts(start+verified+end)[name]
        self.assertEqual(receipt["verifiedFiles"],4814)
        node = dict(receipt,snapshotName=name,location="External",sqlIdentity=[1,2,3000,4],sqlSha256="ab"*32)
        nodes = {"backup:External":node}
        snap = {"sources":{"Backups":{"nodes":nodes}}}
        with patch("discovery.photo_policy",return_value=({},True)), \
             patch("verification.photo_dump_digest",side_effect=[bytes.fromhex("ab"*32),bytes(32)]) as read:
            self.assertEqual(verification.photo_checks(snap,True)["backup:External"]["status"],"Passed")
            self.assertEqual(verification.photo_checks(snap,True)["backup:External"]["status"],"Failed")
            del node["sqlSha256"]
            self.assertEqual(verification.photo_checks(snap,True)["backup:External"]["status"],"Unknown")
            self.assertEqual(read.call_count,2)

    def test_catalog_membership_is_independent_of_residency(self):
        models = [dict(name="cold",state="installed"),dict(name="hot",state="resident",device="GPU",epoch=1)]
        probes = {"Ollama":lambda:models}
        source = json.loads(scan(self.db,probes))["sources"]["Ollama"]
        self.assertIn("catalog:AWAC",source["nodes"])
        self.assertEqual({e["a"] for e in source["edges"] if e["b"]=="catalog:AWAC"},{"model:cold","model:hot"})
        self.assertEqual({e["b"] for e in source["edges"]},{"catalog:AWAC","device:GPU"})
        source = json.loads(scan(self.db,dict(probes,AWAC=lambda:{})))["sources"]["Ollama"]
        self.assertEqual({e["a"]:e["relation"] for e in source["edges"] if e["b"]=="controller:AWAC"},
                         {"catalog:AWAC":"catalog of","model:hot":"managed by"})

    def test_detached_volumes_require_agreement_with_stopped_container_mounts(self):
        import discovery
        from unittest.mock import patch
        source = dict(nodes={},edges=[dict(a="container:c",relation="mounts",b="volume:"+name)
                                      for name in ("busy","busy","race")])
        listing = "\n".join(json.dumps([name,"local","local"]) for name in ("busy","race","unused"))
        with patch("discovery.run",side_effect=[listing,"race\nunused\nnew\n"]):
            discovery.volume_inventory(source)
        self.assertEqual(source["nodes"]["volume:busy"]["consumers"],1)
        self.assertEqual(source["nodes"]["volume:busy"]["state"],"Referenced")
        self.assertEqual(source["nodes"]["volume:unused"]["state"],"Unattached")
        self.assertEqual({e["a"] for e in source["edges"] if e["b"]=="context:desktop-linux"},
                         {"volume:busy","volume:race","volume:unused"})
        for name in ("race","new"):
            self.assertEqual(source["nodes"]["volume:"+name]["state"],"Recheck")

    def test_wsl_checks_skip_stopped_and_changed_registrations(self):
        import time
        from unittest.mock import patch
        import discovery
        import verification
        rows = [dict(name=key,key=key,version=2,state="Running") for key in ("example","changed","stopped")]
        rows[-1]["state"] = "Stopped"
        source = discovery.graph("WSL",rows)
        source["observed"] = time.time()
        reading = "MemTotal: 42 kB\nMemAvailable: 23 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\ncpu0 1\nbtime 120\n6.6.1-WSL2\n0.10 0.20 0.30 2/123 456\n"
        with patch("discovery.wsl",return_value=[rows[0],dict(rows[1],key="other")]), \
             patch("network.read_config",side_effect=FileNotFoundError), \
             patch("probe.run",return_value=reading) as run:
            checks = verification.wsl_resources({"sources":{"WSL":source}})
        run.assert_called_once()
        self.assertEqual(run.call_args.args[2:5],("example","--user","nobody"))
        self.assertEqual(checks["wsl:example"]["guest"]["processors"],1)
        self.assertEqual(checks["wsl:example"]["guest"]["loadAverage"],[0.1,0.2,0.3])
        self.assertEqual(checks["wsl:example"]["guest"]["kernel"],"6.6.1-WSL2")
        self.assertNotIn("engineBytes",checks["wsl:example"]["guest"])
        self.assertEqual(checks["wsl:changed"]["status"],"Unknown")
        self.assertNotIn("wsl:stopped",checks)

    def test_wsl_checks_detect_excess_memory_and_replacement_during_read(self):
        import time
        from unittest.mock import patch
        import discovery
        import verification
        guest = dict(name="example",key="original",version=2,state="Running")
        source = dict(discovery.graph("WSL",[guest]),observed=time.time())
        reading = "MemTotal: 3145728 kB\nMemAvailable: 23 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\ncpu0 1\nbtime 120\n"
        with patch("discovery.wsl",side_effect=[[guest],[guest],[guest],[dict(guest,key="new")]]), \
             patch("network.read_config",return_value=("[wsl2]\nmemory=2GB\n","stamp")), \
             patch("verification.WSL_CONFIG") as config, patch("probe.run",return_value=reading):
            config.stat.return_value.st_mtime = 100
            snapshot = {"sources":{"WSL":source}}
            first = verification.wsl_resources(snapshot)["wsl:original"]
            self.assertEqual(first["status"],"Review")
            self.assertIn("memory exceeds",first["detail"])
            second = verification.wsl_resources(snapshot)["wsl:original"]
            self.assertEqual(second["status"],"Unknown")
            self.assertNotIn("guest",second)

    def test_wsl_disk_allocation_needs_both_completed_hours(self):
        from monitoring import summaries
        disk = dict(identity="test",hostVolume="D:",fileBytes=200,allocatedBytes=100,state="Present")
        snap = json.loads(scan(self.db, {
            "WSL": lambda: [dict(name="Example",key="w",state="Stopped",version=2,systemDisk=disk)],
            "Windows": lambda: dict(resources=dict(total=100,free=20,cpu=1),
                                    disk=[dict(Name="D:",Size=1000,FreeSpace=200)])}))
        uid = "vhdx:test"
        self.assertIn(dict(a=uid,relation="path on",b="disk:D:"),snap["sources"]["WSL"]["edges"])
        hour, = self.db.execute("SELECT hour FROM hourly WHERE uid=? AND metric='allocatedBytes'",(uid,)).fetchone()
        now = (hour+1)*3600
        self.assertNotIn(uid,summaries(self.db,now))
        self.db.execute("INSERT INTO hourly VALUES(?,?,?,?,1)",(hour-24,uid,"allocatedBytes",80))
        self.assertEqual(summaries(self.db,now)[uid]["allocationDelta24h"],20)

    def test_container_log_counts_never_return_messages_or_count_a_line_twice(self):
        from discovery import log_counts
        raw = (b"2026-12-15T00:00:02.123456789Z ERROR connection refused token=private\n"
               b"2026-12-15T00:00:01Z connection refused\n"
               b"2026-12-15T00:00:03Z unrelated private data\n"
               b"bad timestamp: private\n")
        result = log_counts(raw)
        self.assertEqual((result["lines"],result["skipped"]),(3,1))
        finding, = result["findings"]
        self.assertEqual((finding["category"],finding["count"]),("Connection refused",2))
        self.assertLess(finding["first"],finding["last"])
        self.assertNotIn("private",str(result))

    def test_elevated_collector_exits_before_opening_inventory(self):
        import server
        from unittest.mock import patch
        with patch.object(server.verification,"collector_elevated",return_value=True), patch.object(server,"DATA") as root:
            with self.assertRaisesRegex(SystemExit,"Start menu"):
                server.launch()
            root.mkdir.assert_not_called()

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)

    def collect(self, probe):
        return json.loads(scan(self.db, {"Docker": probe}))

    def test_link_journal_survives_failed_reads_and_expires_with_events(self):
        import monitoring,time
        now = time.time()
        docker = dict(nodes={"old":dict(name="api"),"new":dict(name="api")},observed=now)
        edge = dict(a="route",b="old",relation="proxies to",internal="http port 80")
        proxy = dict(nodes={"route":dict(name="web")},edges=[edge],observed=now)
        def collect():
            monitoring.record_links(self.db,dict(Proxy=proxy,Docker=docker),{},now)
        collect()
        proxy["edges"] = []
        docker["error"] = "Timeout"
        collect()
        docker.pop("error")
        proxy["skipped"] = 1
        collect()
        proxy["skipped"] = 0
        edge["b"] = "new"
        proxy["edges"] = [edge]
        collect()
        collect()
        edge["internal"] = "http port 8080"
        collect()
        proxy["edges"] = []
        collect()
        self.assertEqual([r[0] for r in self.db.execute("SELECT change FROM events ORDER BY sequence")],
                         ["match changed","match changed","match lost"])
        first = json.loads(self.db.execute("SELECT body FROM link_event ORDER BY sequence").fetchone()[0])
        self.assertEqual((first["before"]["peer"],first["after"]["peer"]),("old","new"))
        self.db.execute("DELETE FROM events")
        self.assertEqual(self.db.execute("SELECT count(*) FROM link_event").fetchone()[0],0)

    def test_component_notes_reject_stale_writes_and_stay_out_of_topology(self):
        import server,settings
        note = dict(uid="service:sample",version="",sealed="private note")
        with self.assertRaises(ValueError):
            server.save_note(self.db,note)
        note["sealed"] = "AQAAANCMnd8BFdERjHoAwE/Cl+sAAAAA"
        saved = server.save_note(self.db,note)
        self.assertNotIn(note["sealed"],cached_snapshot(self.db).decode())
        saved_mark = settings.recovery_marks(self.db)["Component notes"]
        self.assertTrue(saved_mark)
        with self.assertRaisesRegex(ValueError,"changed elsewhere"):
            server.save_note(self.db,dict(note,sealed=""))
        server.save_note(self.db,dict(note,sealed="",**saved))
        self.assertIsNone(self.db.execute("SELECT uid FROM component_notes").fetchone())
        self.assertNotEqual(saved_mark,settings.recovery_marks(self.db)["Component notes"])

    def test_verification_expires_and_never_transfers_to_a_new_container(self):
        from pathlib import Path
        from unittest.mock import patch
        import verification
        row = ["first","/api","image","api:v1","running",None,None,None,None,{}, {},[],[None],0,"start"]
        probes = {"Docker":lambda:[row],"Kuma":lambda:[]}
        root = Path(__file__).parent.parent
        snapshot = self.collect(probes["Docker"])
        verification.run(self.db,root,snapshot,probes)
        report = verification.report(self.db,root,snapshot)
        self.assertEqual(report["checks"]["container:first"]["status"],"Unknown")
        refreshed = self.collect(probes["Docker"])
        node = refreshed["sources"]["Docker"]["nodes"]["container:first"]
        self.assertIn("restartWindow",node)
        node.update(restartTarget="api",mappedRuntime=True,powerActions=["restart"],powerBlocker="peer",
                    stack="example",stackService="api",runtimeBlocker="Check deployment files")
        self.assertNotIn("invalid",verification.report(self.db,root,refreshed)["checks"]["container:first"])
        node["health"] = "unhealthy"
        self.assertEqual(verification.report(self.db,root,refreshed)["checks"]["container:first"]["invalid"],
                         "State or identity changed")
        row[13] += 1
        restarted = self.collect(probes["Docker"])
        self.assertEqual(verification.report(self.db,root,restarted)["checks"]["container:first"]["invalid"],"State or identity changed")
        with patch("verification.time.time",return_value=report["checked"]+901):
            self.assertEqual(verification.report(self.db,root,snapshot)["checks"]["database"]["invalid"],"Expired")
        row[0] = "replacement"
        current = self.collect(probes["Docker"])
        checks = verification.report(self.db,root,current)["checks"]
        self.assertIn("invalid",checks["container:first"])
        self.assertEqual(checks["container:replacement"]["detail"],"Not checked in this run")

    def test_endpoint_evidence_stays_separate_and_follows_the_verified_binding(self):
        from pathlib import Path
        from datetime import datetime, timezone
        from discovery import graph
        import verification
        image = "sha256:7709b3f2300ddd17ef79e079aae99117a4efefd08230a3a18879b8e083ed03ee"
        ports = {"6001/tcp":[dict(HostIp="127.0.0.1",HostPort="6001")]}
        row = ["ui","/local-pocketrisu",image,"app","running",None,"pocketrisu","pocketrisu",
               None,{},ports,[],[None],0,"2026-01-01T00:00:00Z","",[],False]
        probes = {"Docker":lambda:[row],"AWAC":lambda:dict(pocketRisuOnline=True)}
        root = Path(__file__).parent.parent
        snapshot = self.collect(probes["Docker"])
        snapshot["sources"]["AWAC"] = graph("AWAC",probes["AWAC"]())
        verification.run(self.db,root,snapshot,probes)
        def results():
            return verification.report(self.db,root,snapshot)["checks"]
        uid = "endpoint:container:ui"
        checks = results()
        self.assertEqual(checks["container:ui"]["status"],"Unknown")
        self.assertEqual(checks[uid]["status"],"Passed")
        self.assertEqual(checks["container:ui"]["endpoint"]["status"],"Passed")
        self.assertTrue(checks[uid]["review"])
        self.assertNotIn("invalid",checks[uid])
        def timeout():
            raise TimeoutError("private connection details")
        verification.run(self.db,root,snapshot,dict(probes,AWAC=timeout))
        failed = results()[uid]
        self.assertEqual((failed["status"],failed["invalid"]),("Unknown","AWAC read failed · retry"))
        self.assertNotIn("private",str(failed))
        verification.run(self.db,root,snapshot,probes)
        self.assertNotIn("invalid",results()[uid])
        def live(online):
            return json.loads(scan(self.db,dict(probes,AWAC=lambda:dict(pocketRisuOnline=online))))
        offline = live(False)
        self.assertEqual(offline["endpoints"]["container:ui"]["status"],"Review")
        self.assertIn("PocketRisu",offline["incidents"][0]["symptom"])
        self.assertIsNone(live(None)["incidents"][0]["ended"])
        online = live(True)
        self.assertEqual(online["endpoints"]["container:ui"]["status"],"Passed")
        endpoint = online["endpoints"]["container:ui"]
        self.assertEqual(endpoint["probeTarget"],"compose/pocketrisu/pocketrisu")
        self.assertEqual((endpoint["samples"]["passed"],endpoint["samples"]["total"]),(1,2))
        self.assertNotIn("probe",online["summaries"]["container:ui"]["reliability"])
        self.assertEqual(online["summaries"]["container:ui"]["reliability"]["endpoint"]["passed"],1)
        scan(self.db,{"Docker":probes["Docker"]},prior=online)
        self.assertEqual(self.db.execute("SELECT SUM(count) FROM hourly WHERE metric='endpoint'").fetchone(),(2,))
        self.assertEqual(online["incidents"][0]["outcome"],"Recovered")
        docker = snapshot["sources"]["Docker"]
        docker["observed"] -= 500
        self.assertEqual(results()[uid]["invalid"],"Docker observation stale")
        self.assertNotIn("endpoint",results()["container:ui"])
        ports["6001/tcp"][0]["HostIp"] = "0.0.0.0"
        self.assertFalse(live(True)["endpoints"])
        snapshot["sources"]["Docker"] = graph("Docker",[row])
        self.assertIn("invalid",results()[uid])
        ports["6001/tcp"][0]["HostIp"] = "127.0.0.1"
        row[14] = datetime.now(timezone.utc).isoformat()
        snapshot["sources"]["Docker"] = graph("Docker",[row])
        self.assertEqual(verification.workload_checks(snapshot["sources"])[uid]["status"],"Unknown")

    def test_dns_patch_is_scoped_to_one_zone(self):
        import hashlib,network
        lines = []
        for zone in ("home.arpa","lab.home.arpa"):
            lines.extend([zone+":53 {","errors","reload 30s 5s"])
            for kind in ("A","AAAA","HTTPS"):
                lines.extend([f"template IN {kind} {zone} {{",
                              'match "^[^.]+[.]'+zone.replace(".","[.]")+'[.]$"',
                              'answer "{{ .Name }} 60 IN A 100.64.0.1"' if kind=="A" else "rcode NOERROR","}"])
            lines.append("}")
        text = "\r\n".join(lines)
        def digest(body):
            return hashlib.sha256(body.encode("utf-8-sig")).hexdigest()
        def change(body):
            return network.ttl_patch(body,digest(body),"dns:*.home.arpa",120)[1]
        draft = change(text)
        self.assertEqual(draft["proposedSha256"],digest(text.replace("60 IN","120 IN",1)))
        self.assertNotIn("lab",draft["patch"])
        with self.assertRaises(ValueError):
            change(text.replace("errors","import external",1))

        from unittest.mock import patch
        from pathlib import Path
        import verification as v,server
        request = dict(uid="dns:*.home.arpa",sha256=digest(text),ttl=120)
        locks = dict.fromkeys(("Coordinator","Managed update"),Path(__file__))
        with (patch.object(v,"review_dns",return_value=dict(draft,skipped=0,binding="local",routes=[])) as review,
              patch.object(v.maintenance,"LOCKS",locks),patch.object(v.media,"check_updates"),
              patch.object(v.control,"protect_token",side_effect=lambda value,**kw:value),
              patch.object(network,"read_config",return_value=(text,digest(text))),
              patch.object(network,"commit_config") as write,
              patch.object(v,"dns_reloaded",side_effect=[False,True,True])):
            approval = v.dns_preview(self.db,request)
            self.assertEqual(v.dns_apply(self.db,approval)["outcome"],"Restored")
            self.assertEqual(write.call_args.args[1:],(draft["proposedSha256"],text.encode("utf-8-sig")))
            with self.assertRaises(ValueError):
                v.dns_apply(self.db,approval)
            self.assertEqual(write.call_count,2)
            receipt = v.dns_apply(self.db,v.dns_preview(self.db,request))
            self.assertEqual(receipt["outcome"],"Verified")
            import registry
            rows = {}
            def setting(adapter,target,key,owner,*args,**kwargs):
                rows[owner] = kwargs
                return kwargs
            registry.dns_settings(self.db,{},setting)
            self.assertEqual(rows["*.home.arpa"]["status"],"Drift")
            self.assertEqual(rows["*.home.arpa"]["lastApplied"],120)
            self.assertNotIn("effective",rows["*.home.arpa"])
            self.assertNotIn("desired",rows["*.lab.home.arpa"])
            server.restore_preview(self.db,dict(id=receipt["id"],fingerprint=receipt["fingerprint"]),None)
            review.assert_called_with(dict(request,ttl=60,sha256=draft["proposedSha256"]))
            write.side_effect = ValueError("Concurrent edit")
            self.assertEqual(v.deploy_dns(approval["plan"],b"old",b"new"),"Unchanged")
            self.assertEqual(write.call_count,4)
            adopt = dict(request,ttl=60,action="adopt")
            lab = dict(adopt,uid="dns:*.lab.home.arpa")
            review.return_value.update(before=60,after=60,proposedSha256=digest(text))
            self.db.execute("""UPDATE control_changes SET outcome='Recovery required',
                plan=json_set(plan,'$.expires',0) WHERE id=?""",(receipt["id"],))
            self.db.commit()
            with self.assertRaisesRegex(ValueError,"interrupted DNS zone"):
                v.dns_preview(self.db,lab)
            approval = v.dns_preview(self.db,adopt)
            self.assertEqual(approval["plan"]["tracking"]["recoveryReceipt"],receipt["id"])
            self.assertEqual(v.dns_apply(self.db,approval)["outcome"],"Adopted")
            review.return_value.update(zone="*.lab.home.arpa")
            v.dns_apply(self.db,v.dns_preview(self.db,lab))
            review.return_value.update(zone="*.home.arpa")
            v.dns_apply(self.db,v.dns_preview(self.db,dict(adopt,action="external")))
            registry.dns_settings(self.db,{},setting)
            self.assertNotIn("desired",rows["*.home.arpa"])
            self.assertEqual(rows["*.lab.home.arpa"]["desired"],60)
            self.assertEqual(write.call_count,4)

    def test_dns_answers_are_bound_to_local_publications_and_corefile(self):
        from pathlib import Path
        from unittest.mock import patch
        import network
        import verification
        address = "100.64.0.2"
        image = "sha256:72ac66121c747b7cb5fc9034e7f3e93454a01094630f54e3b08e972ce937802d"
        ports = {"53/"+p:[dict(HostIp=address,HostPort="53")] for p in ("tcp","udp")}
        mount = dict(Type="bind",Source=str(network.COREFILE),Destination="/Corefile",RW=False)
        row = ["dns","/private-coredns",image,"dns","running","healthy","private-dns","coredns",
               None,{},ports,[mount],[],0,"start","",[],False]
        uid = "dns:*.lab.test"
        node = dict(name="*.lab.test",kind="dns",address=address,ttl=60,sha256="first")
        dns = dict(nodes={uid:node},edges=[],observed=verification.time.time())
        probes = {"Docker":lambda:[row],"DNS":lambda:dns}
        root = Path(__file__).parent.parent
        snapshot = self.collect(probes["Docker"])
        snapshot["sources"]["DNS"] = dns
        def result():
            return verification.report(self.db,root,snapshot)["checks"][uid]
        with patch("network.local_dns_answer",return_value=dict(addressMatches=True,ttl=60)) as answer:
            verification.run(self.db,root,snapshot,probes)
            self.assertEqual(result()["status"],"Passed")
            node["sha256"] = "second"
            self.assertIn("invalid",result())
            node["sha256"] = "first"
            snapshot["sources"]["Docker"]["nodes"]["container:dns"]["restarts"] += 1
            self.assertIn("invalid",result())
            self.assertEqual(answer.call_count,2)
            answer.side_effect = [TimeoutError(),dict(addressMatches=True,ttl=30)]
            check = verification.dns_checks(snapshot["sources"],probe=True)[uid]
            self.assertEqual(check["answers"]["UDP"]["status"],"Unknown")
            self.assertEqual(check["status"],"Failed")
            ports["53/udp"][0]["HostIp"] = "0.0.0.0"
            snapshot["sources"]["Docker"] = verification.graph("Docker",[row])
            self.assertEqual(verification.dns_checks(snapshot["sources"],probe=True)[uid]["status"],"Unknown")
            self.assertEqual(answer.call_count,4)

    def test_coordinator_report_redacts_unrecognized_fields_and_preserves_file_age(self):
        from discovery import update_report
        row = dict(Container="app", Status="DigestChangedReview", Mode="ManualRegistry", Source="private")
        source = update_report(123, [row,dict(row,Container="db",Status="private",Mode="private"),
                                     dict(row,Container="web",Error="private")],
                               api=("Connected",{"app":"None reported","extra":"Available"}))
        self.assertEqual(source["nodes"]["update:extra"]["apiUpdate"],"Available")
        self.assertNotIn("modified",source["nodes"]["update:extra"])
        self.assertNotIn("policy",source["nodes"]["update:extra"])
        self.assertEqual(source["nodes"]["update:web"]["apiUpdate"],"Unlisted")
        self.assertTrue(source["nodes"]["update:app"]["review"])
        self.assertEqual(source["nodes"]["update:web"]["state"],"Check failed")
        self.assertEqual(source["reported"],123)
        self.assertNotIn("private",json.dumps(source))
        with self.assertRaises(ValueError):
            update_report(123,[row,row])

    def test_large_snapshot_round_trip_across_upgrade_and_rollback(self):
        from server import saved_source, save_source
        for name in ("Windows","Events"):
            current = dict(nodes={}, edges=[], observed=1, data="value"*1000)
            save_source(self.db,name,current)
            self.assertEqual(saved_source(self.db,name),current)
            size = self.db.execute("SELECT length(body) FROM snapshot WHERE source=?",(name+".gz",)).fetchone()[0]
            self.assertLess(size,1000)
            current["observed"] = 2
            self.db.execute("INSERT INTO snapshot VALUES(?,?)",(name,json.dumps(current)))
            self.assertEqual(saved_source(self.db,name),current)
            save_source(self.db,name,current)
            self.assertEqual(saved_source(self.db,name),current)
            self.assertIsNone(self.db.execute("SELECT 1 FROM snapshot WHERE source=?",(name,)).fetchone())

    def test_timing_only_scan_preserves_payload_and_refreshes_age(self):
        from server import saved_source, save_source
        for name,key in (("Windows","Windows.gz"),("Docker","Docker")):
            current = dict(nodes={},edges=[],observed=1,cpuMs=4,data="value"*1000)
            save_source(self.db,name,current)
            def body():
                return self.db.execute("SELECT body FROM snapshot WHERE source=?",(key,)).fetchone()[0]
            original = body()
            del current["cpuMs"]
            for at in (2,3):
                current.update(observed=at,waitMs=at)
                save_source(self.db,name,current)
                self.assertEqual(body(),original)
                self.assertEqual(saved_source(self.db,name),current)
            current.update(observed=4,data="changed")
            save_source(self.db,name,current)
            self.assertNotEqual(body(),original)
            self.assertEqual(saved_source(self.db,name),current)

    def test_cache_preserves_observation_age_without_claiming_current_settings(self):
        original = self.collect(lambda: [])
        cached = json.loads(cached_snapshot(self.db))
        self.assertTrue(cached["sources"]["Docker"]["pending"])
        self.assertEqual(cached["sources"]["Docker"]["observed"], original["sources"]["Docker"]["observed"])
        self.assertIsNone(cached["effective"])
        self.assertIsNone(cached["revision"])
        self.assertNotIn("pending", self.collect(lambda: [])["sources"]["Docker"])

    def test_full_inventory_retains_last_snapshot_until_recovery(self):
        from server import collection_failure
        row = ["first", "/api", "sha256:abc", "api:v1", "running", None,
               "stack", "api", "", {}, {}, [], [], 0, "2026-01-01"]
        before = self.collect(lambda: [row])
        limit = self.db.execute("PRAGMA page_count").fetchone()[0]
        self.db.execute(f"PRAGMA max_page_count={limit}")
        row[3] = "v"*100000
        with self.assertRaises(sqlite3.OperationalError) as error:
            self.collect(lambda: [row])
        failed = collection_failure(json.dumps(before), error.exception)
        self.assertEqual(json.loads(failed)["collectorError"], "Storage full")
        self.assertIsNone(json.loads(alert_feed(failed))["effective"])
        cached = json.loads(cached_snapshot(self.db))["sources"]["Docker"]
        self.assertEqual(cached["observed"], before["sources"]["Docker"]["observed"])
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.db.execute(f"PRAGMA max_page_count={limit+100}")
        recovered = self.collect(lambda: [row])
        self.assertNotIn("collectorError", recovered)
        self.assertEqual(recovered["sources"]["Docker"]["nodes"]["container:first"]["tag"], row[3])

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
        row[4] = "exited"
        stopped = self.collect(lambda: [row])
        self.assertFalse(stopped["incidents"])
        node = stopped["sources"]["Docker"]["nodes"]["container:first"]
        self.assertIsNone(node["health"])
        self.assertEqual(node["lastHealth"],"unhealthy")
        row[4] = "running"
        self.collect(lambda: [row])
        repeated = self.collect(lambda: [row])
        self.assertEqual(len(repeated["incidents"]), 1)
        row[4] = "exited"
        for retained in ("unhealthy","healthy"):
            row[5] = retained
            incident = self.collect(lambda: [row])["incidents"][0]
            self.assertIsNone(incident["ended"])
            self.assertEqual(incident["last_seen"],repeated["incidents"][0]["last_seen"])
        row[4] = "running"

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

    def test_photo_power_requires_order_and_rechecks_peer_when_applying(self):
        from unittest.mock import patch
        import deployment
        def member(key):
            return [key,"/"+key,"image","tag","running","healthy","standalone-migration",key,"",{}, {},[],[],0,
                    "start","compose.json",[],False,[None],"b"*64,0,0,"unless-stopped"]+[None]*7+[[None],0,False]
        app,db = member("photoprism"),member("photoprism-mariadb")
        rows = [app,db]
        def nodes():
            result = self.collect(lambda:rows)["sources"]["Docker"]["nodes"]
            return result["container:photoprism"],result["container:photoprism-mariadb"]
        self.enterContext(patch.object(deployment,"runtime_owner",return_value="verified"))
        self.enterContext(patch.object(deployment,"docker",return_value=rows))
        self.enterContext(patch.object(deployment,"check_locks"))
        command = self.enterContext(patch.object(deployment,"run_power"))
        uid = "container:photoprism-mariadb"
        self.assertEqual(nodes()[1]["powerActions"],[])
        self.assertEqual(nodes()[1]["powerBlocker"]["uid"],"container:photoprism")
        with self.assertRaisesRegex(ValueError,"Stop PhotoPrism"):
            deployment.power_plan(self.db,uid,"restart")
        app[4] = "exited"
        self.assertIn("restart",nodes()[1]["powerActions"])
        approval = deployment.power_preview(self.db,dict(uid=uid,action="restart"))
        app[0] = "replacement"
        with self.assertRaisesRegex(ValueError,"Stale"):
            deployment.power_apply(self.db,dict(approval,confirm=db[7]))
        command.assert_not_called()
        app[0],db[5] = "photoprism","starting"
        self.assertEqual(nodes()[0]["powerActions"],[])
        db[5] = "healthy"
        self.assertEqual(nodes()[0]["powerActions"],["start"])
        rows.pop()
        with self.assertRaisesRegex(ValueError,"Verify the identity"):
            deployment.power_plan(self.db,"container:photoprism","start")

    def test_managed_power_follows_receipt_ids_and_dependency_health(self):
        plan = dict(after={"web":{"depends_on":["db"]},"db":{}},verified={"containers":{"web":"a","db":"b"}})
        self.db.execute("INSERT INTO control_changes(target,plan,outcome) VALUES('deploy/hv-demo',?,'Verified')",
                        (json.dumps(plan),))
        app = ["a","/web","image","web:v1","running","healthy","hv-demo","web","db:service_healthy",{}, {},[],[],0,"a"]
        db = ["b","/db","image","db:v1","running","healthy","hv-demo","db","",{}, {},[],[],0,"a"]
        def nodes():
            return self.collect(lambda:[app,db])["sources"]["Docker"]["nodes"]
        running = nodes()
        self.assertEqual(running["container:b"]["powerActions"],[])
        self.assertEqual(running["container:b"]["powerBlocker"]["uid"],"container:a")
        app[4],db[5] = "exited","starting"
        self.assertEqual(nodes()["container:a"]["powerActions"],[])
        db[5] = "healthy"
        self.assertEqual(nodes()["container:a"]["powerActions"],["start"])
        app[0] = "replacement"
        self.assertNotIn("powerActions",nodes()["container:replacement"])

    def test_service_assessment_reports_socket_and_withholds_expired_backup(self):
        import verification
        app = ["id","/app","img","app:v1","running",None,None,None,None,{}, {},
               [dict(Type="bind",Source="/run/host-services/docker.proxy.sock",Destination="/var/run/docker.sock",RW=False)],[],0,"a"]
        snapshot = self.collect(lambda:[app])
        check = dict(source="Media",container="container:id",status="Passed",observed=1,detail="Database restored")
        def service():
            return verification.service_assessments(snapshot,{"backup:app":check})["container:id"]
        self.assertTrue(service()["dockerSocket"])
        self.assertEqual(service()["backup"]["status"],"Passed")
        check["invalid"] = "Expired"
        self.assertNotIn("backup",service())

    def test_photo_recovery_requires_the_checked_pair_and_keeps_originals_gap_visible(self):
        import verification,time
        copy = dict(location="External",snapshotName="auto-20261214-234506",sections=["database","storage","deployment"])
        sources = dict(Backups=dict(observed=time.time(),nodes={"external":copy,
            "photos":dict(originals=True,coverage="Subfolder only")}),Docker=dict(nodes={"app":dict(name="photoprism")}))
        pair = dict(status="Passed",snapshotName="auto-20261213-234506")
        def guide():
            return verification.recovery_guide(dict(sources=sources),"app",dict(sqlPair=pair),{})
        self.assertEqual(guide()["steps"],[])
        pair["snapshotName"] = copy["snapshotName"]
        self.assertIn("originals",guide()["blocker"])
        self.assertTrue(guide()["steps"])
        self.assertEqual(guide()["restore"],"Unknown")
        photos = sources["Backups"]["nodes"]["photos"]
        photos.update(coverage="Root matches",copyDisks="Different")
        self.assertIn("originals",guide()["blocker"])
        sources["Windows"] = dict(observed=time.time())
        self.assertNotIn("blocker",guide())
        photos["copyDisks"] = "Same"
        self.assertIn("originals",guide()["blocker"])
        sources["Backups"]["pending"] = True
        self.assertIsNone(guide())

    def test_dependency_lead_survives_recovery_and_expires_with_incident(self):
        app = ["id","/web","image","web:v1","running","healthy","demo","web","db:service_healthy",{}, {},[],[],0,"a"]
        db = ["data","/db","image","db:v1","running","unhealthy","demo","db","",{}, {},[],[],0,"a"]
        def incidents():
            return {r["uid"]:r for r in self.collect(lambda:[app,db])["incidents"]}
        incidents()
        app[5] = "unhealthy"
        rows = incidents()
        lead = rows["container:id"]["finding"]
        self.assertEqual((lead["confidence"],lead["incident"]),("Possible",rows["container:data"]["id"]))
        app[5] = db[5] = "healthy"
        app[8] = ""
        recovered = incidents()["container:id"]
        self.assertEqual(recovered["outcome"],"Recovered")
        self.assertEqual(recovered["finding"],lead)
        self.db.execute("DELETE FROM incidents WHERE id=?",(recovered["id"],))
        self.assertIsNone(self.db.execute("SELECT 1 FROM incident_findings").fetchone())

    def test_service_reliability_separates_missing_checks_and_restarts(self):
        app = ["id", "/web","image","web:v1","running",None,"demo","web","db:service_healthy",{}, {},[],[],0,"a"]
        db = ["data","/db","image","db:v1","running","healthy","demo","db","",{}, {},[],[],0,"a"]
        def observe():
            return self.collect(lambda:[app,db])["summaries"]["container:id"]
        self.assertNotIn("score",observe())
        app[14] = "b"
        db[5] = "unhealthy"
        observe()
        def missing():
            raise TimeoutError()
        self.collect(missing)
        db[5] = "starting"
        row = observe()
        self.assertEqual(row["score"],50)
        self.assertEqual(row["reliability"]["dependencies"]["total"],2)
        self.assertEqual(row["reliability"]["stable"]["total"],1)
        self.assertEqual(row["reliability"]["stable"]["weightPercent"],33.33)
        self.assertNotIn("probe",row["reliability"])
        app[0] = "replacement"
        self.assertNotIn("score",self.collect(lambda:[app,db])["summaries"]["container:replacement"])

    def test_restart_threshold_uses_only_observed_increments_and_requires_recovery_evidence(self):
        from monitoring import record
        uid = "container:id"
        previous = dict(nodes={})
        def observe(at,total,state="running",threshold=3):
            nonlocal previous
            node = dict(kind="container",state=state,name="app",restarts=total,started="a",health="unhealthy")
            current = dict(nodes={uid:node},observed=at,edges=[])
            record(self.db,"Docker",current,dict(restartCount=threshold,pollSeconds=300,diskFreePercent=10),previous)
            previous = current
            return node.get("restartWindow",{})
        def outcomes():
            return [r[0] for r in self.db.execute("SELECT outcome FROM incidents WHERE source='Restarts' ORDER BY id")]

        self.assertFalse(observe(10000,17))
        self.assertEqual(observe(10100,19)["status"],"Monitoring")
        self.assertEqual(observe(10400,20)["status"],"Alert")
        self.assertEqual(observe(10900,20)["count"],3)
        boundary = observe(10950,20)
        self.assertEqual((boundary["count"],boundary["possible"],boundary["status"]),(1,3,"Checking recovery"))
        observe(11100,20,"exited")
        self.assertEqual(outcomes(),[None])
        observe(11200,20)
        self.assertEqual(outcomes(),["Recovered"])
        observe(11300,23)
        observe(11400,0)
        observe(11500,3)
        observe(12300,30)
        observe(12400,33)
        observe(12500,40,threshold=0)
        self.assertEqual(observe(12600,55,threshold=0)["status"],"Off")
        self.assertEqual(outcomes(),["Recovered","Counter reset","Evidence interrupted","Closed after threshold change"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM incidents WHERE source='Docker' AND ended IS NULL").fetchone()[0],1)

    def test_container_memory_converts_usage_independently_of_limit(self):
        import discovery
        from unittest.mock import patch
        readings = ["1.5GiB / 2GiB","512MiB / 9.7GiB","-- / 2GiB"]
        output = "\n".join(json.dumps(dict(ID=str(i),MemUsage=usage,CPUPerc="1%",MemPerc="20%",
                                         PIDs="1",NetIO="",BlockIO="")) for i,usage in enumerate(readings))
        with patch.object(discovery,"run",return_value=output):
            samples = discovery.docker_stats()
        self.assertEqual([s["usedBytes"] for s in samples.values()],[1536*1024**2,512*1024**2,None])

    def test_container_rates_require_matching_runtime_and_monotonic_counters(self):
        from datetime import datetime,timezone
        from monitoring import container_rates,trend
        import time
        now = int(time.time())-1
        uid = "container:"+"a"*64
        def stamp(at):
            return datetime.fromtimestamp(at,timezone.utc).isoformat()
        node = dict(started=stamp(now-100),state="running")
        def sample(at,total,old):
            item = dict(counters=dict(read=stamp(at),net={"eth0":[total]*8},block={"8:0":dict(read=total,write=total)}))
            data = dict(observed=at,samples={uid:item})
            container_rates(self.db,data,old,dict(pollSeconds=60),dict(nodes={uid:node}))
            return data
        first = sample(now-60,100,{})
        self.assertNotIn("ioRates",first["samples"][uid])
        self.assertNotIn("ioRates",sample(now,50,first)["samples"][uid])
        node["started"] = stamp(now-30)
        self.assertNotIn("ioRates",sample(now,220,first)["samples"][uid])
        node["started"] = stamp(now-100)
        sample(now,220,first)
        point, = trend(self.db,dict(uid="io:"+uid[10:],seconds=900))["points"]
        self.assertEqual((point["receive"],point["write"],point["rxDropped"]),(2,2,120))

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

    def test_chart_ranges_and_distinct_kuma_heartbeats(self):
        import time
        from monitoring import trend
        now = int(time.time())
        row = dict(id=4, name="Proxy", type="http", active=1, parent=None, status=1,
                   interval=60, heartbeat=now-60, ping=0)
        for status, at in [(1, now-60), (1, now-60), (0, now), (1, now-600)]:
            row.update(status=status, heartbeat=at)
            scan(self.db, {"Kuma": lambda: [row]})
        request = dict(uid="monitor:4", seconds=900)
        self.assertEqual(trend(self.db, request)["points"], [(now-60, 0, "up"), (now, None, "down")])
        self.db.executemany("INSERT INTO samples VALUES(?,?,?,?)", [
            (now-4000, "container:a", 240, 30), (now, "container:b", 1, 50)])
        request["uid"] = "container:a"
        self.assertEqual(trend(self.db, request)["points"], [])
        request["seconds"] = 86400
        self.assertEqual(trend(self.db, request)["points"], [(now-4000, 240, 30)])
        with self.assertRaises(ValueError):
            trend(self.db, dict(request, seconds=999999))

    def test_latency_group_binds_each_monitor_and_restores_its_own_rule(self):
        import control
        from server import restore_preview
        from unittest.mock import patch
        nodes = {"monitor:"+str(i):dict(name=str(i),state="up",pingMs=40,latencyKey=str(i)*64) for i in (1,2,3)}
        drafts = [dict(uid=k,version=0,binding=n["latencyKey"],milliseconds=500,required=3) for k,n in nodes.items()]
        for item,limit in zip(drafts,(100,200)):
            before = control.latency_preview(self.db,dict(item,milliseconds=limit),nodes)
            item["version"] = control.latency_apply(self.db,before,nodes)["id"]
        with self.assertRaises(ValueError):
            control.latency_preview(self.db,dict(changes=drafts*2),nodes)
        approval = control.latency_preview(self.db,dict(changes=drafts),nodes)
        original = control.latency_rules(self.db)
        with self.assertRaises(ValueError):
            control.latency_apply(self.db,approval,{**nodes,"monitor:3":dict(nodes["monitor:3"],latencyKey="a"*64)})
        self.assertEqual(control.latency_rules(self.db),original)
        saved = control.latency_apply(self.db,approval,nodes)["receipts"]
        receipt = control.receipts(self.db,target="latency/monitor:2")[0]
        self.assertEqual((receipt["monitorName"],receipt["batchSize"],receipt["fingerprint"]),("2",3,approval["fingerprint"]))
        request = dict(id=saved[1]["id"],fingerprint=approval["fingerprint"])
        with patch("server.latency_monitors",return_value=nodes):
            undo = restore_preview(self.db,request,None)
            self.assertEqual([c["after"] for c in undo["plan"]["changes"]],
                             [original[k]["after"] for k in ("monitor:1","monitor:2")]+[None])
            restored = control.latency_apply(self.db,undo,nodes)["receipts"]
            rules = control.latency_rules(self.db)
            self.assertIsNone(rules["monitor:3"]["after"])
            later = control.latency_preview(self.db,dict(drafts[2],version=restored[2]["id"]),nodes)
            control.latency_apply(self.db,later,nodes)
            with self.assertRaises(ValueError):
                restore_preview(self.db,dict(id=restored[0]["id"],fingerprint=undo["fingerprint"]),None)

    def test_latency_rule_requires_distinct_live_samples_and_preserves_outages(self):
        import control
        from server import restore_preview
        from unittest.mock import patch
        uid = "monitor:4"
        row = dict(id=4,name="Proxy",type="http",active=1,parent=None,status=1,interval=60,
                   heartbeat=10000,ping=120,latencyKey="a"*64,hostHash="b"*64,port=443,protocol="https")
        with patch("time.time",return_value=10000) as clock:
            def poll(at, **values):
                clock.return_value = at
                row.update(heartbeat=at,**values)
                state = json.loads(scan(self.db,{"Kuma":lambda:[row]}))
                current = state["sources"]["Kuma"]
                return current["nodes"],[i["source"] for i in state["incidents"] if i["ended"] is None]
            nodes,_ = poll(10000)
            draft = dict(uid=uid,version=0,binding=row["latencyKey"],milliseconds=100,required=2)
            approval = control.latency_preview(self.db,draft,nodes)
            with self.assertRaises(ValueError):
                control.latency_apply(self.db,approval,{uid:dict(nodes[uid],latencyKey="c"*64)})
            saved = control.latency_apply(self.db,approval,nodes)
            with self.assertRaises(ValueError):
                control.latency_apply(self.db,approval,nodes)
            self.assertFalse(poll(10000)[1])
            self.assertFalse(poll(10060)[1])
            self.assertFalse(poll(10060)[1])
            self.assertFalse(poll(10120,status=3)[1])
            self.assertFalse(poll(10180,status=1)[1])
            self.assertEqual(poll(10240)[1],["Latency"])
            self.assertEqual(poll(10300,ping=None)[1],["Latency"])
            self.assertEqual(poll(10360,ping=110)[1],["Latency"])
            self.assertFalse(poll(10420,ping=90)[1])
            self.assertFalse(poll(10480,ping=130)[1])
            self.assertEqual(poll(10540)[1],["Latency"])
            self.assertEqual(poll(10600,status=0)[1],["Kuma"])
            nodes,_ = poll(10660,status=1)
            clear = control.latency_preview(self.db,dict(draft,version=saved["id"],milliseconds=0),nodes)
            receipt = control.latency_apply(self.db,clear,nodes)
            request = dict(id=receipt["id"],fingerprint=receipt["fingerprint"])
            with patch("server.latency_monitors",return_value=nodes):
                control.latency_apply(self.db,restore_preview(self.db,request,None),nodes)
            self.assertFalse(poll(10720)[1])
            self.assertFalse(poll(10780,latencyKey="c"*64)[1])
            self.assertFalse(poll(10840)[1])

    def test_kuma_history_resumes_without_replaying_old_incidents(self):
        import time
        from unittest.mock import patch
        from discovery import kuma
        from monitoring import trend
        now = int(time.time())
        row = dict(id=4,name="Proxy",type="http",active=1,parent=None,status=1,interval=60,heartbeat=now,ping=9)
        batch = dict(rows=[row],cursor=[27,now,13,now-180],limited=True,reasons=[[4,now-60,"Timeout"],[4,now,"Timeout"]],history=[
            [4,now,1,9],[4,now-60,0,50],[4,now-120,3,None],[4,now-90000,1,2]])
        with patch("discovery.run",return_value=json.dumps(batch)) as query:
            first = json.loads(scan(self.db,{"Kuma":kuma}))
            self.assertNotIn("history",first["sources"]["Kuma"])
            self.assertFalse(first["incidents"])
            query.return_value = json.dumps(dict(batch,history=[],cursor=[27,now],limited=False))
            again = json.loads(scan(self.db,{"Kuma":kuma}))
            self.assertEqual(query.call_args.args[-4:],("27",str(now),"13",str(now-180)))
            self.assertFalse(again["sources"]["Kuma"]["limited"])
            scan(self.db,{"Kuma":kuma})
            self.assertEqual(query.call_args.args[-2:],("27",str(now)))
            self.assertEqual(again["sources"]["Kuma"]["historyRead"],0)
        report = trend(self.db,dict(uid="monitor:4",seconds=86400))
        self.assertEqual(report["reasons"],{str(now-60):"Timeout"})
        self.db.execute("DELETE FROM heartbeats WHERE uid='monitor:4'")
        self.assertFalse(trend(self.db,dict(uid="monitor:4",seconds=86400))["reasons"])
        self.assertEqual(report["points"],
                         [(now-120,None,"maintenance"),(now-60,None,"down"),(now,9,"up")])

    def test_kuma_reason_tracks_heartbeat_and_preserves_first_finding(self):
        import time
        from monitoring import heartbeat_finding
        now = int(time.time())
        row = dict(id=4,name="Push",type="push",active=1,parent=None,status=0,interval=60,heartbeat=now-10,ping=None)
        def collect():
            batch = dict(rows=[row],reasons=[[4,now-10,"Task result 1"]])
            return json.loads(scan(self.db,{"Kuma":lambda:batch}))
        first = collect()
        lead = first["incidents"][0]["finding"]
        self.assertEqual((lead["candidate"],lead["at"]),("Task result 1",now-10))
        row.update(status=1,heartbeat=now)
        self.assertEqual(collect()["incidents"][0]["finding"],lead)
        node = first["sources"]["Kuma"]["nodes"]["monitor:4"]
        node["pushTarget"] = "task:Demo"
        event = dict(label="Action finished",result="0",at=(now-60)*1000,record=9)
        events = dict(observed=now,nodes={"execution:demo":dict(name="Demo")},runs={"Demo":[dict(events=[event])]})
        snapshot = dict(sources={"Events":events})
        self.assertIn("returned 0",heartbeat_finding(snapshot,node)["contradiction"])
        from network import heartbeat_check
        node["failureReason"] = "Task result 0x00000001 · WUD blocked by StartMobileHost"
        detail = heartbeat_finding(snapshot,node)
        self.assertIn("WudConflicts.ps1",detail["check"])
        self.assertIn("returned 0",detail["contradiction"])
        self.assertIsNone(heartbeat_check(node["failureReason"]+" https://private.invalid"))
        event["result"] = "1"
        self.assertIn("same code",heartbeat_finding(snapshot,node)["basis"])
        events["runs"]["Demo"].append(dict(events=[dict(event,record=10)]))
        self.assertNotIn("same code",heartbeat_finding(snapshot,node)["basis"])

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
        self.assertIsNone(json.loads(alert_feed(cached_snapshot(self.db)))["effective"])
        self.assertIsNone(json.loads(alert_feed(json.dumps(dict(first,collectorError="Timeout")).encode()))["effective"])
        self.assertEqual(first["sources"]["Kuma"]["edges"][0]["b"], "group:3")
        nodes = first["sources"]["Kuma"]["nodes"]
        self.assertEqual(nodes["group:3"]["downChildren"],["Proxy"])
        self.assertEqual(nodes["monitor:4"]["groupName"],"Web")
        for status, active, heartbeat, state in [
            (1, 1, now - 180, "stale"), (1, 1, now + 180, "stale"),
            (1, 1, None, "unknown"), (3, 1, now, "maintenance"),
            (1, 0, now, "disabled"), (2, 1, now, "pending")
        ]:
            row.update(status=status, active=active, heartbeat=heartbeat)
            result = collect()
            self.assertEqual(result["sources"]["Kuma"]["nodes"]["monitor:4"]["state"], state)
            self.assertNotIn("downChildren",result["sources"]["Kuma"]["nodes"]["group:3"])
            self.assertIsNone(result["incidents"][0]["ended"])
            feed = json.loads(alert_feed(json.dumps(result).encode()))
            self.assertEqual(feed["sources"]["Kuma"]["nodes"],{"monitor:4":dict(state=state,heartbeat=heartbeat)})
            self.assertNotIn("name",feed["incidents"][0])
            self.assertNotIn("symptom",feed["incidents"][0])
        row.update(status=1, active=1, heartbeat=now)
        recovered = collect()
        self.assertEqual(recovered["incidents"][0]["outcome"], "Recovered")
        self.assertEqual(json.loads(alert_feed(json.dumps(recovered).encode()))["incidents"][0]["outcome"],"Recovered")

    def test_push_target_requires_matching_registration_and_unique_current_task(self):
        import discovery, hmac, network, time
        from unittest.mock import patch
        token = "private test value"
        config = dict(monitors=[dict(kind="task",monitor_id=7,target="Backup",push_token=token)])
        check = dict(nonce="sample",proof=hmac.digest(token.encode(),b"sample","sha256").hex())
        with patch.object(network,"read_config",return_value=(json.dumps(config),"")):
            self.assertFalse(discovery.push_bindings({"7":dict(check,proof="changed")}))
            binding = discovery.push_bindings({"7":check})[7]
        now = time.time()
        windows = dict(observed=now,nodes={"task:a":dict(kind="task",name=r"\Backup")})
        events = dict(observed=now,nodes={"execution:a":dict(kind="execution",name=r"\Backup")})
        def links():
            kuma = dict(nodes={"monitor:7":dict(kind="monitor",pushKey=binding)},edges=[],observed=now)
            network.push_links(dict(sources=dict(Kuma=kuma,Windows=windows,Events=events)))
            self.assertNotIn("pushExecution",kuma["nodes"]["monitor:7"])
            self.assertNotIn("pushKey",json.dumps(kuma))
            self.assertNotIn(token,json.dumps(kuma))
            return kuma["edges"]
        self.assertEqual(links(),[dict(a="monitor:7",b="task:a",relation="collector checks")])
        windows["nodes"]["task:b"] = dict(kind="task",name=r"\other\Backup")
        self.assertFalse(links())
        del windows["nodes"]["task:b"]
        windows["pending"] = True
        self.assertFalse(links())
        windows.update(pending=False,nodes={})
        monitor = dict(kind="monitor",pushKey=binding)
        kuma = dict(nodes={"monitor:7":monitor},edges=[],observed=now)
        network.push_links(dict(sources=dict(Kuma=kuma,Windows=windows,Events=events)))
        self.assertEqual(monitor["pushExecution"],"execution:a")
        self.assertNotIn("pushTarget",monitor)
        self.assertFalse(kuma["edges"])
        events["nodes"]["execution:b"] = dict(kind="execution",name=r"\other\Backup")
        self.assertFalse(links())
        events["nodes"].pop("execution:b")
        events["pending"] = True
        self.assertFalse(links())

    def test_incident_links_require_current_evidence_and_preserve_disagreement(self):
        import time
        from monitoring import incident_context
        now = time.time()
        monitor = dict(id=1,source="Kuma",uid="monitor:1",opened=now-10,last_seen=now,ended=None)
        prior = dict(monitor,id=2,opened=now-100,ended=now-95)
        pressure = dict(monitor,id=3,source="Stats",uid="container:c")
        proxy = dict(observed=now,nodes={"p":dict(kind="proxy")},
                     edges=[dict(a="p",b="container:c",relation="proxies to")])
        kuma = dict(observed=now,nodes={"monitor:1":dict(kind="monitor",state="down",heartbeat=now,intervalSeconds=30)},
                    edges=[dict(a="monitor:1",b="p",relation="possible monitor target")])
        docker = dict(observed=now,nodes={"container:c":dict(kind="container",health="healthy")})
        events = [dict(uid="monitor:1",change="configuration changed",observed=t) for t in [now-15,now-5]]
        def report():
            rows = [monitor.copy(),prior.copy(),pressure.copy()]
            sources = dict(Docker=docker,Kuma=kuma,Proxy=proxy,Stats=dict(observed=now))
            incident_context(dict(sources=sources,incidents=rows,events=events),self.db)
            return rows
        for age,action in [(920,"pause"),(60,"oom"),(30,"die"),(25,"start"),(22,"health_status: healthy"),(3,"stop")]:
            self.db.execute("INSERT INTO docker_events(nanos,uid,action,received) VALUES(?,?,?,?)",
                            (int((now-age)*1e9),"container:c",action,now))
        current, closed, other = report()
        self.assertEqual([e["action"] for e in current["dockerEvents"]],["health_status: healthy","start","oom"])
        self.assertEqual(current["dockerEvents"],other["dockerEvents"])
        self.assertIn("healthy",current["finding"]["contradiction"])
        self.assertEqual(current["finding"]["confidence"],"Possible")
        self.assertEqual(current["possibleTarget"],dict(uid="container:c",via="proxy",probe="healthy"))
        self.assertEqual(current["priorOpenings"],1)
        self.assertEqual(current["changeAt"],now-15)
        self.assertEqual(current["related"],[3])
        self.assertEqual(other["related"],[1])
        self.assertEqual(closed,prior)
        self.db.execute("DELETE FROM docker_events")
        pressure.update(opened=now-25)
        lead = report()[0]["finding"]
        self.assertEqual((lead["candidate"],lead["incident"]),("Container RAM alert",3))
        self.assertIn("healthy",lead["contradiction"])
        pressure.update(opened=now-11,source="Restarts")
        self.assertEqual(report()[0]["finding"]["candidate"],"Container restart alert")
        monitor.update(source="Latency",last_seen=now-10)
        kuma["nodes"]["monitor:1"].update(state="up",heartbeat=now-12,intervalSeconds=30)
        kuma["latency"] = {"monitor:1":dict(status="Alert",heartbeat=now-12)}
        slow,_,other = report()
        self.assertEqual(slow["evidenceAt"],now-12)
        self.assertNotIn("finding",slow)
        pressure.update(opened=now-15,source="Docker")
        self.assertEqual(report()[0]["finding"]["candidate"],"Container failure")
        self.assertEqual(slow["possibleTarget"],current["possibleTarget"])
        self.assertEqual(other["related"],[1])
        kuma["nodes"]["monitor:1"]["intervalSeconds"] = 5
        self.assertNotIn("related",report()[2])
        kuma["nodes"]["monitor:1"]["intervalSeconds"] = 30
        kuma["latency"]["monitor:1"]["status"] = "No sample"
        self.assertNotIn("possibleTarget",report()[0])
        monitor.update(source="Kuma",last_seen=now)
        kuma["nodes"]["monitor:1"]["state"] = "down"
        pressure["last_seen"] -= 30
        self.assertNotIn("related",report()[0])
        kuma["nodes"]["monitor:1"]["state"] = "maintenance"
        self.assertNotIn("possibleTarget",report()[0])
        kuma["nodes"]["monitor:1"]["state"] = "down"
        proxy["pending"] = True
        self.assertNotIn("possibleTarget",report()[0])
        proxy["pending"] = False
        proxy["edges"].append(dict(a="p",b="container:d",relation="proxies to"))
        self.assertNotIn("possibleTarget",report()[0])

    def test_service_watch_opens_recovers_and_restores_without_changing_windows(self):
        import control
        from server import restore_preview
        from unittest.mock import patch
        def collect(state):
            data = dict(resources=dict(total=100,free=20,cpu=1),service=[dict(Name="Store",state="Running")])
            if state:
                data["service"].append(dict(Name="Worker",state=state))
            return json.loads(scan(self.db,{"Windows":lambda:data}))
        first = collect("Stopped")
        self.assertFalse(first["incidents"])
        nodes = first["sources"]["Windows"]["nodes"]
        request = control.watch_preview(self.db,dict(target="watch/Worker",enabled=True),nodes)
        with self.assertRaises(ValueError):
            control.watch_apply(self.db,request,{})
        receipt = control.watch_apply(self.db,request,nodes)
        with self.assertRaises(ValueError):
            control.watch_apply(self.db,request,nodes)
        self.assertEqual(collect("Stopped")["incidents"][0]["symptom"],"Windows service stopped")
        def unavailable():
            raise OSError("Windows inventory unavailable")
        failed = json.loads(scan(self.db,{"Windows":unavailable}))
        self.assertIsNone(next(i for i in failed["incidents"] if i["uid"]=="service:Worker")["ended"])
        self.assertIsNone(next(i for i in collect("Start Pending")["incidents"] if i["uid"]=="service:Worker")["ended"])
        self.assertEqual(next(i for i in collect("Running")["incidents"] if i["uid"]=="service:Worker")["outcome"],"Recovered")
        missing = collect(None)
        self.assertIn("missing",missing["incidents"][0]["symptom"])
        with patch("server.watch_nodes",return_value={}):
            undo = restore_preview(self.db,dict(id=receipt["id"],fingerprint=receipt["fingerprint"]),None)
        control.watch_apply(self.db,undo,{})
        self.assertEqual(collect(None)["incidents"][0]["outcome"],"Monitoring disabled")

    def test_service_alert_group_rechecks_every_name_and_restores_together(self):
        import control
        from server import restore_preview
        nodes = {"service:"+n:dict(kind="service",name=n) for n in ("Store","Worker")}
        changes = [dict(target="watch/"+n["name"],enabled=True) for n in nodes.values()]
        with self.assertRaises(ValueError):
            control.watch_preview(self.db,dict(changes=changes*2),nodes)
        approval = control.watch_preview(self.db,dict(changes=changes),nodes)
        with self.assertRaises(ValueError):
            control.watch_apply(self.db,approval,{"service:Store":nodes["service:Store"]})
        self.assertFalse(control.service_watches(self.db))
        receipt = control.watch_apply(self.db,approval,nodes)["receipts"][0]
        self.assertEqual(set(control.service_watches(self.db)),set(nodes))
        undo = restore_preview(self.db,dict(id=receipt["id"],fingerprint=receipt["fingerprint"]),None)
        redo = control.watch_apply(self.db,undo,nodes)["receipts"][0]
        self.assertFalse(control.service_watches(self.db))
        for enabled in (True,False):
            change = control.watch_preview(self.db,dict(target="watch/Worker",enabled=enabled),nodes)
            control.watch_apply(self.db,change,nodes)
        with self.assertRaisesRegex(ValueError,"service alert changed"):
            restore_preview(self.db,dict(id=redo["id"],fingerprint=redo["fingerprint"]),None)

    def test_windows_service_links_are_case_insensitive_and_keep_partial_coverage(self):
        rows = dict(resources=dict(total=100,free=20,cpu=1),
                    service=[dict(Name="Worker",state="Running"),dict(Name="Store",state="Stopped")])
        def windows():
            return json.loads(scan(self.db,{"Windows":lambda:rows}))["sources"]["Windows"]
        initial = windows()["nodes"]["service:Worker"]
        self.assertEqual(initial["serviceCoverage"],"Unavailable")
        self.assertNotIn("requires",initial)
        rows["serviceLinks"] = [dict(consumer="WORKER",required="store"),dict(consumer="Worker",required="Store"),
                                dict(consumer="Store",required="driver"),dict(consumer="unknown",required="Worker")]
        result = windows()
        self.assertEqual([e for e in result["edges"] if e["relation"]=="requires service"],
                         [dict(a="service:Worker",b="service:Store",relation="requires service")])
        store = result["nodes"]["service:Store"]
        self.assertEqual((store["dependents"],store["runningDependents"],store["otherRequirements"]),(1,1,1))
        self.assertEqual(store["serviceCoverage"],"Partial")
        self.assertEqual(result["nodes"]["service:Worker"]["otherDependents"],1)
        self.assertNotIn("service:driver",result["nodes"])
        rows["driver"] = [dict(Name="Driver",state="Running")]
        result = windows()
        self.assertIn(dict(a="service:Store",b="driver:Driver",relation="requires driver"),result["edges"])
        self.assertEqual(result["nodes"]["service:Store"]["serviceCoverage"],"Observed")
        self.assertEqual(result["nodes"]["driver:Driver"]["dependents"],1)
        self.assertEqual(result["nodes"]["service:Worker"]["serviceCoverage"],"Partial")

    def test_pid_reuse_and_service_timing(self):
        def process(pid, parent, created):
            return dict(Name="job.exe", pid=pid, parent=parent, created=created, workingSet=100)

        rows = dict(resources=dict(total=100, free=20, cpu=1), serviceObserved="2026-01-02",
                    process=[process(3, 0, "2026-01-03"), process(4, 3, "2026-01-01")],
                    service=[dict(Name="Job", pid=3)])
        def windows():
            result = json.loads(scan(self.db, {"Windows": lambda: rows}))
            return result["sources"]["Windows"]

        first = windows()
        self.assertEqual({e["relation"] for e in first["edges"]}, {"runs on"})
        rows["process"][0]["created"] = "2025-12-31"
        second = windows()
        self.assertEqual({e["relation"] for e in second["edges"]}, {"runs on", "hosted by", "started by"})
        self.assertEqual(len(first["nodes"].keys() - second["nodes"].keys()), 1)

    def test_disk_queue_needs_slow_completions_and_continuous_counters(self):
        from monitoring import disk_latency

        def observe(step,prior,depth=2):
            io = dict(frequency=1000,read=step*300,reads=step*10,
                      clock=step*600000000,queueTicks=step*600000000*depth)
            current = dict(processTick=step*60000,nodes={"drive:a":dict(kind="drive",io=io)})
            disk_latency(current,prior,dict(pollSeconds=60))
            return current

        first = observe(1,{"nodes":{}})
        second = observe(2,first)
        third = observe(3,second)
        disk = third["nodes"]["drive:a"]
        self.assertEqual((disk["averageQueue"],disk["readLatencyMs"],disk["slowQueueSamples"]),(2,30,2))
        self.assertNotIn("averageQueue",observe(4,third,0)["nodes"]["drive:a"])
        self.assertNotIn("slowQueueSamples",observe(6,third)["nodes"]["drive:a"])
        self.assertEqual(observe(2,observe(1,{"nodes":{}},0),0)["nodes"]["drive:a"]["slowQueueSamples"],0)

    def test_process_rates_follow_creation_time_and_gpu_engine(self):
        from discovery import graph
        from monitoring import process_activity
        def observe(tick,previous,pages=None):
            memory = dict(availableBytes=9000,committedBytes=120000,commitLimit=200000,
                          pagesIn=tick if pages is None else pages,clock=tick*10000)
            tasks = [dict(Name="job",pid=i,parent=0,workingSet=100,privateBytes=4*tick+i,created=str(tick if i==3 else i),
                          cpuTicks=tick*6000,readBytes=tick*2,writtenBytes=1000000-tick,
                          gpu=dict(engine="3D",enginePercent=45,engineId=f"0x00_0xabcd_phys_0_eng_{int(i==3)}"))
                     for i in (1,2,3)]
            current = graph("Windows",dict(resources=dict(total=100,free=20,cpu=95,logicalCpus=2,readyThreads=1,memoryCounters=memory),
                                           processTick=tick,process=tasks))
            process_activity(current,previous,dict(pollSeconds=60))
            return current
        first = observe(10000,{"nodes":{}})
        second = observe(70000,first)
        a,b,c = [n for n in second["nodes"].values() if n["kind"]=="process"]
        self.assertEqual((a["cpuPercent"],a["readBps"],a["gpu"]["busyPeers"]),(30,2000,1))
        self.assertNotIn("writeBps",b)
        self.assertNotIn("cpuPercent",c)
        self.assertNotIn("privateDelta",c)
        self.assertEqual(a["privateDelta"],240000)
        host = next(iter(second["samples"]))
        self.assertEqual(second["nodes"][host]["memoryCounters"]["pagesInPerSecond"],1000)
        third = observe(130000,second)
        self.assertEqual(third["nodes"][host]["memoryCounters"]["lowMemorySamples"],2)
        self.assertNotIn("pagesInPerSecond",observe(190000,third,0)["nodes"][host]["memoryCounters"])
        self.assertNotIn("lowMemorySamples",observe(300000,second)["nodes"][host]["memoryCounters"])
        self.assertNotIn("busyPeers",c["gpu"])
        nodes = second["nodes"]
        self.assertEqual([nodes[k]["pid"] for k in nodes[a["activeEngine"]]["engineOwners"]],[1,2])
        self.assertEqual([nodes[k]["pid"] for k in nodes[next(iter(second["samples"]))]["cpuLeaders"]],[1,2])
        self.assertEqual(len({e["b"] for e in second["edges"] if e["relation"]=="active on GPU engine"}),2)
        self.assertFalse(any("cpuPercent" in n for n in observe(300000,second)["nodes"].values()))

    def test_update_backfill_survives_rotation_without_moving_scheduler_cursor(self):
        from unittest.mock import patch
        from monitoring import task_runs, UPDATE_TASK
        task = dict(nodes={"task:updates":dict(kind="task",name=UPDATE_TASK)})
        def batch(record):
            event = dict(task="Other",run="x",record=record,at=5000,event=100,result=None)
            return dict(nodes={},edges=[],observed=6,events=[event],syncRecords=None)
        entry = dict(task=UPDATE_TASK,run="daily",record=10,at=1000,event=100,result=None)
        first,second = batch(3000),batch(6000)
        with patch("monitoring.scheduler_records",return_value=[entry]) as read:
            task_runs(first,{},task)
            task_runs(second,first,task)
            read.assert_called_once_with(None,task=UPDATE_TASK)
        self.assertEqual(second["records"][0]["record"],6000)
        self.assertEqual(second["runs"][UPDATE_TASK][0]["start"],1000)
        self.assertNotIn(entry,second["records"])
        rotated = dict(batch(6100),observed=3700)
        with patch("monitoring.scheduler_records",return_value=[]):
            task_runs(rotated,second,task)
        self.assertEqual(rotated["runs"][UPDATE_TASK][0]["start"],1000)

    def test_upgrade_versions_keep_live_registration_separate_from_report(self):
        import discovery
        from unittest.mock import patch
        lines = ["Name   Id            Version  Available  Source","-"*47,
                 "Tool   Tool.Example  1.1      1.2        winget","1 upgrade available."]
        item = dict(package="Tool.Example")
        discovery.upgrade_versions(lines,[item])
        self.assertEqual((item["previous"],item["target"]),("1.1","1.2"))
        with patch.object(discovery.winreg,"OpenKey"), patch.object(discovery.winreg,"QueryValueEx") as read:
            read.return_value = ("1.3",discovery.winreg.REG_SZ)
            discovery.user_package_versions([dict(upgradeFailures=[item])])
            self.assertEqual(item["userVersion"],"1.3")
            read.side_effect = FileNotFoundError
            discovery.user_package_versions([dict(upgradeFailures=[item])])
            self.assertNotIn("userVersion",item)
            self.assertEqual(item["target"],"1.2")
            item["code"] = "0x8A150057"
            with patch.object(discovery,"portable_link_conflicts",side_effect=[{"tool.exe":"Other.Tool"},{}]):
                discovery.user_package_versions([dict(upgradeFailures=[item])])
                self.assertEqual(item["result"],"Shared aliases")
                discovery.user_package_versions([dict(upgradeFailures=[item])])
                self.assertNotIn("linkConflicts",item)
                self.assertEqual(item["result"],"Removal failed")

    def test_sonarr_scan_and_push_are_independent_of_scheduler_success(self):
        import discovery
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        with TemporaryDirectory() as root, patch.object(discovery,"SONARR_LOGS",Path(root).resolve()):
            start = 1767225600000
            worker = dict(start=start+700,end=start+1200,durationMs=500)
            watcher = dict(worker)
            later = dict(start=start+5000,end=start+6200,durationMs=1200)
            (Path(root)/"recovery.log").write_text("2026-01-01 00:00:00Z Starting mode=AUTO-METADATA\n"
                "2026-01-01 00:00:01Z Recovery run complete.\n")
            (Path(root)/"kuma-watch.log").write_text("2026-01-01 00:00:01Z PUSH status=down attempt=1 message=private title\n")
            discovery.sonarr_evidence({discovery.SONARR_WORKER:[later,worker],discovery.SONARR_WATCH:[watcher]})
            self.assertEqual(worker["scanResult"],"Scan completed")
            self.assertEqual(later["scanResult"],"No matching scan")
            self.assertTrue(watcher["scanReview"])
            self.assertNotIn("private",str(watcher))

    def test_hevc_pause_requires_unique_run_and_does_not_expose_log_text(self):
        from datetime import datetime
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        import discovery
        stamp = datetime(2026,12,15,0,0,3)
        at = int(stamp.timestamp()*1000)
        run = dict(start=at-1800,end=at+500,correlation="one")
        with TemporaryDirectory() as folder, patch.object(discovery,"HEVC_LOGS",Path(folder).resolve()):
            path = discovery.HEVC_LOGS/"Run-20261215-000003-123.log"
            path.write_text(fr"[{stamp}] Start mode=RunOnce pid=123 script=D:\Docker\Automation\Media-HEVC-Worker\Invoke-Media-HEVC-Unattended.ps1"
                            +f"\n[{stamp}] DRAINED: private\n",encoding="utf-8")
            discovery.hevc_evidence([run,dict(run,correlation="two")],at/1000+1)
            self.assertNotIn("hevc",run)
            discovery.hevc_evidence([run],at/1000+1)
            self.assertEqual(run.pop("hevc"),dict(label="Maintenance pause",at=at))
            path.write_text(fr"[{stamp}] Start mode=RunOnce pid=123 script=D:\Services\HEVC\Workers\Invoke-HEVCUnattended.ps1"
                            +f"\n[{stamp}] DRAINED: private\n",encoding="utf-8")
            discovery.hevc_evidence([run],at/1000+1)
            self.assertEqual(run["hevc"],dict(label="Maintenance pause",at=at))
            lines = ["out_time=00:10:09.123456","dup_frames=0","drop_frames=0","speed=4.61x","progress=continue"]
            with path.open("a",encoding="utf-8") as stream:
                stream.writelines(f"[{stamp}] {line}\n" for line in lines)
            discovery.hevc_evidence([run],at/1000+1)
            self.assertEqual(run.pop("hevc"),dict(at=at,label="FFmpeg sample",mediaTime="00:10:09",speed=4.61))
            with path.open("a",encoding="utf-8") as stream:
                stream.write("[2026-12-15 00:00:05] progress=end\n")
            discovery.hevc_evidence([run],at/1000+1)
            self.assertEqual(run.pop("hevc")["speed"],4.61)
            with path.open("a",encoding="utf-8") as stream:
                stream.write(f"[{stamp}] speed=private\n[{stamp}] progress=continue\n")
            discovery.hevc_evidence([run],at/1000+1)
            self.assertNotIn("hevc",run)

    def test_upgrade_report_requires_one_enclosing_run_and_matching_total(self):
        from datetime import datetime
        from pathlib import Path
        from unittest.mock import mock_open, patch
        import discovery
        stamp = datetime.now().astimezone().replace(microsecond=0)
        start = int(stamp.timestamp()*1000)
        run = dict(start=start,end=start+800,durationMs=800,outcome="Action needs review")
        report = "\n".join(stamp.isoformat()+" "+line for line in (
            "Starting Updates","ignored command details","Package Tool.Example exit=-1978335107","Upgrade failures: 1"))
        path = discovery.UPDATE_LOGS/stamp.strftime("Updates-%Y-%m-%d_%H-%M-%S.log")
        with patch.object(Path,"is_file",return_value=True), patch.object(Path,"resolve",return_value=path), \
                patch.object(Path,"open",mock_open(read_data=report.encode())):
            discovery.update_failures([run,dict(run)])
            self.assertNotIn("upgradeFailures",run)
            with patch.object(Path,"open",mock_open(read_data=(report[:-1]+"2").encode())):
                discovery.update_failures([run])
                self.assertNotIn("upgradeFailures",run)
            discovery.update_failures([run])
            self.assertEqual(run["upgradeFailures"],[dict(package="Tool.Example",code="0x8A15007D")])
            clean = dict(start=start,end=start+800,durationMs=800,outcome="Scheduler completed")
            report = "\n".join(stamp.isoformat()+" "+line for line in (
                "Starting Updates","Package Tool.Example exit=0","Package Tool.Other exit=0",
                "Verification Tool.Example: installed=1.2 target=1.2"))
            with patch.object(Path,"open",mock_open(read_data=report.encode())):
                discovery.update_failures([clean])
            self.assertEqual([p["result"] for p in clean["upgradeChecks"]],["Target matched","Exit 0 only"])

    def test_cleanup_check_tracks_running_jobs_and_unverified_or_imminent_starts(self):
        from datetime import datetime,timedelta
        import discovery
        now = datetime.now().astimezone()
        nodes = {"task:"+name:dict(state="Ready",registration="current",dailyFixed=True,
                 schedule=[{}],nextRun=(now+timedelta(hours=3)).isoformat()) for name in discovery.CLEANUP_PEERS}
        self.assertEqual(discovery.cleanup_check(nodes,now)["blockers"],[])
        worker = nodes["task:"+discovery.HEVC_TASK]
        worker.update(state="Running",lastRun=(now-timedelta(hours=3)).isoformat())
        nodes["task:"+discovery.WUD_TASK]["nextRun"] = (now+timedelta(hours=2)).isoformat()
        del nodes[next(k for k in nodes if "PhotoPrism" in k)]
        issues = discovery.cleanup_check(nodes,now)["blockers"]
        self.assertEqual({i["task"]:i["reason"] for i in issues},
                         {"HEVC":"Running","WUD V19":"Starts within 2 h","PhotoPrism backup":"Schedule unverified"})

    def test_cleanup_window_requires_fixed_registered_schedules_and_handles_midnight(self):
        from datetime import datetime,timedelta
        import discovery
        day = datetime.now().replace(hour=23,minute=30,second=0,microsecond=0)
        cleanup = dict(registration="current",state="Ready",timeout="PT2H",nextRun=(day+timedelta(days=1)).isoformat())
        nodes = {"task:"+discovery.VHDX_TASK:cleanup}
        for name in discovery.CLEANUP_PEERS:
            nodes["task:"+name] = dict(registration="current",state="Ready",dailyFixed=True,
                                       schedule=[dict(start="2025-01-01T01:30:00")])
        worker = nodes["task:"+discovery.HEVC_TASK]
        worker.update(dailyFixed=False,schedule=[dict(start="2025-01-01T00:00:00")])
        discovery.cleanup_window(nodes)
        self.assertNotIn("cleanupWindow",cleanup)
        worker["dailyFixed"] = True
        discovery.cleanup_window(nodes)
        self.assertEqual(cleanup["cleanupWindow"]["overlaps"],[dict(task="HEVC",time="00:00")])
        self.assertIn("candidate",cleanup["cleanupWindow"])
        from unittest.mock import patch
        with patch("discovery.datetime",wraps=datetime) as clock:
            clock.now.return_value=day
            worker.update(state="Running",lastRun=day.replace(hour=0).isoformat())
            discovery.cleanup_window(nodes)
            self.assertEqual(cleanup["cleanupWindow"]["observedOverlap"],["HEVC"])

    def test_cleanup_projects_half_minute_triggers_and_cross_midnight_slots(self):
        import discovery
        from datetime import datetime,timedelta
        day = datetime.now().replace(hour=0,minute=0,second=0,microsecond=0)
        nodes = {"task:"+name:dict(state="Ready",registration="ok",dailyFixed=True,
                schedule=[dict(start="2025-01-01T10:32:30")]) for name in discovery.CLEANUP_PEERS}
        cleanup = nodes["task:"+discovery.VHDX_TASK] = dict(state="Ready",registration="ok",timeout="PT2H",
                nextRun=(day+timedelta(days=1,hours=10)).isoformat())
        discovery.cleanup_window(nodes)
        window = cleanup["cleanupWindow"]
        self.assertEqual(window["overlaps"][0]["time"],"10:32:30")
        self.assertTrue(any(m%60==15 for _,m in window["minuteSlots"]))
        self.assertEqual(discovery.cleanup_slot(1395),"23:15–01:15")
        window["minuteSlots"] = [(30,1395)]
        run = dict(start=day.timestamp()*1000,end=day.timestamp()*1000+60000,durationMs=60000)
        discovery.cleanup_history(nodes,dict(observed=day.timestamp()+120,runs={discovery.WUD_TASK:[run]}))
        self.assertEqual(window["recentOverlap"][0]["task"],"WUD V19")
        self.assertNotIn("coordinateHevc",window)

    def test_cleanup_history_keeps_a_finished_overlap_after_log_rotation(self):
        from datetime import datetime, timedelta
        from unittest.mock import patch
        import discovery, monitoring
        name = discovery.HEVC_TASK
        nodes = {"task:"+k:dict(kind="task",name=k,state="Ready") for k in discovery.CLEANUP_PEERS}
        cleanup = nodes["task:"+discovery.VHDX_TASK] = dict(kind="task",name=discovery.VHDX_TASK)
        day = datetime.now().replace(hour=0,minute=0,second=0,microsecond=0)
        def entry(number,code,at):
            return dict(record=number,task=name,event=code,run="one",at=int(at.timestamp()*1000),result=None)
        start = entry(1,100,day-timedelta(minutes=30))
        stop = entry(2,102,day+timedelta(minutes=10))
        def batch(events,hour):
            return dict(nodes={},edges=[],observed=(day+timedelta(hours=hour)).timestamp(),events=events,syncRecords=None)
        initial,refresh = batch([start,stop],1),batch([],3)
        with patch("monitoring.scheduler_records",return_value=[]),patch("monitoring.hevc_evidence"),patch("monitoring.vhdx_evidence"):
            monitoring.task_runs(initial,{},dict(nodes=nodes))
            initial["records"] = []
            monitoring.task_runs(refresh,initial,dict(nodes=nodes))
        nodes["task:"+name]["schedule"] = [dict(start=day.replace(hour=9,minute=45).isoformat())]
        window = cleanup["cleanupWindow"] = dict(minuteSlots=[(60,0),(30,600),(15,720)])
        discovery.cleanup_history(nodes,refresh)
        self.assertEqual(window["recentOverlap"][0]["task"],"HEVC")
        self.assertEqual(window["alternative"]["time"],"12:00–14:00")
        self.assertEqual(window["jobsWithHistory"],1)
        self.assertNotIn("minuteSlots",window)
        self.assertEqual(refresh["records"],[])

    def test_task_overlap_replay_and_gap(self):
        def event(record, run, code, result=None):
            return dict(task="Example", run=run, record=record, at=record * 1000, event=code, result=result)

        def collect(events):
            return json.loads(scan(self.db, {"Events": lambda: dict(events=events)}))["sources"]["Events"]

        first = [event(1, "one", 100), event(2, "two", 100)]
        collect(first)
        more = first + [event(3, "one", 201, "1"), event(4, "one", 102), event(5, "two", 102)]
        collect(more)
        replay = collect(more)
        runs = replay["runs"]["Example"]
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[0]["durationMs"], 3000)
        self.assertEqual(runs[1]["outcome"], "Action needs review")
        self.assertEqual(len(runs[1]["events"]), 3)
        self.assertNotIn("gap", replay)
        gap = collect([event(i, str(i), 100) for i in range(10, 510)])
        self.assertIn("gap", gap)

    def test_notification_task_uses_only_matching_adjacent_failure(self):
        from unittest.mock import patch
        from discovery import task_event, UX_TASK
        from monitoring import task_runs, task_failure, notification_evidence
        xml = fr"""<Event><System><EventID>203</EventID><EventRecordID>10</EventRecordID>
          <TimeCreated SystemTime="2026-12-15T11:22:37.118Z"/></System>
          <EventData><Data Name="TaskName">{UX_TASK}</Data><Data Name="ResultCode">2147942402</Data>
          <Data Name="ActionName">%systemroot%\system32\MusNotification.exe</Data></EventData></Event>"""
        action = task_event(xml)
        self.assertNotIn("notificationLaunch",task_event(xml.replace("MusNotification","Other")))
        start = dict(action,event=101,record=11)
        del start["notificationLaunch"]
        current = dict(events=[start,action],nodes={},edges=[],observed=start["at"]/1000,syncRecords=None)
        with patch("monitoring.scheduler_records",return_value=[]):
            task_runs(current,{})
        runs = current["runs"][UX_TASK]
        failure = task_failure(runs[0])
        with patch("monitoring.UX_PROGRAM") as program:
            program.stat.side_effect = FileNotFoundError()
            notification_evidence(runs,failure)
        self.assertEqual((failure["actionRecord"],failure["programState"]),(10,"Missing"))
        runs[1]["events"][0]["at"]-=1
        other = task_failure(runs[0])
        notification_evidence(runs,other)
        self.assertNotIn("program",other)

    def test_defender_skip_requires_matching_scan_and_reason(self):
        from unittest.mock import patch
        from discovery import DEFENDER_TASK, defender_skip
        records = [dict(task=DEFENDER_TASK,record=i,event=kind,at=1000+i,run="job",
                        result="2147942402" if kind==201 else None,defenderScan=kind==201)
                   for i,kind in enumerate((100,200,201,102))]
        action = lambda: dict(events=records[::-1],syncRecords=None)
        begin = dict(event="1000",at=1001,scan="a",trigger="55",record=1)
        stop = dict(event="1002",at=1002,scan="b",record=2,index="4",
                    reason="Scheduled scan was skipped because the last successful scan was within the last 7 days")
        with patch("discovery.event_records",return_value=[stop,begin]):
            first = json.loads(scan(self.db,{"Events":action}))
            self.assertIsNone(first["incidents"][0]["ended"])
            stop["scan"] = "a"
            result = json.loads(scan(self.db,{"Events":action}))
            run = result["sources"]["Events"]["runs"][DEFENDER_TASK][0]
            self.assertEqual(run["defenderSkip"]["stopRecord"],2)
            self.assertEqual(run["events"][2]["result"],"2147942402")
            self.assertEqual(result["incidents"][0]["outcome"],"Skipped · recent scan")
            stop["reason"] = "Other interruption"
            self.assertIsNone(defender_skip(1001,1002))

    def test_defender_interruption_keeps_scheduler_failure_after_later_quick_scan(self):
        from unittest.mock import patch
        from discovery import DEFENDER_TASK, defender_interruption
        records = [dict(task=DEFENDER_TASK,record=i,event=kind,at=1000+i*1000,run="job",
                        result="2147943691" if kind==201 else None)
                   for i,kind in enumerate((100,200,201,102))]
        begin = dict(event="1000",at=2060,scan="a",trigger="55",record=1,kind="Quick Scan")
        stop = dict(event="1002",at=3056,scan="a",record=2,index="3",kind="Quick Scan",reason="RPC connection rundown")
        later = dict(event="1000",at=5000,scan="b",record=3,kind="Quick Scan")
        done = dict(event="1001",at=6000,scan="b",record=4,kind="Quick Scan")
        with patch("discovery.event_records",return_value=[done,later,stop,begin]):
            result = json.loads(scan(self.db,{"Events":lambda:dict(events=records[::-1],syncRecords=None)}))
            run = result["sources"]["Events"]["runs"][DEFENDER_TASK][0]
            self.assertEqual(run["outcome"],"Action needs review")
            self.assertEqual(run["defenderStop"]["laterCompleted"],6)
            self.assertIsNone(result["incidents"][0]["ended"])
            done["scan"] = "c"
            self.assertNotIn("laterCompleted",defender_interruption(2000,3000))
            stop["scan"] = "d"
            self.assertIsNone(defender_interruption(2000,3000))

    def test_scheduler_xml_and_partial_failure_refresh(self):
        from discovery import task_event, SYNC_TASK
        from time import time
        event = task_event(f"""<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">
          <System><EventID>100</EventID><EventRecordID>42</EventRecordID>
          <TimeCreated SystemTime="2026-12-14T14:32:55.7639999Z"/><Correlation ActivityID="{{AB}}"/></System>
          <EventData><Data Name="TaskName">{SYNC_TASK}</Data><Data Name="UserContext">S-1-5-18</Data>
          <Data Name="ActionName">private</Data></EventData></Event>""")
        self.assertEqual(event,dict(task=SYNC_TASK,event=100,record=42,at=1797258775763,run="ab",result=None,syncSystem=True))
        event["at"] = int(time()*1000)-1000
        first = json.loads(scan(self.db,{"Events":lambda:dict(events=[event]),"Kuma":lambda:[]}))
        failure = dict(event,event=201,record=43,at=event["at"]+500,result="1")
        updated = json.loads(scan(self.db,{"Events":lambda:dict(events=[failure,event])},first))
        read = updated["sources"]["Events"]["failureRead"]
        self.assertEqual(read["at"],failure["at"]/1000)
        self.assertGreaterEqual(read["delayMs"],500)
        self.assertEqual(updated["sources"]["Kuma"],first["sources"]["Kuma"])
        self.assertEqual(updated["scannedAt"],first["scannedAt"])
        self.assertEqual(updated["incidents"][0]["source"],"Events")
        replay = json.loads(scan(self.db,{"Events":lambda:dict(events=[failure])},updated))
        self.assertEqual(replay["sources"]["Events"]["failureRead"],read)

    def test_failure_publishes_before_slow_probe_and_advances_cursor(self):
        from discovery import task_events
        from threading import Event
        from time import time
        from types import SimpleNamespace
        from unittest.mock import patch
        first = dict(task="Example",run="abc",record=41,at=int(time()*1000)-100,event=100,result=None)
        old = json.loads(scan(self.db,{"Events":lambda:dict(events=[first]),"Kuma":lambda:[]}))
        failure = dict(first,record=42,event=201,at=first["at"]+50,result="1")
        released = Event()
        signal = SimpleNamespace(subscription=True,changed=lambda:not released.is_set())
        updates = []
        def slow():
            if not released.wait(3):
                raise TimeoutError()
            return []
        def publish_failure():
            updates.append(json.loads(scan(self.db,{"Events":task_events},old,task_signal=signal)))
            released.set()
        with patch("discovery.scheduler_records",side_effect=[[failure,first],[failure]]) as read, patch("discovery.sync_records",return_value=None):
            final = json.loads(scan(self.db,{"Kuma":slow,"Events":task_events},task_signal=signal,on_failure=publish_failure))
            read.assert_called_with((42,failure["at"]))
        self.assertEqual(len(updates),1)
        self.assertNotIn("error",final["sources"]["Kuma"])
        self.assertEqual(updates[0]["incidents"][0]["source"],"Events")
        self.assertEqual(updates[0]["sources"]["Events"]["failureRead"],final["sources"]["Events"]["failureRead"])

    def test_event_cursor_survives_failure_and_detects_reused_record_ids(self):
        from unittest.mock import patch
        from discovery import task_events
        def event(record, at):
            return dict(task="Example", run=str(at), record=record, at=at, event=100, result=None)
        def collect():
            return json.loads(scan(self.db, {"Events":task_events}))["sources"]["Events"]
        first, second = event(15,1000), event(30,2000)
        with patch("discovery.sync_records",return_value=None), patch("discovery.scheduler_records") as query:
            query.side_effect = [[first], OSError(), [second,first], [second], [event(30,3000)]]
            collect()
            query.assert_called_with(None)
            self.assertIn("error",collect())
            result = collect()
            query.assert_called_with((15,1000))
            self.assertNotIn("gap",result)
            self.assertEqual(len(collect()["runs"]["Example"]),2)
            query.assert_called_with((30,2000))
            reset = collect()
            self.assertIn("gap",reset)
            self.assertEqual(len(reset["runs"]["Example"]),1)

    def test_sync_operator_check_pairs_native_launcher_with_its_host(self):
        import maintenance
        from unittest.mock import patch
        pins = {
            "Start-AWACController.ps1":"cfe98800deb41767d1b5c34d75e55202c39f908321acd69fedc2c8a39ceab799",
            "monitoring_production.py":"094b54d6b28fbda99ac41ca37968d2202a19b88c3c248d5a9a6c939f0cadb80f",
            "monitoring_ollama.py":"a104a016f78cb84964f632cf9e3731387dd728a6d4b46d74a28bda6f0adece34",
            "production_host_memory.py":"64f208df9724be369cc8cfe22a0ed884fb818b1638dc5ffc51e8b48d3940d36f",
            "production_host.py":"b9475ec184d288573adcf0fe5e8a4c866aef21492d312954be7367c79b730036",
            "win_pipe.py":"1a25c832a67cde85a3bdb695281fb437beffa108569c9fec7978f18de94630e7",
            "KumaSync.py":"e0f3d3e866316a54772d613713100ade2bc729bf8acc19313a268751116d681a",
        }
        runs = [{"start":1000,"syncSystem":True}]
        def config(path):
            if path.name=="config.pending.json":
                return '{"operators":["S-1-5-18"]}',""
            return "",pins[path.name]
        with patch.object(maintenance,"read_config",side_effect=config):
            self.assertEqual(maintenance.sync_operator_check(runs)["state"],"Listed on disk")
            pins["production_host_memory.py"]="851ff1357f7528c54beeab86b0fca39d381205d807dcee71e0e27807a22486b5"
            result = maintenance.sync_operator_check(runs)
            self.assertEqual(result["state"],"Policy unverified")
            self.assertEqual(result["unreviewed"],["production_host_memory.py"])
            pins["production_host_memory.py"]="7fac6da60ba35e4930183ae2f8535be59c30ad48e9f51114f3680522c7b2f6c7"
            for launcher in ("28ea4040902b17314d1be5efe06f1b7facbc202114b004ffa72fa4f28ad01117",
                             "00410cc73b8fe41cc6c4bf6fe69441e21d43dbca4ef76f5a11246c06f05ca482"):
                pins["Start-AWACController.ps1"]=launcher
                self.assertEqual(maintenance.sync_operator_check(runs)["state"],"Listed on disk")
            for launcher in ("fc9a92221b80f16bec4548ed24047c2843ea7affb247ea141fbdda3580c12b7f",
                             "54d42898ec56c300c96597c584fc2bd61919cef863974c5487da51d36d30abc7",
                             "ba0fa57bec59ee725d6d7f44638470e3e2ff29c74821a8e28588630c1f85c22b"):
                pins["Start-AWACController.ps1"]=launcher
                pins["production_host_hlv.py"]=pins["production_host_memory.py"]
                self.assertEqual(maintenance.sync_operator_check(runs)["unreviewed"],["production_host_hlv.py"])
                pins["production_host_hlv.py"]="f3155ea119e46f1174c9e6dcf13cbca38ab64cfff5b95c051a3f5e4c49223d16"
                self.assertEqual(maintenance.sync_operator_check(runs)["state"],"Listed on disk")
            pins["Start-AWACController.ps1"]="d33c267cbfa3a59ad35d1d076f6adea06f99d432fe5938bdcb099830f1ad1b6e"
            self.assertEqual(maintenance.sync_operator_check(runs)["unreviewed"],["production_host_hlv.py"])
            pins["production_host_hlv.py"]="07711664e7414af3bb7f60cfaf75011e87d73944669cc5e9b1abcebed9dc28b7"
            self.assertEqual(maintenance.sync_operator_check(runs)["state"],"Listed on disk")
            pins["production_host_acceptance.py"]="0"*64
            pins["Start-AWACController.ps1"]="0"*64
            self.assertIn("Controller launcher",maintenance.sync_operator_check(runs)["unreviewed"])

    def test_sync_holds_are_redacted_and_only_link_to_unique_completed_runs(self):
        import discovery
        from io import BytesIO
        from unittest.mock import patch
        lines = (b"1970-01-01T00:00:02+00:00 HOLD: Pipe read timeout\n"
                 b"1970-01-01T00:00:02.500+00:00 PASS: maintenance state verified\n"
                 b"1970-01-01T00:00:02.600+00:00 PASS: maintenance state verified private\n"
                 b"1970-01-01T00:00:03+00:00 HOLD: private detail\n")
        with patch.object(discovery,"SYNC_LOG") as path:
            path.resolve.return_value = path
            path.open.return_value = BytesIO(lines)
            records = discovery.sync_records()
        task = r"\HomeLab\Applications\AWAC\MaintainWhisperSubsMonitoring"
        events = [dict(task=task,run="one",record=i,at=i*1000,event=e,result="0")
                  for i,e in enumerate([100,200,201,102],1)]
        def collect():
            return json.loads(scan(self.db, {"Events":lambda:dict(events=events,syncRecords=records)}))["sources"]["Events"]
        result = collect()
        self.assertNotIn("private",json.dumps(result))
        self.assertEqual(result["syncLog"]["timeouts"],1)
        self.assertEqual(result["syncLog"]["passes"],1)
        self.assertEqual(result["syncLog"]["entries"],2)
        self.assertEqual(result["runs"][task][0]["holds"][1]["category"],"Other hold")
        self.assertTrue(result["nodes"]["execution:"+task.lower()]["review"])
        import maintenance
        self.assertEqual(maintenance.sync_operator_check(result["runs"][task]),{"state":"Account unknown"})
        events[0]["syncUser"] = True
        sid = "S-1-5-21-1-2-3-1001"
        with patch.object(discovery,"collector_identity",return_value=("local",sid)), \
             patch.object(maintenance,"read_config",return_value=(json.dumps({"operators":[sid]}),"changed")):
            check = maintenance.sync_operator_check(collect()["runs"][task])
        self.assertTrue(check["listedOnDisk"])
        self.assertEqual(check["account"],"Collector user")
        self.assertNotIn(sid,str(check))
        del events[0]["syncUser"]
        events[0]["syncSystem"] = True
        with patch.object(maintenance,"read_config",return_value=('{"operators":["S-1-5-18"]}',"changed")):
            check = maintenance.sync_operator_check(collect()["runs"][task])
        self.assertEqual(check["state"],"Policy unverified")
        self.assertIn("Controller launcher",check["unreviewed"])
        self.assertIn("production_host_acceptance.py",check["unreviewed"])
        self.assertEqual(check["timedOutRuns"],1)
        self.assertNotIn("S-1-5",str(check))
        events.append(dict(events[2],run="partial",record=7,result="1"))
        with patch.object(discovery,"run",return_value="{}"),patch.object(discovery,"sync_records",return_value=records):
            evidence = maintenance.sync_check(dict(sources={"Events":collect()}))
        self.assertEqual([evidence["task"][k] for k in ("retained","timed","timeouts")],[2,1,1])
        self.assertEqual(evidence["task"]["holdRuns"],1)
        self.assertEqual(evidence["task"]["holdCategories"],{"Other hold":1,"Pipe read timeout":1})
        self.assertEqual((evidence["task"]["passRuns"],evidence["task"]["lastPass"]),(1,2.5))
        self.assertFalse(evidence["kuma"]["current"])
        self.assertEqual(evidence["history"]["entries"],3)
        self.assertEqual(evidence["history"]["lastPass"],2.5)
        with patch.object(discovery,"sync_records",side_effect=[None,records]):
            history = maintenance.sync_history(dict(automatic=[
                dict(started=1,finished=2.2,waitingFor=[task[1:]]),
                dict(started=2.3,finished=3,waitingFor=[task[1:]]),
                dict(started=1,finished=4,waitingFor=["AWAC-Mobile-Web"])]))
        self.assertEqual((history["filesRead"],history["reportedWaits"],history["waitsWithHold"]),(1,2,2))
        self.assertEqual(history["waitCategories"],{"Pipe read timeout":1,"Other hold":1})
        events.extend([dict(events[0],run="two",record=5),dict(events[3],run="two",record=6)])
        self.assertFalse(any("holds" in run or "syncPasses" in run for run in collect()["runs"][task]))

    def test_gpu_hold_requires_owned_clean_worker_and_paused_pair(self):
        import maintenance
        from unittest.mock import patch
        results = {"status":{"result":"Ready","normal":True},"telemetry":{"result":"WhisperSubs closed"}}
        row = {"scoped":1,"active":0,"paused":1}
        worker = "owner exited 0 false"
        def run(*args,**kwargs):
            return worker if "inspect" in args else json.dumps([row])
        with patch("discovery.run",side_effect=run),patch.object(maintenance,"read_config") as config:
            config.return_value = ('{"worker":"owner","monitors":[110,111]}',"")
            self.assertEqual(maintenance.sync_scope(results)["state"],"GPU hold verified")
            for worker in ("other exited 0 false","owner exited 1 false","owner exited 0 true","owner running 0 false"):
                self.assertEqual(maintenance.sync_scope(results)["state"],"Unknown target")
            worker = "owner exited 0 false"
            row["active"] = 1
            self.assertEqual(maintenance.sync_scope(results)["state"],"Differs")
            row.update(active=0,paused=0)
            self.assertEqual(maintenance.sync_scope(results)["state"],"Unknown target")
            row["paused"] = 1
            results["status"]["normal"] = False
            self.assertEqual(maintenance.sync_scope(results)["state"],"Unknown target")
            results["status"]["normal"] = True
            config.return_value = ('{"worker":"owner","monitors":[110]}',"")
            self.assertEqual(maintenance.sync_scope(results)["state"],"Unknown target")

    def test_sync_check_retains_independent_evidence_without_raw_replies(self):
        import io
        import maintenance
        from contextlib import redirect_stdout
        from unittest.mock import Mock, patch
        pipe = Mock()
        pipe.client.side_effect = [TimeoutError("private"),dict(ok=True,result={"WhisperSubs":"Open | 1 ticket(s)","secret":"private"})]
        output = io.StringIO()
        with patch.dict("sys.modules",win_pipe=pipe),patch("sys.path",[]),redirect_stdout(output):
            exec(maintenance.SYNC_READS,{})
        self.assertNotIn("private",output.getvalue())
        results = json.loads(output.getvalue())
        self.assertEqual(results["status"]["result"],"Timed out")
        self.assertEqual(results["telemetry"]["result"],"WhisperSubs open")
        self.assertEqual([call.args[1]["action"] for call in pipe.client.call_args_list],["status","telemetry"])
        with patch("discovery.run",return_value='[{"scoped":1,"active":0}]') as query:
            self.assertEqual(maintenance.sync_scope(results)["state"],"Unknown target")
            results["status"]["result"] = "Ready"
            self.assertEqual(maintenance.sync_scope(results)["state"],"Matches")
            results["status"]["result"] = "Training"
            results["telemetry"]["result"] = "WhisperSubs closed"
            self.assertEqual(maintenance.sync_scope(results)["state"],"Differs")
            query.return_value = '[{"scoped":0,"active":1}]'
            drift = maintenance.sync_scope(results)
            self.assertEqual(drift["state"],"Check scope")
            self.assertNotIn("active",drift)

    def test_restart_requires_matching_running_resident_task(self):
        from datetime import datetime
        from monitoring import confirmed_restart
        name = r"\LabMCP Shared Service"
        run = dict(trigger="User launch", start=1700000000000, events=[dict(label=s) for s in
                   ("User launch","Started","Action started")])
        task = dict(state="Running", lastResult="0x00041301", lastRun=datetime.fromtimestamp(1700000000).isoformat())
        self.assertTrue(confirmed_restart(name,run,task))
        self.assertFalse(confirmed_restart("Other",run,task))
        self.assertFalse(confirmed_restart(name,run,dict(task,state="Ready")))
        self.assertFalse(confirmed_restart(name,dict(run,start=1700000005000),task))
        self.assertFalse(confirmed_restart(name,dict(run,end=1700000010000),task))

    def test_scheduler_idle_stop_keeps_unrelated_errors_open(self):
        events = [dict(task=task,run=task,record=offset+i,at=i*1000,event=event,
                       result=code if event==201 else None)
                  for task,code,offset in [("Idle","2147943691",0),("Broken","1",10)]
                  for i,event in enumerate([100,200,201,102,328],1)]
        snapshot = json.loads(scan(self.db, {"Events":lambda:dict(events=events)}))
        nodes = snapshot["sources"]["Events"]["nodes"]
        self.assertEqual(nodes["execution:idle"]["state"],"Deferred · idle period ended")
        self.assertEqual(nodes["execution:broken"]["state"],"Action needs review")

    def test_new_launch_after_termination_preserves_previous_failure(self):
        events = [dict(task="Controller",run="a" if i<=5 else "b",record=i,at=i*1000,event=event,
                       result="2147943691" if event==201 else None)
                  for i,event in enumerate([100,200,201,102,111,100,200],1)]
        def collect():
            return json.loads(scan(self.db, {"Events":lambda:dict(events=events)}))

        snapshot = collect()
        self.assertEqual(snapshot["incidents"][0]["symptom"],"Scheduler · Previous run terminated, new run started")
        self.assertIsNone(snapshot["incidents"][0]["ended"])
        self.assertEqual(snapshot["sources"]["Events"]["nodes"]["execution:controller"]["correlation"],"a")
        events.extend(dict(task="Controller",run="b",record=i,at=i*1000,event=event,
                           result="0" if event==201 else None) for i,event in enumerate([201,102],8))
        self.assertIsNotNone(collect()["incidents"][0]["ended"])

    def test_time_trigger_and_action_are_distinct_from_scheduler_completion(self):
        def collect(correlation,code,trigger,registration=None):
            batch = [dict(task="Example",run=correlation,record=i,at=i*1000,event=event,
                          result=code if event==201 else None)
                     for i,event in enumerate([107,100,200,201,102],1 if correlation=="a" else 6)]
            windows = dict(resources=dict(total=100,free=50,cpu=0),
                           scripts={"example.vbs":dict(sha256="a"*64,workerResult="Does not wait")},
                           task=[dict(Name="Example",triggers=[trigger],registration=registration,
                                      actionTypes=["ExecAction"],actions=[dict(program="wscript.exe",script="example.vbs")])])
            return json.loads(scan(self.db, {"Windows":lambda:windows,"Events":lambda:dict(events=batch)}))

        failed = collect("a","2147942402","Daily")
        self.assertEqual(failed["incidents"][0]["taskFailure"]["reason"],"File not found")
        evidence = failed["sources"]["Events"]["nodes"]["execution:example"]
        self.assertEqual(evidence["trigger"],"Time trigger")
        self.assertEqual(evidence["state"],"Action needs review")
        self.assertEqual(evidence["binding"],"Partial definition")
        self.assertIsNone(failed["incidents"][0]["ended"])
        changed = collect("a","2147942402","Hourly")
        self.assertEqual(changed["sources"]["Events"]["nodes"]["execution:example"]["binding"],
                         "Changed since observation")
        recovered = collect("b","0","Hourly","original")
        current = recovered["sources"]["Events"]["nodes"]["execution:example"]
        self.assertEqual(current["state"],"Action returned zero")
        self.assertEqual(current["failedRuns"],1)
        self.assertEqual(recovered["incidents"][0]["outcome"],"Recovered")
        self.assertNotIn("taskFailure",recovered["incidents"][0])
        self.assertEqual(current["binding"],"Matched at observation")
        self.assertEqual(current["workerResult"],"Does not wait")
        changed = collect("b","0","Hourly","replacement")
        self.assertNotIn("workerResult",changed["sources"]["Events"]["nodes"]["execution:example"])
        self.assertEqual(changed["sources"]["Events"]["nodes"]["execution:example"]["binding"],"Changed since observation")
        self.assertEqual([(e["uid"],e["change"]) for e in changed["events"] if e["change"]=="task definition changed"],
                         [("task:Example","task definition changed")])

    def test_volume_restore_needs_no_live_stack_and_rotation_rejects_reused_name(self):
        import hashlib
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import verification
        folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        disk = dict(folder=str(folder),disk=1,dockerDisk=0,id="test",free=1024**3)
        self.enterContext(patch("verification.recovery_disk",return_value=disk))
        self.enterContext(patch("deployment.check_locks"))
        data = b"private volume"
        info = dict(files=1,bytes=len(data),manifest=hashlib.sha256(data).hexdigest(),volumes={"store":"/data"},
                    service="api",project="hv-test",stackOwner="original")
        snapshot = self.enterContext(patch("verification.stack_snapshot",return_value=(info,data)))
        detached = self.enterContext(patch("verification.volume_archive"))
        def backup(action,**kw):
            request = dict(project="hv-test",service="api",action=action,disk="test",**kw)
            return verification.workload_backup(self.db,folder,request,None,stack=True)
        plan = backup("plan")
        self.assertFalse(list(folder.iterdir()))
        receipt = backup("store",**plan)
        self.assertEqual(receipt["outcome"],"Verified")
        saved = folder/receipt["name"]
        self.assertNotIn(data,saved.read_bytes())
        snapshot.reset_mock()
        checked = backup("check")
        self.assertEqual(checked["fileRestore"],"Passed")
        self.assertGreaterEqual(checked["rehearsalSeconds"],0)
        self.assertLessEqual(checked["savedAt"],checked["checked"])
        snapshot.assert_not_called()
        detached.assert_called_with(info["volumes"],archive=data)
        info["stackOwner"] = "another"
        with self.assertRaisesRegex(ValueError,"different project owner"):
            backup("plan")
        self.assertTrue(saved.exists())

    def test_online_backup_requires_approved_source_before_checkpoint(self):
        from unittest.mock import patch
        import verification
        disk = dict(folder="unused",disk=1,dockerDisk=0,id="test",free=1024**3)
        info = dict(project="hv-test",service="db",uid="container:trial",volumes={"data":"/var/lib/postgresql"},
                    credential="trial",credentialVersion="v1",maxBytes=96*1024**2,online="pg_basebackup")
        self.enterContext(patch("verification.pocket_disk",return_value=disk))
        self.enterContext(patch("deployment.check_locks"))
        self.enterContext(patch("verification.stack_snapshot",return_value=(info,None)))
        capture = self.enterContext(patch("verification.postgres_snapshot"))
        request = dict(project="hv-test",service="db",disk="test")
        approval = verification.workload_backup(self.db,None,dict(request,action="plan"),None,stack=True)
        capture.assert_not_called()
        with patch("deployment.postgres_credential",return_value=("v2","test")):
            with self.assertRaisesRegex(ValueError,"Credential changed"):
                verification.workload_backup(self.db,None,dict(request,action="store",**approval),None,stack=True)
        capture.assert_not_called()

    def test_pocketrisu_coverage_ignores_only_sqlite_shared_memory(self):
        import io,tarfile,verification
        from unittest.mock import patch
        def content(index=b"a",log=b"a",other=b"a"):
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream,mode="w:gz") as archive:
                files = {str(i):b"SQLite format 3\0" for i in range(4)}
                files.update({"0-shm":index,"0-wal":log,"unrelated-shm":other})
                for name,data in files.items():
                    member = tarfile.TarInfo("save/"+name)
                    member.size = len(data)
                    archive.addfile(member,io.BytesIO(data))
            with patch.object(verification,"workload_crypt",return_value=stream.getvalue()):
                return verification.pocket_content(b"sealed")
        original = content()
        self.assertEqual(original,content(index=b"b"))
        self.assertNotEqual(original,content(log=b"b"))
        self.assertNotEqual(original,content(other=b"b"))

    def test_pocketrisu_rotation_needs_unchanged_source_and_detached_startup(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import verification
        folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        disk = dict(folder=str(folder),disk=1,dockerDisk=0,id="test",free=1024**3)
        info = dict(files=7,databases=4,bytes=4096,manifest="a"*64,scripts=["b"*64,"c"*64])
        self.enterContext(patch("verification.recovery_disk",return_value=disk))
        self.enterContext(patch("deployment.check_locks"))
        self.enterContext(patch("compose.pocketrisu_source",return_value=["id","name","image"]+[None]*12))
        self.enterContext(patch("compose.save_archive",return_value=(info,b"private archive")))
        startup = self.enterContext(patch("compose.rehearse_save"))
        def backup(action,**args):
            return verification.workload_backup(self.db,folder,dict(action=action,disk="test",**args),None)
        def preview(name):
            with patch("time.strftime",return_value=name):
                return backup("plan",uid="container:id")
        first = preview("pocketrisu-20261215T000001Z.risu")
        self.assertFalse(list(folder.iterdir()))
        self.assertEqual(backup("store",**first)["outcome"],"Verified")
        def coverage():
            return verification.pocket_coverage(self.db,folder,info,"image")["status"]
        self.assertEqual(coverage(),"Matches")
        saved = folder/first["plan"]["name"]
        self.assertNotIn(b"private archive",saved.read_bytes())
        startup.assert_called_once_with("image","a"*64,b"private archive",scripts=info["scripts"])
        second = preview("pocketrisu-20261215T000002Z.risu")
        info["manifest"] = "b"*64
        self.assertEqual(coverage(),"Save differs")
        with self.assertRaises(ValueError):
            backup("store",**second)
        third = preview("pocketrisu-20261215T000003Z.risu")
        self.assertEqual(backup("store",**third)["outcome"],"Verified")
        self.assertFalse(saved.exists())
        fourth = preview("pocketrisu-20261215T000004Z.risu")
        startup.side_effect = ValueError()
        self.assertEqual(backup("store",**fourth)["outcome"],"Recovery required")
        startup.side_effect = None
        self.assertEqual(backup("check")["name"],third["plan"]["name"])
        (folder/third["plan"]["name"]).write_bytes(b"corrupt")
        self.assertEqual(coverage(),"Unverified")

    def test_backup_limits_preserve_existing_archives_and_restore_from_history(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import control, settings, verification
        from server import restore_preview
        with TemporaryDirectory() as folder, patch("verification.installed",return_value=("Passed","",None)):
            root = Path(folder).resolve() / "release"
            for i in range(51):
                (root.parent/f"verified-1.{i}.dpapi").touch()
            def listing():
                return verification.archives(self.db,root)
            self.assertEqual(len(listing()["rows"]),51)
            space = verification.archive_capacity(self.db,root.parent,settings.read(self.db))
            self.assertEqual(space["blocked"],listing()["blocked"])
            self.assertEqual(space["replaceCount"],0)
            self.assertNotIn("rows",space)
            self.assertNotIn("folder",space)
            self.assertEqual(listing()["suggestedLimits"],dict(backupCount=52,backupMiB=256))
            with patch("verification.shutil.disk_usage",return_value=type("Space",(),{"free":64*1024**2+space["estimatedBytes"]*5})):
                plan = verification.backup(self.db,root,dict(action="capacity",additional=5))
                self.assertEqual((plan["availableCopies"],plan["maximumCopies"]),(0,5))
                self.assertEqual(plan["suggestedLimits"],dict(backupCount=56,backupMiB=256))
                self.assertIsNone(verification.backup(self.db,root,dict(action="capacity",additional=6))["suggestedLimits"])
            with self.assertRaisesRegex(ValueError,"count limit"):
                verification.backup(self.db,root,dict(action="create"))
            approval = settings.preview(self.db,dict(revision=0,values=dict(backupCount=60,backupMiB=32)))
            settings.apply(self.db,approval)
            self.assertIsNone(listing()["blocked"])
            self.assertIsNone(listing()["suggestedLimits"])
            self.assertEqual(control.receipts(self.db)[0]["after"]["backupCount"],60)
            prior = json.loads(self.db.execute("SELECT desired FROM monitoring_revisions").fetchone()[0])
            self.assertNotIn("backupCount",prior)
            self.assertEqual(settings.preview(self.db,dict(revision=1,values=dict(prior,pollSeconds=90)))["plan"]["values"]["backupCount"],60)
            with (root.parent/"verified-1.0.dpapi").open("r+b") as archive:
                archive.truncate(32*1024**2)
            self.assertIn("storage limit",listing()["blocked"])
            self.assertEqual(listing()["suggestedLimits"],dict(backupCount=60,backupMiB=33))
            plan = verification.backup(self.db,root,dict(action="capacity",additional=12))
            self.assertEqual(plan["suggestedLimits"],dict(backupCount=63,backupMiB=32+(12*plan["estimatedBytes"]+1048575)//1048576))
            undo = restore_preview(self.db,dict(id=1,fingerprint=approval["fingerprint"]),None)
            settings.apply(self.db,undo)
            self.assertEqual(listing()["limits"]["values"],dict(backupCount=50,backupMiB=256))
            self.assertEqual(listing()["count"],51)

    def test_recovery_copy_requires_the_reviewed_disk_and_current_quota(self):
        import hashlib, settings, verification
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as folder, patch("verification.installed",return_value=("Passed","",None)):
            root = Path(folder).resolve()/"release"
            target = root.parent/"copies"
            disk = dict(id="A"*64,folder=str(target),disk=1,sourceDisk=0)
            with patch("verification.recovery_disks",return_value=[disk]), patch("verification.subprocess.run") as run:
                approval = verification.backup(self.db,root,dict(action="plan",disk=disk["id"]))
                request = dict(action="store",disk=disk["id"],**approval)
                self.assertFalse(target.exists())
                for change in (dict(disk="B"*64),dict(plan=dict(request["plan"],name="../other.dpapi"))):
                    with self.assertRaises(ValueError):
                        verification.backup(self.db,root,{**request,**change})
                disk["disk"] = 2
                with self.assertRaisesRegex(ValueError,"changed"):
                    verification.backup(self.db,root,request)
                disk["disk"] = 1
                run.assert_not_called()
                path = target/request["plan"]["name"]
                def snapshot(command,**kwargs):
                    if "-VerifyOnly" in command:
                        return verification.subprocess.CompletedProcess(command,0,json.dumps(dict(
                            sha256=hashlib.sha256(b"copy").hexdigest().upper(),revision=3,
                            startup=dict(status="Passed",preferences=dict(pollSeconds=90)))))
                    self.assertEqual(command[-2:],["-RecoveryId",disk["id"]])
                    target.mkdir()
                    path.write_bytes(b"copy")
                run.side_effect = snapshot
                self.assertFalse(verification.backup(self.db,root,request)["failed"])
                with self.assertRaisesRegex(ValueError,"changed"):
                    verification.backup(self.db,root,request)
                self.assertEqual(verification.archives(self.db,root)["count"],0)
                verification.backup(self.db,root,dict(action="verify",name=path.name,disk=disk["id"]))
                rows = verification.backup(self.db,root,dict(action="list",disk=disk["id"]))["rows"]
                self.assertEqual(rows[0]["result"]["fingerprint"],approval["fingerprint"])
                preview = verification.backup(self.db,root,dict(action="preview",disk=disk["id"],name=path.name,
                    revision=0,sha256=rows[0]["result"]["sha256"],keys=["pollSeconds"]))
                (root.parent/path.name).write_bytes(b"copy")
                with patch("verification.recovery_disks",return_value=[]), self.assertRaisesRegex(ValueError,"disk changed"):
                    settings.apply(self.db,preview,root=root)
                self.assertEqual(settings.apply(self.db,preview,root=root)["values"]["pollSeconds"],90)
                self.assertEqual(settings.apply(self.db,preview["rollback"])["values"]["pollSeconds"],60)

    def test_rotation_keeps_previous_copy_until_verified_and_rechecks_identity(self):
        import hashlib, settings, verification
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as folder, patch("verification.installed",return_value=("Passed","",None)):
            root = Path(folder).resolve()/"release"
            old = root.parent/"homelab-20260101T000000Z.dpapi"
            old.write_bytes(b"old")
            marks = settings.recovery_marks(self.db)
            status = "Passed"
            def snapshot(command,**kwargs):
                path = Path(command[command.index("-Path")+1])
                if "-VerifyOnly" not in command:
                    path.write_bytes(b"new")
                    return
                return verification.subprocess.CompletedProcess(command,0,json.dumps(dict(
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest().upper(),marks=marks,startup=dict(status=status))))
            disk = dict(id="A"*64,folder=str(root.parent),disk=1,sourceDisk=0)
            with patch("verification.recovery_disks",return_value=[disk]), patch("verification.subprocess.run",side_effect=snapshot):
                verification.backup(self.db,root,dict(action="verify",name=old.name,disk=disk["id"]))
                self.assertEqual(verification.backup(self.db,root,dict(action="plan",disk=disk["id"]))["plan"]["replace"],[])
                for i in range(49):
                    (root.parent/f"verified-1.{i}.dpapi").touch()
                approval = verification.backup(self.db,root,dict(action="plan",disk=disk["id"]))
                self.assertEqual([r["name"] for r in approval["plan"]["replace"]],[old.name])
                request = dict(action="store",disk=disk["id"],**approval)
                status = "Review"
                result = verification.backup(self.db,root,request)
                self.assertFalse(result["rotationComplete"])
                self.assertEqual(old.read_bytes(),b"old")
                (root.parent/result["name"]).unlink()
                status = "Passed"
                result = verification.backup(self.db,root,request)
                self.assertEqual(result["replaced"],[old.name])
                self.assertFalse(old.exists())
                self.assertEqual((root.parent/result["name"]).read_bytes(),b"new")
                with self.assertRaises(ValueError):
                    verification.backup(self.db,root,request)

    def test_selected_preferences_require_the_verified_archive_until_apply(self):
        import hashlib, settings, verification, control
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as folder, patch("verification.installed",return_value=("Passed","",None)):
            root = Path(folder).resolve()/"release"
            path = root.parent/"verified-1.0.dpapi"
            path.write_bytes(b"original")
            digest = hashlib.sha256(path.read_bytes()).hexdigest().upper()
            startup = dict(status="Passed",preferences=dict(pollSeconds=90,diskFreePercent=22))
            result = dict(revision=5,sha256=digest,startup=startup)
            request = dict(action="preview",name=path.name,sha256=digest,revision=0,keys=["pollSeconds"])
            with patch("verification.subprocess.run") as check:
                check.return_value.stdout = json.dumps(result)
                verification.backup(self.db,root,dict(action="verify",name=path.name))
                with self.assertRaisesRegex(ValueError,"select changed"):
                    verification.backup(self.db,root,dict(request,keys=["historyDays"]))
                approval = verification.backup(self.db,root,request)
            path.write_bytes(b"replaced")
            with self.assertRaisesRegex(ValueError,"Archive changed"):
                settings.apply(self.db,approval,root=root)
            self.assertEqual(settings.read(self.db)["revision"],0)
            path.write_bytes(b"original")
            saved = settings.apply(self.db,approval,root=root)
            self.assertEqual((saved["values"]["pollSeconds"],saved["values"]["diskFreePercent"]),(90,10))
            self.assertEqual(control.receipts(self.db)[0]["archive"]["sha256"],digest)
            path.unlink()
            self.assertEqual(settings.apply(self.db,approval["rollback"])["values"]["pollSeconds"],60)

    def test_rehearsal_checks_cached_inventory_and_reconciles_only_the_copy(self):
        import verification
        self.collect(lambda:[])
        with self.db:
            self.db.execute("INSERT INTO control_changes(target,outcome) VALUES('user/NO_COLOR','Pending')")
        restored = sqlite3.connect(":memory:")
        self.addCleanup(restored.close)
        self.db.backup(restored)
        restored.execute("PRAGMA query_only=ON")
        result = verification.rehearse(restored)
        inventory = result.pop("inventory")
        self.assertEqual(result,dict(status="Review",sources=1,recovery=1))
        self.assertEqual(inventory[-1],dict(source="Docker",status="Saved",observed=json.loads(
            self.db.execute("SELECT body FROM snapshot WHERE source='Docker'").fetchone()[0])["observed"]))
        self.assertIn(dict(source="Kuma",status="Missing"),inventory)
        restored.execute("UPDATE snapshot SET body=json_set(body,'$.observed',99999999999)")
        self.assertIn(dict(source="Docker",status="Undated"),verification.rehearse(restored)["inventory"])
        self.assertEqual(self.db.execute("SELECT outcome FROM control_changes").fetchone()[0],"Pending")
        restored.execute("UPDATE snapshot SET body='private'")
        self.assertEqual(verification.rehearse(restored),dict(status="Failed",stage="Saved inventory"))

    def test_archive_comparison_detects_changes_and_rejects_stale_evidence(self):
        import hashlib
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import settings
        import verification
        with TemporaryDirectory() as folder, patch("verification.installed",return_value=("Passed","",None)):
            path = Path(folder).resolve() / "homelab-20261213T183916Z.dpapi"
            path.touch()
            def read():
                return verification.archives(self.db,path.parent/"release")["rows"][0]
            def record(result):
                self.db.execute("INSERT OR REPLACE INTO archive_checks VALUES(?,?,?,?,?)",
                                (path.name,path.stat().st_mtime_ns,path.stat().st_size,123,json.dumps(result)))
            record({"revision":1})
            self.assertNotIn("coverage",read())
            record({"startup":dict(release="older",status="Passed")})
            self.assertNotIn("startup",read()["result"])
            self.db.execute("INSERT INTO views VALUES('private','original')")
            self.db.executemany("INSERT INTO control_changes(id,outcome) VALUES(?,?)",[(1,"Pending"),(2,"Verified")])
            marks = settings.recovery_marks(self.db)
            marks.pop("Connection versions")
            record({"marks":marks})
            self.assertEqual(read()["coverage"]["Saved views"],"Matches")
            self.db.execute("UPDATE views SET body='different note'")
            self.db.execute("UPDATE control_changes SET outcome='Recovery required' WHERE id=1")
            row = read()
            self.assertEqual(row["coverage"]["Change receipts"],"Differs")
            self.assertEqual(row["coverage"]["Saved views"],"Differs")
            self.assertEqual(row["coverage"]["Connection versions"],"Unknown")
            self.assertNotRegex(str(row),"marks|private|different note")
            path.write_bytes(b"changed")
            self.assertNotIn("result",read())
            info = path.stat()
            record(dict(marks=marks,sha256=hashlib.sha256(path.read_bytes()).hexdigest().upper()))
            self.assertEqual(read()["digestStatus"],"Matches")
            path.write_bytes(b"altered")
            os.utime(path,ns=(info.st_atime_ns,info.st_mtime_ns))
            row = read()
            self.assertEqual(row["digestStatus"],"Recheck")
            self.assertNotIn("result",row)
            self.assertNotIn("coverage",row)

    def test_media_backup_requires_local_intact_database_and_config(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import verification
        import zipfile

        with TemporaryDirectory() as directory, patch("media.CONFIG",Path(directory).resolve()):
            name = "sonarr_backup_v4.0.20.3014_2026.12.11_23.18.43.zip"
            path = Path(directory)/"sonarr"/"Backups"/"scheduled"/name
            path.parent.mkdir(parents=True)
            for table in ("Config","VersionInfo","ScheduledTasks","Series"):
                self.db.execute("CREATE TABLE "+table+"(id INTEGER PRIMARY KEY)")
            image = self.db.serialize()
            def build(data,config="<Config><Port>8989</Port></Config>"):
                with zipfile.ZipFile(path,"w") as archive:
                    archive.writestr("config.xml",config)
                    archive.writestr("sonarr.db",data)
                return dict(name=name,size=path.stat().st_size)
            record = build(image)
            evidence = {}
            self.assertEqual(verification.check_zip("sonarr",record,evidence=evidence)[0],"Passed")
            self.assertTrue(verification.media_archive_current("sonarr",evidence))
            self.assertEqual(verification.check_zip("sonarr",dict(record,name="../"+name))[0],"Unknown")
            path.write_bytes(path.read_bytes().replace(b"<Port>",b"<Lost>"))
            self.assertFalse(verification.media_archive_current("sonarr",evidence))
            self.assertEqual(verification.check_zip("sonarr",record)[0],"Failed")
            self.assertEqual(verification.check_zip("sonarr",build(b"not a database"))[0],"Failed")
            self.assertEqual(verification.check_zip("sonarr",build(image,"<Config>"))[0],"Failed")
            self.assertEqual(verification.check_zip("sonarr",build(image[:18]+b"\x02\x02"+image[20:]))[0],"Unknown")

    def test_webui_archive_needs_the_committed_log_and_rejects_corruption(self):
        from contextlib import closing
        from io import BytesIO
        from pathlib import Path
        import tarfile
        from tempfile import TemporaryDirectory
        import maintenance

        with TemporaryDirectory() as directory:
            path = Path(directory)/"webui.db"
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA page_size=4096")
                db.execute("PRAGMA journal_mode=WAL")
                for name in ("user","chat","auth"):
                    db.execute("CREATE TABLE "+name+"(id INTEGER PRIMARY KEY)")
                image = path.read_bytes()
                wal = path.with_name("webui.db-wal").read_bytes()
                db.execute("CREATE TABLE orphan(owner INTEGER REFERENCES user(id))")
                db.execute("INSERT INTO orphan VALUES(42)")
                db.commit()
                broken = path.with_name("webui.db-wal").read_bytes()
        def check(log):
            stream = BytesIO()
            with tarfile.open(fileobj=stream,mode="w") as archive:
                for name,content in (("./webui.db",image),("./webui.db-wal",log)):
                    member = tarfile.TarInfo(name)
                    member.size = len(content)
                    archive.addfile(member,BytesIO(content))
            return maintenance.webui_database(bytearray(stream.getvalue()))
        self.assertEqual(check(wal),"In-memory restore passed")
        self.assertEqual(check(broken),"Foreign key violation")
        self.assertEqual(check(wal[:-1]),"Unverified")
        self.assertEqual(check(wal[:-1]+bytes([wal[-1]^1])),"Unverified")

    def test_recovery_checks_bind_journal_to_receipt_and_archive(self):
        import hashlib
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import maintenance

        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            journal = root/"attempt-journal"/("a"*64+"-"+"b"*32+".json")
            journal.parent.mkdir()
            folder = root/"managed-receipts"/"web-20260101-010203-450"
            folder.mkdir(parents=True)
            receipt = folder/"receipt.json"
            record = dict(Schema=1,Container="web",CandidateId="sha256:"+"a"*64,
                          StartedUtc="2026-01-01T01:02:03Z",Receipt=str(receipt))
            journal.write_text(json.dumps(record))
            self.assertEqual(maintenance.attempts(root)[2],1)
            data = dict(Container="web",Candidate=record["CandidateId"],Previous="sha256:"+"b"*64,
                        Status="Healthy",RecoveryTag="local/update-recovery:"+folder.name)
            receipt.write_text(json.dumps(data))
            self.assertEqual(maintenance.attempts(root)[2],0)
            (folder/"data.tar").write_bytes(b"abc")
            (folder/"data.sha256").write_text(hashlib.sha256(b"abc").hexdigest())
            self.assertEqual(maintenance.archive(folder,3),("Checksum matched",3))
            self.assertEqual(maintenance.archive(folder,2),("Outside read budget",0))
            (folder/"data.tar").write_bytes(b"bad")
            self.assertEqual(maintenance.archive(folder,3),("Checksum mismatch",3))
            receipt.write_text(json.dumps(dict(data,Container="other")))
            self.assertEqual(maintenance.attempts(root)[2],1)
            journal.write_text(json.dumps(dict(record,Receipt=str(root/"other"/"receipt.json"))))
            with self.assertRaises(ValueError):
                maintenance.attempts(root)

    def test_automatic_report_keeps_only_known_wait_names(self):
        from unittest.mock import patch
        import discovery
        report = dict(Schema=1,Apply=True,TrialOnly=False,Status="PreflightBlocked",
                      StartedUtc="2026-01-01T01:00:00+00:00",FinishedUtc="2026-01-01T01:05:00+00:00",
                      Error="Maintenance wait expired: AWAC-Mobile-Web, private, CoordinateEncoding, MaintainStorage, BackupDatabase, MaintainSharedNetwork",AuthorizationId="private")
        path = discovery.WUD_AUTOMATIC/"WUD-V19-Automatic-20260101-010000-000.json"
        with patch.object(discovery,"WUD_AUTOMATIC") as root, patch.object(discovery.network,"read_config",
                return_value=(json.dumps(report),"hash")):
            root.resolve.return_value = root
            root.glob.return_value = [path]
            result = discovery.automatic_reports()
            pending = dict(Schema=1,Apply=True,TrialOnly=False,Status="TrialAuthorized",
                           StartedUtc="2026-01-01T02:00:00Z",ExpiresUtc="2026-01-01T02:30:00Z")
            root.glob.return_value = [path,path.with_name("WUD-V19-Automatic-20260101-020000-000.json")]
            with patch.object(discovery.network,"read_config",side_effect=lambda p:(json.dumps(report if p==path else pending),"hash")), \
                    patch.object(discovery.time,"time",return_value=discovery.datetime.fromisoformat(pending["StartedUtc"]).timestamp()) as now:
                self.assertEqual(discovery.automatic_reports(),result)
                now.return_value += 1801
                with self.assertRaises(ValueError):
                    discovery.automatic_reports()
        self.assertEqual(result[0]["waitingFor"], [
            discovery.MOBILE_TASK[1:],discovery.HEVC_TASK[1:],r"HomeLab\Docker\Maintenance\MaintainStorage",
            r"HomeLab\Docker\WUD\BackupDatabase",r"HomeLab\Docker\Networking\MaintainSharedNetwork"])
        self.assertNotIn("private",json.dumps(result))
        self.assertTrue(result[0]["timeout"])

    def test_wud_terminal_receipt_and_live_docker_identity_are_separate(self):
        from unittest.mock import patch
        import discovery
        import time
        cid,image = "a"*64,"sha256:"+"b"*64
        healthy = dict(Id=cid,ImageId=image,State="running",Health="healthy")
        doc = dict(Schema=1,Apply=True,TrialOnly=False,Status="NoDeploymentPerformed",StageRemoved=True,
                   StartedUtc="2026-01-01T00:00:00Z",FinishedUtc="2026-01-01T00:01:00Z",
                   BeforeOpenWebUI=healthy,AfterOpenWebUI=healthy,Attempts=[],CoordinatorExit=0,
                   UnrelatedContainerChanges=[],BreakerPresent=False,BridgeEnabledMarkerPresentAfter=False,
                   ProductionApprovalPresentAfter=False)
        row = [cid,"/open-webui",image,"tag","running","healthy",None,None,None,{},{},[],[],0,"start"]
        path = discovery.WUD_AUTOMATIC/"WUD-V19-Automatic-20260101-000000-000.json"
        def latest():
            with patch.object(discovery,"WUD_AUTOMATIC") as root, patch.object(discovery.network,"read_config",
                    return_value=(json.dumps(doc),"hash")):
                root.resolve.return_value = root
                root.glob.return_value = [path]
                reports = discovery.automatic_reports()
            probes = {"Docker":lambda:[row],"WUD":lambda:(time.time(),
                      [dict(Container="open-webui",Mode="LocalSource",Status="Unknown")],reports)}
            return json.loads(scan(self.db,probes))["sources"]["WUD"]["nodes"]["coordinator:wud-v19"]
        self.assertEqual(latest()["trial"]["attempts"],0)
        doc.update(Status="AutomaticRouteTrialPassed",Attempts=[dict(Container="open-webui",IdentityMatches=True,
                   Status="Healthy",CandidateId=image,ReceiptPath="private")])
        passed = latest()
        self.assertEqual(passed["dockerCheck"],"Healthy match")
        self.assertNotIn("private",json.dumps(passed))
        self.assertNotIn("dockerCheck",json.loads(cached_snapshot(self.db))["sources"]["WUD"]["nodes"]["coordinator:wud-v19"])
        row[2] = "sha256:"+"c"*64
        self.assertEqual(latest()["dockerCheck"],"Image unconfirmed")
        del doc["StageRemoved"]
        self.assertEqual(latest()["state"],"Report needs review")
        doc["StageRemoved"] = True
        doc["Attempts"][0]["CandidateId"] = row[2]
        self.assertNotIn("trial",latest())

    def test_sync_timing_counts_only_recent_completed_runs_and_handles_minute_crossings(self):
        import maintenance
        runs = [dict(start=at,end=at+duration,durationMs=duration) for at,duration in
                [(1000,1000),(3603000,27000),(3650000,12000),(3710000,12000)]]
        runs.append(dict(start=3700000))
        timing = maintenance.sync_timing(dict(observed=3720,runs={maintenance.discovery.SYNC_TASK:runs}))
        self.assertEqual((timing["completed"],timing["beforeHalf"],timing["latestFinishMs"]),(2,1,62000))

    def test_hevc_stop_requests_cover_current_and_legacy_workers(self):
        import maintenance
        from unittest.mock import patch
        for path, label in (
            (maintenance.HEVC / "CoordinatorStop.request", "HEVC coordinator stop"),
            (maintenance.LEGACY_HEVC / "coordinator-stop.request", "Legacy HEVC coordinator stop"),
        ):
            with self.subTest(path=path), patch("maintenance.presence",
                    side_effect=lambda candidate: "Present" if candidate == path else "Absent"):
                present = [name for name, item in maintenance.markers().items() if item["state"] == "Present"]
                self.assertEqual(present, [label])

    def test_current_wud_runner_requires_the_reviewed_package(self):
        import maintenance
        from unittest.mock import patch
        pins = {
            "Invoke-WUDV19Automatic.ps1": "2f31384853fff7d1747cd00cf16ef4aded9112fc1d9131f58b94d57b4a63786b",
            "Assert-WUDV16Readiness.ps1": "c7fe122714a38401e98fcb444bd94d2063f8ef87dde59130b72c5a35a6f77a06",
            "Assert-AwacIdle.py": "36923be01549423693c3133a62fd8f735d0740de826b84bd4f68d3689eb0ce1e",
            "PackageHashes.json": "15d98af828c69dbb6e8aed2acbb2b63b4bce94970293c0010c695aa15e56a64c",
        }
        with patch("maintenance.read_config", side_effect=lambda p: ("", pins[p.name])):
            self.assertEqual(maintenance.runner_matches(), "Mobile identity check")
            for name in pins:
                with self.subTest(name=name), patch.dict(pins, {name: "0"*64}):
                    self.assertIsNone(maintenance.runner_matches())

    def test_wud_mobile_release_requires_matching_companion_files(self):
        import maintenance
        from unittest.mock import patch
        runner = "1401a5cc861dfba8288ecb00d356db64fc257cdc565bd9e6cc23df573e35a02d"
        pins = {
            "Invoke-WUDV19Automatic.ps1": runner,
            "Assert-WUDV16Readiness.ps1": "0acb021cdc79b9f3a62f13a8b68ffa04dbc1ea88e6abe1b98ee8a6bb413c7986",
            "Assert-AwacIdle.py": "a385a771c6de79b2247ef922b268f7dd02cb1e6c98e380598f82776d0ef90777",
            "PackageHashes.json": "2e2f22f2694345c0d6d30f848afad4247a7d5bbb5f455158b10e092205d54c98",
        }
        with patch("maintenance.read_config",side_effect=lambda p: ("",pins[p.name])):
            self.assertEqual(maintenance.runner_matches(),"Mobile identity check")
            for name in pins:
                with self.subTest(name=name), patch.dict(pins,{name:"0"*64}):
                    self.assertIsNone(maintenance.runner_matches())

    def test_wud_busy_tasks_follow_grouped_paths_and_controller_state(self):
        import maintenance
        from time import time
        from unittest.mock import patch
        now = time()
        controller = r"\HomeLab\Applications\AWAC\StartController"
        startup = r"\HomeLab\Applications\AWAC\WaitForStartup"
        storage = r"\HomeLab\Docker\Maintenance\MaintainStorage"
        network = r"\HomeLab\Docker\Networking\MaintainSharedNetwork"
        rows = [dict(name=name,state="Running") for name in (storage,startup,controller)]
        nodes = {name:dict(kind="task",name=name,state="Queued") for name in (
            network, r"\Other\MaintainSharedNetwork", r"\HomeLab\Docker\WUD\StartMobileHost")}
        snapshot = dict(sources={"Windows":dict(observed=now,nodes=nodes)})
        with patch("control.maintenance_schedules",return_value=dict(observed=now,rows=rows)):
            tasks = maintenance.task_evidence(snapshot)
            self.assertEqual({t["name"] for t in tasks["busy"]},{storage,startup,network})
            snapshot["sources"]["WUD"] = dict(observed=now,automatic=[
                dict(finished=now-30,waitingFor=[controller[1:],storage[1:]])])
            with patch("maintenance.runner_matches",return_value="Mobile identity check"):
                waits = maintenance.wait_check(snapshot)["reportedWaits"]
                self.assertEqual({w["name"]:w["rule"] for w in waits},
                                 {controller[1:]:"Allowed while running",storage[1:]:"Would wait"})
            rows[-1]["state"] = "Queued"
            self.assertIn(controller, {t["name"] for t in maintenance.task_evidence(snapshot)["busy"]})

    def test_protected_schedules_bound_rows_by_broker_version(self):
        import control
        from unittest.mock import patch
        with patch("control.subprocess.run") as run:
            for count in (7,10):
                snapshot = dict(observed=123,expected=count,rows=[{}]*count)
                run.return_value.stdout = json.dumps(snapshot)
                self.assertEqual(control.maintenance_schedules(),snapshot)
                snapshot["rows"].append({})
                run.return_value.stdout = json.dumps(snapshot)
                with self.assertRaises(ValueError):
                    control.maintenance_schedules()

    def test_reported_waits_keep_task_observations_separate_from_report_time(self):
        import maintenance
        from unittest.mock import patch
        from time import time
        now = time()
        mobile,sync = maintenance.discovery.WUD_WAITS[:2]
        task = dict(kind="task",name="\\"+mobile,state="Running")
        windows = dict(observed=now-15,nodes={"mobile":task})
        wud = dict(observed=now,automatic=[dict(finished=now-3600,waitingFor=[mobile,sync])])
        snapshot = dict(sources={"Windows":windows,"WUD":wud})
        with patch("control.maintenance_schedules",side_effect=ValueError), patch("discovery.sync_records",
                return_value=[dict(at=now*1000,category="Pipe busy")]), patch("discovery.run",
                return_value=json.dumps(dict(skipped=2,first=now-120,latest=now-60,instanceId="private"))):
            windows["nodes"]["wud_host"] = dict(task,name=r"\HomeLab\Docker\WUD\StartMobileHost")
            del windows["nodes"]["mobile"]
            self.assertEqual(maintenance.task_evidence(snapshot)["reportedWaits"][0]["state"],"Unavailable")
            windows["nodes"]["mobile"] = task
            first,second = maintenance.task_evidence(snapshot)["reportedWaits"]
            self.assertEqual(first["instance"],dict(skipped=2,first=now-120,latest=now-60))
            self.assertEqual((first["state"],first["reportedAt"],first["observed"]),("Running",now-3600,now-15))
            self.assertEqual(second["state"],"Unavailable")
            with patch("maintenance.runner_matches",return_value=True):
                windows["nodes"]["queued"] = dict(task,name=r"\Folder\HEVC worker",state="Queued")
                windows["nodes"]["controller"] = dict(task,name=r"\HomeLab\Applications\AWAC\StartController")
                check = maintenance.wait_check(snapshot)
                self.assertEqual(check["otherBusy"],[dict(name="HEVC worker",state="Queued",source="Windows",
                                                          observed=now-15,rule="Would wait")])
                waits = check["reportedWaits"]
                self.assertEqual([w["rule"] for w in waits],["Would wait","Unknown"])
                self.assertEqual(waits[1]["syncLog"]["result"],"Pipe busy")
                task["state"] = "Ready"
                self.assertEqual(maintenance.wait_check(snapshot)["reportedWaits"][0]["rule"],"Idle at check")
            with patch("maintenance.runner_matches",return_value="Mobile identity check"), patch("maintenance.markers",
                    return_value={"HEVC drain request":{"state":"Present"},"WUD manual bridge":{"state":"Absent"}}):
                task.update(state="Running",overlap="IgnoreNew",timeout="PT0S")
                result = maintenance.wait_check(snapshot)
                self.assertEqual(result["holds"],[dict(name="HEVC drain request",state="Present")])
                self.assertEqual(result["reportedWaits"][0]["rule"],"Mobile identity check")
                self.assertEqual(result["mobileAccess"],dict(host="Unavailable",controller="Unavailable"))
                task["state"] = "Queued"
                self.assertEqual(maintenance.wait_check(snapshot)["reportedWaits"][0]["rule"],"Would wait")
            with patch("maintenance.runner_matches",return_value=False):
                self.assertEqual(maintenance.wait_check(snapshot)["otherBusy"][0]["rule"],"Unknown")
                self.assertEqual(maintenance.wait_check(snapshot)["reportedWaits"][0]["rule"],"Unknown")
            windows["nodes"]["other"] = dict(task,name="\\Other\\"+mobile)
            self.assertEqual(maintenance.task_evidence(snapshot)["reportedWaits"][0]["state"],"Ambiguous")
            windows["pending"] = True
            self.assertEqual(maintenance.task_evidence(snapshot)["reportedWaits"][0]["state"],"Unavailable")
            wud["automaticUnavailable"] = True
            self.assertEqual(maintenance.task_evidence(snapshot)["reportedWaits"],[])

    def test_wud_run_requires_unique_enclosing_window_and_current_task_incident(self):
        import time
        from discovery import WUD_TASK
        report = dict(started=10,finished=20,state="Preflight blocked",timeout=True,waitingFor=[],sha256="a")
        reports = [report]
        def run(name,offset):
            return [dict(task=WUD_TASK,run=name,event=code,at=at,record=offset+i,result="2147942401")
                    for i,(at,code) in enumerate([(9000,100),(20500,201),(21000,102)])]
        events = run("first",1)
        probes = {"WUD":lambda:(time.time(),[dict(Container="db",Status="Unknown",Mode="LocalSource")],
                                [r.copy() for r in reports]),"Events":lambda:dict(events=events,syncRecords=[])}
        snap = json.loads(scan(self.db,probes))
        match = snap["sources"]["WUD"]["automatic"][0]["scheduler"]
        self.assertEqual((match["start"],match["end"],match["result"]),(9,21,"2147942401"))
        self.assertIn("uid",match)
        a,b = snap["incidents"]
        self.assertEqual((a["related"],b["related"]),([b["id"]],[a["id"]]))
        self.assertEqual(a["updateWindow"]["state"],"Preflight blocked")
        cached = json.loads(cached_snapshot(self.db))
        self.assertNotIn("uid",cached["sources"]["WUD"]["automatic"][0]["scheduler"])
        self.assertFalse(any("related" in r for r in cached["incidents"]))
        events[:] = [dict(events[0],at=25000,record=1,run="new")]
        rotated = json.loads(scan(self.db,probes))
        archived = rotated["sources"]["WUD"]["automatic"][0]["scheduler"]
        self.assertEqual(archived["result"],match["result"])
        self.assertNotIn("uid",archived)
        self.assertFalse(any("updateWindow" in r for r in rotated["incidents"]))
        events[:] = run("second",5)
        reports.append(dict(report,started=11,sha256="b"))
        ambiguous = json.loads(scan(self.db,probes))
        self.assertFalse(any("scheduler" in r for r in ambiguous["sources"]["WUD"]["automatic"]))
        reports.pop()
        events.extend(run("concurrent",10))
        self.assertNotIn("scheduler",json.loads(scan(self.db,probes))["sources"]["WUD"]["automatic"][0])

    def test_wud_overlap_counts_only_completed_runs_and_future_starts(self):
        import discovery
        from datetime import datetime
        now = discovery.time.time()
        worker = dict(state="Running",nextRun=datetime.fromtimestamp(now+300).isoformat())
        update = dict(state="Ready",nextRun=datetime.fromtimestamp(now+900).isoformat())
        nodes = {"task:"+discovery.HEVC_TASK:worker,"task:"+discovery.WUD_TASK:update}
        runs = [dict(start=(now-1800)*1000,end=(now-900)*1000,durationMs=900000),
                dict(start=(now-600)*1000,end=(now-500)*1000,durationMs=100000),dict(start=now*1000)]
        events = dict(runs={discovery.HEVC_TASK:runs})
        risk = discovery.wud_hevc_overlap(nodes,events)
        self.assertEqual((risk["overlaps"],risk["completed"]),(1,2))
        worker["nextRun"] = datetime.fromtimestamp(now-300).isoformat()
        self.assertIsNone(discovery.wud_hevc_overlap(nodes,events))
        worker.update(nextRun=datetime.fromtimestamp(now+21600).isoformat(),lastRun=datetime.fromtimestamp(now-30).isoformat())
        update["nextRun"] = datetime.fromtimestamp(now+300).isoformat()
        risk = discovery.wud_hevc_overlap(nodes,events)
        self.assertTrue(risk["active"])
        self.assertEqual(risk["overlaps"],1)
        worker["state"] = "Ready"
        self.assertIsNone(discovery.wud_hevc_overlap(nodes,events))

    def test_wait_evidence_is_bound_to_report_window_and_survives_event_rotation(self):
        import time
        name = r"HomeLab\Applications\AWAC\MaintainWhisperSubsMonitoring"
        report = dict(started=10,finished=20,state="Preflight blocked",timeout=True,waitingFor=[name],sha256="a")
        def event(record,run,at,code):
            return dict(task="\\"+name,run=run,event=code,at=at,record=record,result="1")
        events = [event(1,"a",9000,100),event(2,"c",10500,100),event(3,"a",11000,102),
                  event(4,"c",12300,102),event(5,"b",20001,100),event(6,"b",21000,201),event(7,"b",22000,102)]
        probes = {"WUD":lambda:(time.time(),[dict(Container="db",Status="Unknown",Mode="LocalSource")],[report.copy()]),
                  "Events":lambda:dict(events=events,syncRecords=[dict(at=at,category="Pipe busy") for at in (9900,10100)])}
        snap = json.loads(scan(self.db,probes))
        match = snap["sources"]["WUD"]["automatic"][0]["overlaps"][name]
        self.assertEqual((match["runs"],match["holds"],match["coveredMs"]),(2,1,2300))
        self.assertEqual({r["source"]:r["evidenceAt"] for r in snap["incidents"]},{"WUD":20,"Events":22})
        events[:] = [event(1,"d",25000,100)]
        rotated = json.loads(scan(self.db,probes))
        self.assertEqual(rotated["sources"]["WUD"]["automatic"][0]["overlaps"][name],match)
        missing = json.loads(scan(self.db,{"WUD":lambda:(time.time(),probes["WUD"]()[1],None)}))
        self.assertTrue(missing["sources"]["WUD"]["automaticUnavailable"])
        self.assertIsNone(next(r for r in missing["incidents"] if r["source"]=="WUD")["ended"])
        report["sha256"] = "b"
        self.assertEqual(json.loads(scan(self.db,probes))["sources"]["WUD"]["automatic"][0]["overlaps"],{})
        self.assertTrue(all("evidenceAt" not in r for r in json.loads(cached_snapshot(self.db))["incidents"]))

    def test_acknowledgement_is_bound_to_one_incident_and_health_samples_exclude_gaps(self):
        import time
        from monitoring import acknowledge
        monitor = dict(id=4, name="Web", type="http", active=1, parent=None, status=0,
                       interval=60, heartbeat=int(time.time()), ping=12)
        probes = {"Kuma": lambda: [monitor]}
        current = json.loads(scan(self.db, probes))
        incident = current["incidents"][0]
        acknowledge(self.db, incident)
        with self.assertRaises(ValueError):
            acknowledge(self.db, incident)
        monitor["status"] = 3
        import server
        from unittest.mock import patch
        prior = scan(self.db, probes)
        reviewed = json.loads(prior)["incidents"][0]
        self.assertTrue(reviewed["acknowledged"])
        with patch.object(server,"latest",prior), patch.object(server,"pending_reviews",{}):
            server.review_incident(self.db,reviewed,undo=True)
            self.assertIsNone(json.loads(server.latest)["incidents"][0]["acknowledged"])
            server.publish(prior)
            self.assertIsNone(json.loads(server.latest)["incidents"][0]["acknowledged"])
            with self.assertRaises(ValueError):
                acknowledge(self.db,reviewed,undo=True)
            new = dict(incident,**acknowledge(self.db,incident))
            with self.assertRaises(ValueError):
                acknowledge(self.db,reviewed,undo=True)
        monitor["status"] = 1
        recovered = json.loads(scan(self.db, probes))
        with self.assertRaises(ValueError):
            acknowledge(self.db,new,undo=True)
        self.assertEqual(recovered["summaries"]["monitor:4"]["checks"], 2)
        self.assertEqual(recovered["summaries"]["monitor:4"]["passing"], 1)
        self.assertEqual(recovered["events"][0]["uid"], "monitor:4")
        monitor["status"] = 0
        self.assertIsNone(json.loads(scan(self.db, probes))["incidents"][0]["acknowledged"])

    def test_capacity_requires_coverage_and_bounded_residuals(self):
        from monitoring import forecast
        rows = [(h, 50+h) for h in range(24)]
        self.assertIsNone(forecast(rows[:23]))
        self.assertIsNone(forecast(rows+[(60,80)]))
        self.assertIsNone(forecast([(h, h%2*80) for h in range(24)]))
        self.assertEqual(forecast(rows)["estimate"], 79)
        self.assertEqual(forecast(rows)["direction"],"Rising")
        peak = [(h,60 if h==10 else 50) for h in range(30)]
        self.assertEqual(forecast(peak)["direction"],"No clear trend")
        self.assertEqual(forecast(peak)["isolatedPeaks"],1)
        self.assertEqual(forecast(peak[:9]+peak[10:])["isolatedPeaks"],0)
        from monitoring import summaries
        self.db.executemany("INSERT INTO hourly VALUES(?,?,?,?,?)",
            [(h,"host:pc","download",10*(100+h),10) for h in range(29)]+[(29,"host:pc","download",1350,10)])
        result = summaries(self.db,30*3600)["host:pc"]["download"]
        self.assertEqual(result["samples"],300)
        self.assertEqual(result["target"],35*3600)
        self.assertEqual(result["backtest"],dict(target=29*3600,estimate=129,actual=135,error=6))
        self.assertLess(result["lower"],result["estimate"])
        self.assertGreater(result["upper"],result["estimate"])
        self.assertNotIn("host:pc",summaries(self.db,31*3600))

    def test_published_forecast_survives_refit_and_waits_for_complete_target_hour(self):
        from monitoring import forecast_results, summaries
        from unittest.mock import patch
        uid = "host:pc"
        self.db.executemany("INSERT INTO hourly VALUES(?,?,?,?,?)",
            [(h,uid,"memory",10*(20+h),10) for h in range(24)])
        now = 24*3600
        source = dict(observed=now,nodes={uid:{}})
        snap = dict(sources={"Windows":source})
        estimates = summaries(self.db,now)
        with patch("network.time.time",return_value=now):
            forecast_results(self.db,snap,estimates,now)
            estimates[uid]["memory"]["estimate"] = 75
            forecast_results(self.db,snap,estimates,now+1)
        self.db.execute("INSERT INTO hourly VALUES(29,?,'memory',550,10)",(uid,))
        self.db.execute("INSERT INTO forecasts VALUES(29,'disk:O:','used',?,0.45,0.45,0.45,'percent')",(now,))
        self.db.execute("INSERT INTO hourly VALUES(29,'disk:O:','used',4.5362,10)")
        results = {}
        forecast_results(self.db,snap,results,30*3600-1)
        self.assertFalse(results)
        forecast_results(self.db,snap,results,30*3600)
        disk = results["disk:O:"]["forecastResults"]["used"]
        self.assertEqual((disk["actual"],disk["error"],disk["withinInterval"]),(0.45,0,True))
        check = results[uid]["forecastResults"]["memory"]
        self.assertEqual((check["estimate"],check["actual"],check["error"],check["withinInterval"]),(49,55,6,False))
        import local_ai
        source.update(observed=30*3600,nodes={uid:dict(kind="host")},edges=[])
        with patch("network.time.time",return_value=30*3600):
            brief = local_ai.brief(dict(snap,summaries=results,incidents=[]),uid)
            self.assertIn("absolute error 6",str(brief["facts"]))
        forecast_results(self.db,snap,{},now+86401)
        self.assertFalse(self.db.execute("SELECT 1 FROM forecasts").fetchone())

    def test_container_forecast_requires_a_live_running_sample(self):
        from monitoring import forecast_results
        from unittest.mock import patch
        uid = "container:worker"
        docker = dict(observed=86400,nodes={uid:dict(state="running")})
        stats = dict(observed=86400,samples={uid:dict(memory=0)})
        snap = dict(sources={"Stats":stats,"Docker":docker})
        with patch("network.time.time",return_value=86400):
            for when,state in [(85000,"running"),(86400,"exited"),(86400,"running")]:
                stats["observed"] = when
                docker["nodes"][uid]["state"] = state
                data = {uid:dict(memory=dict(end=86400,target=104400,estimate=10,lower=8,upper=12,unit="percent"))}
                forecast_results(self.db,snap,data,86400)
                expected = when==86400 and state=="running"
                self.assertEqual("memory" in data[uid],expected)
                self.assertEqual(bool(self.db.execute("SELECT 1 FROM forecasts").fetchone()),expected)

    def test_forecast_warning_uses_lower_bound_hysteresis_and_cooldown(self):
        import time
        from monitoring import forecast_alerts
        uid = "disk:D:"
        windows = dict(observed=time.time(),nodes={uid:dict(kind="disk",name="D:")})
        snap = dict(sources={"Windows":windows},effective=dict(diskFreePercent=10))
        def check(lower,estimate):
            forecast_alerts(self.db,snap,{uid:dict(used=dict(lower=lower,estimate=estimate,target=windows["observed"]+21600))})
            return self.db.execute("SELECT outcome FROM incidents WHERE source='Forecast' ORDER BY id").fetchall()
        self.assertEqual(check(89,92),[])
        self.assertEqual(check(90,92),[(None,)])
        self.assertEqual(check(86,89),[(None,)])
        self.assertEqual(check(85,87),[("Recovered",)])
        self.assertEqual(check(91,94),[("Recovered",)])
        self.db.execute("UPDATE incidents SET ended=ended-21601")
        self.assertEqual(check(91,94),[("Recovered",),(None,)])
        forecast_alerts(self.db,snap,{})
        self.assertEqual(check(91,94)[-1],("Evidence expired",))

    def test_docker_stream_replay_and_partial_reconciliation(self):
        from time import time_ns
        from monitoring import docker_event, docker_activity
        line = str(time_ns()) + " " + "a"*64 + " health_status: healthy"
        self.assertTrue(docker_event(self.db, line))
        self.assertFalse(docker_event(self.db, line))
        self.assertEqual(len(docker_activity(self.db)["events"]), 1)
        self.assertTrue(docker_event(self.db,line.replace("health_status: healthy","oom")))
        self.assertEqual(docker_activity(self.db)["events"][0]["action"],"oom")
        with self.assertRaises(ValueError):
            docker_event(self.db, line + " private")
        initial = json.loads(scan(self.db, {"Docker": lambda: [], "Stats": lambda: {"container:id": {"cpu": 1, "memory": 2}}}))
        updated = json.loads(scan(self.db, {"Docker": lambda: []}, initial))
        self.assertEqual(initial["sources"]["Stats"], updated["sources"]["Stats"])
        self.assertEqual(initial["trends"], updated["trends"])

    def test_rejected_docker_records_do_not_block_or_expose_the_following_event(self):
        from io import BytesIO
        from time import time_ns
        from monitoring import docker_activity
        from server import consume_docker, docker_changed
        self.addCleanup(docker_changed.clear)
        event = (" "+"a"*64+" start\n").encode()
        valid = str(time_ns()-3_000_000_000).encode()+event
        data = b"private\xff\nprivate\n"+b"x"*256+valid+b"9999999999999999999"+event+valid+valid
        consume_docker(self.db,BytesIO(data))
        result = docker_activity(self.db)
        self.assertTrue(docker_changed.is_set())
        self.assertEqual(len(result["events"]),1)
        self.assertGreaterEqual(result["events"][0]["delayMs"],3000)
        self.assertEqual({r["reason"]:r["occurrences"] for r in result["notices"]},
                         {"Docker clock ahead":1,"Oversized event":1,"Invalid event":2})
        self.assertNotIn("private",json.dumps(result))

    def test_docker_chunks_preserve_partial_records_and_bound_burst_history(self):
        from monitoring import docker_activity
        from server import consume_docker, docker_changed
        from unittest.mock import Mock,patch
        self.addCleanup(docker_changed.clear)
        def event(i):
            return f"{i*1000000000} {'a'*64} start\n".encode()
        pipe = Mock()
        pipe.read1.side_effect = [event(1700000000)[:10],event(1700000000)[10:]+b"x"*256,
                                  b"x"*1024,b"\n"+event(1700000000),
                                  *(b"".join(event(1700000000+i) for i in range(n,n+50)) for n in range(1,501,50)),b""]
        with patch("monitoring.time.time",return_value=1700000499):
            consume_docker(self.db,pipe)
        result = docker_activity(self.db)
        self.assertEqual(result["notices"][0]["reason"],"Oversized event")
        self.assertEqual(len(result["events"]),50)
        self.assertEqual(result["delivery"],dict(samples=499,clockAhead=1,firstReceipt=1700000499,
                         lastReceipt=1700000499,atLeastTwoSeconds=497,medianMs=249000,p95Ms=474000,peakMs=498000))
        self.assertEqual(self.db.execute("SELECT count(*) FROM docker_events").fetchone()[0],500)

    def test_docker_checkpoint_outside_replay_does_not_skip_the_available_window(self):
        from monitoring import docker_activity, docker_resume
        self.db.execute("INSERT INTO docker_checkpoint VALUES(1,1000)")
        self.assertEqual(docker_resume(self.db,1002,continuous=True),999)
        self.assertEqual(docker_resume(self.db,1002),702)
        self.assertEqual(docker_resume(self.db,1300),1000)
        self.assertEqual(docker_activity(self.db)["notices"],[])
        self.assertEqual(docker_resume(self.db,1400,continuous=True),1100)
        self.assertEqual(docker_activity(self.db)["notices"][0]["reason"],"Checkpoint outside replay window")
        self.assertEqual(docker_resume(self.db,1400),1100)
        self.assertEqual(docker_resume(self.db,990,continuous=True),690)
        self.assertEqual(docker_activity(self.db)["notices"][0]["reason"],"Host clock moved back")
