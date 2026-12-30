"""Summary: Exercise DNS and proxy configuration.
Description: Exercise DNS and proxy configuration. Run this suite through unittest discovery.
Name: test_network.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Parameters: unittest selection flags, all cases by default
Dependencies: Python unittest and local visualiser modules
Permissions: Developer account
Inputs: Test fixtures for DNS and proxy configuration
Outputs: Test results
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Runs isolated test cases
Recovery: Correct the failing case and rerun the named module
Example: python -B -m unittest test_network
"""
import unittest

import network


CONFIG = """
set $forward_scheme http;
set $server "api";
set $port 8080;
listen 443 ssl;
server_name api.lab.test;
ssl_certificate /data/custom_ssl/npm-5/fullchain.pem;
ssl_certificate_key /data/custom_ssl/npm-5/private.pem;
location / {
    include conf.d/include/proxy.conf;
}
"""


class NetworkTests(unittest.TestCase):
    def test_management_checks_installed_container_port_and_reviewed_version_before_login(self):
        from unittest.mock import call, patch
        import management
        for kind,name,port,version in (("proxy","local-nginx-proxy-manager",81,"2.17.1"),
                                       ("kuma","local-uptime-kuma",4301,"2.5.13")):
            request = dict(kind=kind,id=7,login={})
            binding = f"127.0.0.1:{port}"
            with patch.object(management.deployment,"cli",side_effect=[binding,version]) as cli:
                with self.assertRaisesRegex(management.Refused,"local account"):
                    management.manage(None,request,False)
                self.assertEqual(cli.call_args_list,[call("port",name,f"{port}/tcp"),
                                                     call("exec",name,"node","-p","require('./package.json').version")])
            for replies,reason in ((["0.0.0.0:81"],"binding"),([binding,"9.9.9"],"version")):
                with patch.object(management.deployment,"cli",side_effect=replies):
                    with self.assertRaisesRegex(management.Refused,reason):
                        management.manage(None,request,False)

    def test_route_review_preserves_private_fields_and_rejects_drift(self):
        import sqlite3
        from unittest.mock import patch
        import management
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        management.control.initialize(db)
        old = dict(id=7,domain_names=["api.lab.test"],forward_scheme="http",forward_host="api",
                   forward_port=8080,advanced_config="private",meta={"nginx_online":True})
        values = dict(forward_scheme="http",forward_host="api",forward_port=8081)
        request = dict(kind="proxy",id=7,name="api.lab.test",values=values,login=dict(username="admin",password="secret"))
        with patch.object(management.deployment,"cli",side_effect=lambda a,*args:"2.17.1" if a=="exec" else "127.0.0.1:81"), \
                patch.object(management,"Proxy") as proxy:
            client = proxy.return_value
            client.read.return_value = old
            review = management.manage(db,request,False)
            self.assertNotIn("secret",str(review))
            self.assertNotIn("private",str(review))
            client.read.return_value = dict(old,advanced_config="changed")
            with self.assertRaises(management.Refused):
                management.manage(db,dict(request,**review),True)
            client.write.assert_not_called()
            offline = dict(old,meta={"nginx_online":False},**values)
            before = {k:old[k] for k in values}
            client.read.side_effect = [dict(offline,advanced_config="changed")]
            self.assertEqual(management.route_result(client,7,old,before,values,offline),"Recovery required")
            client.write.assert_not_called()
            client.read.side_effect = [offline,old]
            self.assertEqual(management.route_result(client,7,old,before,values,offline),"Rolled back")
            client.write.assert_called_once_with(7,offline,before)
            client.read.side_effect = [old,dict(old,**values)]
            client.write.return_value = 7
            self.assertEqual(management.manage(db,dict(request,**review),True)["outcome"],"Verified")
            with self.assertRaises(management.Refused):
                management.changes("kuma",0,{},dict(name="App",url="http://user:key@app",interval=60))

    def test_dependencies_count_distinct_consumers_and_preserve_compose_identity(self):
        sources = dict(Docker=dict(edges=[
            dict(a="compose:web",b="compose:db",relation="depends on"),
            dict(a="compose:web",b="compose:db",relation="depends on"),
            dict(a="container:a",b="shared",relation="mounts"),
            dict(a="container:b",b="shared",relation="mounts"),
            dict(a="container:b",b="solo",relation="mounts"),
            dict(a="container:b",b="host",relation="runs on")]),
            Proxy=dict(edges=[dict(a="route",b="container:a",relation="proxies to")]))
        index = {row["uid"]:row for row in network.dependencies(sources)}
        self.assertEqual(set(index),{"compose:db","shared","container:a"})
        self.assertEqual(index["compose:db"]["consumers"],["compose:web"])
        self.assertEqual(index["shared"]["consumers"],["container:a","container:b"])
        self.assertEqual(index["container:a"]["collectors"],["Proxy"])

    def test_kuma_endpoint_matches_require_unique_alias_or_exact_proxy_port(self):
        import hashlib
        def monitor(host,port):
            return dict(hostHash=hashlib.sha256(host.encode()).hexdigest(),port=port)
        kuma = dict(nodes={"direct":monitor("web",80),"route":monitor("api.lab.test",443),
                           "other":monitor("api.lab.test",8443),"push":{}},edges=[])
        docker = dict(nodes={"k":dict(kind="container",name="local-uptime-kuma")},edges=[
            dict(a="k",b="net",relation="joins",aliases=[]),
            dict(a="api",b="net",relation="joins",aliases=["web"]),
            dict(a="other",b="external",relation="joins",aliases=["web"])])
        proxy = dict(nodes=network.proxy_config(CONFIG,"7.conf","digest"),edges=[])
        sources = dict(Docker=docker,Proxy=proxy,Kuma=kuma)
        network.correlate(sources)
        self.assertEqual({e["a"]:e["b"] for e in kuma["edges"]},{"direct":"api","route":next(iter(proxy["nodes"]))})
        docker["edges"][-1]["b"] = "net"
        kuma["edges"].clear()
        proxy["error"] = "TimeoutError"
        network.correlate(sources)
        self.assertFalse(kuma["edges"])

    def test_shared_network_and_ambiguity(self):
        routes = network.proxy_config(CONFIG, "7.conf", "digest")
        self.assertNotIn("private.pem", str(routes))
        docker = dict(nodes={"mount": dict(name=str(network.PROXY_DATA))}, edges=[
            dict(a="proxy", b="mount", relation="mounts", destination="/data"),
            dict(a="proxy", b="net", relation="joins", aliases=[]),
            dict(a="api1", b="net", relation="joins", aliases=["api"]),
            dict(a="api2", b="other", relation="joins", aliases=["api"]),
        ])
        proxy = dict(nodes=routes, edges=[])
        network.correlate(dict(Docker=docker, Proxy=proxy))
        self.assertEqual([e["b"] for e in proxy["edges"] if e["relation"] == "proxies to"], ["api1"])
        import time
        docker["nodes"]["net"]=dict(name="shared")
        proxy["observed"]=docker["observed"]=time.time()
        kuma = dict(observed=time.time(),nodes={"http":dict(kind="monitor",name="API check",state="up")},
                    edges=[dict(a="http",b=next(iter(routes)),relation="possible monitor target")])
        snapshot = dict(sources=dict(Docker=docker,Proxy=proxy,Kuma=kuma))
        change = dict(side="Docker only",alias="api",network="shared")
        used = change.copy()
        network.alias_consumers(snapshot,"api1",[used])
        self.assertEqual(used.pop("clients"),[
            dict(uid=next(iter(routes)),kind="proxy",name="api.lab.test",state="configured",via="api"),
            dict(uid="http",kind="monitor",name="API check",state="up",via="api.lab.test")])
        self.assertEqual(used,dict(change,proxyRoutes=1,monitors=1))
        docker["nodes"]["private"]=dict(name="isolated")
        docker["edges"].append(dict(a="api1",b="private",relation="joins",aliases=["api"]))
        isolated = dict(change,network="isolated")
        network.alias_consumers(snapshot,"api1",[isolated])
        self.assertEqual(isolated["clients"],[])
        docker["edges"].pop()
        proxy["observed"]=0
        network.alias_consumers(snapshot,"api1",[change])
        self.assertNotIn("proxyRoutes",change)
        docker["edges"][-1]["b"] = "net"
        proxy["edges"].clear()
        network.correlate(dict(Docker=docker, Proxy=proxy))
        self.assertFalse(any(e["relation"] == "proxies to" for e in proxy["edges"]))
        self.assertEqual(next(iter(routes.values()))["mapping"], "Ambiguous alias")
        with self.assertRaises(ValueError):
            network.proxy_config(CONFIG + 'set $server "another";', "7.conf", "digest")

    def test_dns_templates_must_match_one_label(self):
        template = '''template IN A lab.test {
            match "^[^.]+[.]lab[.]test[.]$"
            answer "{{ .Name }} 60 IN A 192.0.2.3"
        }'''
        source = network.dns_templates(template, "hash")
        self.assertEqual(source["nodes"]["dns:*.lab.test"]["address"], "192.0.2.3")
        with self.assertRaises(ValueError):
            network.dns_templates(template.replace("[^.]+", ".*"), "hash")

    def test_socket_pairs_require_unique_reverse_and_stable_owner(self):
        from copy import deepcopy
        rows = dict(interfaces=[],routes=[],states=[],listeners=[],socketStart="2026-01-03",
                    owners=[dict(pid=i,created="2026-01-01") for i in (1,2)],
                    udp=[dict(LocalAddress="::",OwningProcess=1,ports=[53,54])],
                    connections=[dict(pid=i,state="Established",address="127.0.0.1",port=i,
                                      peer="127.0.0.1",peerPort=3-i) for i in (1,2)])
        rows["connections"].append(dict(pid=1,state="Established",address="10.0.0.1",port=4,peer="203.0.113.9",peerPort=80))
        rows["interfaces"] = [dict(id="ethernet",index=1,name="Ethernet",addresses=["10.0.0.1"])]
        windows = dict(nodes={str(i):dict(kind="process",pid=i,created="2026-01-01") for i in (1,2)})
        def check():
            local = network.local_graph(rows)
            self.assertNotIn("203.0.113.9",str(local))
            w = deepcopy(windows)
            network.correlate(dict(Network=local,Windows=w))
            return w["nodes"],[e["relation"] for e in local["edges"]]
        nodes,edges = check()
        self.assertEqual(edges,["TCP peer","TCP peer","opened by"])
        self.assertEqual(nodes["1"]["sockets"]["Established"],2)
        self.assertEqual(nodes["1"]["sockets"]["loopback"],1)
        self.assertEqual(nodes["1"]["sockets"]["UDP"],2)
        self.assertEqual(nodes["1"]["sockets"]["interfaces"],[dict(name="Ethernet",established=1)])
        rows["interfaces"].append(dict(id="second",index=2,name="Second",addresses=["10.0.0.1"]))
        self.assertEqual(check()[0]["1"]["sockets"]["interfaces"],[])
        rows["connections"].append(rows["connections"][0])
        self.assertEqual(check()[1],["opened by"])
        rows["connections"].pop()
        windows["nodes"]["1"]["created"]="2026-01-02"
        self.assertEqual(check()[1],[])
        self.assertNotIn("sockets",check()[0]["1"])

    def test_counter_reset_and_process_reuse(self):
        old = dict(observed=1, nodes={"i": dict(received=100, sent=10)})
        local = dict(observed=3, edges=[], nodes={
            "i": dict(kind="interface", received=0, sent=250010),
            "l": dict(kind="listener", name="[::]:80/tcp", pid=2, created="2026-01-01"),
        })
        network.rates(local, old)
        self.assertNotIn("receivedMbps", local["nodes"]["i"])
        self.assertEqual(local["nodes"]["i"]["sentMbps"], 1)
        windows = dict(nodes={"p": dict(kind="process", pid=2, created="2026-01-02")})
        network.correlate(dict(Network=local, Windows=windows))
        self.assertFalse(local["edges"])
        windows["nodes"]["p"]["created"] = "2025-12-31"
        local["reused"] = True
        network.correlate(dict(Network=local, Windows=windows))
        self.assertFalse(local["edges"])
        local.pop("reused")
        network.correlate(dict(Network=local, Windows=windows))
        self.assertEqual(local["edges"][0]["relation"],"opened by")
