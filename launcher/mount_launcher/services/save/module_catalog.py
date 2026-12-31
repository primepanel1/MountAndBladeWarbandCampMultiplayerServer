"""Oyun Modules/Native txt dosyalarından isim katalogları."""

from __future__ import annotations

import re
from pathlib import Path

from mount_launcher.services.warband import find_warband_exe

ATTR_NAMES = ("strength", "agility", "intelligence", "charisma")
PROF_NAMES = (
    "one_handed",
    "two_handed",
    "polearm",
    "archery",
    "crossbow",
    "throwing",
    "firearm",
)
EQUIP_SLOTS = (
    "item_0",
    "item_1",
    "item_2",
    "item_3",
    "head",
    "body",
    "foot",
    "gloves",
    "horse",
    "horse_item",
)


class ModuleCatalog:
    def __init__(self, module_dir: Path):
        self.module_dir = module_dir
        self.troops: list[dict] = []
        self.parties: list[dict] = []
        self.items: list[dict] = []
        self.factions: list[dict] = []
        self.variables: list[str] = []
        self.skills: list[str] = []
        self._load_all()

    def troop_name(self, idx: int) -> str:
        if 0 <= idx < len(self.troops):
            return self.troops[idx].get("name") or self.troops[idx].get("id") or f"trp_{idx}"
        return f"trp_{idx}"

    def troop_id(self, idx: int) -> str:
        if 0 <= idx < len(self.troops):
            return self.troops[idx].get("id") or f"trp_{idx}"
        return f"trp_{idx}"

    def party_name(self, idx: int) -> str:
        if 0 <= idx < len(self.parties):
            return self.parties[idx].get("name") or self.parties[idx].get("id") or f"p_{idx}"
        return f"p_{idx}"

    def party_id(self, idx: int) -> str:
        if 0 <= idx < len(self.parties):
            return self.parties[idx].get("id") or f"p_{idx}"
        return f"p_{idx}"

    def item_name(self, idx: int) -> str:
        if 0 <= idx < len(self.items):
            return self.items[idx].get("name") or self.items[idx].get("id") or f"itm_{idx}"
        return f"itm_{idx}"

    def item_id(self, idx: int) -> str:
        if 0 <= idx < len(self.items):
            return self.items[idx].get("id") or f"itm_{idx}"
        return f"itm_{idx}"

    def faction_name(self, idx: int) -> str:
        if 0 <= idx < len(self.factions):
            return self.factions[idx].get("name") or self.factions[idx].get("id") or f"fac_{idx}"
        return f"fac_{idx}"

    def faction_id(self, idx: int) -> str:
        if 0 <= idx < len(self.factions):
            return self.factions[idx].get("id") or f"fac_{idx}"
        return f"fac_{idx}"

    def variable_name(self, idx: int) -> str:
        if 0 <= idx < len(self.variables):
            return self.variables[idx]
        return f"var_{idx}"

    def skill_name(self, idx: int) -> str:
        if 0 <= idx < len(self.skills):
            return self.skills[idx]
        return f"skl_{idx}"

    def troop_is_hero(self, idx: int) -> bool:
        if 0 <= idx < len(self.troops):
            return bool(self.troops[idx].get("flags", 0) & 0x10000000)
        return False

    def _load_all(self) -> None:
        self.variables = _load_lines(self.module_dir / "variables.txt")
        self.skills = _load_skills(self.module_dir / "skills.txt")
        self.troops = _load_troops(self.module_dir / "troops.txt")
        self.parties = _load_parties(self.module_dir / "parties.txt")
        self.items = _load_items(self.module_dir / "item_kinds1.txt")
        self.factions = _load_factions(self.module_dir / "factions.txt")


def catalog_for_module(module_name: str, game_executable: str = "") -> ModuleCatalog:
    exe = find_warband_exe(game_executable)
    if not exe:
        raise FileNotFoundError("mb_warband.exe bulunamadı — mod kataloğu yüklenemedi.")
    module_dir = exe.parent / "Modules" / module_name
    if not module_dir.is_dir():
        raise FileNotFoundError(f"Mod klasörü bulunamadı: {module_dir}")
    return ModuleCatalog(module_dir)


def _load_lines(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return [ln.strip() for ln in path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]


def _load_skills(path: Path) -> list[str]:
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        return []
    names: list[str] = []
    for line in lines[1:]:
        parts = line.split()
        if parts and parts[0].startswith("skl_"):
            names.append(parts[0])
    return names


def _load_troops(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    troops: list[dict] = []
    i = 1
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("trp_"):
            parts = line.split()
            flags = int(parts[4], 10) if len(parts) > 4 else 0
            troops.append(
                {
                    "id": parts[0],
                    "name": parts[1] if len(parts) > 1 else parts[0],
                    "plural": parts[2] if len(parts) > 2 else parts[1] if len(parts) > 1 else parts[0],
                    "flags": flags,
                }
            )
        i += 1
    return troops


def _load_parties(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    parties: list[dict] = []
    for line in lines[2:]:
        line = line.strip()
        if not line or line.startswith("partiesfile"):
            continue
        m = re.match(r"^\d+\s+\d+\s+\d+\s+(p_\S+)\s+(\S+)", line)
        if m:
            parties.append({"id": m.group(1), "name": m.group(2).replace("_", " ")})
    return parties


def _load_items(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    items: list[dict] = []
    for line in lines[2:]:
        line = line.strip()
        if line.startswith("itm_"):
            parts = line.split()
            items.append(
                {
                    "id": parts[0],
                    "name": parts[1] if len(parts) > 1 else parts[0],
                }
            )
    return items


def _load_factions(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    factions: list[dict] = []
    for line in lines[2:]:
        line = line.strip()
        if line.startswith("fac_") or line.startswith("0 fac_"):
            parts = line.split()
            if parts[0] == "0" and len(parts) > 1:
                fid, fname = parts[1], parts[2] if len(parts) > 2 else parts[1]
            else:
                fid, fname = parts[0], parts[1] if len(parts) > 1 else parts[0]
            factions.append({"id": fid, "name": fname.replace("_", " ")})
    return factions
