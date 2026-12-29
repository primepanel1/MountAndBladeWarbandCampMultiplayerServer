"""War Of Realms — client/server taşınabilir yol çözümlemesi.

client/paths.py veya server/paths.py ortam değişkenlerini export eder.
Yoksa eski düzen: phase klasörleri Warband kökünde (client/.. ile yan yana).
"""
from __future__ import annotations

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _from_env(key: str) -> Path | None:
    raw = os.environ.get(key, "").strip()
    return Path(raw) if raw else None


def _phases_root() -> Path:
    bundled = _from_env("WOR_PHASES_DIR")
    if bundled and bundled.is_dir():
        return bundled
    if HERE.parent.name == "phases":
        return HERE.parent
    return HERE.parent


def lit_dir() -> Path:
    return _from_env("WOR_LIT_DIR") or HERE


def poc_dir() -> Path:
    return _from_env("WOR_POC_DIR") or (_phases_root() / "CampaignMP_PausePoC")


def p7_dir() -> Path:
    return _from_env("WOR_P7_DIR") or (_phases_root() / "CampaignMP_Phase7")


def p10_dir() -> Path:
    return _from_env("WOR_P10_DIR") or (_phases_root() / "CampaignMP_Phase10")


def p11_dir() -> Path:
    return _from_env("WOR_P11_DIR") or (_phases_root() / "CampaignMP_Phase11")


def launcher_dir() -> Path:
    return _from_env("WOR_LAUNCHER_DIR") or (_phases_root() / "LAUNCHER_PRIME")


def client_dir() -> Path | None:
    return _from_env("WOR_CLIENT_DIR")


def server_dir() -> Path | None:
    return _from_env("WOR_SERVER_DIR")


def client_config_path() -> Path:
    cd = client_dir()
    if cd:
        return cd / "config.json"
    legacy = HERE.parent / "client" / "config.json"
    if legacy.is_file():
        return legacy
    return launcher_dir() / "config.json"


def campaign_module_dirs(name: str) -> list[Path]:
    """Every distinct on-disk copy of a campaign module.

    The dev tree links CampaignMP_Phase7\\runtime\\Modules\\<name> to the Litdum
    runtime, so both paths are one folder and this returns a single entry. A
    packaged bundle carries two real copies and the game only ever touches the
    Phase 7 one, so callers must consider both to stay in sync with it.
    """
    out: list[Path] = []
    seen: set[str] = set()
    for runtime in (lit_dir() / "runtime", p7_dir() / "runtime"):
        path = runtime / "Modules" / name
        if not path.is_dir():
            continue
        try:
            key = os.path.normcase(str(path.resolve()))
        except OSError:
            key = os.path.normcase(str(path))
        if key in seen:
            continue
        seen.add(key)
        out.append(path)
    return out


def campaign_lua_dirs(name: str) -> list[Path]:
    """Where to write so the running game picks the file up."""
    return [mod / "lua" for mod in campaign_module_dirs(name)]


def newest_lua_file(name: str, filename: str) -> Path | None:
    """The freshest copy of a file the game may have written, or None."""
    best: Path | None = None
    best_mtime = -1.0
    for lua in campaign_lua_dirs(name):
        path = lua / filename
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if mtime > best_mtime:
            best = path
            best_mtime = mtime
    return best


def export_env(
    *,
    bundle_dir: Path,
    phases_dir: Path,
    client_dir_path: Path | None = None,
    server_dir_path: Path | None = None,
) -> None:
    """client/paths.py veya server/paths.py tarafından çağrılır."""
    os.environ["WOR_PHASES_DIR"] = str(phases_dir)
    if client_dir_path:
        os.environ["WOR_CLIENT_DIR"] = str(client_dir_path)
    if server_dir_path:
        os.environ["WOR_SERVER_DIR"] = str(server_dir_path)
    mapping = {
        "WOR_LIT_DIR": bundle_dir / "CampaignMP_Phase_Lityum",
        "WOR_POC_DIR": bundle_dir / "CampaignMP_PausePoC",
        "WOR_P7_DIR": bundle_dir / "CampaignMP_Phase7",
        "WOR_P10_DIR": bundle_dir / "CampaignMP_Phase10",
        "WOR_P11_DIR": bundle_dir / "CampaignMP_Phase11",
        "WOR_LAUNCHER_DIR": bundle_dir / "LAUNCHER_PRIME",
    }
    for key, path in mapping.items():
        if path.is_dir():
            os.environ[key] = str(path)
