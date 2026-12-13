import json
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from discovery import PROBES, graph

ROOT = Path(__file__).parent
DATA = Path(os.environ["LOCALAPPDATA"]) / "HomelabVisualizer"
TOKEN = secrets.token_urlsafe(32)
latest = b'{"sources":{},"changes":[]}'


def scan(db, probes=PROBES):
    sources = {}
    for source, probe in probes.items():
        previous = db.execute("SELECT body FROM snapshot WHERE source=?", (source,)).fetchone()
        old = json.loads(previous[0]) if previous else dict(nodes={}, edges=[])
        try:
            current = graph(source, probe())
        except Exception as exc:
            sources[source] = dict(old, error=type(exc).__name__)
            continue
        with db:
            if previous:
                for uid in old["nodes"].keys() | current["nodes"].keys():
                    before, after = old["nodes"].get(uid), current["nodes"].get(uid)
                    if not before or not after or any(before.get(k) != after.get(k) for k in ("state", "health")):
                        change = "added" if not before else "removed" if not after else "state changed"
                        db.execute("INSERT INTO changes VALUES(?,?,?)",
                                   (current["observed"], (after or before)["name"], change))
            db.execute("DELETE FROM changes WHERE rowid NOT IN (SELECT rowid FROM changes ORDER BY rowid DESC LIMIT 200)")
            db.execute("REPLACE INTO snapshot VALUES(?,?)", (source, json.dumps(current)))
        sources[source] = current
    return json.dumps(dict(sources=sources, changes=db.execute(
        "SELECT * FROM changes ORDER BY rowid DESC LIMIT 200").fetchall())).encode()


def collect():
    global latest
    DATA.mkdir(exist_ok=True)
    with sqlite3.connect(DATA / "inventory.sqlite") as db:
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS snapshot(source TEXT PRIMARY KEY, body TEXT);
            CREATE TABLE IF NOT EXISTS changes(observed REAL, name TEXT, change TEXT);
        """)
        while True:
            latest = scan(db)
            time.sleep(60)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(403)
        if self.path == "/api/topology":
            if not secrets.compare_digest(self.headers.get("Authorization", "").encode(),
                                          ("Bearer " + TOKEN).encode()):
                return self.send_error(401)
            body, mime = latest, "application/json"
        elif self.path in ("/", "/app.js", "/style.css"):
            file, mime = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                          "/style.css": ("style.css", "text/css")}[self.path]
            body = (ROOT / file).read_bytes()
        else:
            return self.send_error(404)
        self.send_response(200)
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
