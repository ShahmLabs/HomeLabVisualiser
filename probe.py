"""CPU accounting for collector threads and their direct Windows child processes."""
import ctypes
import subprocess
import threading
import time


usage = threading.local()


def observe(source, probe, submitted, graph):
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
        del usage.children


def run(*args, input_text=None, timeout=20, encoding="utf8"):
    with subprocess.Popen(args, stdin=subprocess.PIPE if input_text is not None else None,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding=encoding,
                          creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) as child:
        try:
            output, _ = child.communicate(input_text, timeout=timeout)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise
        if child.returncode:
            raise subprocess.CalledProcessError(child.returncode,args)
        if getattr(usage,"children",None) is not None:
            # CPython keeps the process handle open until Popen is released, including after exit.
            handle = getattr(child,"_handle",None)
            created,ended,kernel,user = (ctypes.c_uint64() for _ in range(4))
            if handle and ctypes.windll.kernel32.GetProcessTimes(ctypes.c_void_p(int(handle)),
                    ctypes.byref(created),ctypes.byref(ended),ctypes.byref(kernel),ctypes.byref(user)):
                usage.children += 100*(kernel.value+user.value)
            else:
                usage.children = None
        return output
