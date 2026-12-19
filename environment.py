"""Summary: Masked Compose inventory and explicitly selected non-secret draft profiles.
Description: Parse Compose layers and compare explicitly selected preferences.
Name: environment.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector import
Parameters: No CLI. Use the typed arguments of the requested operation.
Dependencies: Python and functools, pathlib, network, hashlib, json, re, sys
Permissions: Collector user with access to compose documents and saved profiles
Inputs: Compose documents and saved profiles
Outputs: Masked environment records and draft comparisons
Logging: Collector diagnostics and caller error handling
ExitCodes: Library functions return values or raise exceptions
SideEffects: Can save selected profile settings
Recovery: Restore the prior profile and regenerate the comparison
Example: Import environment from the visualiser runtime
"""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys

from network import read_config

sys.path.insert(0, str(Path(__file__).with_name("PyYAML.zip")))
ROOTS = (Path("D:/Docker/Compose"), Path("D:/Docker/private-dns"), Path("D:/Docker/rustdesk"))
OVERRIDES = (Path("D:/Docker/Maintenance/WUD-Custom-Updates"),
             Path("D:/Docker/Maintenance/Container-Renames/overrides"))
KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
REFERENCE = re.compile(r"\$\{(" + KEY.pattern + r")(?:(:?[-+?])[^{}$\r\n]*)?\}")
PHOTO_WORKERS = ("PHOTOPRISM_INDEX_WORKERS","PHOTOPRISM_WORKERS")
PHOTO_OPTIONS = {**dict.fromkeys(PHOTO_WORKERS,("auto",*map(str,range(1,17)))),
                 "PHOTOPRISM_LOG_LEVEL":("info","warning","error"),
                 "PHOTOPRISM_AUTO_INDEX":("-1","60","300","600","900","1800","3600"),
                 "PHOTOPRISM_THUMB_UNCACHED":("false","true"),
                 "PHOTOPRISM_RAW_PRESETS":("false","true"),
                 "PHOTOPRISM_INDEX_SCHEDULE":tuple("@every "+t for t in ("15m","30m","1h","3h","6h","12h","24h")),
                 "PHOTOPRISM_THUMB_SIZE":("720","1080","1280","1920","2560","3840"),
                 "PHOTOPRISM_THUMB_SIZE_UNCACHED":("1920","2560","3840","5120","7680")}
# Managed WUD 9.9.0. Only registry request concurrency, never pull or trigger settings.
WUD_IMAGE = "sha256:4943341d0e502f32e958711e66dc0b615b1e7a29ee69ba1358b9a99aa704c2b8"
WUD_LIMITS = {f"WUD_REGISTRY_{registry}_PUBLIC_CONCURRENCY":("1","2","3","4")
              for registry in ("HUB","GHCR","LSCR")}
# Creation evidence only. These keys must never become draft or profile choices.
OLLAMA_READINGS = {
    "CUDA_VISIBLE_DEVICES": ("-1","0"),
    "HIP_VISIBLE_DEVICES": ("-1","0"),
    "NVIDIA_VISIBLE_DEVICES": ("all","none","void"),
    "OLLAMA_HOST": ("0.0.0.0:11434","127.0.0.1:11434"),
    "OLLAMA_CONTEXT_LENGTH": ("2048","4096","8192","16384","32768","65536","131072","262144"),
    "OLLAMA_FLASH_ATTENTION": ("0","1","false","true"),
    "OLLAMA_VULKAN": ("0","1","false","true"),
    "OLLAMA_KEEP_ALIVE": ("-1","0","1m","5m","10m","15m","30m","1h"),
    "OLLAMA_KV_CACHE_TYPE": ("f16","q8_0","q4_0"),
    "OLLAMA_MAX_LOADED_MODELS": tuple(map(str,range(1,9))),
    "OLLAMA_NUM_PARALLEL": tuple(map(str,range(1,9))),
}
PREFERENCES = {
    "TZ": ("Asia/Amman", "UTC", "Etc/UTC"),
    "LANG": ("C", "C.UTF-8", "en_US.UTF-8"),
    "S6_VERBOSITY": ("0", "1", "2", "3"),
    "LOG_LEVEL": ("info", "warn", "error"),
    "AIO_LOG_LEVEL": ("warn", "info", "error"),
    **PHOTO_OPTIONS,
    **WUD_LIMITS,
}


def preferences(keys, matches, choices=PREFERENCES):
    values = {}
    for entry in matches:
        if not entry:
            continue
        key, _, value = entry.partition("=")
        if keys.count(key) == 1 and value in choices.get(key, ()):
            values[key] = value
    return values


def container_preferences(row):
    values = preferences(row[12],row[18])
    if "LOG_LEVEL" in values and (row[1],row[3],row[6],row[7]) not in (
            ("/seerr","ghcr.io/seerr-team/seerr:latest","unowned-services","seerr"),
            ("/flaresolverr","ghcr.io/flaresolverr/flaresolverr:latest","standalone-migration","flaresolverr")):
        values.pop("LOG_LEVEL")
    if (row[1],row[2],row[6],row[7]) != ("/wud",WUD_IMAGE,"wud","wud"):
        for key in WUD_LIMITS:
            values.pop(key,None)
    if not values.keys() & PHOTO_OPTIONS.keys():
        return values
    if (row[1]!="/photoprism" or row[7]!="photoprism"
            or not re.fullmatch(r"photoprism/photoprism(?::[\w.-]+|@sha256:[a-f0-9]{64})?",row[3] or "")):
        return {k:v for k,v in values.items() if k not in PHOTO_OPTIONS}
    if sum(row[12].count(k) for k in PHOTO_WORKERS)>1:
        for key in PHOTO_WORKERS:
            values.pop(key,None)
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


def yaml_document(text, *, inventory=False, replacements=None):
    import yaml

    class StrictLoader(yaml.SafeLoader):
        def construct_document(self,node):
            # Only the inventory accepts whole-field merge tags on service overrides.
            if replacements is not None and isinstance(node,yaml.MappingNode):
                for key,services in node.value:
                    if key.value!="services" or not isinstance(services,yaml.MappingNode):
                        continue
                    for service,spec in services.value:
                        if not isinstance(spec,yaml.MappingNode):
                            continue
                        for pos,(field,value) in enumerate(spec.value):
                            if field.value not in ("environment","env_file") or value.tag not in ("!override","!reset"):
                                continue
                            if value.tag=="!reset":
                                if value.value not in ([], "", "null"):
                                    raise ValueError("Unsupported reset value")
                                spec.value[pos] = field, yaml.SequenceNode("tag:yaml.org,2002:seq",[])
                            elif isinstance(value,yaml.SequenceNode):
                                value.tag = "tag:yaml.org,2002:seq"
                            elif isinstance(value,yaml.MappingNode) and field.value=="environment":
                                value.tag = "tag:yaml.org,2002:map"
                            else:
                                raise ValueError("Unsupported replacement")
                            if not isinstance(service.value,str):
                                raise ValueError("Unsupported service name")
                            replacements.setdefault(service.value,set()).add(field.value)
            return super().construct_document(node)

        def compose_node(self,parent,index):
            if self.check_event(yaml.AliasEvent) or self.peek_event().anchor is not None:
                raise ValueError
            return super().compose_node(parent,index)

        def construct_mapping(self,node,deep=False):
            for key,value in node.value:
                if key.tag=="tag:yaml.org,2002:merge":
                    raise ValueError
                # Port replacement does not affect environment precedence.
                if inventory and key.value=="ports" and value.tag=="!override" and isinstance(value,yaml.SequenceNode):
                    value.tag="tag:yaml.org,2002:seq"
            result = super().construct_mapping(node,deep)
            if len(result) != len(node.value) or not all(isinstance(k,str) for k in result):
                seen = set()
                for key,_ in node.value:
                    name = self.construct_object(key)
                    if not isinstance(name,str) or name in seen:
                        raise yaml.constructor.ConstructorError(None,None,"Duplicate or non-text key",key.start_mark)
                    seen.add(name)
                raise ValueError
            return result

    try:
        return yaml.load(text,Loader=StrictLoader)
    except (yaml.YAMLError,OverflowError) as exc:
        raise ValueError("Unsupported Compose YAML") from exc


def compose_document(text, *, replacements=None):
    def unique(pairs):
        result = dict(pairs)
        if len(result)!=len(pairs):
            raise ValueError("Duplicate Compose key")
        return result
    return json.loads(text,object_pairs_hook=unique) if text.lstrip().startswith("{") else yaml_document(text,inventory=True,replacements=replacements)


def literal(key, value, quoted=False, references=None):
    if value is None:
        return "null"
    single_quoted = quoted and value.startswith("'")
    if quoted and len(value) >= 2 and value[0] in "'\"" and value[-1] == value[0]:
        value = value[1:-1]
    if value == "":
        return "empty"
    if references is not None and isinstance(value, str) and not single_quoted and value.startswith("$") and KEY.fullmatch(value[1:]):
        references[key] = [(value[1:],"")]
    elif references is not None and isinstance(value, str) and not single_quoted and "${" in value:
        # Never keep defaults, alternate values or error messages.
        remainder = REFERENCE.sub("", value)
        if not any(token in remainder for token in ("$", "{", "}", "\\", "'", '"')) and not re.search(r"(^|\s)#", value):
            rules = list(dict.fromkeys(REFERENCE.findall(value)))
            if 1 <= len(rules) <= 16:
                references[key] = rules
    return value if value in PREFERENCES.get(key, ()) else "masked"


def declarations(lines, quoted=True, references=None, *, raw=False):
    result = {}
    for line in lines:
        line = line.lstrip() if raw else line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = (line if raw else line.removeprefix("export ")).partition("=")
        if not KEY.fullmatch(name.strip()):
            raise ValueError("Unsupported environment syntax")
        if not raw:
            value = value.strip()
        if quoted and not raw:
            # In dotenv only, a whitespace-separated # outside quotes starts a comment.
            if value.startswith(("'", '"')):
                match = re.fullmatch(r"""((['"])(?:\\.|(?!\2)[^\\])*\2)(?:\s+#.*)?""", value)
                if not match:
                    raise ValueError("Unsupported quoted value")
                value = match[1]
            else:
                value = re.split(r"\s#", value, maxsplit=1)[0].rstrip()
        name = name.strip()
        if name in result:
            raise ValueError("Duplicate environment key")
        result[name] = literal(name, value, quoted and not raw, None if raw else references) if sep else "unresolved"
    return result


def service_block(data, service, references=None):
    spec = data.get("services", {}).get(service, {})
    if "include" in data or "extends" in spec:
        raise ValueError("External Compose inputs are not resolved")
    env, files = spec.get("environment", {}), spec.get("env_file", [])
    if isinstance(env, list):
        keys = declarations(env, quoted=False, references=references)
    else:
        keys = {}
        for key,value in env.items():
            if not KEY.fullmatch(key) or value is not None and not isinstance(value,(str,int,float)):
                raise ValueError("Unsupported environment entry")
            keys[key] = literal(key,str(value) if type(value) is int else value,references=references)
    return keys, [files] if isinstance(files, str) else files


def compare_settings(entries, nodes, preferences):
    for item in entries:
        if item["scope"] == "interpolation candidate":
            continue
        uid = item["uid"]
        node = nodes[uid]
        for key, value in item["keys"].items():
            if key not in PREFERENCES or key in item["shadowed"]:
                continue
            current = preferences[uid].get(key)
            if current is None:
                current = ("Absent" if key not in node["environment"] else
                           "Empty" if key in node["emptyKeys"] else "Masked")
            if item["partial"]:
                result = "Partial coverage"
            elif value not in PREFERENCES[key] or current == "Masked":
                result = "Unknown"
            else:
                result = "Matches" if current == value else "Differs"
            item.setdefault("comparison", {})[key] = dict(current=current, result=result)


def file_identity(path):
    item = dict(fileId=hashlib.sha256(str(path).encode()).hexdigest()[:24])
    if re.fullmatch(r"[\w.-]{1,128}",path.name):
        item["name"] = path.name
    return item


def compose_inventory(rows):
    entries = []
    gaps = {}
    sources = []

    def evidence(uid, role, path=None, *, reason=None, keys=None, count=1, optional=False):
        item = dict(uid=uid,role=role,status=reason or "Read",review=bool(reason))
        if optional:
            item["optional"] = True
            if keys is None:
                item["status"] = "Optional file absent"
        if path is not None:
            item.update(file_identity(path))
        if keys is not None:
            item["keys"] = len(keys)
            if "name" in item:
                item["path"] = str(path)
        if count>1:
            item["count"] = count
        sources.append(item)

    @lru_cache(maxsize=96)
    def read(path):
        if (not any(path.is_relative_to(root) for root in ROOTS + OVERRIDES) or ".." in path.parts
                or ":" in str(path)[2:] or read.cache_info().misses > 96):
            raise ValueError("Outside allowed roots or limit")
        return read_config(path)[0]

    @lru_cache(maxsize=96)
    def document(path,override):
        replacements = {}
        data = compose_document(read(path),replacements=replacements if override else None)
        return data, replacements

    for row in rows[128:]:
        if row[7] and row[15]:
            count = row[15].count(",")+1
            gaps["container:"+row[0]] = {"Container count limit": count}
            evidence("container:"+row[0],"Compose",reason="Container count limit",count=count)
    for row in rows[:128]:
        cid, service, labels = row[0], row[7], row[15]
        if not service or not labels:
            continue
        paths = labels.split(",")
        project = Path(paths[0]).parent
        start = len(entries)
        replaced = {}
        skipped = {}
        def skip(reason, role, path=None, count=1):
            skipped[reason] = skipped.get(reason, 0) + count
            evidence("container:"+cid,role,path,reason=reason,count=count)

        def record(scope,path,keys,rules):
            references = {}
            for key,uses in rules.items():
                names = list(dict.fromkeys(name for name,operator in uses))
                references[key] = names[0] if len(names)==1 else names
            entries.append(dict(uid="container:"+cid,scope=scope,path=str(path),keys=keys,
                                references=references,inputRules=rules))

        for index, label in enumerate(paths[:12]):
            path = Path(label)
            role = f"Override {index}" if index else "Base"
            if label=="-":
                skip("Standard input",role)
                continue
            try:
                roots = ROOTS + OVERRIDES if index else ROOTS
                if (not any(path.is_relative_to(root) for root in roots)
                        or ".." in path.parts or ":" in str(path)[2:]):
                    skip("Outside allowed roots",role,path)
                    continue
                if path.suffix.lower() not in (".yaml", ".yml", ".json"):
                    skip("Unsupported file type",role,path)
                    continue
                references = {}
                data, replacements = document(path,index>0)
                env, files = service_block(data, service, references)
                if not isinstance(files,list):
                    raise ValueError
                for scope in replacements.get(service,()):
                    replaced[scope] = len(entries)
                evidence("container:"+cid,role,path,keys=env)
                if env:
                    record("environment",path,env,references)
            except FileNotFoundError:
                skip("File missing",role,path)
                continue
            except OSError:
                skip("File unavailable",role,path)
                continue
            except (ValueError, TypeError, AttributeError, RecursionError):
                skip("Unsupported syntax or read limit",role,path)
                continue
            if len(files)>96:
                skip("File count limit","Env file",count=len(files)-96)
                files = files[:96]
            for pos, filename in enumerate(files+([] if index else [".env"])):
                default = pos==len(files)
                role = "Project input" if default else "Env file"
                optional = raw = False
                if isinstance(filename,dict):
                    if (set(filename)-{"path","required","format"} or type(filename.get("required",True)) is not bool
                            or "format" in filename and filename["format"]!="raw"):
                        skip("Unsupported env_file declaration",role)
                        continue
                    optional = not filename.get("required",True)
                    raw = filename.get("format")=="raw"
                    if raw:
                        role = "Raw env file"
                    filename = filename.get("path")
                if not isinstance(filename, str):
                    skip("Unsupported env_file declaration",role)
                    continue
                source = project / filename
                if (not any(source.is_relative_to(root) for root in ROOTS)
                        or ".." in source.parts
                        or not (re.fullmatch(r"(?:\./)?[\w.-]+", filename)
                                or re.fullmatch(r"(?:[Dd]:/)?[\w./-]+\.env", filename.replace("\\", "/")))):
                    skip("Unsupported env_file path",role)
                    continue
                try:
                    references = {}
                    keys = declarations(read(source).splitlines(), references=references, raw=raw)
                except FileNotFoundError:
                    if optional:
                        evidence("container:"+cid,role,source,optional=True)
                    elif not default:
                        skip("Missing env_file",role,source)
                    continue
                except OSError:
                    skip("File unavailable",role,source)
                    continue
                except ValueError:
                    skip("Unsupported syntax or read limit",role,source)
                    continue
                evidence("container:"+cid,role,source,keys=keys,optional=optional)
                record("interpolation candidate" if default else "env_file",source,keys,references)
        if len(paths) > 12:
            skip("File count limit","Override",count=len(paths)-12)
        if skipped:
            gaps["container:"+cid] = skipped
        # Only rank recognized Compose declarations. The project .env is not
        # itself a container environment source.
        seen = set()
        for scope in ("environment", "env_file"):
            for i in range(len(entries)-1,start-1,-1):
                item = entries[i]
                if item["scope"] != scope:
                    continue
                item["partial"] = bool(skipped)
                if i < replaced.get(scope,start):
                    item["shadowed"] = sorted(item["keys"])
                else:
                    item["shadowed"] = sorted(seen.intersection(item["keys"]))
                    seen.update(item["keys"])
    return entries, gaps, sources
