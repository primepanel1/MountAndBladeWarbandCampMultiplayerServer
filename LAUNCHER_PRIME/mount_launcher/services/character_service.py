"""Character appearance service — decodes Warband face keys and builds
the list of (BrfMeshData, texture_rgba) layers needed to render a character.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from mount_launcher.services.brf_reader import BrfMeshData, WarbandBrfCatalog

_MALE_HAIR_MESHES = [
    None,
    "man_hair_a", "man_hair_b", "man_hair_c", "man_hair_d",
    "man_hair_e", "man_hair_g", "man_hair_h", "man_hair_k",
    "man_hair_m", "man_hair_n", "man_hair_o", "man_hair_p",
    "man_hair_q", "man_hair_r", "man_hair_s",
]
_FEMALE_HAIR_MESHES = [
    None,
    "woman_hair_a", "woman_hair_b", "woman_hair_c", "woman_hair_d",
    "woman_hair_e", "woman_hair_f", "woman_hair_g", "woman_hair_n",
    "woman_hair_o", "woman_hair_p", "woman_hair_q", "woman_hair_r",
    "woman_hair_s", "woman_hair_t",
]
_BEARD_MESHES = [
    None,
    "beard_a", "beard_b", "beard_c", "beard_d", "beard_e",
    "beard_f", "beard_g", "beard_h", "beard_i", "beard_j",
    "beard_k", "beard_l", "beard_m", "beard_n", "beard_o",
]

_SKIN_COLORS = [
    (210, 172, 138, 255),
    (195, 155, 120, 255),
    (180, 140, 105, 255),
    (165, 125,  90, 255),
    (150, 110,  78, 255),
    (130,  95,  65, 255),
    (110,  80,  52, 255),
    ( 90,  62,  38, 255),
]
_HAIR_COLORS = [
    (240, 220, 150, 255),
    (220, 200, 130, 255),
    (180, 130,  70, 255),
    (140,  90,  40, 255),
    ( 90,  55,  25, 255),
    ( 40,  30,  20, 255),
    (200, 195, 195, 255),
    (240, 240, 240, 255),
]


def decode_face_keys(face_keys: list[int]) -> dict:
    k0 = int(face_keys[0]) if face_keys else 0
    return {
        "hair_idx":   (k0 >>  0) & 0xF,
        "beard_idx":  (k0 >>  4) & 0xF,
        "skin_idx":   min((k0 >>  8) & 0xF, 7),
        "hair_color": min((k0 >> 12) & 0xF, 7),
        "age":        (k0 >> 16) & 0xFF,
    }


def _load_tex(textures_dir: Path, name: str) -> "np.ndarray | None":
    from mount_launcher.services.item_icons import _resolve_texture_path
    from mount_launcher.services.mesh_renderer import _load_dds_rgba
    p = _resolve_texture_path(textures_dir, name)
    return _load_dds_rgba(p) if p else None


def _tint_texture(arr: "np.ndarray", tint_rgba: tuple[int, int, int, int]) -> "np.ndarray":
    out = arr.astype(np.float32).copy()
    for c, t in enumerate(tint_rgba[:3]):
        out[:, :, c] = np.clip(out[:, :, c] * (t / 200.0), 0, 255)
    return out.astype(np.uint8)


def _pick_equipment_mesh(meshes: list[str]) -> str | None:
    if not meshes:
        return None
    cleaned = [
        m for m in meshes
        if m and "scabbard" not in m.lower() and "flying" not in m.lower()
    ]
    if not cleaned:
        return None
    for m in cleaned:
        ml = m.lower()
        if "inventory" in ml or ml.startswith("inv_"):
            return m
    if len(cleaned) >= 2:
        return cleaned[1]
    return cleaned[0]


def _mesh_arm_span(brf: "WarbandBrfCatalog", mesh_name: str) -> float:
    m = brf.load_mesh(mesh_name)
    if not m or not m.positions:
        return 0.0
    p = np.array(m.positions, dtype=np.float32)
    band = p[(p[:, 1] > 0.90) & (p[:, 1] < 1.25)]
    if len(band) < 8:
        band = p
    return float(band[:, 0].max() - band[:, 0].min())


def _clone_mesh(mesh: "BrfMeshData", pos: np.ndarray, nor: np.ndarray) -> "BrfMeshData":
    class _M:
        positions = pos.tolist()
        normals = nor.tolist()
        uvs = mesh.uvs
        faces = mesh.faces
        material = mesh.material

    return _M()


def _mesh_width(mesh: "BrfMeshData") -> float:
    if not mesh.positions:
        return 0.0
    p = np.array(mesh.positions, dtype=np.float32)
    return float(p[:, 0].max() - p[:, 0].min())


_SHOULDERS = {
    1: np.array([0.17, 1.34, -0.02], dtype=np.float32),
    -1: np.array([-0.17, 1.34, -0.02], dtype=np.float32),
}


def _drop_arms_down(
    mesh: "BrfMeshData",
    *,
    drop_deg: float = 92.0,
    x_min: float = 0.20,
    y_min: float = 0.78,
) -> tuple["BrfMeshData", np.ndarray]:
    """T-pose kolları omuzdan aşağı döndür; vambrace + kol bütün kalır."""
    pos = np.array(mesh.positions, dtype=np.float32).copy()
    nor = np.array(mesh.normals, dtype=np.float32).copy()
    rad = math.radians(drop_deg)
    for i in range(len(pos)):
        x, y, z = pos[i]
        side = 1 if x >= 0 else -1
        if y < y_min or abs(x) < x_min:
            continue
        pivot = _SHOULDERS[side]
        vx, vy, vz = pos[i] - pivot
        ang = -rad if side > 0 else rad
        c, s = math.cos(ang), math.sin(ang)
        rx = vx * c - vy * s
        ry = vx * s + vy * c
        pos[i] = (rx + pivot[0], ry + pivot[1], z)
        nx, ny, nz = nor[i]
        nor[i] = (nx * c - ny * s, nx * s + ny * c, nz)
    return _clone_mesh(mesh, pos, nor), pos


def _wrist_positions(pos: np.ndarray) -> dict[str, np.ndarray]:
    wrists: dict[str, np.ndarray] = {}
    for side, label in ((1, "R"), (-1, "L")):
        band = pos[(pos[:, 0] * side > 0.08) & (pos[:, 1] > 0.55) & (pos[:, 1] < 0.95)]
        if len(band):
            wrists[label] = band[np.argmin(band[:, 1])].copy()
    return wrists


_GAUNTLET_WRISTS = (
    (-0.22, 0.86, -0.04),
    (0.22, 0.86, -0.04),
)


def _append_gauntlets(
    layers: list,
    brf: "WarbandBrfCatalog",
    textures_dir: Path,
    wrists: dict[str, np.ndarray] | None = None,
) -> None:
    tex = None
    wrist_map = wrists or {}
    fallback = {"L": np.array(_GAUNTLET_WRISTS[0], dtype=np.float32), "R": np.array(_GAUNTLET_WRISTS[1], dtype=np.float32)}
    for side in ("L", "R"):
        wrist = wrist_map.get(side, fallback[side])
        name = "gauntlets_L" if side == "L" else "gauntlets_R"
        m = brf.load_mesh(name)
        if m is None:
            continue
        if tex is None:
            tn = brf.texture_for_material(m.material) or ""
            tex = _load_tex(textures_dir, tn) if tn else None
        pos = np.array(m.positions, dtype=np.float32)
        nor = np.array(m.normals, dtype=np.float32)
        pos = pos - pos.mean(axis=0) + wrist
        layers.append((_clone_mesh(m, pos, nor), tex, None))


def _apply_inventory_pose(
    layers: list,
    *,
    brf: "WarbandBrfCatalog",
    textures_dir: Path,
    with_gauntlets: bool = False,
) -> list:
    out: list = []
    wrists: dict[str, np.ndarray] = {}
    for mesh, tex, off in layers:
        if off is None and _mesh_width(mesh) > 0.80:
            mesh, pos = _drop_arms_down(mesh)
            wrists.update(_wrist_positions(pos))
        out.append((mesh, tex, off))
    if with_gauntlets:
        _append_gauntlets(out, brf, textures_dir, wrists or None)
    return out


def _skin_texture(textures_dir: Path, skin_tint: tuple[int, int, int, int]) -> "np.ndarray | None":
    base = _load_tex(textures_dir, "man_body8")
    if base is None:
        return None
    return _tint_texture(base, skin_tint)


def build_character_layers(
    profile: dict,
    brf: "WarbandBrfCatalog",
    textures_dir: Path,
    *,
    for_inventory: bool = False,
) -> "list[tuple]":
    """Karakter katmanları (envanter: kol düşürme + eldiven hizalama)."""
    player = profile.get("player", {})
    app = decode_face_keys(player.get("face_keys", [0, 0, 0, 0]))
    equipped = player.get("equipped_items", {})
    is_female = False

    skin_tint = _SKIN_COLORS[app["skin_idx"]]
    hair_tint = _HAIR_COLORS[app["hair_color"]]

    body_mesh_name = "woman_body" if is_female else "man_body"
    body_m = brf.load_mesh(body_mesh_name)
    if body_m:
        body_pos = np.array(body_m.positions, dtype=np.float32)
        body_top = float(body_pos[:, 1].max())
        body_arm = float(body_pos[:, 1].mean())
    else:
        body_top, body_arm = 1.57, 1.00

    head_offset = np.array([0.0, body_top + 0.02, 0.0], dtype=np.float32)
    hand_offset = np.array([0.0, body_arm * 0.65, 0.0], dtype=np.float32)
    NO_OFF = None
    layers: list[tuple] = []

    def _tex_for(
        m: "BrfMeshData", tint: tuple | None = None, *, skin_fallback: bool = False
    ) -> "np.ndarray | None":
        tn = brf.texture_for_material(m.material) or ""
        tex = _load_tex(textures_dir, tn) if tn else None
        if tex is None and skin_fallback and tint is not None:
            tex = _skin_texture(textures_dir, tint)
        if tex is not None and tint is not None and not skin_fallback:
            tex = _tint_texture(tex, tint)
        return tex

    def add(mesh_name: str, offset=NO_OFF, tint: tuple | None = None, *, skin_fallback: bool = False) -> None:
        m = brf.load_mesh(mesh_name)
        if m is None:
            return
        tex = _tex_for(m, tint, skin_fallback=skin_fallback)
        layers.append((m, tex, offset))

    def _item_mesh_name(slot: str) -> str | None:
        entry = equipped.get(slot)
        if not entry:
            return None
        item_id = entry.get("item_id", "")
        from mount_launcher.services.item_icons import _load_item_mesh_map
        from mount_launcher.services.brf_reader import resolve_module_dir
        from mount_launcher.config import load_config
        from mount_launcher.services.warband import find_warband_exe

        cfg = load_config()
        exe = find_warband_exe(str(cfg.get("game_executable") or ""))
        if not exe:
            return None
        module_name = str(
            profile.get("module")
            or cfg.get("save_module")
            or cfg.get("warband_mod")
            or "LitdumSrc"
        )
        module_dir = resolve_module_dir(exe.parent, module_name)
        meshes = list(_load_item_mesh_map(str(module_dir)).get(item_id, []))
        if not meshes:
            native = resolve_module_dir(exe.parent, "Native")
            meshes = list(_load_item_mesh_map(str(native)).get(item_id, []))
        return _pick_equipment_mesh(meshes)

    def add_item(slot: str, offset=NO_OFF) -> None:
        if for_inventory and slot == "gloves":
            return
        mn = _item_mesh_name(slot)
        if not mn:
            return
        if (
            not for_inventory
            and slot in ("body", "gloves")
            and _mesh_arm_span(brf, mn) > 1.05
        ):
            return
        m = brf.load_mesh(mn)
        if m:
            tex = _tex_for(m)
            layers.append((m, tex, offset))

    has_head_armor = bool(equipped.get("head"))
    has_body_armor = bool(equipped.get("body"))
    head_mesh = "female_head" if is_female else "male_head"

    # Ten — gövde zırhı varken gizle (çift kabuk / bleed)
    if not has_body_armor:
        add(body_mesh_name, NO_OFF, tint=skin_tint)

    add_item("foot", NO_OFF)
    add_item("body", NO_OFF)
    if not for_inventory:
        add_item("gloves", hand_offset)

    if has_head_armor:
        add_item("head", head_offset)
    else:
        add(head_mesh, head_offset, tint=skin_tint)
        hair_table = _FEMALE_HAIR_MESHES if is_female else _MALE_HAIR_MESHES
        hair_name = hair_table[app["hair_idx"] % len(hair_table)]
        if hair_name:
            add(hair_name, head_offset, tint=hair_tint)
        if not is_female and app["beard_idx"] > 0:
            bname = _BEARD_MESHES[app["beard_idx"] % len(_BEARD_MESHES)]
            if bname:
                add(bname, head_offset, tint=hair_tint)

    if for_inventory:
        layers = _apply_inventory_pose(
            layers,
            brf=brf,
            textures_dir=textures_dir,
            with_gauntlets=bool(equipped.get("gloves")),
        )

    return layers
