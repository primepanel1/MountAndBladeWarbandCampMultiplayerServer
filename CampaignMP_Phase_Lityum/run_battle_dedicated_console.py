#!/usr/bin/env python3
"""LitdumBattle dedicated window: game server + live [battle] logs in one console."""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P8 = WARBAND / "CampaignMP_Phase8"
RT = P8 / "runtime"
MOD = RT / "Modules" / "LitdumBattle"
POC = MOD / "lua" / "poc_status.txt"
RESULT = MOD / "lua" / "battle_result.txt"
BLOG = LIT / "litdum_battle.log"
CONSOLE_PID = LIT / "battle_console.pid"

if str(LIT) not in sys.path:
    sys.path.insert(0, str(LIT))
if str(WARBAND / "CampaignMP_Phase7") not in sys.path:
    sys.path.insert(0, str(WARBAND / "CampaignMP_Phase7"))

from start_litdum_battle import CONFIG_NAME, MODULE_NAME, PORT, port_listening  # noqa: E402


def emit(line: str) -> None:
    print("[battle] " + line, flush=True)
    try:
        with BLOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + line + "\n")
    except OSError:
        pass


def tail_battle_logs(stop: threading.Event) -> None:
    poc_pos = 0
    result_sig = ""
    while not stop.is_set():
        if POC.is_file():
            try:
                text = POC.read_text(encoding="utf-8", errors="replace")
                if len(text) > poc_pos:
                    for line in text[poc_pos:].splitlines():
                        line = line.strip()
                        if line and line != "reset":
                            emit(line)
                    poc_pos = len(text)
            except OSError:
                pass
        elif poc_pos:
            poc_pos = 0

        if RESULT.is_file():
            try:
                text = RESULT.read_text(encoding="utf-8", errors="replace").strip()
                if text and text != result_sig and "winner=" in text:
                    emit("=== BATTLE RESULT ===")
                    for line in text.splitlines():
                        emit(line)
                    emit("=== END RESULT ===")
                    result_sig = text
            except OSError:
                pass
        elif result_sig:
            result_sig = ""

        stop.wait(0.35)


def main() -> int:
    from wor_embed import embedded, popen_flags_no_window, startupinfo_hidden

    _launcher = WARBAND / "LAUNCHER_PRIME"
    if str(_launcher) not in sys.path:
        sys.path.insert(0, str(_launcher))
    if not embedded():
        try:
            from console_banner import print_banner

            print_banner("battle", title="LitdumBattle UDP %d" % PORT)
        except Exception:
            pass
    else:
        emit("embedded mode — no separate Battle console window")

    try:
        CONSOLE_PID.write_text("%d\n" % __import__("os").getpid(), encoding="ascii")
    except OSError:
        pass

    exe_d = RT / "mb_warband_wse2_dedicated.exe"
    if not exe_d.is_file():
        print("dedicated exe missing:", exe_d, flush=True)
        return 1

    stop = threading.Event()
    threading.Thread(target=tail_battle_logs, args=(stop,), daemon=True).start()
    emit("Battle console log active")

    ded_cmd = [
        str(exe_d),
        "--config-path",
        "server_config.ini",
        "-r",
        CONFIG_NAME,
        "--module",
        MODULE_NAME,
    ]

    proc: subprocess.Popen | None = None
    if not port_listening(PORT):
        emit("Launching dedicated UDP %d..." % PORT)
        kw = {"cwd": str(RT)}
        if embedded():
            kw["creationflags"] = popen_flags_no_window()
            si = startupinfo_hidden()
            if si is not None:
                kw["startupinfo"] = si
            kw["stdout"] = subprocess.DEVNULL
            kw["stderr"] = subprocess.DEVNULL
        proc = subprocess.Popen(ded_cmd, **kw)
        emit("Dedicated pid %s" % proc.pid)
    else:
        emit("Dedicated already on UDP %d — tailing logs" % PORT)

    rc = 0
    try:
        if proc is not None:
            rc = proc.wait()
            emit("Dedicated exited code %s" % rc)
        else:
            while port_listening(PORT):
                stop.wait(1.0)
    except KeyboardInterrupt:
        emit("console interrupted")
    finally:
        stop.set()
        try:
            if CONSOLE_PID.is_file():
                CONSOLE_PID.unlink()
        except OSError:
            pass

    return rc


if __name__ == "__main__":
    raise SystemExit(main())
