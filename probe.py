"""Summary: CPU accounting for collector threads and their direct Windows child processes.
Description: Measure collector activity and report Docker resource counters when run as a script.
Name: probe.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Application
Trigger: Collector subprocess
Parameters: Container IDs on stdin. No command-line options.
Dependencies: Windows, Python and Docker engine access
Permissions: Collector user
Inputs: Container identifiers and process counters
Outputs: JSON counter records
Logging: Standard output for observations
ExitCodes: Unavailable containers are skipped. Unhandled failures exit nonzero.
SideEffects: Queries local process and Docker statistics
Recovery: Retry once the requested containers are running
Example: Pipe container IDs to python probe.py
"""
import ctypes
import os
import subprocess
import threading
import time


usage = threading.local()


class StartupInfo(ctypes.Structure):
    _fields_ = [("size",ctypes.c_uint32),("reserved",ctypes.c_void_p),("desktop",ctypes.c_void_p),
                ("title",ctypes.c_wchar_p),("window",ctypes.c_uint32*7),("flags",ctypes.c_uint32),
                ("show",ctypes.c_uint16),("reservedSize",ctypes.c_uint16),("reservedData",ctypes.c_void_p),
                ("handles",ctypes.c_void_p*3)]


def launch_link():
    info = StartupInfo()
    ctypes.windll.kernel32.GetStartupInfoW(ctypes.byref(info))
    # STARTF_TITLEISLINKNAME distinguishes a shell shortcut from an arbitrary window title.
    return info.title if info.flags & 0x800 else None


def shell_folder(identifier):
    path = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None,identifier,None,0,path)!=0 or not path.value:
        raise OSError("Windows folder unavailable")
    return path.value


class ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [("size",ctypes.c_uint32),("faults",ctypes.c_uint32),
                ("peak",ctypes.c_size_t),("working",ctypes.c_size_t),("quotas",ctypes.c_size_t*6)]


class CollectorMeter:
    """Measure one full scan interval, including any intervening Docker refreshes."""
    def __init__(self):
        self.previous = None
        self.children = []

    def sample(self, poll):
        now, cpu = time.monotonic(), time.process_time()
        cores = os.cpu_count()
        percent = None
        if self.previous and cores and None not in self.children:
            elapsed = now-self.previous[0]
            if 0 < elapsed <= 2*poll+30:
                seconds = cpu-self.previous[1]+sum(self.children)/1e9
                percent = round(100*seconds/(elapsed*cores),4)
        self.previous = now,cpu
        self.children.clear()
        memory = ProcessMemoryCounters()
        memory.size = ctypes.sizeof(memory)
        mib = None
        if ctypes.windll.kernel32.K32GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(memory),memory.size):
            mib = round(memory.working/1048576,2)
        return percent,mib


def observe(source, probe, submitted, graph, meter=None):
    start = time.monotonic()
    cpu = time.thread_time_ns()
    usage.children = 0
    try:
        result = graph(source, probe())
        result["waitMs"] = round((start - submitted) * 1000)
        result["durationMs"] = round((time.monotonic() - start) * 1000)
        if usage.children is not None:
            result["cpuMs"] = round((time.thread_time_ns()-cpu + usage.children)/1_000_000)
        return result
    finally:
        if meter is not None:
            meter.children.append(usage.children)
        del usage.children


def run(*args, input_text=None, timeout=20, encoding="utf8"):
    with subprocess.Popen(args, stdin=subprocess.PIPE if input_text is not None else None,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding=encoding,
                          creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) as child:
        try:
            output, _ = child.communicate(input_text, timeout=timeout)
        except subprocess.TimeoutExpired:
            usage.children = None
            child.kill()
            child.communicate()
            raise
        except (OSError,UnicodeError):
            usage.children = None
            raise
        if getattr(usage,"children",None) is not None:
            # CPython keeps the process handle open until Popen is released, including after exit.
            handle = getattr(child,"_handle",None)
            created,ended,kernel,user = (ctypes.c_uint64() for _ in range(4))
            if handle and ctypes.windll.kernel32.GetProcessTimes(ctypes.c_void_p(int(handle)),
                    ctypes.byref(created),ctypes.byref(ended),ctypes.byref(kernel),ctypes.byref(user)):
                usage.children += 100*(kernel.value+user.value)
            else:
                usage.children = None
        if child.returncode:
            raise subprocess.CalledProcessError(child.returncode,args)
        return output


def docker_counters():
    """Read exact totals. The caller limits this entire optional pass to a few seconds."""
    import http.client
    import json
    import re
    import sys

    class PipeReader:
        def makefile(self, mode):
            return pipe

    fields = ("rx_bytes","tx_bytes","rx_packets","tx_packets","rx_dropped","tx_dropped","rx_errors","tx_errors")
    for cid in sys.stdin.read(65536).split():
        if not re.fullmatch("[0-9a-f]{64}",cid):
            continue
        try:
            with open(r"\\.\pipe\dockerDesktopLinuxEngine","r+b",buffering=0) as pipe:
                pipe.write((f"GET /v1.47/containers/{cid}/stats?stream=false&one-shot=true HTTP/1.1\r\n"
                            "Host: localhost\r\nConnection: close\r\n\r\n").encode("ascii"))
                response = http.client.HTTPResponse(PipeReader())
                response.begin()
                if response.status!=200:
                    continue
                data = json.loads(response.read(524288))
            if data.get("id")!=cid:
                continue
            counters = dict(read=data["read"],net={},block={})
            for device,metrics in (data.get("networks") or {}).items():
                values = [metrics.get(k) for k in fields]
                if all(type(v) is int and v>=0 for v in values):
                    counters["net"][device] = values
            for item in data.get("blkio_stats",{}).get("io_service_bytes_recursive") or []:
                operation = item["op"].lower()
                if operation in ("read","write") and type(item["value"]) is int and item["value"]>=0:
                    device = f"{item['major']}:{item['minor']}"
                    counters["block"].setdefault(device,{})[operation] = item["value"]
            print(json.dumps([cid,counters]))
        except (OSError,http.client.HTTPException,ValueError,KeyError,TypeError):
            continue


if __name__=="__main__":
    docker_counters()
