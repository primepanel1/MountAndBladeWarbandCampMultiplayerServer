"""The asset viewer reads models, skeletons and animations and shows them to this computer only."""
import json
import struct
import sys
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

DEV = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEV / "tools" / "asset_viewer"))
import brf  # noqa: E402
import catalog  # noqa: E402


def text(s: str) -> bytes:
    return struct.pack("<i", len(s)) + s.encode()


def points(*p) -> bytes:
    return struct.pack("<i", len(p)) + b"".join(struct.pack("<3f", *v) for v in p)


def mesh(name: str, *corners, material: str = "skin", rig: bytes = struct.pack("<i", 0)) -> bytes:
    vertex = b"".join(struct.pack("<iI3f2f", i, 0xFF8040FF, 0, 0, 1, .25, .25) for i in range(len(corners)))
    return text(name) + struct.pack("<i", 0) + text(material) + points(*corners) + rig + struct.pack("<i", 0) \
        + struct.pack("<i", len(corners)) + vertex + struct.pack("<4i", 1, 0, 1, 2)


TWO_BONES = struct.pack("<i", 2) + struct.pack("<iiif", 0, 1, 0, 1.0) + struct.pack("<iiififif", 1, 3, 0, .25, 1, 1.0, 2, 1.0)


def bone(parent: int, name: str, up: float) -> bytes:
    return struct.pack("<i", parent) + text(name) + struct.pack("<i12f", 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, up)


def turn(*keys) -> bytes:
    return struct.pack("<i", len(keys)) + b"".join(struct.pack("<i4f", f, *q) for f, q in keys)


@pytest.fixture
def package(tmp_path):
    body = text("body") + struct.pack("<i", 1) + text("bo_box") + text("sphere") + struct.pack("<4fi", 1, 0, 0, 0, 0)
    half = .5 ** .5
    data = b"".join([
        text("rfver "), struct.pack("<i", 1),
        text("material"), struct.pack("<i", 1), text("skin"), struct.pack("<I", 0x720), *(text(s) for s in
                                                                                         ("shader", "arm", "none", "none", "none", "none")),
        struct.pack("<4f", 16, 1, 1, 1),
        text("mesh"), struct.pack("<i", 2), mesh("arm", (0, 0, 0), (1, 0, 0), (0, 0, 1), rig=TWO_BONES),
        mesh("male_head", (0, 0, 0), (.1, 0, 0), (0, 0, .1)), body,
        text("skeleton"), struct.pack("<i", 1), text("skel_human"), struct.pack("<i", 2), bone(-1, "root", 1), bone(0, "top", .5),
        text("skeleton_anim"), struct.pack("<i", 1), text("bow_down"), struct.pack("<i", 2),
        turn((0, (0, 0, 0, 1)), (10, (half, 0, 0, half))), turn((0, (0, 0, 0, 1))),
        struct.pack("<iifff", 1, 0, 0, 0, 2), text("end")])
    path = tmp_path / "test.brf"
    path.write_bytes(data)
    return path


@pytest.fixture
def shelf(package):
    c = catalog.Catalog.__new__(catalog.Catalog)
    got = brf.read(package)
    c.meshes, c.materials, c.skeletons, c.animations = got.meshes, got.materials, got.skeletons, got.animations
    return c


def geometry(raw: bytes):
    n, corners = struct.unpack_from("<II", raw)
    kind = [("p", "<f4", 3), ("n", "<f4", 3), ("uv", "<f4", 2), ("c", "u1", 4), ("b", "u1", 4), ("w", "u1", 4)]
    return np.frombuffer(raw, kind, n, 32), np.frombuffer(raw, "<u4", corners, 32 + 44 * n)


def test_a_package_is_read_to_its_end(package):
    got = brf.read(package)
    assert list(got.meshes) == ["arm", "male_head"] and got.materials["skin"].diffuse == "arm"
    assert [b.name for b in got.skeletons["skel_human"].bones] == ["root", "top"] and list(got.animations) == ["bow_down"]
    package.write_bytes(package.read_bytes()[:-30])
    with pytest.raises((ValueError, struct.error)):
        brf.read(package)


def test_a_point_follows_its_bones_and_the_picture_is_the_right_way_up(shelf):
    v, corners = geometry(shelf.geometry("arm"))
    assert corners.tolist() == [0, 1, 2] and v["uv"][0].tolist() == [.25, .75]
    assert v["c"][0].tolist() == [0x80, 0x40, 0xFF, 0xFF]
    assert v["b"][0][:2].tolist() == [0, 1] and v["w"][0][:2].tolist() == [204, 51] and v["w"][1][0] == 255


def test_a_head_gets_its_other_half(shelf):
    v, corners = geometry(shelf.geometry("male_head"))
    assert len(v) == 6 and v["p"][:, 0].min() == pytest.approx(-.1) and corners[3:].tolist() == [5, 4, 3]
    assert v["uv"][3][0] == pytest.approx(.75)


def test_bones_move_with_their_parents_also_between_the_written_frames(shelf):
    raw = shelf.motion("bow_down", 0, 10)
    frames, bones = struct.unpack_from("<II", raw)
    m = np.frombuffer(raw, "<f4", offset=8).reshape(frames, bones, 4, 4)
    assert (frames, bones) == (11, 2)
    assert m[0, 1, 3, :3] == pytest.approx([0, 0, 3.5])                   # 1 + 2 moved up, and half a metre more
    assert m[10, 1, 3, :3] == pytest.approx([0, -.5, 3], abs=1e-5)        # bent forward by a quarter turn
    assert m[5, 1, 3, 1] == pytest.approx(-.5 * .5 ** .5, abs=1e-3)


def test_things_go_where_people_look_for_them():
    house = lambda n: bool(catalog.BUILDING.search(n)) and not catalog.FURNITURE.search(n)
    assert house("town_house_a") and house("stable_b") and not house("table_castle_a") and not house("chair_castle_a")


@pytest.fixture
def viewer():
    import importlib.util
    spec = importlib.util.spec_from_file_location("asset_viewer_main", DEV / "tools" / "asset_viewer" / "__main__.py")
    main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(main)
    return main


def test_only_this_computer_gets_an_answer(viewer, tmp_path):
    server = viewer.serve(viewer.Viewer(tmp_path))
    try:
        assert server.server_address[0] == "127.0.0.1"
        url = "http://127.0.0.1:%d/" % server.server_address[1]
        for page in viewer.PAGES:
            with urllib.request.urlopen(url + page, timeout=5) as r:
                assert r.status == 200 and r.read()
        with urllib.request.urlopen(url + "api/modules", timeout=5) as r:
            assert isinstance(json.loads(r.read()), list)
        with pytest.raises(urllib.error.HTTPError) as stranger:
            urllib.request.urlopen(urllib.request.Request(url, headers={"Host": "evil.example:80"}), timeout=5)
        assert stranger.value.code == 403
        with pytest.raises(urllib.error.HTTPError) as outside:
            urllib.request.urlopen(url + "../__main__.py", timeout=5)
        assert outside.value.code == 404
    finally:
        server.shutdown()
        server.server_close()


def test_a_small_picture_leaves_out_the_big_levels(viewer):
    levels = [(512, 512), (256, 256), (128, 128)]
    sizes = [w // 4 * (h // 4) * 8 for w, h in levels]
    head = bytearray(128)
    head[:4], head[84:88] = b"DDS ", b"DXT1"
    struct.pack_into("<II", head, 12, 512, 512)
    struct.pack_into("<I", head, 28, 3)
    data = bytes(head) + b"".join(bytes([i]) * n for i, n in enumerate(sizes))
    assert struct.unpack_from("<III4s", viewer.dds(data)) == (512, 512, 3, b"DXT1") and len(viewer.dds(data)) == 16 + sum(sizes)
    small = viewer.dds(data, 256)
    assert struct.unpack_from("<III4s", small) == (256, 256, 2, b"DXT1") and small[16] == 1
    assert struct.unpack_from("<III4s", viewer.dds(data[:-10]))[2] == 2      # a level cut short is left out


def test_both_languages_have_the_same_words():
    import re
    js = (DEV / "tools/asset_viewer/ui/app.js").read_text(encoding="utf-8")
    words = js[js.index("const WORDS"):js.index("const ICONS")]
    tr, en = words.split("\n  en: {")
    keys = lambda part: set(re.findall(r"(?:^|[,{]\s*|\n\s*)(\w+): (?:\"|n =>)", part))
    assert keys(tr) == keys(en) and len(keys(en)) > 90


def test_it_has_the_launchers_colours():
    import re
    of = lambda f: dict(re.findall(r"--([\w-]+): (#\w{6});", (DEV / f).read_text(encoding="utf-8")))
    assert len(of("launcher_new/ui/index.html")) > 9
    assert of("tools/asset_viewer/ui/style.css") == of("launcher_new/ui/index.html")


def test_the_old_viewer_is_gone():
    old = DEV / "launcher" / "mount_launcher" / "views"
    assert not (old / "item_viewer.py").exists()
    assert "item_viewer" not in (old / "profile_hub.py").read_text(encoding="utf-8") + (old / "__init__.py").read_text(encoding="utf-8")
