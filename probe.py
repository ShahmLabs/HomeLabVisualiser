"""CPU accounting for collector threads and their direct Windows child processes."""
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
