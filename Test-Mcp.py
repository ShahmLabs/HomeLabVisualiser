"""Summary: Live stdio acceptance. The client always declines the confirmation form.
Description: Exercise the installed stdio endpoint with a client that declines confirmation prompts.
Name: Test-Mcp.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Parameters: Required positional path to homelab_mcp.py
Dependencies: Python MCP SDK and running collector
Permissions: Standard installation owner
Inputs: Local server entry point
Outputs: Live acceptance assertions
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Launches a child MCP process and queries the installation
Recovery: Close the test session and verify collector connectivity
Example: python Test-Mcp.py homelab_mcp.py
"""
import asyncio
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client


async def check(entry):
    prompts = []

    async def decline(ctx, params):
        prompts.append(params.message)
        return types.ElicitResult(action="decline")

    server = StdioServerParameters(command=sys.executable,args=["-I","-B",str(entry)])
    async with stdio_client(server) as (reader,writer):
        async with ClientSession(reader,writer,elicitation_callback=decline) as session:
            await session.initialize()
            tools = {t.name:t for t in (await session.list_tools()).tools}
            assert set(tools["homelab_apply"].inputSchema["properties"])=={"fingerprint"}
            duration = tools["homelab_request_admin_session"].inputSchema["properties"]
            assert set(duration)=={"minutes","single_action"} and duration["minutes"]["const"]==duration["minutes"]["default"]==60

            async def call(name,**args):
                result = await session.call_tool("homelab_"+name,args)
                if result.isError and name=="preview_media":
                    reason = "Review application health errors before changing multiple apps."
                    if any(reason in getattr(c,"text","") for c in result.content):
                        raise AssertionError(name+" · "+reason)
                assert not result.isError, name
                return result.structuredContent

            status = await call("status")
            stacks = await call("deployments")
            assert isinstance(stacks["projects"],list) and "UTC" in stacks["preferences"]["TZ"]
            stale = await session.call_tool("homelab_preview_stack_settings",
                {"project":"hv-test","service":"web","version":-1,"values":{"TZ":"UTC"}})
            assert stale.isError and "Reload" in stale.content[0].text
            blocked = await session.call_tool("homelab_preview_deployment",{"text":"name: hv-test\nservices: {web: {privileged: true}}"})
            assert blocked.isError
            assert status["collectors"]
            if status["collectors"]["Kuma"]["status"]=="Current" and status["monitors"]:
                issues = sum(count for key in ("monitors","groups") for state,count in status[key].items() if state!="up")
                assert status["kumaAllUp"] is (issues==0) and len(status["kumaReview"])==min(issues,10)
            else:
                assert status["kumaAllUp"] is None
            local = await call("verify",run=True,local_only=True)
            assert any(row["name"]=="Collector privileges" and row["status"]=="Passed" for row in local["rows"])
            broker = await call("admin_status",include_schedules=True)
            assert not tools["homelab_end_admin_session"].inputSchema["properties"]
            count = len(prompts)
            assert not (await call("end_admin_session"))["ended"]
            if len(prompts)>count:
                details = json.loads(prompts.pop().split("\n",1)[1])
                assert details["sessionMode"] in ("single","session") and details["sessionExpires"]>0
            if broker["online"] and broker.get("sessionMode")!="single":
                assert not broker["canRequest"] and broker["schedules"]["expected"] in (7,10)
                assert all(set(row)<={"name","state","missed","lastResult","triggers","lastRun","nextRun","componentId"}
                           for row in broker["schedules"]["rows"])
            elif broker["canRequest"]:
                assert (await call("request_admin_session"))["requested"] is False
                details = json.loads(prompts.pop().split("\n",1)[1])
                assert details["minutes"]==60 and details["scriptSha256"]==broker["scriptSha256"]
                assert details["jellyfinDelay"]==(broker["installed"]=="Current")
                if broker["installed"]=="Current":
                    assert (await call("request_admin_session",single_action=True))["requested"] is False
                    once = json.loads(prompts.pop().split("\n",1)[1])
                    assert once["singleAction"] and once["minutes"]==5
            residency = (await call("settings",target="awac/residency"))["rows"]
            assert residency and residency[0]["key"]=="awacProfile"
            assert all(r["access"]=="Read only" and "desired" not in r for r in residency)
            for row in residency:
                if row["key"].startswith("runner") and row["status"]=="Matches":
                    assert row["identityMatches"] and row["effective"]["context"]==row["expected"]["context"]
            if status["collectors"]["Windows"]["status"]=="Current":
                assert status["collectors"]["Windows"]["taskRead"] in ("Full","Rechecked")
                tasks = (await call("components",kind="task",limit=1))["rows"]
                if tasks:
                    schedule = (await call("task_runs",component_id=tasks[0]["id"]))["schedule"]
                    assert schedule["componentId"]==tasks[0]["id"] and "principal" not in schedule
                    assert all(set(t)<={"kind","start","repeat","enabled"} for t in schedule["triggers"])
            cost = status["collectorResources"]
            assert cost["status"]=="Current" and cost["scans"]>=1
            assert 0<cost["workingSetMiB"]["latest"]<=cost["workingSetMiB"]["peak"]
            cpu = cost["cpuPercent"]
            if cpu["samples"]:
                assert 0<=cpu["median"]<=cpu["p95"]<=cpu["peak"]
            for source in status["collectors"].values():
                if "cpuMs" in source:
                    assert source["status"]=="Current" and source["cpuMs"]>=0 and "durationMs" in source
            assert "dockerStream" in status
            reports = await call("update_reports")
            assert len(reports["rows"])<=8 and all(
                set(row)-{"scheduler","stageRemoved","deploymentAttempts","dockerCheck"}==
                {"started","finished","state","timeout","waits"} for row in reports["rows"])
            for index,item in enumerate(reports["rows"]):
                if "stageRemoved" in item:
                    assert type(item["stageRemoved"]) is bool
                if "deploymentAttempts" in item:
                    assert type(item["deploymentAttempts"]) is int and item["deploymentAttempts"] in (0,1)
                if "dockerCheck" in item:
                    assert index==0 and "deploymentAttempts" in item
                    assert item["dockerCheck"] in ("Reported container absent","Image unconfirmed","Health unconfirmed","Healthy match")
                if "scheduler" in item:
                    run = item["scheduler"]
                    assert run["start"]<=item["started"]<item["finished"]<=run["end"]
                    assert set(run)<={"start","end","outcome","result","observed","componentId","runId"}
            assert "status" in await call("activity",view="notices")
            assert "rows" in await call("activity",view="events")
            dependencies = await call("impact",limit=5)
            services = await call("impact",kind="service",limit=5)
            service = next((r for r in services["rows"] if r["current"] and "requires service" in r["relations"]),None)
            if service:
                component = service["component"]
                brief = await call("local_review",id=component["id"],topic="dependencies")
                assert not brief["ranked"] and brief["evidence"][0]["ref"]=="E1" and "proposal" not in brief
                trace = await call("impact",component_id=component["id"],kind="service",limit=5)
                assert trace["direct"]>=component["dependents"]>0
                assert all(h["conditional"] and h["evidence"]=="configured" for h in trace["rows"])
                if trace["incompleteServices"]:
                    assert all("step" not in h for h in trace["rows"])
            target = next((r for r in dependencies["rows"] if r["current"]),None)
            if target:
                root = target["component"]["id"]
                impact = await call("impact",component_id=root,scenario="degradation")
                assert impact["root"]["id"]==root and impact["direct"]>0
                assert impact["total"]==sum(impact["byKind"].values())==impact["direct"]+impact["indirect"]
                assert all(r["conditional"] and len(r["parent"])==24 for r in impact["rows"])
            executions = await call("components",kind="execution",limit=1)
            if executions["rows"]:
                task = executions["rows"][0]["id"]
                runs = await call("task_runs",component_id=task,limit=1)
                run = runs["rows"][0]
                detail = await call("task_runs",component_id=task,run_id=run["runId"])
                events = detail["timeline"]["rows"]
                assert detail["run"]["runId"]==run["runId"] and events
                assert events==sorted(events,key=lambda e:e["at"])
                assert all(set(e)<={"record","at","label","result","category","hresult"} for e in events)
            nodes = await call("components",kind="container",limit=1)
            if nodes["rows"]:
                id = nodes["rows"][0]["id"]
                assert (await call("component",id=id))["component"]["id"]==id
                logs = await call("container_logs",component_id=id)
                assert logs["status"] in ("Read","Unavailable","Size limit")
                assert all(set(item)=={"at","ms","exitCode"} for item in logs["checks"])
                assert all(set(item)=={"category","count","first","last"} for item in logs.get("findings",[]))
            assert "rows" in await call("environment",limit=1)
            sources = await call("environment",view="files")
            if sources["rows"]:
                first = sources["rows"][0]
                assert not {"path","uid","values"} & first.keys()
                owner = await call("environment",view="files",component_id=first["componentId"])
                assert owner["rows"] and all(r["componentId"]==first["componentId"] for r in owner["rows"])
                mapping = await call("environment",view="deployment",component_id=first["componentId"])
                for item in mapping["rows"]:
                    assert item["componentId"]==first["componentId"] and "uid" not in item
                    for layer in item["layers"]:
                        assert all(set(layer.get(k,{}))<={"name","fileId"} for k in ("docker","mapped"))
            scopes = await call("environment",view="windows",key="Path")
            assert scopes["total"]==1 and scopes["rows"][0]["key"]=="PATH"
            assert all(scopes["rows"][0][k] in ("Absent","Present","Empty","Unknown")
                       for k in ("user","machine","session","probe"))
            archives = await call("backups")
            assert "count" in archives
            current = (await call("settings",query="pollSeconds"))["rows"][0]
            change = {"pollSeconds":60 if current["stored"]!=60 else 65}
            preview = await call("preview",target="monitoring",values=change)
            fingerprint = preview["fingerprint"]
            assert preview["values"]["pollSeconds"]==change["pollSeconds"]
            assert (await call("apply",fingerprint=fingerprint))["applied"] is False
            assert len(prompts)==1 and fingerprint in prompts[0] and "pollSeconds" in prompts[0]
            assert (await session.call_tool("homelab_apply",{"fingerprint":fingerprint})).isError
            assert len(prompts)==1
            path = await call("environment",view="path")
            path_tools = await call("environment",view="tools",query="pwsh.exe")
            if path_tools["status"]!="Unavailable":
                assert path_tools["total"]==1 and path_tools["rows"][0]["name"]=="pwsh.exe"
                tool = path_tools["rows"][0]
                for entry in tool["hits"]+tool["skipped"]:
                    assert set(entry)=={"scope","position"} and 1<=entry["position"]<=path_tools[entry["scope"]]["count"]
                assert not any(hit in tool["skipped"] for hit in tool["hits"])
            if path.get("missingPositions") and path["status"] in ("Duplicates","Missing folder"):
                position = path["missingPositions"][0]
                missing = await call("preview",target="user/PATH",values=dict(removeMissing=position,userDigest=path["user"]["digest"]))
                assert missing["missingEntry"] and missing["positions"]==[dict(position=position)]
                assert missing["after"]["count"]==path["user"]["count"]-1
                assert (await call("apply",fingerprint=missing["fingerprint"]))["applied"] is False
                assert json.loads(prompts[-1].split("\n",1)[1])==missing
                if path["duplicates"]:
                    both = await call("preview",target="user/PATH",values=dict(removeMissing=position,userDigest=path["user"]["digest"],removeDuplicates=True))
                    assert both["positions"]==missing["positions"]+path["duplicates"]
                    assert both["after"]["count"]==missing["after"]["count"]-len(path["duplicates"])
                    assert (await call("apply",fingerprint=both["fingerprint"]))["applied"] is False
                    assert json.loads(prompts[-1].split("\n",1)[1])==both
            if path["status"]=="Duplicates":
                cleanup = await call("preview",target="user/PATH",values=dict(removeDuplicates=True))
                assert cleanup["positions"]==path["duplicates"] and not cleanup["restoreEntries"]
                assert cleanup["after"]["count"]==path["user"]["count"]-len(path["duplicates"])
                assert (await call("apply",fingerprint=cleanup["fingerprint"]))["applied"] is False
                assert json.loads(prompts[-1].split("\n",1)[1])==cleanup
            alerts = (await call("settings",query="ramAlert",limit=50))["rows"]
            targets = [r["target"] for r in alerts if r["adapter"]=="ram" and r["access"]=="Edit" and not r["stored"]][:2]
            if len(targets)==2:
                group = await call("preview_ram",targets=targets,percent=85,required=3)
                assert [r["target"] for r in group["changes"]]==targets
                assert all(r["after"]==dict(threshold=85,required=3,limit=r["limit"]) for r in group["changes"])
                assert (await call("apply",fingerprint=group["fingerprint"]))["applied"] is False
                assert json.loads(prompts[-1].split("\n",1)[1])==group
            monitors = (await call("settings",query="latencyAlert",limit=50))["rows"]
            editable_monitor = next((r for r in monitors if r["access"]=="Edit" and r["stored"] is None),None)
            if editable_monitor:
                values = dict(latencyAlert=dict(milliseconds=500,required=3))
                latency = await call("preview",target=editable_monitor["target"],values=values)
                assert latency["after"]["milliseconds"]==500 and latency["after"]["required"]==3
                assert (await call("apply",fingerprint=latency["fingerprint"]))["applied"] is False
                assert json.loads(prompts[-1].split("\n",1)[1])==latency
            assistant = {r["key"]:r for r in (await call("settings",target="assistant"))["rows"]}
            if assistant["model"]["stored"] is None:
                gateway = "https" if assistant["endpoint"]["stored"]=="loopback" else "loopback"
                selection = await call("preview",target="assistant",values={"endpoint":gateway})
                assert selection["after"]["endpoint"]==gateway and selection["after"]["model"] is None
                assert (await call("apply",fingerprint=selection["fingerprint"]))["applied"] is False
                assert json.loads(prompts[-1].split("\n",1)[1])==selection
            windows = (await call("settings",query="windows",limit=50))["rows"]
            editable = [r for r in windows if r["adapter"]=="windows" and r["scope"]=="User" and r["access"]=="Edit"]
            profile = await call("windows_profile")
            assert profile["overrides"]=={r["key"]:r["stored"] for r in editable if r["stored"] is not None}
            assert set(profile["inherited"])=={r["key"] for r in editable if r["stored"] is None}
            assert profile["values"]=={r["key"]:r["stored"] for r in editable}
            assert all(v in next(r["choices"] for r in editable if r["key"]==k) for k,v in profile["machineDefaults"].items())
            if len(editable)>=2:
                values = {r["key"]:None if r["stored"] is not None else r["choices"][0] for r in editable[:2]}
                group = await call("preview_windows",values={**profile["overrides"],**values})
                assert {r["target"]:r["after"] for r in group["changes"]}=={"user/"+k:v for k,v in values.items()}
                assert (await call("apply",fingerprint=group["fingerprint"]))["applied"] is False
                assert json.loads(prompts[-1].split("\n",1)[1])==group
            history = (await call("settings",target="monitoring",query="historyHours"))["rows"][0]
            if archives.get("suggestedLimits"):
                capacity = await call("preview",target="monitoring",values=archives["suggestedLimits"])
                assert capacity["values"]==dict(capacity["before"],**archives["suggestedLimits"])
                assert (await call("apply",fingerprint=capacity["fingerprint"]))["applied"] is False
                assert (await call("backups"))["limits"]==archives["limits"]
            assert set(history["retained"])=={"samples","heartbeats","hardware","containerIo"}
            if history["retained"]["hardware"] and status["collectors"]["Windows"]["status"]=="Current":
                host = (await call("components",kind="host",source="Windows"))["rows"][0]
                hardware = (await call("component",id=host["id"]))["hardware"]
                assert hardware["scans"] and hardware["metrics"]
                for metric in hardware["metrics"].values():
                    assert metric["samples"]<=hardware["scans"] and metric["median"]<=metric["p95"]<=metric["peak"]
            limits = await call("preview",target="monitoring",values={"historyHours":1 if history["stored"]!=1 else 24})
            assert "heartbeats" in limits["historyExpiry"]["rows"]
            assert (await call("apply",fingerprint=limits["fingerprint"]))["applied"] is False
            assert json.loads(prompts[-1].split("\n",1)[1])==limits
            assert not tools["homelab_create_backup"].inputSchema["properties"]
            count = len(prompts)
            backup = await call("create_backup")
            assert not backup["created"]
            assert len(prompts)==count+(0 if backup.get("blocked") else 1)
            assert (await call("backups"))["count"]==archives["count"]
            disks = (await call("recovery_disks"))["disks"]
            if disks:
                target = disks[0]
                assert target["disk"]!=target["sourceDisk"]
                copies = await call("backups",disk=target["id"])
                if not copies["blocked"]:
                    review = await call("preview_recovery_copy",disk=target["id"])
                    assert review["folder"]==target["folder"] and review["count"]==copies["count"]
                    assert not (await call("apply",fingerprint=review["fingerprint"]))["applied"]
                    assert json.loads(prompts[-1].split("\n",1)[1])==review
            apps = (await call("media"))["apps"]
            formats = (await call("settings",query="timeFormat"))["rows"]
            clock = next((r for r in formats if r["key"]=="timeFormat" and r["access"]=="Edit"),None)
            if clock:
                value = next(v for v in clock["choices"] if v!=clock["stored"])
                preview = await call("preview",target=clock["target"],values={"timeFormat":value})
                assert preview["after"]==dict(preview["before"],timeFormat=value)
                assert (await call("apply",fingerprint=preview["fingerprint"]))["applied"] is False
                assert json.loads(prompts[-1].split("\n",1)[1])==preview
            ready = {"media/"+a["app"] for a in apps if a.get("supported") and a.get("health")==[]}
            themes = [r for r in (await call("settings",query="theme"))["rows"]
                      if r["target"] in ready and r["key"]=="theme" and r["access"]=="Edit"]
            if len(themes)>=2:
                targets = [r["target"] for r in themes[:2]]
                value = next(v for v in themes[0]["choices"] if all(v!=r["stored"] for r in themes[:2]))
                group = await call("preview_media",targets=targets,values={"theme":value})
                assert [c["target"] for c in group["changes"]]==targets
                assert all(c["after"]==dict(c["before"],theme=value) and "source" not in c for c in group["changes"])
                if group.get("previewOnly"):
                    assert group["requires"].startswith("WUD ") and "fingerprint" not in group and "expires" not in group
                    print("WUD blocked group approval. Checked the read-only comparison.",flush=True)
                else:
                    assert (await call("apply",fingerprint=group["fingerprint"]))["applied"] is False
                    assert json.loads(prompts[-1].split("\n",1)[1])==group
                current = {r["target"]:r["stored"] for r in (await call("settings",query="theme"))["rows"] if r["key"]=="theme"}
                assert all(current[c["target"]]==c["before"]["theme"] for c in group["changes"])
            selected = next((a for a in apps if a.get("supported") and a["backups"]),None)
            if selected:
                app = selected["app"]
                copy = (await call("media",backup_app=app))["rows"][0]
                assert set(copy)=={"time","size","id"}
                checked = await call("check_media_backup",app=app,id=copy["id"])
                assert checked["id"]==copy["id"] and checked["created"]==copy["time"] and checked["size"]==copy["size"]
            choices = await call("settings",query="compose",limit=50)
            candidate = next((r for r in choices["rows"] if r["adapter"]=="compose" and r["access"]=="Draft"
                              and "trackingStatus" not in r),None)
            if candidate:
                tracking = await call("preview_tracking",target=candidate["target"],action="adopt")
                assert tracking["tracking"]["after"][candidate["key"]]==candidate["effective"]
                assert tracking["componentId"]==candidate["componentId"] and "source" not in tracking
                assert (await call("apply",fingerprint=tracking["fingerprint"]))["applied"] is False
                assert json.loads(prompts[-1].split("\n",1)[1])==tracking
            targets = [r["target"] for r in choices["rows"] if r["key"]=="TZ" and r["access"]=="Draft"
                       and r["status"]=="No draft"][:2]
            if len(targets)==2:
                comparison = await call("compose_review",target=targets[0],values={"TZ":"UTC"})
                assert comparison["deployable"] is False and comparison["values"]["TZ"]=="UTC"
                assert all(set(link)<={"relation","service","instances","docker","mapped","state","health"}
                           for link in comparison["links"] or [])
                assert set(comparison.get("maintenance",{})) <= {"checked","busy","windows","broker","markers",
                    "unknownMarkers","receipt","started","runtime","recovery","archive"}
                assert not {"files","mappedFiles","override","template","source","image","aliasDraft"} & comparison.keys()
                assert not comparison["aliasDraftVerified"]
                preview = await call("preview_compose",targets=targets,values={"TZ":"UTC"})
                assert (await call("apply",fingerprint=preview["fingerprint"]))["applied"] is False
                shown = json.loads(prompts[-1].split("\n",1)[1])
                assert shown==preview and [c["target"] for c in shown["changes"]]==targets
                assert all(c["after"]["TZ"]=="UTC" and "source" not in c for c in shown["changes"])
            assert (await call("status"))["revision"]==status["revision"]
            print(f"MCP verified {len(tools)} tools, live reads, preview, decline and replay rejection.")


if __name__=="__main__":
    asyncio.run(check(Path(sys.argv[1]).resolve()))
