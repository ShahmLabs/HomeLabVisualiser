"""Masked Compose inventory and explicitly selected non-secret draft profiles."""
from functools import lru_cache
import json
from pathlib import Path
import re

from network import read_config

ROOTS = (Path("D:/Docker/Compose"), Path("D:/Docker/private-dns"), Path("D:/Docker/rustdesk"))
OVERRIDES = (Path("D:/Docker/Maintenance/WUD-Custom-Updates"),
             Path("D:/Docker/Maintenance/Container-Renames/overrides"))
KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
PREFERENCES = {
    "TZ": ("Asia/Amman", "UTC", "Etc/UTC"),
    "LANG": ("C", "C.UTF-8", "en_US.UTF-8"),
    "S6_VERBOSITY": ("0", "1", "2", "3"),
    "AIO_LOG_LEVEL": ("warn", "info", "error"),
}


def preferences(keys, matches):
    values = {}
    for entry in matches:
        if not entry:
            continue
        key, _, value = entry.partition("=")
        if keys.count(key) == 1 and value in PREFERENCES.get(key, ()):
            values[key] = value
    return values


def profiles(db):
    result = {}
    for uid,name,project,parent,body in db.execute("SELECT * FROM profiles ORDER BY id"):
        values = json.loads(body)
        inherited = result[parent]["effective"] if parent is not None else {}
        result[uid] = dict(id=uid,name=name,project=project,parent=parent,values=values,
                           effective={**inherited,**values})
    return list(result.values())


def save_profile(db, draft):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if "remove" in draft:
            uid = draft["remove"]
            if type(uid) is not int:
                raise ValueError("Choose a profile")
            if db.execute("SELECT 1 FROM profiles WHERE parent=?",(uid,)).fetchone():
                raise ValueError("Remove dependent profiles first")
            if not db.execute("DELETE FROM profiles WHERE id=?",(uid,)).rowcount:
                raise ValueError("Profile was already removed")
        else:
            name, project = draft.get("name"), draft.get("project","")
            parent, values = draft.get("parent"), draft.get("values")
            if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,47}",name.strip()):
                raise ValueError("Use a short profile name with letters, numbers, spaces, dots, dashes or underscores")
            if not isinstance(project,str) or project and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,99}",project):
                raise ValueError("Invalid Compose project")
            if not isinstance(values,dict) or not values or any(v not in PREFERENCES.get(k,()) for k,v in values.items()):
                raise ValueError("Select only supported non-secret preferences")
            existing = profiles(db)
            if len(existing) >= 50:
                raise ValueError("Remove a profile first. Limit 50.")
            if any(row["name"].lower() == name.strip().lower() for row in existing):
                raise ValueError("Choose a new profile name")
            # New immutable profiles can only refer to an existing, older profile.
            if parent is not None and (type(parent) is not int or not any(
                    row["id"] == parent and row["project"] in ("",project) for row in existing)):
                raise ValueError("Choose a base profile available in this project")
            db.execute("INSERT INTO profiles(name,project,parent,settings) VALUES(?,?,?,?)",
                       (name.strip(),project,parent,json.dumps(values)))
        return profiles(db)


def declarations(lines):
    result = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.removeprefix("export ").partition("=")
        if not KEY.fullmatch(name.strip()):
            raise ValueError("Unsupported environment syntax")
        value = value.strip()
        if value.startswith(("'", '"')) and not re.fullmatch(r"""(['"]).*\1(?:\s+#.*)?""", value):
            raise ValueError("Unsupported multiline value")
        result[name.strip()] = "unresolved" if not sep else "empty" if value in ("", '""', "''") else "masked"
    return result


def service_block(text, service):
    if text.lstrip().startswith("{"):
        spec = json.loads(text).get("services", {}).get(service, {})
        env, files = spec.get("environment", {}), spec.get("env_file", [])
        if isinstance(env, list):
            keys = declarations(env)
        else:
            keys = {k: "null" if v is None else "empty" if v == "" else "masked"
                    for k, v in env.items() if KEY.fullmatch(k)}
        return keys, [files] if isinstance(files, str) else files

    # Only support conventional block mappings and lists. Skip ambiguous YAML.
    keys, files = {}, []
    services = selected = False
    section = ""
    for line in text.splitlines():
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            services = value == "services:"
            selected = False
        elif services and indent == 2:
            selected = value == service + ":"
            section = ""
        elif selected and indent == 4:
            section, _, rest = value.partition(":")
            if section == "env_file" and rest.strip():
                files.append(rest.strip().strip("'\""))
            if section == "<<" or section == "environment" and rest.strip():
                raise ValueError("Unsupported mapping")
        elif selected and section in ("env_file", "environment"):
            if indent != 6:
                raise ValueError("Unsupported nesting")
            if section == "env_file":
                files.append(value.removeprefix("- ").strip("'\""))
            elif value.startswith("- "):
                keys.update(declarations([value[2:].strip("'\"")]))
            else:
                key, sep, raw = value.partition(":")
                if not sep or not KEY.fullmatch(key) or raw.strip().startswith(("|", ">")):
                    raise ValueError("Unsupported YAML")
                keys[key] = ("null" if raw.strip() in ("", "null", "~") else
                             "empty" if raw.strip() in ("''", '""') else "masked")
    return keys, files


def compose_inventory(rows):
    entries = []
    skipped = 0

    @lru_cache(maxsize=96)
    def read(path):
        if (not any(path.is_relative_to(root) for root in ROOTS + OVERRIDES) or ".." in path.parts
                or ":" in str(path)[2:] or read.cache_info().misses > 96):
            raise ValueError("Outside allowed roots or limit")
        return read_config(path)[0]

    for row in rows[:128]:
        cid, service, labels = row[0], row[7], row[15]
        if not service or not labels:
            continue
        paths = labels.split(",")
        project = Path(paths[0]).parent
        start = len(entries)
        prior_skipped = skipped
        for index, label in enumerate(paths[:12]):
            path = Path(label)
            try:
                if (path.suffix.lower() not in (".yaml", ".yml", ".json")
                        or not index and not any(path.is_relative_to(root) for root in ROOTS)):
                    raise ValueError("Unknown source")
                env, files = service_block(read(path), service)
                if env:
                    entries.append(dict(uid="container:"+cid, scope="environment", path=str(path), keys=env))
                if index == 0:
                    files = [*files, ".env"]
                for pos, filename in enumerate(files):
                    if not isinstance(filename, str):
                        skipped += 1
                        continue
                    source = project / filename
                    if (not any(source.is_relative_to(root) for root in ROOTS)
                            or not (re.fullmatch(r"(?:\./)?[\w.-]+", filename)
                                    or re.fullmatch(r"(?:[Dd]:/)?[\w./-]+\.env", filename.replace("\\", "/")))):
                        skipped += 1
                        continue
                    default = index == 0 and pos == len(files)-1
                    try:
                        keys = declarations(read(source).splitlines())
                    except FileNotFoundError:
                        if not default:
                            skipped += 1
                        continue
                    entries.append(dict(uid="container:"+cid, scope="interpolation candidate" if default else "env_file",
                                        path=str(source), keys=keys))
            except (OSError, ValueError, TypeError, AttributeError, RecursionError):
                skipped += 1
        skipped += max(0, len(paths)-12)
        # Only rank recognized Compose declarations. The project .env is not
        # itself a container environment source.
        seen = set()
        for scope in ("environment", "env_file"):
            for item in reversed(entries[start:]):
                if item["scope"] != scope:
                    continue
                item["shadowed"] = sorted(seen.intersection(item["keys"]))
                item["partial"] = skipped != prior_skipped
                seen.update(item["keys"])
    return entries, skipped
