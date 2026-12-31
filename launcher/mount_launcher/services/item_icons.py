"""Warband eşya ikonları — stilize siluet + mesh texture rengi."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PyQt5.QtGui import QPixmap

from PIL import Image

from mount_launcher.config import BASE_DIR
from mount_launcher.services.brf_reader import WarbandBrfCatalog, WORKSHOP_LITDUM, resolve_module_dir
from mount_launcher.services.mesh_renderer import _load_dds_rgba, render_stylized_icon
from mount_launcher.services.warband import find_warband_exe


def _composite_on_slot(item_img: "Image.Image", size: int) -> "Image.Image":
    """Litdum slot siluetinin üstüne oturan şeffaf ikon (ekstra gri kutu yok)."""
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    if item_img is not None:
        inner = int(size * 0.90)
        scaled = item_img.resize((inner, inner), Image.LANCZOS)
        if scaled.mode != "RGBA":
            scaled = scaled.convert("RGBA")
        offset = (size - inner) // 2
        canvas.paste(scaled, (offset, offset), scaled)
    return canvas

ICON_CACHE_DIR = BASE_DIR / "assets" / "item_icons"
ICON_SIZE = 128
_CACHE_VERSION = "gl_v12"


# item_kinds1.txt type values (lower byte of first flags field after meshes)
_ITEM_TYPE_HORSE      = 1
_ITEM_TYPE_1H_WPN     = 2
_ITEM_TYPE_2H_WPN     = 3
_ITEM_TYPE_POLEARM    = 4
_ITEM_TYPE_ARROWS     = 5
_ITEM_TYPE_BOLTS      = 6
_ITEM_TYPE_SHIELD     = 7
_ITEM_TYPE_BOW        = 8
_ITEM_TYPE_CROSSBOW   = 9
_ITEM_TYPE_THROWN     = 10
_ITEM_TYPE_GOODS      = 11
_ITEM_TYPE_HEAD_ARMOR = 12
_ITEM_TYPE_BODY_ARMOR = 13
_ITEM_TYPE_FOOT_ARMOR = 14
_ITEM_TYPE_HAND_ARMOR = 15


def _parse_item_line(line: str) -> tuple[str, list[str], int] | None:
    """Parse one item_kinds1.txt line → (item_id, mesh_names, item_type)."""
    line = line.strip()
    if not line.startswith("itm_"):
        return None
    parts = line.split()
    if len(parts) < 6:
        return None
    item_id = parts[0]
    try:
        mesh_count = int(parts[3])
    except ValueError:
        return None
    meshes: list[str] = []
    idx = 4
    for _ in range(mesh_count):
        if idx >= len(parts):
            break
        meshes.append(parts[idx])
        idx += 2
    # flags field is the first token after all meshes
    item_type = 0
    if idx < len(parts):
        try:
            item_type = int(parts[idx]) & 0xFF
        except ValueError:
            pass
    return item_id, meshes, item_type


# Keep legacy alias used by inventory overlay
def _parse_item_meshes(line: str) -> tuple[str, list[str]] | None:
    result = _parse_item_line(line)
    if result is None:
        return None
    return result[0], result[1]


@lru_cache(maxsize=4)
def _load_item_mesh_map(module_dir: str) -> dict[str, list[str]]:
    path = Path(module_dir) / "item_kinds1.txt"
    if not path.is_file():
        return {}
    mapping: dict[str, list[str]] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parsed = _parse_item_line(line)
        if parsed:
            mapping[parsed[0]] = parsed[1]
    return mapping


@lru_cache(maxsize=4)
def _load_item_type_map(module_dir: str) -> dict[str, int]:
    """Return {item_id: item_type_int} for all items."""
    path = Path(module_dir) / "item_kinds1.txt"
    if not path.is_file():
        return {}
    mapping: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parsed = _parse_item_line(line)
        if parsed:
            mapping[parsed[0]] = parsed[2]
    return mapping


@lru_cache(maxsize=4)
def _load_item_id_by_index(module_dir: str) -> tuple[str, ...]:
    """item_kinds1.txt order → kind index (itm_N fallback)."""
    path = Path(module_dir) / "item_kinds1.txt"
    if not path.is_file():
        return ()
    ids: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parsed = _parse_item_line(line)
        if parsed:
            ids.append(parsed[0])
    return tuple(ids)


def _pick_icon_meshes(meshes: list[str], item_type: int = 0) -> list[str]:
    """Prefer inventory-friendly meshes (quiver over lone arrow; skip scabbards)."""
    if not meshes:
        return []
    cleaned = [m for m in meshes if m and "scabbard" not in m.lower() and "flying" not in m.lower()]
    if not cleaned:
        cleaned = list(meshes)
    if item_type in (_ITEM_TYPE_ARROWS, _ITEM_TYPE_BOLTS):
        preferred = [m for m in cleaned if "quiver" in m.lower()]
        if preferred:
            return preferred + [m for m in cleaned if m not in preferred]
    return cleaned


def _resolve_item_id(item_id: str, id_by_index: tuple[str, ...]) -> str:
    """Map itm_583 → real itm_guard_helmet when starter kit only has kind index."""
    raw = (item_id or "").strip()
    if not raw:
        return raw
    if raw in id_by_index or not raw.startswith("itm_"):
        return raw
    suffix = raw[4:]
    if suffix.isdigit():
        idx = int(suffix)
        if 0 <= idx < len(id_by_index):
            return id_by_index[idx]
    return raw


def pil_to_qpixmap(img) -> QPixmap:
    from PIL import Image
    from PyQt5.QtGui import QImage

    if img.mode != "RGBA":
        img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    qimg = QImage(data, img.width, img.height, img.width * 4, QImage.Format_RGBA8888)
    return QPixmap.fromImage(qimg.copy())


def _resolve_texture_path(textures_dirs: Path | list[Path], tex_name: str) -> Path | None:
    if not tex_name:
        return None
    dirs = textures_dirs if isinstance(textures_dirs, list) else [textures_dirs]
    stem = tex_name.lower().removesuffix(".dds")
    for textures_dir in dirs:
        if textures_dir is None or not textures_dir.is_dir():
            continue
        for candidate in (textures_dir / f"{stem}.dds", textures_dir / f"{tex_name}.dds"):
            if candidate.is_file():
                return candidate
        for path in textures_dir.glob("*.dds"):
            if path.stem.lower() == stem:
                return path
    return None


class ItemIconProvider:
    def __init__(self, module_name: str = "Native", game_executable: str = ""):
        self.module_name = module_name
        self._mesh_map: dict[str, list[str]] = {}
        self._type_map: dict[str, int] = {}
        self._id_by_index: tuple[str, ...] = ()
        self._textures_dir: Path | None = None
        self._texture_dirs: list[Path] = []
        self._brf: WarbandBrfCatalog | None = None
        self._native_brf: WarbandBrfCatalog | None = None
        self._native_mesh_map: dict[str, list[str]] = {}
        self._pixmap_cache: dict[str, QPixmap] = {}
        ICON_CACHE_DIR.mkdir(parents=True, exist_ok=True)

        exe = find_warband_exe(game_executable)
        if exe:
            game_root = exe.parent
            module_dir = resolve_module_dir(game_root, module_name)
            module_dir_str = str(module_dir)
            self._mesh_map = _load_item_mesh_map(module_dir_str)
            self._type_map = _load_item_type_map(module_dir_str)
            self._id_by_index = _load_item_id_by_index(module_dir_str)
            self._texture_dirs = [
                d
                for d in (
                    module_dir / "Textures",
                    WORKSHOP_LITDUM / "Textures",
                    resolve_module_dir(game_root, "Native") / "Textures",
                    game_root / "Textures",
                )
                if d.is_dir()
            ]
            self._textures_dir = self._texture_dirs[0] if self._texture_dirs else game_root / "Textures"
            self._brf = WarbandBrfCatalog(game_root, module_name, module_dir)
            if module_name != "Native":
                native_dir = resolve_module_dir(game_root, "Native")
                self._native_mesh_map = _load_item_mesh_map(str(native_dir))
                self._native_brf = WarbandBrfCatalog(game_root, "Native", native_dir)

    def _cache_path(self, item_id: str) -> Path:
        safe = self.module_name.replace(" ", "_")
        return ICON_CACHE_DIR / f"{_CACHE_VERSION}_{safe}_{item_id}.png"

    def _load_best_mesh(self, item_id: str, meshes: list[str], item_type: int = 0):
        """Load mesh + texture; fall back to Native when Litdum body mesh is a half-shell."""
        import numpy as np

        def _try(brf, names):
            if not brf or not names:
                return None, None
            mesh = None
            for name in names:
                mesh = brf.load_mesh(name)
                if mesh:
                    break
            if not mesh:
                return None, None
            texture = None
            if self._texture_dirs:
                tex_name = brf.texture_for_material(
                    mesh.material, brf.mesh_path(mesh.name)
                )
                if tex_name:
                    tex_path = _resolve_texture_path(self._texture_dirs, tex_name)
                    if tex_path:
                        texture = _load_dds_rgba(tex_path)
            return mesh, texture

        candidates = _pick_icon_meshes(meshes, item_type)
        mesh, texture = _try(self._brf, candidates)

        # Litdum coat_of_plates_a1 etc. are often half-width; Native full mesh looks right
        if mesh is not None and item_type == _ITEM_TYPE_BODY_ARMOR:
            pos = np.array(mesh.positions, dtype=np.float32)
            dims = pos.max(axis=0) - pos.min(axis=0)
            if float(dims[0]) < float(dims[1]) * 0.55 and self._native_brf:
                native_meshes = _pick_icon_meshes(
                    self._native_mesh_map.get(item_id, []), item_type
                )
                nmesh, ntex = _try(self._native_brf, native_meshes)
                if nmesh is not None:
                    mesh, texture = nmesh, (ntex if ntex is not None else texture)

        if mesh is None and self._native_brf:
            native_meshes = _pick_icon_meshes(
                self._native_mesh_map.get(item_id, []), item_type
            )
            mesh, texture = _try(self._native_brf, native_meshes)

        return mesh, texture

    def _render_item(self, item_id: str, meshes: list[str], item_name: str,
                     item_type: int = 0) -> QPixmap:
        mesh, texture = self._load_best_mesh(item_id, meshes, item_type)

        # Try hardware OpenGL renderer first
        pil = None
        if mesh is not None:
            try:
                from mount_launcher.services.gl_renderer import render_item_icon_gl, _view_angles
                import numpy as np
                pos = np.array(mesh.positions, dtype=np.float32)
                ay, ax = _view_angles(pos, item_type=item_type)
                pil = render_item_icon_gl(mesh, texture, ICON_SIZE,
                                          angle_y=ay, angle_x=ax)
            except Exception:
                pass

        # Software fallback (textured mesh / hull — not tan placeholders)
        if pil is None:
            pil = render_stylized_icon(item_id, item_name, mesh, texture, ICON_SIZE)

        # Composite: dark slot background + item + gold border
        pil = _composite_on_slot(pil, ICON_SIZE)

        cache_path = self._cache_path(item_id)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        pil.save(cache_path, "PNG")
        return pil_to_qpixmap(pil)

    def pixmap_for(self, item: dict) -> QPixmap:
        raw_id = str(item.get("item_id") or "")
        if not raw_id and item.get("item_kind_id") is not None:
            raw_id = "itm_%s" % item.get("item_kind_id")
        item_id = _resolve_item_id(raw_id, self._id_by_index)
        item_name = str(item.get("item_name") or item_id)
        if not item_id:
            return pil_to_qpixmap(
                _composite_on_slot(render_stylized_icon("itm_unknown", "?", None, None), ICON_SIZE)
            )

        if item_id in self._pixmap_cache:
            return self._pixmap_cache[item_id]

        cache_path = self._cache_path(item_id)
        if cache_path.is_file():
            pm = QPixmap(str(cache_path))
            if not pm.isNull():
                self._pixmap_cache[item_id] = pm
                return pm

        meshes = self._mesh_map.get(item_id, [])
        itype = self._type_map.get(item_id, 0)
        pm = self._render_item(item_id, meshes, item_name, item_type=itype)
        self._pixmap_cache[item_id] = pm
        return pm
