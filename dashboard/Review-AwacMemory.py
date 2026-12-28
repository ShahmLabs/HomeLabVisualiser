"""Summary: Prepare or apply the reviewed AWAC R11.4 startup memory fix. No process control.
Description: Review the AWAC startup memory change and apply only its approved revision.
Name: Review-AwacMemory.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Parameters: --approve accepts a preview digest. Default is review.
Dependencies: Python on Windows and local AWAC deployment
Permissions: Operator with read access and elevated rights for approved changes
Inputs: Startup launcher and candidate content
Outputs: Review evidence or deployment result
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Approved execution changes AWAC deployment files
Recovery: Restore the previous reviewed deployment and verify service health
Example: python Review-AwacMemory.py
"""
import argparse
import hashlib
import ctypes
from pathlib import Path
import tempfile


def replace_launcher(data):
    with tempfile.NamedTemporaryFile(dir=ROOT,delete=False) as tmp:
        tmp.write(data)
    try:
        if not ctypes.windll.kernel32.ReplaceFileW(str(LAUNCHER),tmp.name,None,0,None,None):
            raise ctypes.WinError()
    finally:
        Path(tmp.name).unlink(missing_ok=True)

ROOT = Path(r"C:\Program Files\AWAC")
HOST = ROOT/"state/production_host_acceptance.py"
LAUNCHER = ROOT/"Start-AWACController.ps1"
NEW_HOST = HOST.with_name("production_host_memory.py")
OLD_HOST = "480A05B30577E0A997C64444E9E5376D890E11BF631586B3364A1ADBABEDF4BD"
OLD_LAUNCHER = "4D5FCD1835AE305E1CA0C1F48977FA4A75C0B49373DB76BB461F136EFB87BB81"

HELPERS = '''
def resume_with_memory_guard(native, bridge, recovery, initial):
    try:
        if initial and native.rp_ram_probe() < 2048:
            raise RuntimeError('Available physical RAM below 2 GiB')
        native.resume()
        recovery.memory_wait = False
        return True
    except RuntimeError as exc:
        if (str(exc) != 'Available physical RAM below 2 GiB' or getattr(exc,'__notes__',None)
                or not (initial or recovery.active)):
            raise
        # Verify both gateways are drained before publishing a paused controller.
        native.pause(45, 'low physical RAM')
        for client in (bridge.client, native.renewal.client):
            if client.command('status') != {'admitting':False,'active':0,'drained':True}:
                raise RuntimeError('Low-memory drain not verified') from exc
        bridge.ready = False
        retrying = recovery.active
        recovery.memory_wait = True
        recovery.memory_stable = False
        recovery.begin('Inference paused: low physical RAM')
        if retrying:
            raise RetryLater('Waiting for physical RAM') from exc
        return False


def waiting_for_ram(native, recovery):
    if not recovery.memory_wait or not recovery.due():
        return False
    enough = native.rp_ram_probe() >= 8192
    if enough and recovery.memory_stable:
        return False
    recovery.memory_stable = enough
    recovery.next = recovery.clock() + 15
    return True


'''

def digest(data):
    return hashlib.sha256(data).hexdigest().upper()


def candidate(original, launcher):
    if (digest(original),digest(launcher)) != (OLD_HOST,OLD_LAUNCHER):
        raise ValueError("AWAC version changed")
    src = original.decode()
    for old,new in (
        ("def main(root, *, native_factory=",HELPERS+"def main(root, *, native_factory="),
        ("        admission_lock=threading.RLock()", "        recovery.memory_wait=False\n        admission_lock=threading.RLock()"),
        ("                                native.resume()", """                                if not resume_with_memory_guard(native, bridge, recovery, runtime is None):
                                    return"""),
        ("            renewal_fault=b.r.fault", """            if waiting_for_ram(native, recovery):
                continue
            renewal_fault=b.r.fault"""),
        ("        result['Backend version']='R11'", """        if self.recovery is not None and self.recovery.memory_wait:
            result['Controller health']='Low memory - inference paused until 8 GiB available'
        result['Backend version']='R11'""")):
        if src.count(old)!=1:
            raise ValueError("Unrecognized AWAC code")
        src=src.replace(old,new)
    compile(src,str(HOST),"exec")
    host=src.encode()
    if launcher.count(OLD_HOST.encode())!=2:
        raise ValueError("Unexpected launcher pins")
    launcher = launcher.replace(HOST.name.encode(),NEW_HOST.name.encode())
    if launcher.count(NEW_HOST.name.encode())!=2:
        raise ValueError("Unexpected overlay references")
    return host, launcher.replace(OLD_HOST.encode(),digest(host).encode())


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--approve")
    args=parser.parse_args()
    paths=(HOST,LAUNCHER)
    for p in (*paths,NEW_HOST,ROOT,HOST.parent):
        if p.is_symlink() or p.is_junction():
            raise ValueError("Redirected path")
    original=tuple(p.read_bytes() for p in paths)
    updated=candidate(*original)
    proof=digest(Path(__file__).read_bytes()+b''.join(original+updated))
    print("Host and launcher:",*(digest(b) for b in updated))
    print("Plan:",proof)
    if args.approve is None:
        return
    if args.approve!=proof:
        raise ValueError("Plan mismatch")
    # The running controller keeps its original overlay until a normal start.
    if not NEW_HOST.exists():
        with NEW_HOST.open("xb") as output:
            output.write(updated[0])
    if NEW_HOST.read_bytes()!=updated[0] or LAUNCHER.read_bytes()!=original[1]:
        raise ValueError("Deployment drift")
    replace_launcher(updated[1])
    if LAUNCHER.read_bytes()!=updated[1] or NEW_HOST.read_bytes()!=updated[0]:
        replace_launcher(original[1])
        raise ValueError("Verification failed")
    print("Verified for next AWAC start")


if __name__=="__main__":
    main()
