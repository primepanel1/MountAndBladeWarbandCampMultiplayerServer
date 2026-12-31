from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

P11 = Path(__file__).resolve().parents[2]
WARBAND = P11.parent
P10 = WARBAND / "CampaignMP_Phase10"
RT = P10 / "runtime"
MOD = RT / "Modules" / "LocationMP"
TEMPLATE = P10 / "LocationMP.txt"
if str(WARBAND / "CampaignMP_Phase7") not in sys.path:
    sys.path.append(str(WARBAND / "CampaignMP_Phase7"))
import server_passwords  # noqa: E402
MODULE_NAME = "LocationMP"


def port_listening(port: int) -> bool:
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("0.0.0.0", port))
        sock.close()
        return False
    except OSError:
        try:
            sock.close()
        except OSError:
            pass
        return True


def config_name_for(mp_scene: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_]+", "_", mp_scene or "loc")[:48]
    return "LocationMP_%s.txt" % safe


def write_dedicated_config(mp_scene: str, port: int, out: Path | None = None) -> Path:
    out = out or (RT / config_name_for(mp_scene))
    text = TEMPLATE.read_text(encoding="utf-8")
    text = text.replace("__MP_SCENE__", mp_scene)
    lines = []
    for line in text.splitlines():
        if line.startswith("set_port "):
            lines.append("set_port %d" % port)
        elif line.startswith("set_server_name "):
            lines.append("set_server_name Loc_%s" % mp_scene[:24])
        else:
            lines.append(line)
    out.write_text(server_passwords.fill("\n".join(lines), server_passwords.new_password()), encoding="utf-8")
    return out


def join_password(mp_scene: str) -> str:
    """From the config this town server was started with."""
    return server_passwords.join_password(RT / config_name_for(mp_scene))


def write_active_location(mp_scene: str, spawn_profile: str, instance_key: str, location_id: str, kind: str) -> None:
    lua = MOD / "lua"
    lua.mkdir(parents=True, exist_ok=True)
    (lua / "active_location.txt").write_text(
        "mp_scene=%s\nspawn_profile=%s\ninstance_key=%s\nlocation_id=%s\nlocation_kind=%s\n"
        % (mp_scene, spawn_profile, instance_key, location_id, kind),
        encoding="ascii",
    )


class NativeWindowsBackend:
    """Host process backend (Phase 10 dedicated). Docker-ready interface."""

    def __init__(self, runtime: Path | None = None) -> None:
        self.runtime = runtime or RT
        self.exe = self.runtime / "mb_warband_wse2_dedicated.exe"
        if not self.exe.is_file():
            raise FileNotFoundError("missing dedicated exe: %s" % self.exe)

    def prepare(self, st) -> None:
        """All town servers here share one module folder: tell the next one
        which place it is."""
        write_active_location(st.mp_scene, st.spawn_profile, st.instance_key, st.location_id, st.kind)

    def join_password(self, mp_scene: str) -> str:
        return join_password(mp_scene)

    def start(self, *, mp_scene: str, port: int, config_name: str | None = None) -> int:
        # Refuse to double-bind — caller should treat existing listener as ready.
        if port_listening(port):
            raise RuntimeError("UDP %d already in use (another dedicated alive)" % port)
        cfg = config_name or config_name_for(mp_scene)
        write_dedicated_config(mp_scene, port, self.runtime / cfg)
        title = "LOC %s UDP %d" % (mp_scene, port)
        cmd = [
            str(self.exe),
            "--config-path",
            "server_config.ini",
            "-r",
            cfg,
            "--module",
            MODULE_NAME,
        ]
        # Console Hub sets WOR_EMBEDDED=1 → no separate Python/LOC window.
        try:
            sys.path.insert(0, str(WARBAND / "CampaignMP_Phase_Lityum"))
            from wor_embed import embedded, popen_flags_no_window, startupinfo_hidden
        except Exception:
            embedded = lambda: False  # noqa: E731
            popen_flags_no_window = lambda: 0  # noqa: E731
            startupinfo_hidden = lambda: None  # noqa: E731

        if embedded():
            log_dir = self.runtime / "loc_logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            log_path = log_dir / ("%s_%d.log" % (mp_scene, port))
            log_f = open(log_path, "a", encoding="utf-8", errors="replace")
            print("[loc] starting %s UDP %d (embedded, log=%s)" % (mp_scene, port, log_path), flush=True)
            kw = {
                "cwd": str(self.runtime),
                "creationflags": popen_flags_no_window(),
                "stdout": log_f,
                "stderr": subprocess.STDOUT,
            }
            si = startupinfo_hidden()
            if si is not None:
                kw["startupinfo"] = si
            proc = subprocess.Popen(cmd, **kw)
        else:
            flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
            launcher = WARBAND / "LAUNCHER_PRIME" / "launch_with_banner.py"
            if launcher.is_file():
                argv = [
                    sys.executable,
                    str(launcher),
                    "--banner",
                    "location",
                    "--title",
                    title,
                    "--",
                ] + cmd
            else:
                argv = cmd
            proc = subprocess.Popen(
                argv,
                cwd=str(self.runtime),
                creationflags=flags,
            )
        deadline = time.time() + 40
        while time.time() < deadline:
            if port_listening(port):
                pid = int(proc.pid)
                print("[loc] ready %s UDP %d pid=%s" % (mp_scene, port, pid), flush=True)
                # Register LOC Python console into server window org group
                try:
                    tile = WARBAND / "CampaignMP_Phase_Lityum" / "console_tile.py"
                    if tile.is_file():
                        subprocess.call(
                            [
                                sys.executable,
                                str(tile),
                                "register",
                                "server",
                                str(pid),
                                "loc-%s" % mp_scene,
                            ],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                except OSError:
                    pass
                return pid
            if proc.poll() is not None:
                raise RuntimeError("dedicated exited early code=%s" % proc.returncode)
            time.sleep(0.4)
        self.stop(int(proc.pid))
        raise RuntimeError("dedicated did not bind UDP %d" % port)

    def stop(self, pid: int) -> None:
        if not pid:
            return
        if os.name == "nt":
            subprocess.call(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            try:
                os.kill(pid, 9)
            except OSError:
                pass

    def is_alive(self, pid: int) -> bool:
        if not pid:
            return False
        if str(P10.parent / "CampaignMP_Phase7") not in sys.path:
            sys.path.insert(0, str(P10.parent / "CampaignMP_Phase7"))
        from phase7_clients import pid_alive

        return bool(pid_alive(int(pid)))

    def port_ready(self, port: int) -> bool:
        return port_listening(port)
