from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import network
import settings
from discovery import PROBES, graph
from monitoring import history, initialize, record, task_runs

ROOT = Path(__file__).parent
DATA = Path(os.environ["LOCALAPPDATA"]) / "HomelabVisualizer"
if ROOT.name.startswith("release-") and (ROOT.parent / "installation.json").is_file():
    DATA = ROOT.parent
reload_settings = threading.Event()
TOKEN = secrets.token_urlsafe(32)
latest = b'{"sources":{},"changes":[]}'


def scan(db, probes=PROBES):
    config = settings.read(db)
    limit = config["values"]["diskFreePercent"]
    sources = {}
    for source, probe in probes.items():
        previous = db.execute("SELECT body FROM snapshot WHERE source=?", (source,)).fetchone()
        old = json.loads(previous[0]) if previous else dict(nodes={}, edges=[])
        try:
            current = graph(source, probe())
            if source == "Network" and previous:
                network.rates(current, old)
            if source == "Events":
                task_runs(current, old)
        except Exception as exc:
            sources[source] = dict(old, error=type(exc).__name__)
            with db:
                record(db, source, sources[source], limit)
            continue
        with db:
            record(db, source, current, limit)
            if previous:
                for uid in old["nodes"].keys() | current["nodes"].keys():
                    if uid.startswith("process:"):
                        continue
                    before, after = old["nodes"].get(uid), current["nodes"].get(uid)
                    if not before or not after:
                        change = "added" if not before else "removed"
                    elif before.get("sha256") != after.get("sha256"):
                        change = "configuration changed"
                    elif any(before.get(k) != after.get(k) for k in ("state", "health")):
                        change = "state changed"
                    else:
                        continue
                    db.execute("INSERT INTO changes VALUES(?,?,?)",
                               (current["observed"], (after or before)["name"], change))
            db.execute("DELETE FROM changes WHERE rowid NOT IN (SELECT rowid FROM changes ORDER BY rowid DESC LIMIT 200)")
            db.execute("REPLACE INTO snapshot VALUES(?,?)", (source, json.dumps(current)))
        sources[source] = current
    network.correlate(sources)
    if "Events" in sources:
        sources["Events"].pop("records", None)
    return json.dumps(dict(sources=sources, effective=config["values"], revision=config["revision"], **history(db), changes=db.execute(
        "SELECT * FROM changes ORDER BY rowid DESC LIMIT 200").fetchall())).encode()


def collect():
    global latest
    DATA.mkdir(exist_ok=True)
    with sqlite3.connect(DATA / "inventory.sqlite") as db:
        initialize(db)
        while True:
            reload_settings.clear()
            latest = scan(db)
            reload_settings.wait(settings.read(db)["values"]["pollSeconds"])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def authorized(self):
        return secrets.compare_digest(self.headers.get("Authorization", "").encode(),
                                      ("Bearer " + TOKEN).encode())

    def local_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_POST(self):
        if not self.local_host() or self.headers.get("Origin") not in (
                None, f"http://127.0.0.1:{self.server.server_port}"):
            return self.send_error(403)
        if not self.authorized():
            return self.send_error(401)
        if self.path not in ("/api/settings/preview", "/api/settings/apply"):
            return self.send_error(404)
        if self.headers.get("Content-Type") != "application/json":
            return self.send_error(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                return self.send_error(413)
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict):
                raise ValueError("Expected an object")
            with closing(sqlite3.connect(DATA / "inventory.sqlite")) as db:
                if self.path.endswith("/preview"):
                    result = settings.preview(db, request)
                else:
                    result = settings.apply(db, request)
                    reload_settings.set()
        except (ValueError, RecursionError) as exc:
            return self.respond(json.dumps({"error": str(exc)}).encode(), status=400)
        except sqlite3.Error:
            return self.send_error(503)
        self.respond(json.dumps(result).encode())

    def do_GET(self):
        if not self.local_host():
            return self.send_error(403)
        if self.path in ("/api/topology", "/api/settings"):
            if not self.authorized():
                return self.send_error(401)
            if self.path == "/api/topology":
                return self.respond(latest)
            try:
                with closing(sqlite3.connect(DATA / "inventory.sqlite")) as db:
                    return self.respond(json.dumps(dict(schema=settings.SCHEMA, **settings.read(db))).encode())
            except sqlite3.Error:
                return self.send_error(503)
        elif self.path in ("/", "/app.js", "/style.css"):
            file, mime = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                          "/style.css": ("style.css", "text/css")}[self.path]
            body = (ROOT / file).read_bytes()
        else:
            return self.send_error(404)
        self.respond(body, mime)

    def respond(self, body, mime="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; object-src 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=collect, daemon=True).start()
        webbrowser.open(f"http://127.0.0.1:{server.server_port}/#{TOKEN}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
