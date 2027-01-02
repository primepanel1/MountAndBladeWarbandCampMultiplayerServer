"""The installer: finding Steam, leaving its files alone, removing itself."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

DEV = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(DEV / "installer"), str(DEV / "tools")]

import build_installer  # noqa: E402
import setup_dev  # noqa: E402
import steam  # noqa: E402
import uninstall  # noqa: E402
import wor_patches  # noqa: E402
import wor_version  # noqa: E402


def make_library(root: Path, game: bool, mod: bool, folder: str = "MountBlade Warband") -> Path:
    apps = root / "steamapps"
    apps.mkdir(parents=True)
    path = apps / "common" / folder
    if game:
        (path / "Modules" / "Native").mkdir(parents=True)
        (path / "mb_warband.exe").write_bytes(b"x")
        (path / "Modules" / "Native" / "module.ini").write_text("")
        (apps / "appmanifest_48700.acf").write_text('"AppState"\n{\n\t"installdir"\t\t"%s"\n}\n' % folder)
    if mod:
        item = apps / "workshop" / "content" / "48700" / "1518700104"
        (item / "Resource").mkdir(parents=True)
        (item / "scripts.txt").write_text("")
    return path


def test_the_game_is_found_in_another_library(tmp_path):
    first, second = tmp_path / "Steam", tmp_path / "Oyunlar Ğ"
    make_library(first, False, False)
    game = make_library(second, True, True, "Warband Two")
    (first / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n"0"\n{\n"path"\t\t"%s"\n}\n"1"\n{\n"path"\t\t"%s"\n}\n}\n'
        % (str(first).replace("\\", "\\\\"), str(second).replace("\\", "\\\\")), encoding="utf-8")
    assert steam.find(first) == (game, second / "steamapps" / "workshop" / "content" / "48700" / "1518700104")


def test_what_is_missing_is_none(tmp_path):
    assert steam.find(tmp_path) == (None, None)
    game = make_library(tmp_path / "s", True, False)
    assert steam.find(tmp_path / "s") == (game, None)


@pytest.mark.parametrize("links_work", [True, False])
def test_shared_folders_never_write_back(tmp_path, monkeypatch, links_work):
    src, dst = tmp_path / "steam", tmp_path / "ours"
    (src / "sub").mkdir(parents=True)
    for name in ("LoadScreen.dds", "grass.dds", "sub/rock.dds"):
        (src / name).write_bytes(name.encode())
    if not links_work:              # another drive
        monkeypatch.setattr(os, "link", lambda *a: (_ for _ in ()).throw(OSError()))
    setup_dev.share_tree(src, dst, ("loadscreen.dds",))
    assert os.path.samefile(src / "grass.dds", dst / "grass.dds") is links_work
    (dst / "LoadScreen.dds").write_bytes(b"our picture")
    assert (src / "LoadScreen.dds").read_bytes() == b"LoadScreen.dds"
    (src / "sub" / "rock.dds").unlink()
    (src / "sub" / "rock.dds").write_bytes(b"Steam updated it")
    setup_dev.share_tree(src, dst, ("loadscreen.dds",))
    assert (dst / "sub" / "rock.dds").read_bytes() == b"Steam updated it"
    assert (dst / "LoadScreen.dds").read_bytes() == b"our picture"


@pytest.mark.skipif(os.name != "nt", reason="junctions")
def test_uninstalling_does_not_reach_through_links(tmp_path):
    steam_dir, ours = tmp_path / "steam", tmp_path / "ours"
    (steam_dir / "deep").mkdir(parents=True)
    (steam_dir / "deep" / "game.txt").write_text("keep me")
    (ours / "runtime").mkdir(parents=True)
    setup_dev.link(ours / "runtime" / "Data", steam_dir)
    assert (ours / "runtime" / "Data" / "deep" / "game.txt").is_file()
    assert uninstall.unlink_folders(ours) == 1
    assert not (ours / "runtime" / "Data").exists()
    assert (steam_dir / "deep" / "game.txt").read_text() == "keep me"


@pytest.mark.parametrize("client,server,answer", [
    ("0.5.0", "0.5.9", ""), ("0.4.9", "0.5.0", "old_client"), ("0.10.0", "0.9.0", "old_server"),
    ("", "0.5.0", "old_client"), ("junk", "0.5.0", "old_client"), ("1.0.0", "1.0.0", "")])
def test_which_versions_play_together(client, server, answer):
    assert wor_version.misfit(client, server) == answer


def test_our_patch_reader_does_what_git_does(tmp_path):
    old = b"".join(b"line %d\n" % n for n in range(60))
    new = old.replace(b"line 0\n", b"").replace(b"line 30\n", b"line 30\nadded\n@@ not a hunk\n")[:-1] + b" end"
    patch = wor_patches.diff("x.py", old, new)
    assert wor_patches.patched(old, patch) == new
    assert wor_patches.patched(b"", wor_patches.diff("x.py", b"", new)) == new
    with pytest.raises(ValueError):
        wor_patches.patched(old.replace(b"line 31\n", b"changed\n"), patch)


def test_the_setup_file_holds_no_game_file_and_nothing_private():
    files = {}
    build_installer.add_source(files)
    names = [n.lower() for n in files]
    assert "installer/install.py" in names and "installer/setup_gui.py" in names
    bad = ("wse2_dist", "mb_warband", "wor.db", "secrets/", "session.json", "known_servers", "install.json",
           "module_scripts.py", ".brf", ".dds", "tests/")
    assert [n for n in names if any(b in n for b in bad) and not n.endswith(".patch")] == []


def test_an_installed_copy_reads_its_paths(tmp_path):
    lit = tmp_path / "game"
    lit.mkdir()
    (lit / "install_paths.py").write_bytes((DEV / "game" / "install_paths.py").read_bytes())
    (tmp_path / "install.json").write_text(json.dumps({"game": "D:\\Oyun", "workshop": "D:\\Mod"}), encoding="utf-8")
    out = subprocess.run([sys.executable, "-c", "import install_paths as p; print(p.installed(), p.game_dir(), "
                                                "p.workshop_dir())"], cwd=lit, capture_output=True, text=True).stdout
    assert out.split() == ["True", "D:\\Oyun", "D:\\Mod"]


def test_the_shortcut_opens_the_new_launcher(monkeypatch):
    import install

    seen = {}
    monkeypatch.setattr(install.subprocess, "run", lambda a, env, **k: seen.update(env))
    install.shortcuts("player")
    assert seen["WOR_TARGET"] == str(install.ROOT / build_installer.build_launcher.NAME)
    install.shortcuts("server")
    assert seen["WOR_TARGET"].endswith("start_server.bat")


def test_the_launcher_goes_into_a_client_folder_once(tmp_path, monkeypatch):
    launcher = build_installer.build_launcher
    monkeypatch.setattr(launcher, "BUILT", tmp_path / "built.exe")
    assert launcher.copy_to(tmp_path / "client") == [launcher.HELPER]        # not built: only its helper
    launcher.BUILT.write_bytes(b"x")
    assert launcher.copy_to(tmp_path / "client") == [launcher.NAME]
    assert launcher.copy_to(tmp_path / "client") == []


def test_the_setup_file_has_the_launchers_helper_but_not_its_source():
    files = {}
    build_installer.add_source(files)
    assert [n for n in files if n.startswith("launcher_new/")] == [build_installer.build_launcher.HELPER]


@pytest.mark.parametrize("before,ops", [
    ("902 1 0 1907 1 0", 6), ("902 1 0 5101 1 0 5112 2 1585267068834414598 0 1907 1 0", 8)])
def test_quit_in_a_town_calls_the_towns_own_script(tmp_path, before, ops):
    """31.12.2026: a fresh installation called the battle's, which is not there."""
    sys.path.insert(0, str(DEV / "server" / "towns"))
    import patch_location_mp as towns

    line = "-62.000000  %d 2071 1 7 4 0 31 2 7 8 %s 3 0 \n"
    menu, strings = tmp_path / "presentations.txt", tmp_path / "quick_strings.txt"
    menu.write_text("presentationsfile version 1\n" + line % (ops, before), encoding="utf-8")
    strings.write_text("1\nqstr_first first\n", encoding="utf-8")
    ours = towns.patch_escape_quit_to_lua(menu, strings)
    want = line % (7, "902 1 0 5101 1 0 5112 2 %d 0" % ours)
    assert menu.read_text(encoding="utf-8").splitlines()[1].split() == want.split()
    towns.patch_escape_quit_to_lua(menu, strings)         # every start does it again
    assert menu.read_text(encoding="utf-8").splitlines()[1].split() == want.split()


def test_the_way_out_of_a_town_says_where_it_leads(tmp_path):
    sys.path.insert(0, str(DEV / "server" / "towns"))
    import patch_location_mp as towns

    path = tmp_path / "strings.txt"
    path.write_text("str_one One\nstr_quit Retreat_from_the_battle\nstr_two Two\n", encoding="utf-8")
    for _ in range(2):
        towns.name_the_way_out(path)
        assert path.read_text(encoding="utf-8") == "str_one One\nstr_quit Back_to_the_map\nstr_two Two\n"


def test_an_update_removes_what_earlier_versions_left(tmp_path):
    import install

    names = (DEV / "installer" / "retired.txt").read_text(encoding="utf-8").split()
    for name in names + ["game/own.txt", "server/campaign/secrets/admin.key"]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x")
    assert install.drop_retired(tmp_path) == len(names) and install.drop_retired(tmp_path) == 0
    left = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")}
    assert left == {"game", "game/own.txt", "server", "server/campaign", "server/campaign/secrets",
                    "server/campaign/secrets/admin.key"}
    assert not [n for n in names if (DEV / n).exists()]       # what we still ship is not on the list
