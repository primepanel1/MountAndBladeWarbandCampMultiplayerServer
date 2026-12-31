"""tools/new_folders.py: an older copy gets the new folder names, nothing is lost."""
import os
import sys
from pathlib import Path

import pytest

DEV = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEV / "tools"))
import new_folders as nf  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != "nt", reason="junctions")


def put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def everything(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_text() for p in root.rglob("*") if p.is_file()}


def test_an_updated_server_keeps_its_accounts_world_and_keys(tmp_path):
    for name in ("wor.db", "wor.db-wal", "world_state.json", "secrets/admin.key", "external_controller/controller.py"):
        put(tmp_path / "CampaignMP_Phase7" / name, "old " + name)
    put(tmp_path / "CampaignMP_Phase11/location_manager_config.json", "old towns")
    put(tmp_path / "CampaignMP_Phase10/runtime/Modules/LocationMP/a.txt", "module")
    # the new version was unpacked over it
    put(tmp_path / "server/campaign/external_controller/controller.py", "new controller")
    put(tmp_path / "server/towns/manager/start_location_manager.py", "new manager")
    assert nf.move([tmp_path]) > 0
    have = everything(tmp_path)
    for name in ("wor.db", "wor.db-wal", "world_state.json", "secrets/admin.key"):
        assert have["server/campaign/" + name] == "old " + name
    assert have["server/campaign/external_controller/controller.py"] == "new controller"
    assert have["_old_folders/CampaignMP_Phase7/external_controller/controller.py"] == "old external_controller/controller.py"
    assert have["server/towns/manager/location_manager_config.json"] == "old towns"
    assert have["server/towns/runtime/Modules/LocationMP/a.txt"] == "module"
    assert nf.old_names(tmp_path) == [] and len(have) == 9
    assert nf.move([tmp_path]) == 0 and everything(tmp_path) == have      # a second time: nothing to do


def test_links_follow_and_what_they_point_to_stays(tmp_path):
    steam, dev, server = tmp_path / "steam", tmp_path / "dev", tmp_path / "server_x"
    put(steam / "Data/game.txt", "steam")
    put(dev / "CampaignMP_Phase_Lityum/runtime/Modules/A/m.txt", "ours")
    mods = dev / "CampaignMP_Phase7/runtime/Modules"
    mods.mkdir(parents=True)
    nf.make_link(mods.parent / "Data", steam / "Data")
    nf.make_link(mods / "A", dev / "CampaignMP_Phase_Lityum/runtime/Modules/A")
    (server / "CampaignMP_Phase7").mkdir(parents=True)
    nf.make_link(server / "CampaignMP_Phase7/A", dev / "CampaignMP_Phase_Lityum/runtime/Modules/A")
    assert nf.move([dev, server], dry=True) > 0 and nf.old_names(dev) == ["CampaignMP_Phase_Lityum", "CampaignMP_Phase7"]
    nf.move([dev, server])
    assert (steam / "Data/game.txt").read_text() == "steam"
    assert nf.target(dev / "server/campaign/runtime/Data") == steam / "Data"
    for link in (dev / "server/campaign/runtime/Modules/A", server / "server/campaign/A"):
        assert nf.is_link(link) and (link / "m.txt").read_text() == "ours"
        assert nf.target(link) == dev.resolve() / "game/runtime/Modules/A"


def test_broken_off_it_goes_on_where_it_stopped(tmp_path, monkeypatch):
    for n in range(4):
        put(tmp_path / ("CampaignMP_Phase7/f%d" % n), str(n))
    (tmp_path / "server/campaign").mkdir(parents=True)
    real, calls = os.rename, []

    def rename(a, b):
        calls.append(a)
        if len(calls) == 3:
            raise PermissionError("in use")
        real(a, b)

    monkeypatch.setattr(os, "rename", rename)
    with pytest.raises(PermissionError):
        nf.move([tmp_path])
    nf.move([tmp_path])
    assert everything(tmp_path) == {"server/campaign/f%d" % n: str(n) for n in range(4)}


def test_no_file_names_an_old_folder():
    """A path to a folder that is gone fails only when that line runs."""
    import subprocess
    names = subprocess.run(["git", "ls-files", "-z"], cwd=DEV, capture_output=True, check=True).stdout.decode().split("\0")
    allowed = {"tools/new_folders.py", "tests/test_new_folders.py", "server/towns/manager/patch_seamless_menus.py"}
    bad = [n for n in names if n.endswith((".py", ".bat", ".lua", ".yml", ".sh", ".cs", ".md")) and n not in allowed
           and any(w in (DEV / n).read_text(encoding="utf-8", errors="replace")
                   for w in ("CampaignMP_Ph", "CampaignMP_Pa", "CampaignMP_W", "LAUNCHER_PRIME"))]
    assert bad == []
