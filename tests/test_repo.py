"""Checks on the files themselves: syntax, patches, nothing private."""
import re
import subprocess
import zipfile

import pytest
from conftest import DEV, load_module


def tracked(*patterns: str) -> list[str]:
    # also files not yet added, so a problem shows before the commit
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", *patterns],
                         cwd=DEV, capture_output=True, check=True).stdout.decode()
    return sorted(f for f in out.split("\0") if f and (DEV / f).is_file())


def test_python_syntax():
    bad = []
    for f in tracked("*.py"):
        try:
            compile((DEV / f).read_bytes(), f, "exec", dont_inherit=True)
        except SyntaxError as exc:
            bad.append("%s:%s %s" % (f, exc.lineno, exc.msg))
    assert not bad


def test_lua_syntax():
    """With LuaJIT, the Lua of the game (so its limits, like 200 locals, count)."""
    lua = pytest.importorskip("lupa.luajit21").LuaRuntime(encoding=None)
    load = lua.eval("function(s, name) local f, err = loadstring(s, name); return err end")
    files = tracked("*.lua")
    assert files
    bad = [err.decode(errors="replace") for f in files
           if (err := load((DEV / f).read_bytes(), b"@" + f.encode()))]
    assert not bad


def test_another_wse2_is_refused(tmp_path, monkeypatch):
    """Its programs are run while the modules are built."""
    setup = load_module("setup_dev", DEV / "tools" / "setup_dev.py")
    monkeypatch.setattr(setup, "DIST", tmp_path / "dist")
    monkeypatch.setattr(setup, "UPSTREAM", tmp_path / "up")
    path = tmp_path / "WSE2.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("w/mb_warband_wse2.exe", "x")
        z.writestr("w/WSE2 SDK/x.py", "x")
    with pytest.raises(SystemExit, match="not WSE2"):
        setup.unpack_wse2(path)
    assert not setup.DIST.exists() and not setup.UPSTREAM.exists()
    setup.unpack_wse2(path, strict=False)                 # --any-wse2
    assert (setup.DIST / "mb_warband_wse2.exe").is_file()


def test_patches_are_well_formed():
    patches = tracked("patches/*.patch")
    assert patches
    for f in patches:
        r = subprocess.run(["git", "apply", "--numstat", "-p1", "-"], cwd=DEV,
                           input=(DEV / f).read_bytes(), capture_output=True)
        assert r.returncode == 0, "%s: %s" % (f, r.stderr.decode(errors="replace"))
        names = [ln.split("\t")[2] for ln in r.stdout.decode().splitlines()]
        assert names == [f.rsplit("/", 1)[1][:-len(".patch")]], f


PRIVATE = {
    "private IP address": rb"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b",
    "Windows user folder": rb"[A-Za-z]:[\\/]+Users[\\/]+(?!Public\b|<|%|you\b|name\b)\w+",
    "Steam ID": rb"\b7656119\d{10}\b|\bSTEAM_[01]:[01]:\d+",
    "e-mail address": rb"\b[\w.+-]+@(?!users\.noreply\.)[\w-]+\.(?:com|net|org|io|dev)\b",
    "secret key": rb"\bgh[pousr]_\w{30,}|\bgithub_pat_\w{20,}|\bptl[ca]_\w{20,}|-----BEGIN [A-Z ]*PRIVATE KEY",
}
ALLOWED = {("LAUNCHER_PRIME/mount_launcher/views/settings_page.py", b"192.168.1.50")}   # example text


def test_nothing_private():
    found = []
    for f in tracked():
        if f == "tests/test_repo.py":
            continue
        data = (DEV / f).read_bytes()
        for what, pattern in PRIVATE.items():
            for m in re.finditer(pattern, data):
                if (f, m.group()) not in ALLOWED:
                    found.append("%s: %s (%s)" % (f, what, m.group().decode(errors="replace")))
    assert not found


def test_no_game_or_personal_files():
    bad = re.compile(r"\.(dds|brf|sco|sav|dat|log|dmp|ogg|mp3|wav)$|(^|/)runtime/|^LAUNCHER_PRIME/save/"
                     r"|launcher_server\.json$|world_state\.json$|LAUNCHER_PRIME/config\.json$", re.I)
    assert not [f for f in tracked() if bad.search(f)]


def test_no_negated_script_calls():
    """The engine ignores neg| in front of call_script: such a condition never holds."""
    src = DEV / "CampaignMP_Phase_Lityum" / "litdum_src" / "module_remote_player.py"
    assert "(neg|call_script" not in src.read_text(encoding="utf-8")


def test_a_place_is_named_only_once():
    """Native clears slot 400 of a place that changes hands: the "(Castle)" in
    front of its name must not depend on that slot."""
    src = DEV / "CampaignMP_Phase_Lityum" / "litdum_src" / "module_remote_player.py"
    script = src.read_text(encoding="utf-8").split('("remote_player_apply_map_name_tags"', 1)[1].split("\n   ]),", 1)[0]
    rename = script.index("(str_store_party_name, s1")
    assert '(eq, "$g_remote_player_names_tagged", 0),' in script[:rename]
    mark = script.index('(party_set_slot, ":party_no", slot_party_name_tagged, 1)')
    assert '(eq, ":tag_kind", 0),' in script[rename:mark]
