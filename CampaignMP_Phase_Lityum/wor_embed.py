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
