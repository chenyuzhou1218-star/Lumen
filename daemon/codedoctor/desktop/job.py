"""The programs Lumen starts for its right side (CodeCut, Code3D, CodePDF ... and what they start, such as Blender) end
with Lumen, even when Lumen does not get to close them itself - a crash, 结束任务 in Task Manager. A Windows job object
with "kill on close" does it: Windows closes the job's handle when Lumen's process ends, and every program in it goes.

Found 2026-11-14: a dozen tool editors from earlier Lumen runs were still running, holding memory, until x264 in the next
run could not get any.

Linux and macOS have no such job for an ordinary program. There a few lines of shell wait beside Lumen, holding the other end of a
pipe: however Lumen ends, the pipe closes, and they end the programs they were told of (each one leads a process group of
its own, so what it started goes with it).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys

_job = None
LINUX = sys.platform.startswith("linux")
MAC = sys.platform == "darwin"
_watch: subprocess.Popen | None = None
_told: list[str] = []  # "pid:start time": the start time tells a program from a later one with the same number
# at the end of the pipe: TERM to every group that is still ours, two seconds, then KILL to what is left
_STARTED = "$(LC_ALL=C /bin/ps -o lstart= -p ${1%%:*} | tr -cd 0-9A-Za-z)" if MAC else "$(sed 's/.*) //' \"/proc/${1%%:*}/stat\" 2>/dev/null | cut -d' ' -f20)"
_WATCH = r"""
all=""
while read -r one; do all="$all $one"; done
ours() { now=@started@; [ -z "$now" ] || [ "$now" = "${1#*:}" ]; }
left=""
for one in $all; do ours "$one" && kill -TERM "-${one%%:*}" 2>/dev/null && left="$left $one"; done
[ -z "$left" ] || sleep 2
for one in $left; do ours "$one" && kill -KILL "-${one%%:*}" 2>/dev/null; done
""".replace("@started@", _STARTED)


def _start_time(pid: int) -> str:
    if MAC:
        try:
            said = subprocess.run(["/bin/ps", "-o", "lstart=", "-p", str(int(pid))], capture_output=True, text=True, timeout=10, env={"LC_ALL": "C"}).stdout
        except (OSError, subprocess.SubprocessError):
            return ""
        return "".join(c for c in said if c.isascii() and c.isalnum())
    try:
        with open(f"/proc/{int(pid)}/stat", encoding="utf-8", errors="replace") as f:
            return f.read().rpartition(")")[2].split()[19]
    except (OSError, IndexError):
        return ""


def _tell_watch(pid: int) -> bool:
    """Linux, macOS: this program (and its group) ends with Lumen."""
    global _watch
    start = _start_time(pid)
    if not start:
        return False
    try:
        if os.getpgid(pid) != pid:  # not the head of its own group: Lumen's own group must not be ended for it
            return False
        one = f"{pid}:{start}"
        lines = [one]
        if _watch is None or _watch.poll() is not None:
            _watch = subprocess.Popen(["/bin/sh", "-c", _WATCH, "lumen-watch"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, start_new_session=True, cwd="/")
            lines = [*_told, one]
        _watch.stdin.write("".join(f"{x}\n" for x in lines).encode("ascii"))
        _watch.stdin.flush()
    except OSError:
        return False
    _told.append(one)
    return True


def end(proc) -> None:
    """End a program Lumen started, with what it started itself where it leads its own group (Linux, macOS)."""
    if proc.poll() is not None:
        return
    try:
        if os.name != "nt" and os.getpgid(proc.pid) == proc.pid:
            os.killpg(proc.pid, signal.SIGTERM)
        else:
            proc.terminate()
    except OSError:
        pass


def _the_job():
    global _job
    if _job is not None or os.name != "nt":
        return _job
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class EXTENDED(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    handle = k32.CreateJobObjectW(None, None)
    if not handle:
        return None
    info = EXTENDED()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):  # 9: extended limit information
        k32.CloseHandle(handle)
        return None
    _job = (k32, handle)  # the handle stays open for as long as Lumen runs, on purpose
    return _job


def adopt(proc) -> bool:
    """Put a started subprocess.Popen into Lumen's job; False where Windows refused."""
    if LINUX or MAC:
        return _tell_watch(proc.pid)
    job = _the_job()
    if job is None:
        return False
    k32, handle = job
    try:
        return bool(k32.AssignProcessToJobObject(handle, int(proc._handle)))
    except (AttributeError, OSError):
        return False


def adopt_pid(pid: int) -> bool:
    """The same for a process known by its id (asyncio's subprocesses do not show their handle): the AI engines
    (codedoctor/engines.py start). What they start - Claude Code's MCP bridge, Codex's own codex.exe - joins with them.

    Found 2026-11-16: a Lumen ended from outside left its Claude Code processes and their bridges running."""
    if (LINUX or MAC) and pid:
        return _tell_watch(pid)
    job = _the_job()
    if job is None or not pid:
        return False
    import ctypes
    from ctypes import wintypes

    k32, handle = job
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    proc = k32.OpenProcess(0x0100 | 0x0001, False, int(pid))  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
    if not proc:
        return False
    try:
        return bool(k32.AssignProcessToJobObject(handle, proc))
    finally:
        k32.CloseHandle(proc)
