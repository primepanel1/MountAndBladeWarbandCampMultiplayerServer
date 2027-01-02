"""The installer: finding Steam, leaving its files alone, removing itself."""
import inspect
import json
import os
import re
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


@pytest.fixture
def setup_window(monkeypatch):
    pytest.importorskip("PyQt5.QtWidgets")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    import setup_gui

    monkeypatch.setattr(setup_gui.steam, "find", lambda: (None, None))
    app = setup_gui.QApplication.instance() or setup_gui.QApplication([])
    setup_gui.load_fonts()
    window = setup_gui.Window()
    window.timer.stop()
    window.test_app = app           # lives as long as the window
    return window


def step_lines(role: str) -> list[str]:
    """What install.py prints for its steps, in the order it does them."""
    import install

    source = inspect.getsource(install.install)
    for name in ("unpack_wse2", "make_base", "native_item_ids", "make_runtimes", "compile_modules"):
        source, n = re.subn(r"(?m)^ *setup\.%s\(.*$" % name, lambda _: inspect.getsource(getattr(setup_dev, name)), source)
        assert n == 1, name
    found = re.findall(r'step\("([^"]+)"|\\n=== ([^"]+)"', source)
    lines = [a or b for a, b in found]
    assert len(lines) == 13, lines
    return [x for x in lines if role == "server" or x != "Setting up the world host"]


class Output:
    """install.py's process, as far as the window looks at it."""

    def __init__(self, lines: list[str]) -> None:
        self.lines = [("%s\n" % x).encode() for x in lines]

    def canReadLine(self):
        return bool(self.lines)

    def readLine(self):
        return self.lines.pop(0)

    def readAll(self):
        return b""

    def state(self):
        return 0


@pytest.mark.parametrize("role", ["player", "server"])
def test_the_setup_window_follows_the_installation(setup_window, role):
    w = setup_window
    (w.player if role == "player" else w.server).setChecked(True)
    w.start_steps()
    seen = [w.at]
    for line in step_lines(role):
        w.process = Output(["", "=== " + line, "some other output"])
        w.read()
        seen.append(w.at)
    assert seen == sorted(seen) and set(seen) == set(range(len(w.steps)))       # every step, none left out
    w.finished(0, 0)
    assert w.done and w.code_box.isHidden() is (role == "player") and w.back.isHidden()


def test_a_broken_off_installation_says_why_and_can_be_repeated(setup_window):
    w = setup_window
    w.start_steps()
    w.process = Output(["=== Applying our patches", "no space left"])
    w.read()
    w.finished(1, 0)
    assert not w.done and w.at == 2 and "no space left" in w.log.toPlainText()
    assert not any(x.isHidden() for x in (w.log, w.back, w.next, w.said))
    w.start_steps()
    assert w.at == 0 and w.list.count() == len(w.steps) and w.next.isHidden() and not w.log.toPlainText()


def test_the_setup_window_has_its_fonts(setup_window):
    import setup_gui

    have = setup_gui.QFontDatabase().families()
    assert setup_gui.TEXT in have and setup_gui.TITLE in have
    files = {}
    build_installer.add_source(files)
    assert {"installer/fonts/" + n for n in ("Cinzel-600.ttf", "Manrope-500.ttf", "Manrope-700.ttf", "cinzel-OFL.txt",
                                             "manrope-OFL.txt")} <= set(files)
