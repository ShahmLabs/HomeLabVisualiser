"""Rebuild the local Kuma monitor tree while retaining external IDs and notification wiring."""
import argparse
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
import time
import urllib.request

ROOT = Path(os.environ["LOCALAPPDATA"]) / "HomeLab" / "Coordinator"
DB = Path("D:/Docker/Volumes/uptime-kuma/kuma.db")
COLLECTOR = Path("D:/Docker/Maintenance/Kuma-Collectors/monitors.json")
KUMA = "local-uptime-kuma"
DOCKER = r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
BACKUP = ROOT / "before-rebuild.db"
PUSH = ROOT / "push.json"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def docker(*args):
    return subprocess.run([DOCKER, "--context", "desktop-linux", *args], timeout=65,
                          check=True, text=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()


def check(db):
    require(db.execute("pragma quick_check").fetchall() == [("ok",)], "Database failed quick_check")
    require(not db.execute("pragma foreign_key_check").fetchall(), "Broken monitor relationships")


def copy_db(source, target):
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
        check(dst)
    src.close()
    dst.close()


def verify_bindings(db, expected):
    rows = db.execute("""SELECT substr(description, length('HLV Coordinator / ')+1), push_token, active
                         FROM monitor WHERE type='push' AND description LIKE 'HLV Coordinator / %'""").fetchall()
    require(len(rows) == len(expected) and all(active == 1 and token for _, token, active in rows)
            and {key: token for key, token, _ in rows} == expected, "Coordinator mapping drift")
    require(not db.execute("""SELECT 1 FROM monitor WHERE type='push' GROUP BY push_token
                              HAVING count(*) > 1 AND max(description LIKE 'HLV Coordinator / %') LIMIT 1""").fetchone(),
            "Duplicate coordinator push destination")


def rebuild(path, checks, existing=None):
    collector = json.loads(COLLECTOR.read_text(encoding="utf-8-sig"))
    covered = {"Docker/" + x["target"] for x in collector["monitors"] if x["kind"] == "container"}
    covered.update("Service/" + x["target"] for x in collector["monitors"] if x["kind"] == "service")
    covered.add("Host/D free space")
    require(covered <= checks.keys(), "Collector and live inventory disagree")
    require(all(checks["Host/" + key]["Up"] for key in ["Windows tasks", "Windows services", "Docker inventory", "Host processes"]),
            "Incomplete discovery")
    tokens = dict(existing or {})
    db = sqlite3.connect(path)
    db.execute("pragma foreign_keys=on")
    try:
        check(db)
        with db:
            db.execute("begin immediate")
            db.execute("pragma defer_foreign_keys=on")
            # These bindings are used by the assistant, the AWAC controller and the WUD maintenance gates.
            for item in collector["monitors"]:
                require(db.execute("select 1 from monitor where id=? and push_token=? and active=1",
                                   (item["monitor_id"], item["push_token"])).fetchone(), "Stale collector mapping")
            require(db.execute("select name from monitor where id=110").fetchone() == ("WhisperSubs | GPU Worker Health",),
                    "Unknown monitor tree")
            original = db.execute("select count(*) from monitor").fetchone()[0]
            if existing is None:
                tables = ["monitor", "monitor_notification", "monitor_group", "monitor_maintenance", "monitor_tag"]
                for table in tables:
                    db.execute(f"create temp table prior_{table} as select * from {table}")
                for table in ["heartbeat", "stat_daily", "stat_hourly", "stat_minutely", "monitor_tls_info", "notification_sent_history"]:
                    db.execute(f"delete from {table}")
                db.execute("delete from monitor")
                for table in tables:
                    db.execute(f"insert into {table} select * from prior_{table}")
            else:
                verify_bindings(db, existing)
                covered.update(existing)
            owner, = db.execute("select user_id from monitor where id=54").fetchone()
            groups = {}
            added_groups = 0
            for key in sorted(set(checks) - covered):
                area, _, label = key.partition("/")
                section = label.split("/")[0] if area == "Task" else area
                group = {"Docker": "Container coverage", "Host": "System health", "Service": "Windows services"}.get(area, "Tasks · " + section)
                if group not in groups:
                    parent = 51 if area == "Task" else 50 if area == "Service" else 48
                    found = db.execute("select id from monitor where type='group' and parent=? and name=? and user_id=?",
                                       (parent, group, owner)).fetchall()
                    require(len(found) <= 1, "Ambiguous monitor group")
                    if found:
                        groups[group] = found[0][0]
                    else:
                        groups[group] = db.execute(
                            "insert into monitor(name,type,user_id,active,parent,interval,retry_interval,timeout) values(?, 'group', ?,1,?,120,30,48)",
                            (group, owner, parent)).lastrowid
                        added_groups += 1
                token = secrets.token_hex(24)
                tokens[key] = token
                db.execute("""insert into monitor(name,type,user_id,active,parent,interval,retry_interval,timeout,
                           maxretries,push_token,description) values(?, 'push', ?,1,?,420,60,2,2,?,?)""",
                           (label.replace("/", " · "), owner, groups[group], token, "HLV Coordinator / " + key))
            before_rules = db.total_changes
            db.execute("""UPDATE monitor SET weight=90-10*CAST(substr(name,1,2) AS INTEGER)
                WHERE type='group' AND parent IS NULL AND name GLOB '0[1-8] | *'
                AND weight<>90-10*CAST(substr(name,1,2) AS INTEGER)""")
            routes = db.execute("""SELECT id FROM notification WHERE user_id=? AND active=1 AND name='Kuma Alerts'
                                   AND json_extract(config,'$.type')='webhook'
                                   AND json_extract(config,'$.webhookURL') LIKE 'http://host.docker.internal:8719/%'""",
                                (owner,)).fetchall()
            require(len(routes) == 1, "Missing or ambiguous Kuma Alerts route")
            alert_id = routes[0][0]
            db.execute("""INSERT INTO monitor_notification (monitor_id, notification_id)
                        SELECT m.id,? FROM monitor m WHERE m.type='group' AND m.user_id=?
                        AND NOT EXISTS (SELECT 1 FROM monitor_notification r
                            WHERE r.monitor_id=m.id AND r.notification_id=?)""", (alert_id, owner, alert_id))
            verify_bindings(db, tokens)
            check(db)
            added = len(tokens) - len(existing or {})
            require(db.execute("select count(*) from monitor").fetchone()[0] == original + added + added_groups,
                    "Monitor count mismatch")
            print("Inventory", len(checks), "existing checks reused", len(covered), "new checks", added, "new groups", added_groups)
            rules_changed = db.total_changes != before_rules
    finally:
        db.close()
    return tokens, rules_changed


def stable_additions(preview, live, previous):
    age = datetime.now(timezone.utc) - datetime.fromisoformat(live["at"])
    require(0 <= age.total_seconds() < 120, "Coordinator status is stale")
    additions = preview.keys() - set(previous)
    require(additions == live["checks"].keys() - set(previous), "Discovery changed; refresh preview after a stable cycle")
    require(not any(re.match(r"Docker/[0-9a-f]{12}_", key) for key in additions),
            "Transient Compose replacements detected; retry after deployment")
    return additions


def start():
    docker("start", KUMA)
    for _ in range(45):
        try:
            if urllib.request.urlopen("http://127.0.0.1:4301/", timeout=2).status == 200:
                return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError("Kuma not ready")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--extend", action="store_true", help="Add missing checks without replacing existing monitors or history")
    args = parser.parse_args()
    data = json.loads((ROOT / "preview.json").read_text())
    age = datetime.now(timezone.utc) - datetime.fromisoformat(data["at"])
    require(0 <= age.total_seconds() < 300, "Refresh coordinator preview")
    inventory = ROOT / "inventory.json"
    existing = None
    previous = []
    backup = BACKUP
    if args.extend:
        existing = json.loads(PUSH.read_text())
        previous = json.loads(inventory.read_text())
        require(existing and existing.keys() <= set(previous), "Invalid coordinator inventory")
        additions = stable_additions(data["checks"], json.loads((ROOT / "status.json").read_text()), previous)
        backup = ROOT / f"before-extend-{len(existing)}-feeds.db"
    else:
        require(not PUSH.exists() and not BACKUP.exists(), "Rebuild already staged or applied")
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        sample = Path(temp) / "preview.db"
        copy_db(DB, sample)
        planned, rules_changed = rebuild(sample, data["checks"], existing)
        if planned == existing and not rules_changed:
            print("No new monitors")
            return
    if not args.apply:
        return
    if args.extend:
        require(not backup.exists(), "Previous extension backup needs review")
        require(stable_additions(data["checks"], json.loads((ROOT / "status.json").read_text()), previous) == additions,
                "Inventory changed during rehearsal")
        require(json.loads(PUSH.read_text()) == existing and json.loads(inventory.read_text()) == previous,
                "Coordinator mapping changed during rehearsal")
    mount = docker("inspect", "-f", '{{range .Mounts}}{{if eq .Destination "/app/data"}}{{.Source}}{{end}}{{end}}', KUMA)
    require(Path(mount).resolve() == DB.parent.resolve(), "Unexpected Kuma mount")
    require(docker("inspect", "-f", "{{.State.Running}}", KUMA) == "true", "Kuma was already offline")
    docker("stop", "--time", "30", KUMA)
    changed = False
    try:
        copy_db(DB, backup)
        tokens, _ = rebuild(DB, data["checks"], existing)
        changed = True
        require(tokens.keys() == planned.keys(), "Live monitor plan changed")
        new = PUSH.with_suffix(".new")
        new.write_text(json.dumps(tokens))
        updated = inventory.with_suffix(".new")
        updated.write_text(json.dumps(sorted(set(previous) | data["checks"].keys())))
        start()
        new.replace(PUSH)
        updated.replace(inventory)
    except BaseException:
        if changed:
            docker("stop", "--time", "30", KUMA)
            copy_db(backup, DB)
            if existing is None:
                PUSH.unlink(missing_ok=True)
            else:
                PUSH.write_text(json.dumps(existing))
                inventory.write_text(json.dumps(previous))
        start()
        raise


if __name__ == "__main__":
    main()
