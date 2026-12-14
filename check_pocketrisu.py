"""Runs only in the disposable Linux checker, with the source mounted read-only."""
import hashlib
import json
import os
from pathlib import Path
import signal
import sqlite3
import stat


def inventory(copy=False):
    entries = {}
    total = 0
    for root,dirs,files,fd in os.fwalk("/app/save",onerror=fail):
        base = Path(root).relative_to("/app/save")
        if len(base.parts)>16 or len(entries)+len(files)+len(dirs)>4096:
            raise ValueError
        for name in dirs+files:
            path = base/name
            info = os.stat(name,dir_fd=fd,follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                if copy:
                    path.mkdir()
                entries[path] = None
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
                raise ValueError
            total += info.st_size
            if total>192*1024**2:
                raise ValueError
            with os.fdopen(os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd),"rb") as source:
                data = source.read(info.st_size+1)
            if len(data)!=info.st_size:
                raise ValueError
            if copy:
                with path.open("xb") as dest:
                    dest.write(data)
            entries[path] = hashlib.sha256(data).digest()
            del data
    return entries,total


def fail(error):
    raise error


def check():
    signal.alarm(40)
    if not os.statvfs("/app/save").f_flag & os.ST_RDONLY or not any(
            line.split()[1:3]==["/work","tmpfs"] for line in Path("/proc/mounts").read_text().splitlines()):
        raise ValueError
    os.chdir("/work")
    entries,size = inventory(True)
    databases = []
    for path,digest in entries.items():
        if digest is None:
            continue
        with path.open("rb") as f:
            if f.read(16)==b"SQLite format 3\0":
                databases.append(path)
            f.seek(0)
            if hashlib.file_digest(f,"sha256").digest()!=digest:
                raise ValueError
    if len(databases)!=4 or inventory()!=(entries,size):
        return "Unverified"
    for path in databases:
        # SQLite rebuilds the transient shared-memory index from the copied WAL.
        path.with_name(path.name+"-shm").unlink(missing_ok=True)
        db = sqlite3.connect(path.absolute().as_uri()+"?mode=rw",uri=True,timeout=1)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            if db.execute("PRAGMA quick_check(1)").fetchall()!=[("ok",)]:
                return "Database check failed"
        finally:
            db.close()
    manifest = hashlib.sha256()
    for name,digest in sorted((bytes(path),digest) for path,digest in entries.items()):
        manifest.update(name+b"\0"+(digest or b""))
    return dict(files=sum(v is not None for v in entries.values()),bytes=size,databases=len(databases),
                manifest=manifest.hexdigest())


if __name__=="__main__":
    try:
        print(json.dumps(check()))
    except Exception:
        print(json.dumps("Unverified"))
