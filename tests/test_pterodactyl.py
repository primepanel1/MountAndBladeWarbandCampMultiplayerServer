"""The panel's folder: what goes to the machine, and that its parts fit together."""
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile

import pytest
from conftest import DEV, load_module

HERE = DEV / "pterodactyl"


@pytest.fixture
def send():
    return load_module("wor_send", HERE / "send.py")


@pytest.fixture
def server(tmp_path):
    root = tmp_path / "server"
    for name, text in {
        "server/battle/runtime/mb_warband_wse2_dedicated.exe": "exe",
        "server/battle/runtime/mb_warband_wse2_p8a.exe": "the player's",
        "server/battle/runtime/Textures/a.dds": "picture",
        "server/battle/runtime/dedicated_rgl_log.txt": "log",
        "server/battle/runtime/Modules/LitdumBattle/lua/main.lua": "lua",
        "server/battle/runtime/Modules/LitdumBattle/lua/connect_pass.txt": "secret",
        "server/battle/runtime/Modules/LitdumBattle/lua/battle_result.txt": "old",
        "server/battle/runtime/Modules/Other/module.ini": "x",
        "server/towns/LocationMP.txt": "now",
        "server/towns/runtime/LocationMP.txt": "the last town here",
        "game/LitdumBattle.txt": "now",
        "server/battle/runtime/LitdumBattle.txt": "set_pass secret",
        "server/towns/runtime/LocationMP_town_6_castle.txt": "set_pass secret",
        "server/towns/runtime/Modules/LocationMP/module.ini": "x",
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    parties = root / "server/campaign/runtime/Modules/LitdumSrcW/parties.txt"
    parties.parent.mkdir(parents=True)
    registry = json.loads((DEV / "server/towns/location_registry.json").read_text(encoding="utf-8"))
    ids = sorted({e["location_id"] for e in registry if re.fullmatch(r"(town|castle|village)_\d+", e["location_id"])})
    parties.write_text("".join("1 %d %d p_%s The_%s%s\n" % (i, i, p, p, " 0" * 15) for i, p in enumerate(ids)))
    return root


def test_only_what_a_server_needs_goes_along(send, server):
    there = send.collect(server)
    game = sorted(n for n in there if n.startswith(("image/battle/", "image/location/")))
    assert game == ["image/battle/LitdumBattle.txt", "image/battle/Modules/LitdumBattle/lua/main.lua", "image/battle/mb_warband_wse2_dedicated.exe",
                    "image/location/LocationMP.txt", "image/location/Modules/LocationMP/module.ini"]
    assert [send.data(there[n]) for n in game if n.endswith("MP.txt") or n.endswith("Battle.txt")] == [b"now"] * 2
    assert set(send.MINE) < set(there)
    assert not [n for n, body in there.items() if isinstance(body, bytes) and n.endswith(".sh") and b"\r" in body]


def test_every_place_has_a_name_and_a_line(send, server):
    there = send.collect(server)
    rows = json.loads(there["places.json"])
    assert len(rows) == 434 == len({r["name"] for r in rows}) == len({r["scene"] for r in rows})
    assert {"scene": "town_6_castle", "name": "The town 6 - Kale"} in rows
    assert {ln.split("|")[0] for ln in there["image/places.txt"].decode().splitlines()} == {r["scene"] for r in rows}


def test_the_eggs_give_what_the_image_reads(send):
    start = (HERE / "image/start.sh").read_text(encoding="utf-8")
    fill = (HERE / "fill.php").read_text(encoding="utf-8")
    for kind in ("battle", "location"):
        egg = json.loads((HERE / ("egg-wor-%s.json" % kind)).read_text(encoding="utf-8"))
        names = {v["env_variable"]: v["default_value"] for v in egg["variables"]}
        assert names["WOR_KIND"] == kind and egg["docker_images"] == {"WoR (Wine)": "~wor-game:1"}
        assert all("${%s:-" % n in start for n in names)
        assert "'%s'" % egg["name"] in fill
    docker = (HERE / "image/Dockerfile").read_text(encoding="utf-8")
    for name in re.findall(r"^COPY (?!--)(\S+)", docker, re.M):
        assert name in ("battle", "location", "places.txt") or "image/" + name in send.MINE


def test_the_two_programs_for_the_other_machine(send, tmp_path):
    """They run there with its own python3; here with this one."""
    def there(program, data=b""):
        code = (program % {"f": "x"}).replace('os.path.expanduser("~/x")', repr(str(tmp_path / "x")))
        return subprocess.run([sys.executable, "-c", code], input=data, capture_output=True, check=True).stdout.decode()

    assert there(send.LOOK) == ""
    (tmp_path / "x" / "old.txt").write_text("old")
    pack = io.BytesIO()
    with tarfile.open(fileobj=pack, mode="w|") as tar:
        for name, body in ((".gone", b"old.txt"), ("image/a b.txt", b"new")):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(body), 0o755
            tar.addfile(info, io.BytesIO(body))
    there(send.TAKE, pack.getvalue())
    assert there(send.LOOK).replace("\\", "/").split(" ", 1) == [hashlib.sha1(b"new").hexdigest(), "image/a b.txt" + ("\r\n" if sys.platform == "win32" else "\n")]
