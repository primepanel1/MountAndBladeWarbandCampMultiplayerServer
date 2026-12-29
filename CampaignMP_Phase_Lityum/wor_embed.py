#!/usr/bin/env python3
"""Shared flag: run under Console Hub without extra CMD/Python windows."""
from __future__ import annotations

import os
import subprocess
import sys


def embedded() -> bool:
    return os.environ.get("WOR_EMBEDDED", "").strip() in ("1", "true", "yes", "on")


def popen_flags_no_window() -> int:
    if sys.platform != "win32":
        return 0
    # Hide console for child exes (dedicated servers) when embedded in the hub.
    return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def startupinfo_hidden():
    if sys.platform != "win32" or not embedded():
        return None
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = 0  # SW_HIDE
    return info


def quiet() -> bool:
    """The launcher was started from the shortcut: helpers get no windows."""
    return os.environ.get("WOR_QUIET", "") == "1"


_JOB = None


def children_die_with_me() -> str:
    """Put this process in a Windows job that kills every process in it when the
    last handle closes, i.e. when it dies in any way. Everything it starts
    afterwards (controller, world host, games, sidecars) is in it.
    12.12.2026: closing the console windows killed the hubs hard and left the
    controller, the world host supervisor and three link sidecars running;
    the next start fought them for the port and its place."""
    global _JOB
    try:
        import ctypes
        from ctypes import wintypes

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps",
                                                        "ReadBytes", "WriteBytes", "OtherBytes")]

        class EXTENDED(ctypes.Structure):
            _fields_ = [("Basic", BASIC), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        job = k32.CreateJobObjectW(None, None)
        info = EXTENDED()
        info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = k32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info))
        ok = ok and k32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(k32.GetCurrentProcess()))
        if ok:
            _JOB = job  # never closed: the handle goes when this process does
            return "children die with this process (job object)"
        else:
            return "job object failed: error %s" % ctypes.get_last_error()
    except Exception as exc:  # noqa: BLE001
        return "job object failed: %s" % exc
