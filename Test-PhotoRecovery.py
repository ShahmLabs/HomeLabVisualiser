r"""Summary: Opt-in PhotoPrism recovery check. All SQL runs in a disposable offline container.
Description: Validate PhotoPrism recovery material using isolated database checks.
Name: Test-PhotoRecovery.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Scheduled
Trigger: \HomeLab\Applications\HomeLabVisualiser\VerifyPhotoPrismRecovery
Parameters: --rehearse creates a temporary copy, --retain reviews retention, --restore selects a file, --application starts an isolated instance, --nightly selects a disk. Default checks the backup.
Dependencies: Python, Windows data protection and Docker
Permissions: Backup owner with Docker access
Inputs: PhotoPrism backups and optional protected archive
Outputs: Recovery verification and optional protected copy
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Uses disposable containers and can retain nightly backups
Recovery: Keep the original backup and retry verification against a known good copy
Example: python Test-PhotoRecovery.py
"""
from contextlib import contextmanager
import argparse
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import subprocess
import sys
import tarfile
import tempfile
import time
import zlib

import discovery
import settings
import verification

RECOVERY = discovery.PHOTO_EXTERNAL / "Full"
CHUNK = 4*1024**2

APP_IMAGE = "sha256:9409cf8e5a6ebcbe3170d14537556cbc20997aaa307096d6eeedbfc5eeef6719"
DB_IMAGE = "sha256:f4054da26e3a9dd6c8b5cc97363e544408b15c0fb369d7359c25dc04826eb6e1"
ORIGINALS = Path("D:/Services/Nextcloud/Data/Shahm/files")
COPIES = Path("F:/Backups/Nextcloud-Originals")


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def docker(*args,data=None,timeout=90):
    run = subprocess.run([discovery.DOCKER,"--context","desktop-linux",*args],input=data,
                         capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
    require(not run.returncode,"Docker "+args[0]+" failed")
    return run.stdout.strip()


def dump(folder):
    require(discovery.photo_policy()[1],"Backup disk identity changed")
    path,identity = discovery.photo_sql(folder)
    checksum = path.with_suffix(".sql.sha256")
    require(checksum.resolve(strict=True)==checksum and checksum.stat().st_size<=68,"Invalid SQL checksum file")
    expected = checksum.read_text(encoding="ascii").strip().lower()
    require(verification.photo_dump_digest(discovery.PHOTO_EXTERNAL,folder.name,identity).hex()==expected,
            "SQL checksum mismatch")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest()==expected,"SQL changed")
    return data


@contextmanager
def database(data):
    cid = docker("run","-d","--pull=never","--network=none","--memory=1536m","--cpus=2",
                 "--tmpfs","/var/lib/mysql:size=768m","-e","MARIADB_ALLOW_EMPTY_ROOT_PASSWORD=1",
                 "-e","MARIADB_DATABASE=photoprism",DB_IMAGE,"--skip-log-bin","--bind-address=127.0.0.1").decode()
    try:
        require(re.fullmatch("[a-f0-9]{64}",cid),"Unexpected container identifier")
        def sql(query):
            return docker("exec","-i",cid,"mariadb","--batch","--skip-column-names","photoprism",data=query)
        for _ in range(45):
            try:
                docker("exec",cid,"healthcheck.sh","--connect","--innodb_initialized",timeout=8)
                break
            except ValueError:
                time.sleep(1)
        else:
            raise ValueError("Database not ready")
        sql(data)
        tables = docker("exec",cid,"mariadb-check","--check","photoprism").splitlines()
        require(tables and all(line.rstrip().endswith(b" OK") for line in tables),"Restored database check failed")
        yield cid,sql
    finally:
        docker("rm","-vf",cid)


def indexed(sql):
    rows = sql(b"""SELECT HEX(file_name),file_size,HEX(file_hash) FROM files
          WHERE file_missing=0 AND file_root='/' AND deleted_at IS NULL
          ORDER BY id LIMIT 50001""").splitlines()
    require(0<len(rows)<=50000,"Unexpected file count")
    files = {}
    for row in rows:
        raw,size,digest = row.decode().split("\t")
        name = bytes.fromhex(raw).decode()
        path = PureWindowsPath(name)
        require(not path.drive and not path.root and path.as_posix()==name and ":" not in name and
                all(part not in (".","..") and part.rstrip(" .")==part and not os.path.isreserved(part)
                    for part in path.parts),"Unsafe indexed path")
        checksum = bytes.fromhex(digest).decode()
        require(re.fullmatch("[a-f0-9]{40}",checksum) and 0<=int(size)<=8*1024**3,"Unsupported file identity")
        require(path not in files,"Duplicate indexed path")
        files[path] = (int(size),checksum)
    return files


def matches(path,expected):
    try:
        if path.resolve(strict=True)!=path or not path.is_file():
            return False
        info = path.stat()
        if info.st_size!=expected[0] or info.st_nlink!=1:
            return False
        with path.open("rb") as f:
            checksum = hashlib.file_digest(f,"sha1").hexdigest()
        return checksum==expected[1] and info.st_mtime_ns==path.stat().st_mtime_ns
    except OSError:
        return False


def matching_sources(files):
    selected = {p:ORIGINALS/p for p,v in files.items() if matches(ORIGINALS/p,v)}
    missing = {p:v for p,v in files.items() if p not in selected}
    sizes = {v[0] for v in missing.values()}
    versions = ORIGINALS.parent/"files_versions"
    if sizes and versions.is_dir() and versions.resolve()==versions:
        for candidate in versions.rglob("*"):
            if (not candidate.is_file() or candidate.stat().st_size not in sizes or
                    candidate.resolve()!=candidate or candidate.stat().st_nlink!=1):
                continue
            with candidate.open("rb") as f:
                actual = (candidate.stat().st_size,hashlib.file_digest(f,"sha1").hexdigest())
            for p,expected in missing.items():
                if actual==expected:
                    selected[p] = candidate
            if len(selected)==len(files):
                break
    print("Current matches",len(files)-len(missing),"version matches",len(selected)-len(files)+len(missing),flush=True)
    return selected


def latest(root,pattern):
    return max(p for p in root.iterdir() if re.fullmatch(pattern,p.name) and p.is_dir() and p.resolve()==p)


class Blob(ctypes.Structure):
    _fields_ = [("length",ctypes.c_uint32),("pointer",ctypes.c_void_p)]


def crypt(data,context,read=False):
    api = ctypes.windll.crypt32
    source = Blob(len(data),ctypes.cast(ctypes.c_char_p(data),ctypes.c_void_p))
    entropy = Blob(len(context),ctypes.cast(ctypes.c_char_p(context),ctypes.c_void_p))
    result = Blob()
    fn = api.CryptUnprotectData if read else api.CryptProtectData
    require(fn(ctypes.byref(source),None,ctypes.byref(entropy),None,None,1,ctypes.byref(result)),
            "Media protection failed. Use the original Windows account.")
    try:
        return ctypes.string_at(result.pointer,result.length)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.pointer))


def media_chunks(stream,files,identity,*,sources=None,shared=None):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    write = sources is not None
    context = ("HV-Photo-Media-2/"+identity).encode()
    if write:
        key = AESGCM.generate_key(bit_length=256)
        metadata = b""
        if shared:
            embedded = {i for i,path in enumerate(files) if path in sources}
            metadata = json.dumps([shared.name,sorted(embedded)]).encode()
        protected = crypt(key+metadata,context)
        stream.write(len(protected).to_bytes(4,"little"))
        stream.write(protected)
    else:
        length = int.from_bytes(stream.read(4),"little")
        require(0<length<=512*1024,"Invalid media key header")
        payload = crypt(stream.read(length),context,True)
        key = payload[:32]
        if len(payload)>32:
            name,indices = json.loads(payload[32:])
            require(re.fullmatch(r"files-\d{8}-\d{6}",name),"Invalid shared snapshot")
            shared = COPIES/name
            embedded = set(indices)
    shared_hashes = nextcloud_receipt(shared) if shared and not write else None
    cipher = AESGCM(key)
    for index,(path,(size,checksum)) in enumerate(files.items()):
        digest = hashlib.sha1()
        source = None
        linked = shared and index not in embedded
        snapshot_digest = hashlib.sha256() if linked and not write else None
        if write and linked:
            continue
        if write or linked:
            live = shared/path if linked else sources[path]
            require(live.resolve(strict=True)==live and live.is_file() and live.stat().st_size==size and
                    (linked or live.stat().st_nlink==1),"Original changed")
            source = live.open("rb")
        try:
            for offset in range(0,max(size,1),CHUNK):
                count = min(CHUNK,size-offset)
                nonce = index.to_bytes(4,"big")+offset.to_bytes(8,"big")
                if linked:
                    data = source.read(count)
                elif write:
                    data = source.read(count)
                    stream.write(cipher.encrypt(nonce,data,context))
                else:
                    try:
                        data = cipher.decrypt(nonce,stream.read(count+16),context)
                    except InvalidTag:
                        raise ValueError("Media authentication failed") from None
                require(len(data)==count,"Media length changed")
                digest.update(data)
                if snapshot_digest:
                    snapshot_digest.update(data)
                yield path,size,data
            if snapshot_digest:
                require(snapshot_digest.hexdigest().upper()==shared_hashes.get(str(path)),"Shared snapshot hash mismatch")
            require(digest.hexdigest()==checksum and (not source or not source.read(1)),"Media hash mismatch")
        finally:
            if source:
                source.close()
    require(write or not stream.read(1),"Unexpected trailing media")


def recovery_disk():
    reply = subprocess.check_output([verification.PS,"-NoProfile","-NonInteractive","-File",
                                    str(Path(__file__).with_name("Backup.ps1")),"-Targets","-PhotoRecovery"],timeout=20,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
    disks = [d for d in json.loads(reply) if Path(d["folder"])==RECOVERY and d["dockerDisk"]!=d["disk"]
             and d["dockerDisk"] is not None]
    require(len(disks)==1 and RECOVERY.resolve(strict=True)==RECOVERY,"Private recovery disk unavailable")
    return disks[0]


def storage_copy(folder):
    # Preserve sidecars and user assets. Do not copy live credentials, sessions or deployment env files.
    out = io.BytesIO()
    with tarfile.open(fileobj=out,mode="w") as tar:
        for name in ("sidecar","users"):
            tree = folder/"storage"/name
            require(tree.resolve(strict=True)==tree,"Redirected storage")
            for path in tree.rglob("*"):
                require(path.resolve(strict=True)==path,"Redirected storage entry")
                if path.is_dir():
                    continue
                require(path.is_file() and path.stat().st_nlink==1 and out.tell()+path.stat().st_size<256*1024**2,
                        "Unexpected storage layout or size")
                tar.add(path,arcname=path.relative_to(tree.parent).as_posix(),recursive=False)
    return out.getvalue()


def header(stream,parts=None):
    result = []
    for index,limit in enumerate((64,256)):
        if parts:
            data = parts[index]
            stream.write(len(data).to_bytes(4,"little"))
            length = len(data)
        else:
            length = int.from_bytes(stream.read(4),"little")
        require(0<length<=limit*1024**2,"Invalid recovery section")
        output = bytearray()
        for offset in range(0,length,CHUNK):
            context = f"HV-Photo-Header-1/{index}/{length}/{offset}".encode()
            if parts:
                raw = data[offset:offset+CHUNK]
                compressed = zlib.compress(raw)
                block = crypt(compressed if len(compressed)<len(raw) else raw,context)
                stream.write(len(block).to_bytes(4,"little"))
                stream.write(block)
            else:
                size = int.from_bytes(stream.read(4),"little")
                require(0<size<=CHUNK+4096,"Invalid encrypted header")
                block = crypt(stream.read(size),context,True)
                expected = min(CHUNK,length-offset)
                # Legacy blocks are always full length. Only shorter blocks are compressed.
                if len(block)<expected:
                    decoder = zlib.decompressobj()
                    block = decoder.decompress(block,expected+1)
                    require(decoder.eof and not decoder.unused_data,"Invalid compressed recovery block")
                require(len(block)==expected,"Invalid recovery block size")
                output.extend(block)
        if not parts:
            require(len(output)==length,"Truncated recovery section")
            result.append(bytes(output))
    return result


def identity(parts):
    return hashlib.sha256(b"".join(hashlib.sha256(data).digest() for data in parts)).hexdigest()


@contextmanager
def isolated(*options):
    cid = docker("run","-d","--pull=never","--read-only","--cpus=2","--memory=1536m",
                 "--security-opt=no-new-privileges","--tmpfs","/tmp:size=128m",*options,
                 "--entrypoint","sleep",APP_IMAGE,"1800").decode()
    try:
        yield cid
    finally:
        docker("rm","-vf",cid)


def fill_volume(cid,chunks):
    # Stream verified records to an anonymous Docker volume without extracting on the host.
    with subprocess.Popen([discovery.DOCKER,"--context","desktop-linux","exec","-i",cid,
                           "tar","-xf","-","-C","/photoprism/originals"],
                          stdin=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=subprocess.CREATE_NO_WINDOW) as upload:
        remaining = 0
        for path,size,block in chunks:
            if not remaining:
                info = tarfile.TarInfo(path.as_posix())
                info.size = remaining = size
                info.mode = 0o444
                upload.stdin.write(info.tobuf())
            upload.stdin.write(block)
            remaining -= len(block)
            if not remaining:
                upload.stdin.write(bytes(-size%512))
        upload.stdin.write(bytes(1024))
        upload.stdin.close()
        require(upload.wait(timeout=60)==0,"Docker originals import failed")


def check_originals(volume,files):
    listing = "".join(f"{checksum}  {path.as_posix()}\n" for path,(_,checksum) in files.items())
    docker("exec","-i","-w","/photoprism/originals",volume,"sha1sum","--check","--status","-",
           data=listing.encode(),timeout=180)
    if any(p.suffix.lower() in (".mov",".mp4") for p in files):
        docker("exec",volume,"sh","-c",
               "video=$(find /photoprism/originals -type f \\( -iname '*.mp4' -o -iname '*.mov' \\) -print -quit); "
               'ffmpeg -v error -nostdin -threads 1 -i "$video" -frames:v 1 -f null -')
        print("Decoded a restored video frame",flush=True)


def check_client(app,command,password,sql):
    # The CLI creates a temporary client only in the detached database.
    output = docker("exec","-i",app,"sh","-c",command.removesuffix("start")+
                    "auth add --name hv-recovery --scope photos --expires 300",data=(password+"\n").encode())
    tokens = re.findall(rb"(?<!\S)[a-zA-Z0-9_-]{48}(?!\S)",output)
    require(len(tokens)==1,"Could not issue a detached client token")
    response = docker("exec","-i",app,"curl","-fsS","--max-time","8","-K","-",
                      "http://127.0.0.1:2342/api/v1/photos?count=1",
                      data=b'header = "Authorization: Bearer '+tokens[0]+b'"\n')
    photos = json.loads(response)
    require(isinstance(photos,list) and len(photos)==1,"No restored photos returned")
    uid = photos[0].get("UID","")
    require(re.fullmatch("[a-z0-9]{16}",uid) and
            sql(f"SELECT COUNT(*) FROM photos WHERE photo_uid='{uid}'".encode())==b"1",
            "Restored client result differs from the catalog")
    print("Authenticated client matched a restored catalog entry",flush=True)


def start_app(db,sql,volume,storage):
    counts = b"SELECT (SELECT COUNT(*) FROM photos),(SELECT COUNT(*) FROM files),(SELECT COUNT(*) FROM auth_users)"
    baseline = sql(counts)
    require(all(int(n)>0 for n in baseline.split()),"Empty restored catalog")
    password = secrets.token_hex(24)
    sql(f"CREATE USER 'rehearsal'@'127.0.0.1' IDENTIFIED BY '{password}'; GRANT ALL ON photoprism.* TO 'rehearsal'@'127.0.0.1';".encode())
    with isolated("--network=container:"+db,"--volumes-from",volume+":ro",
                  "--tmpfs","/photoprism/storage:size=512m") as app:
        with tarfile.open(fileobj=io.BytesIO(storage)) as tar:
            for member in tar:
                require(member.isfile() and member.name.startswith(("users/","sidecar/")) and
                        ".." not in member.name.split("/"),"Unexpected storage entry")
        docker("exec","-i",app,"tar","-xf","-","-C","/photoprism/storage",data=storage)
        mounts = json.loads(docker("inspect",app,"--format","{{json .Mounts}}"))
        require(any(m["Destination"]=="/photoprism/originals" and not m["RW"] for m in mounts),
                "Originals volume is writable")
        command = ("read -r PHOTOPRISM_DATABASE_PASSWORD; export PHOTOPRISM_DATABASE_PASSWORD; "
                   "exec photoprism --database-driver mysql --database-server 127.0.0.1:3306 "
                   "--database-name photoprism --database-user rehearsal --read-only --disable-webdav "
                   "--disable-backups --disable-faces --disable-tls --http-host 127.0.0.1 --workers 1 start")
        if docker("exec",app,"sh","-c","test -d /photoprism/originals/Photos && echo yes || echo no")==b"yes":
            docker("exec","-i",app,"sh","-c",command.removesuffix("start")+"thumbs --originals Photos",
                   data=(password+"\n").encode(),timeout=120)
            generated = docker("exec",app,"find","/photoprism/storage/cache/thumbnails","-type","f","-print","-quit")
            require(generated,"No thumbnails generated")
            print("Generated a thumbnail from restored Photos",flush=True)
        proc = subprocess.Popen([discovery.DOCKER,"--context","desktop-linux","exec","-i",app,"sh","-c",command],
                                stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            proc.stdin.write((password+"\n").encode())
            proc.stdin.close()
            for _ in range(50):
                require(proc.poll() is None,"PhotoPrism exited before readiness")
                try:
                    status = json.loads(docker("exec",app,"curl","-fsS","--max-time","2","http://127.0.0.1:2342/api/v1/status"))
                    if status.get("status")=="operational":
                        break
                except ValueError:
                    pass
                time.sleep(1)
            else:
                raise ValueError("PhotoPrism did not become operational")
            check_client(app,command,password,sql)
            require(sql(counts)==baseline,"Restored catalog counts changed")
            print("PhotoPrism operational · photos, files, users",*baseline.decode().split(),flush=True)
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)


def restore(stream):
    started = time.monotonic()
    parts = header(stream)
    with database(parts[0]) as (db,sql):
        files = indexed(sql)
        catalog = time.monotonic()
        print("Catalog restore seconds",round(catalog-started,1),flush=True)
        with isolated("--network=none","-v","/photoprism/originals") as volume:
            fill_volume(volume,media_chunks(stream,files,identity(parts)))
            check_originals(volume,files)
            imported = time.monotonic()
            print("Restored indexed originals",len(files),"in seconds",round(imported-catalog,1),flush=True)
            start_app(db,sql,volume,parts[1])
            print("Application and client check seconds",round(time.monotonic()-imported,1),flush=True)
    print("Detached recovery seconds",round(time.monotonic()-started,1))


NIGHTLY = "nightly-auto-????????-??????*.hvmedia"


def nextcloud_receipt(folder):
    require(re.fullmatch(r"files-\d{8}-\d{6}",folder.name) and folder.parent==COPIES
            and folder.resolve(strict=True)==folder and folder.is_dir(),"Unexpected Nextcloud path")
    with open(str(folder)+":HVNextcloud","rb") as stream:
        sealed = stream.read(32*1024**2)
    hashes = json.loads(crypt(sealed,folder.name.encode(),True))
    require(isinstance(hashes,dict) and hashes,"Missing Nextcloud checksums")
    return hashes


def verified_nextcloud(folder,unmatched=None):
    hashes = nextcloud_receipt(folder)
    items = list(folder.rglob("*"))
    require(all(p.resolve(strict=True)==p and not p.is_junction() and not p.is_symlink() for p in items),
            "Redirected Nextcloud entry")
    files = {str(p.relative_to(folder)):p for p in items if p.is_file()}
    require(files.keys()==hashes.keys(),"Nextcloud file list changed")
    for name,path in files.items():
        relative = PureWindowsPath(name)
        expected = unmatched.get(relative) if unmatched is not None else None
        catalog = hashlib.sha1() if expected else None
        checksum = hashlib.sha256()
        with path.open("rb") as stream:
            while block:=stream.read(CHUNK):
                checksum.update(block)
                if catalog:
                    catalog.update(block)
        require(checksum.hexdigest().upper()==hashes[name],"Nextcloud file changed")
        if expected and expected==(path.stat().st_size,catalog.hexdigest()):
            del unmatched[relative]
    return files,items


def retire_nextcloud(folder):
    files,items = verified_nextcloud(folder)
    for path in files.values():
        path.unlink()
    for directory in sorted((p for p in items if p.is_dir()),reverse=True):
        directory.rmdir()
    folder.rmdir()


def nightly_receipt(path,disk):
    info = path.stat()
    require(path.resolve(strict=True)==path and path.is_file() and info.st_nlink==1,"Invalid nightly archive")
    return json.dumps([disk,path.name,info.st_ino,info.st_size]).encode()


def check_nightly(path,disk):
    expected = nightly_receipt(path,disk)
    with open(str(path)+":HVReceipt","rb") as stream:
        receipt = stream.read(4097)
    require(len(receipt)<=4096 and crypt(receipt,b"HVNightly1",True)==expected,"Unrecognized nightly archive")


def publish_nightly(path,target,disk,keep):
    copies = sorted(RECOVERY.glob(NIGHTLY))
    require(len(copies)<=keep and all(p.stem<target.stem for p in copies),"Review existing nightly copies")
    for old in copies:
        check_nightly(old,disk)
    path.rename(target)
    with open(str(target)+":HVReceipt","xb") as stream:
        stream.write(crypt(nightly_receipt(target,disk),b"HVNightly1"))
        stream.flush()
        os.fsync(stream.fileno())
    check_nightly(target,disk)
    if len(copies)==keep:
        require(recovery_disk()["id"]==disk,"Recovery disk changed")
        check_nightly(copies[0],disk)
        copies[0].unlink()
    for prior in COPIES.glob("files-????????-??????"):
        if prior.name<target.stem.split("--")[-1]:
            retire_nextcloud(prior)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rehearse",action="store_true",help="Create, decrypt and discard a temporary protected copy")
    parser.add_argument("--retain",action="store_true",help="Review permanent retention of a verified copy")
    parser.add_argument("--restore",help="Rehearse from a retained auto-YYYYMMDD-HHMMSS.hvmedia file")
    parser.add_argument("--application",action="store_true",help="Start an isolated PhotoPrism from the new set")
    parser.add_argument("--nightly",metavar="DISK_ID",help="Keep the latest verified nightly archive")
    args = parser.parse_args()
    started = time.monotonic()
    if args.nightly is not None:
        require(not (args.application or args.retain or args.rehearse or args.restore) and
                args.nightly==recovery_disk()["id"],"Unexpected nightly job or recovery disk")
    if args.restore:
        require(not (args.application or args.retain or args.rehearse) and
                re.fullmatch(r"(?:nightly-)?auto-\d{8}-\d{6}(?:--files-\d{8}-\d{6})?\.hvmedia",args.restore),"Choose a retained recovery filename")
        path = RECOVERY/args.restore
        require(path.resolve(strict=True)==path and path.stat().st_nlink==1,"Invalid recovery file")
        with path.open("rb") as stream:
            restore(stream)
        return
    folder = latest(discovery.PHOTO_EXTERNAL,r"auto-\d{8}-\d{6}")
    copy = latest(COPIES,r"files-\d{8}-\d{6}")
    if args.nightly:
        target = RECOVERY/("nightly-"+folder.name+"--"+copy.name+".hvmedia")
        require(0<=time.time()-time.mktime(time.strptime(copy.name,"files-%Y%m%d-%H%M%S"))<86400,
                "No recent Nextcloud snapshot")
        age = time.time()-time.mktime(time.strptime(folder.name,"auto-%Y%m%d-%H%M%S"))
        require(0<=age<24*3600,"No recent PhotoPrism snapshot")
    data = dump(folder)
    with database(data) as (_,sql):
        files = indexed(sql)
    if args.nightly and target.exists():
        check_nightly(target,args.nightly)
        with target.open("rb") as stream:
            parts = header(stream)
            require(parts[0]==data,"Snapshot SQL changed")
            for _ in media_chunks(stream,files,identity(parts)):
                pass
        print("Existing nightly snapshot verified")
        return
    missing = files.copy()
    verified_nextcloud(copy,missing)
    sources = matching_sources(missing if args.nightly else files)
    print(json.dumps(dict(snapshot=folder.name,originalsSnapshot=copy.name,indexed=len(files),
        backupMatches=len(files)-len(missing),embedded=len(sources))),flush=True)
    if args.rehearse or args.retain or args.application or args.nightly:
        require(len(sources)==(len(missing) if args.nightly else len(files)),"Some indexed content cannot be located")
        parts = [data,storage_copy(folder)]
        binding = identity(parts)
        disk = recovery_disk()
        require(disk["free"]>sum(files[p][0] for p in sources)+2*1024**3,"Insufficient backup space")
        with tempfile.TemporaryDirectory(dir=RECOVERY) as temp:
            path = Path(temp)/"media.hvmedia"
            with path.open("xb") as stream:
                header(stream,parts)
                for _ in media_chunks(stream,files,binding,sources=sources,shared=copy if args.nightly else None):
                    pass
                stream.flush()
                os.fsync(stream.fileno())
            print("Encrypted set staged. Reading from the separate disk.",flush=True)
            verified = path.stat()
            with path.open("rb") as stream:
                if args.application:
                    restore(stream)
                else:
                    require(identity(header(stream))==binding,"Header verification failed")
                    for _ in media_chunks(stream,files,binding):
                        pass
                print("Verified encrypted recovery bytes",stream.tell(),flush=True)
            if args.nightly:
                current = path.stat()
                require(recovery_disk()["id"]==args.nightly and current.st_ino==verified.st_ino and
                        current.st_nlink==1 and current.st_size==verified.st_size and
                        current.st_mtime_ns==verified.st_mtime_ns and path.resolve()==path,"Staged archive changed")
                publish_nightly(path,target,args.nightly,1)
                print("Nightly verification and rotation seconds",round(time.monotonic()-started,1))
            if args.retain:
                target = RECOVERY/(folder.name+".hvmedia")
                require(not target.exists(),"A recovery set already exists")
                plan = dict(target=str(target),disk=disk["id"],files=len(files),binding=binding,
                            bytes=path.stat().st_size,expires=int(time.time())+300)
                fp = settings.sign(plan)
                print(json.dumps(plan),fp,flush=True)
                if input("Enter the fingerprint to keep this copy, or press Enter to discard: ").strip()==fp:
                    require(recovery_disk()["id"]==disk["id"] and time.time()<plan["expires"],"Disk changed or plan expired")
                    current = path.stat()
                    require(current.st_ino==verified.st_ino and current.st_nlink==1 and
                            current.st_size==verified.st_size and current.st_mtime_ns==verified.st_mtime_ns and
                            path.resolve()==path,"Staged recovery set changed")
                    path.rename(target)
                    print("Saved verified copy",target)


if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError,subprocess.SubprocessError,tarfile.TarError) as error:
        sys.exit(str(error) if type(error) is ValueError else "Recovery check failed: "+type(error).__name__)
