"""Opt-in PhotoPrism recovery check. All SQL runs in a disposable offline container."""
from contextlib import contextmanager
import argparse
import ctypes
import hashlib
import tempfile
import io
import tarfile
import settings
import json
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import time

import discovery
import verification

RECOVERY = Path('F:/HomelabVisualizer-Recovery')
CHUNK = 4*1024**2

DB_IMAGE = "sha256:f4054da26e3a9dd6c8b5cc97363e544408b15c0fb369d7359c25dc04826eb6e1"
ORIGINALS = Path("D:/Nextcloud/Data/Shahm/files")
COPIES = Path("F:/Backups/Nextcloud-Originals")


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def docker(*args,data=None,timeout=90):
    run = subprocess.run([discovery.DOCKER,"--context","desktop-linux",*args],input=data,
                         capture_output=True,timeout=timeout)
    require(not run.returncode,"Docker "+args[0]+" failed")
    return run.stdout.strip()


def dump(folder):
    require(discovery.photo_policy()[1],"Backup disk identity changed")
    dumps = []
    for root in (discovery.PHOTO_EXTERNAL,discovery.PHOTO_LOCAL):
        path,identity = discovery.photo_sql(root/folder.name)
        dumps.append(verification.photo_dump_digest(root,folder.name,identity))
    require(dumps[0]==dumps[1],"SQL pair differs")
    data = (folder/"database/photoprism.sql").read_bytes()
    require(hashlib.sha256(data).digest()==dumps[0],"SQL changed")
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
        yield cid,sql
    finally:
        docker("rm","-vf",cid)


def indexed(sql):
    rows = sql(b"""SELECT HEX(file_name),file_size,HEX(file_hash) FROM files
          WHERE file_primary=1 AND file_missing=0 AND file_root='/' AND deleted_at IS NULL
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


def media_chunks(stream,files,identity,*,write=False):
    for index,(path,(size,checksum)) in enumerate(files.items()):
        digest = hashlib.sha1()
        source = None
        if write:
            live = ORIGINALS/path
            require(live.resolve(strict=True)==live and live.is_file() and live.stat().st_nlink==1,"Original changed")
            source = live.open("rb")
        try:
            for offset in range(0,max(size,1),CHUNK):
                count = min(CHUNK,size-offset)
                context = f"HV-Photo-1/{identity}/{index}/{offset}".encode()
                if write:
                    data = source.read(count)
                    sealed = crypt(data,context)
                    stream.write(len(sealed).to_bytes(4,"little"))
                    stream.write(sealed)
                else:
                    length = int.from_bytes(stream.read(4),"little")
                    require(0<length<=CHUNK+4096,"Invalid media record")
                    data = crypt(stream.read(length),context,True)
                require(len(data)==count,"Media length changed")
                digest.update(data)
                yield path,size,data
            require(digest.hexdigest()==checksum and (not source or not source.read(1)),"Media hash mismatch")
        finally:
            if source:
                source.close()
    require(write or not stream.read(1),"Unexpected trailing media")


def recovery_disk():
    reply = subprocess.check_output([verification.PS,"-NoProfile","-NonInteractive","-File",
                                    str(Path(__file__).with_name("Backup.ps1")),"-Targets"],timeout=20)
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
                block = crypt(data[offset:offset+CHUNK],context)
                stream.write(len(block).to_bytes(4,"little"))
                stream.write(block)
            else:
                size = int.from_bytes(stream.read(4),"little")
                require(0<size<=CHUNK+4096,"Invalid encrypted header")
                output.extend(crypt(stream.read(size),context,True))
        if not parts:
            require(len(output)==length,"Truncated recovery section")
            result.append(bytes(output))
    return result


def identity(parts):
    return hashlib.sha256(b"".join(hashlib.sha256(data).digest() for data in parts)).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rehearse",action="store_true",help="Create, decrypt and discard a temporary protected copy")
    parser.add_argument("--retain",action="store_true",help="Review permanent retention of a verified copy")
    args = parser.parse_args()
    folder = latest(discovery.PHOTO_EXTERNAL,r"auto-\d{8}-\d{6}")
    copy = latest(COPIES,r"photos-\d{8}-\d{6}")
    data = dump(folder)
    with database(data) as (_,sql):
        files = indexed(sql)
    scoped = {p:v for p,v in files.items() if p.parts[0].casefold()=="photos"}
    print(json.dumps(dict(snapshot=folder.name,originalsSnapshot=copy.name,indexed=len(files),
        bytes=sum(v[0] for v in files.values()),outsidePhotos=len(files)-len(scoped),
        backupMatches=sum(matches(copy/p.relative_to("Photos"),v) for p,v in scoped.items()),
        sourceMatches=sum(matches(ORIGINALS/p,v) for p,v in files.items()))),flush=True)
    if args.rehearse or args.retain:
        parts = [data,storage_copy(folder)]
        binding = identity(parts)
        disk = recovery_disk()
        require(disk["free"]>sum(v[0] for v in files.values())+2*1024**3,"Insufficient backup space")
        with tempfile.TemporaryDirectory(dir=RECOVERY) as temp:
            path = Path(temp)/"media.hvmedia"
            with path.open("xb") as stream:
                header(stream,parts)
                for _ in media_chunks(stream,files,binding,write=True):
                    pass
                stream.flush()
                os.fsync(stream.fileno())
            with path.open("rb") as stream:
                require(identity(header(stream))==binding,"Header verification failed")
                for _ in media_chunks(stream,files,binding):
                    pass
                print("Verified encrypted recovery bytes",stream.tell(),flush=True)
            if args.retain:
                target = RECOVERY/(folder.name+".hvmedia")
                require(not target.exists(),"A recovery set already exists")
                plan = dict(target=str(target),disk=disk["id"],files=len(files),binding=binding,
                            bytes=path.stat().st_size,expires=int(time.time())+300)
                fp = settings.sign(plan)
                print(json.dumps(plan),fp,flush=True)
                if input("Enter the fingerprint to keep this copy, or press Enter to discard: ").strip()==fp:
                    require(recovery_disk()["id"]==disk["id"] and time.time()<plan["expires"],"Disk changed or plan expired")
                    path.rename(target)
                    print("Saved verified copy",target)


if __name__=="__main__":
    main()
