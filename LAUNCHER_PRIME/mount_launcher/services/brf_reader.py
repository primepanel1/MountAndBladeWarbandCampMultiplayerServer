"""Warband BRF dosyalarından statik mesh okuma."""

from __future__ import annotations

import json
import re
import struct
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from mount_launcher.config import BASE_DIR
from mount_launcher.services.brf_io import BrfReader

MESH_INDEX_PATH = BASE_DIR / "assets" / "mesh_index.json"
# Same Steam library as this install; the default Steam path otherwise.
WORKSHOP_LITDUM = Path(__file__).resolve().parent.joinpath(
    "../../../../../../workshop/content/48700/1518700104").resolve()
if not WORKSHOP_LITDUM.is_dir():
    WORKSHOP_LITDUM = Path(
        r"C:\Program Files (x86)\Steam\steamapps\workshop\content\48700\1518700104"
    )


@dataclass
class BrfMeshData:
    name: str
    material: str
    positions: list[tuple[float, float, float]]
    normals: list[tuple[float, float, float]]
    uvs: list[tuple[float, float]]
    faces: list[tuple[int, int, int]]


@dataclass
class BrfMaterialData:
    name: str
    diffuse_a: str


def _load_vert(reader: BrfReader) -> tuple[int, tuple[float, float, float], tuple[float, float, float]]:
    index = reader.load_int()
    reader.load_uint()  # vertex color
    normal = reader.load_point3()
    if reader.glob_version == 1:
        reader.load_point3()  # tangent
        reader.load_byte()  # tang handedness
    u, v = reader.load_point2()
    v = 1.0 - v
    return index, normal, (u, v)


def _load_tmp_skinning(reader: BrfReader) -> None:
    reader.load_int()  # bone index
    count = reader.load_uint()
    reader._pos += count * 8


def _load_mesh(reader: BrfReader) -> BrfMeshData:
    name = reader.load_string()
    flags = reader.load_uint()
    material = reader.load_string()

    mesh_version = reader.glob_version
    if mesh_version != 0:
        reader.glob_version = 1 if (flags & (1 << 16)) else 2

    positions = reader.load_vector(lambda: reader.load_point3())
    tmp_rig_count = reader.load_uint()
    for _ in range(tmp_rig_count):
        _load_tmp_skinning(reader)

    extra_frames = reader.load_int()
    for _ in range(extra_frames):
        reader.skip_frame()

    verts = reader.load_vector(lambda: _load_vert(reader))
    faces = reader.load_vector(lambda: (
        reader.load_int(),
        reader.load_int(),
        reader.load_int(),
    ))

    reader.glob_version = mesh_version

    resolved_pos: list[tuple[float, float, float]] = []
    normals: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    for pos_idx, normal, uv in verts:
        if 0 <= pos_idx < len(positions):
            resolved_pos.append(positions[pos_idx])
        else:
            resolved_pos.append((0.0, 0.0, 0.0))
        normals.append(normal)
        uvs.append(uv)

    return BrfMeshData(
        name=name,
        material=material,
        positions=resolved_pos,
        normals=normals,
        uvs=uvs,
        faces=faces,
    )


def _skip_mesh_after_name(reader: BrfReader) -> None:
    flags = reader.load_uint()
    mesh_version = reader.glob_version
    if mesh_version != 0:
        reader.glob_version = 1 if (flags & (1 << 16)) else 2
    reader.load_string()  # material
    reader.skip_vector_points()
    tmp_rig_count = reader.load_uint()
    for _ in range(tmp_rig_count):
        _load_tmp_skinning(reader)
    extra = reader.load_int()
    for _ in range(extra):
        reader.skip_frame()
    vert_count = reader.load_uint()
    if reader.glob_version == 0:
        vert_size = 36
    elif reader.glob_version == 1:
        vert_size = 41
    else:
        vert_size = 28
    reader._pos += vert_count * vert_size
    face_count = reader.load_uint()
    reader._pos += face_count * 12
    reader.glob_version = mesh_version


def _skip_mesh(reader: BrfReader) -> None:
    reader.load_string()
    _skip_mesh_after_name(reader)


def _load_material(reader: BrfReader) -> BrfMaterialData:
    name = reader.load_string()
    reader.load_uint()
    reader.load_string()  # shader
    diffuse_a = reader.load_string()
    reader.load_string()  # diffuse_b
    reader.load_string()  # bump
    reader.load_string()  # enviro
    # spec string + 4 floats
    spec_len = struct.unpack_from("<I", reader._data, reader._pos)[0]
    reader._pos += 4 + spec_len + 16
    return BrfMaterialData(name=name, diffuse_a=diffuse_a)


def _skip_material(reader: BrfReader) -> None:
    reader.load_string()
    reader.load_uint()
    for _ in range(5):
        reader.load_string()
    spec_len = struct.unpack_from("<I", reader._data, reader._pos)[0]
    reader._pos += 4 + spec_len + 16


def _scan_mesh_names(path: Path) -> list[str]:
    """BRF içindeki mesh isimlerini okur (geometri yüklemeden)."""
    data = path.read_bytes()
    reader = BrfReader(data)
    names: list[str] = []

    while reader._pos < len(data):
        try:
            token = reader.load_string()
        except (EOFError, struct.error, ValueError):
            break
        if token == "end":
            break
        if token == "rfver ":
            reader.glob_version = reader.load_int()
        elif token == "mesh":
            try:
                count = reader.load_uint()
                for _ in range(count):
                    names.append(reader.load_string())
                    _skip_mesh_after_name(reader)
            except (EOFError, struct.error, ValueError):
                break
        elif token == "material":
            try:
                count = reader.load_uint()
                for _ in range(count):
                    _skip_material(reader)
            except (EOFError, struct.error, ValueError):
                break
        elif token in ("texture", "shader", "skeleton", "skeleton_anim"):
            try:
                count = reader.load_uint()
                for _ in range(count):
                    reader.load_string()
            except (EOFError, struct.error, ValueError):
                break
        else:
            # Unknown section (body, objects, etc.) — stop scanning, keep found names
            break
    return names


def _parse_brf_meshes(path: Path) -> dict[str, BrfMeshData]:
    data = path.read_bytes()
    reader = BrfReader(data)
    meshes: dict[str, BrfMeshData] = {}

    while reader._pos < len(data):
        try:
            token = reader.load_string()
        except (EOFError, struct.error, ValueError):
            break
        if token == "end":
            break
        if token == "rfver ":
            reader.glob_version = reader.load_int()
        elif token == "mesh":
            try:
                count = reader.load_uint()
                for _ in range(count):
                    mesh = _load_mesh(reader)
                    meshes[mesh.name] = mesh
            except (EOFError, struct.error, ValueError):
                break
        elif token == "material":
            try:
                count = reader.load_uint()
                for _ in range(count):
                    _skip_material(reader)
            except (EOFError, struct.error, ValueError):
                break
        elif token in ("texture", "shader", "skeleton", "skeleton_anim"):
            try:
                count = reader.load_uint()
                for _ in range(count):
                    reader.load_string()
            except (EOFError, struct.error, ValueError):
                break
        else:
            # Unknown section (body, objects, etc.) — stop, keep found meshes
            break
    return meshes


def _parse_brf_materials(path: Path) -> dict[str, BrfMaterialData]:
    data = path.read_bytes()
    reader = BrfReader(data)
    materials: dict[str, BrfMaterialData] = {}

    while reader._pos < len(data):
        token = reader.load_string()
        if token == "end":
            break
        if token == "rfver ":
            reader.glob_version = reader.load_int()
        elif token == "material":
            count = reader.load_uint()
            for _ in range(count):
                mat = _load_material(reader)
                materials[mat.name] = mat
        elif token == "mesh":
            count = reader.load_uint()
            for _ in range(count):
                _skip_mesh(reader)
        elif token in ("texture", "shader", "skeleton", "skeleton_anim", "body"):
            count = reader.load_uint()
            for _ in range(count):
                reader.load_string()
        else:
            break
    return materials


def resolve_module_dir(game_root: Path, module_name: str) -> Path:
    """Steam Modules/Native, or LitdumSrc under CampaignMP_Phase_Lityum."""
    name = (module_name or "Native").strip()
    if name.lower() in ("litdum", "litdumsrc", "diplomacy_4.litdum", "diplomacy 4.litdum"):
        lit = game_root / "CampaignMP_Phase_Lityum" / "runtime" / "Modules" / "LitdumSrc"
        if (lit / "item_kinds1.txt").is_file():
            return lit
    steam = game_root / "Modules" / name
    if (steam / "item_kinds1.txt").is_file() or steam.is_dir():
        return steam
    lit = game_root / "CampaignMP_Phase_Lityum" / "runtime" / "Modules" / name
    if lit.is_dir():
        return lit
    return steam


def _module_resource_names(module_dir: Path) -> list[str]:
    ini = module_dir / "module.ini"
    if not ini.is_file():
        return []
    names: list[str] = []
    for line in ini.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\s*load_(?:mod_)?resource\s*=\s*(\S+)", line, re.I)
        if m:
            names.append(m.group(1))
    return names


def _brf_search_paths(game_root: Path, module_name: str, module_dir: Path | None = None) -> list[Path]:
    module_dir = module_dir or resolve_module_dir(game_root, module_name)
    dirs = [
        game_root / "CommonRes",
        module_dir,
        module_dir / "Resource",
        WORKSHOP_LITDUM / "Resource",
    ]
    seen: set[str] = set()
    out: list[Path] = []
    for d in dirs:
        key = str(d).lower()
        if key in seen or not d.is_dir():
            continue
        seen.add(key)
        out.append(d)
    return out


def _mesh_index_path(module_name: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9]+", "_", module_name or "Native").strip("_") or "Native"
    return BASE_DIR / "assets" / f"mesh_index_{safe}.json"


def _find_brf(base_dirs: list[Path], resource: str) -> Path | None:
    for base in base_dirs:
        for name in (f"{resource}.brf", f"{resource}.BRF"):
            path = base / name
            if path.is_file():
                return path
    return None


@lru_cache(maxsize=8)
def _load_mesh_index(game_root: str, module_name: str, module_dir: str = "") -> dict[str, str]:
    cache_key = f"{game_root}|{module_name}|{module_dir}"
    cache_path = _mesh_index_path(module_name)
    for path in (cache_path, MESH_INDEX_PATH):
        if not path.is_file():
            continue
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            if cached.get("_key") == cache_key:
                return cached.get("meshes", {})
        except (json.JSONDecodeError, OSError):
            pass

    root = Path(game_root)
    mod_dir = Path(module_dir) if module_dir else resolve_module_dir(root, module_name)
    base_dirs = _brf_search_paths(root, module_name, mod_dir)
    resources = _module_resource_names(mod_dir)
    index: dict[str, str] = {}

    for resource in resources:
        brf_path = _find_brf(base_dirs, resource)
        if not brf_path:
            continue
        try:
            for name in _scan_mesh_names(brf_path):
                index[name] = str(brf_path)
        except (EOFError, struct.error, UnicodeDecodeError, TypeError, ValueError):
            continue

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps({"_key": cache_key, "meshes": index}, ensure_ascii=False, indent=0),
        encoding="utf-8",
    )
    return index


@lru_cache(maxsize=8)
def _materials_for_brf(brf_path: str) -> dict[str, BrfMaterialData]:
    return _parse_brf_materials(Path(brf_path))


class WarbandBrfCatalog:
    def __init__(
        self,
        game_root: Path,
        module_name: str = "Native",
        module_dir: Path | None = None,
    ):
        self.game_root = game_root
        self.module_name = module_name
        self.module_dir = module_dir or resolve_module_dir(game_root, module_name)
        self._mesh_index = _load_mesh_index(
            str(game_root), module_name, str(self.module_dir)
        )
        self._mesh_cache: dict[str, BrfMeshData] = {}
        self._material_cache: dict[str, BrfMaterialData] = {}

    def mesh_path(self, mesh_name: str) -> Path | None:
        rel = self._mesh_index.get(mesh_name)
        return Path(rel) if rel else None

    def load_mesh(self, mesh_name: str) -> BrfMeshData | None:
        if mesh_name in self._mesh_cache:
            return self._mesh_cache[mesh_name]

        # Direct lookup
        brf_path = self.mesh_path(mesh_name)
        if not brf_path:
            # Try LOD variants (Warband appends .24, .0, etc.)
            for suffix in (".24", ".0", ".4", ".8", ".16", ".40"):
                brf_path = self.mesh_path(mesh_name + suffix)
                if brf_path:
                    break

        if not brf_path:
            return None

        meshes = _parse_brf_meshes(brf_path)
        self._mesh_cache.update(meshes)

        # Return exact or first LOD variant
        if mesh_name in self._mesh_cache:
            return self._mesh_cache[mesh_name]
        for suffix in (".24", ".0", ".4", ".8", ".16", ".40"):
            if mesh_name + suffix in self._mesh_cache:
                return self._mesh_cache[mesh_name + suffix]
        return None

    def texture_for_material(
        self, material_name: str, mesh_brf: Path | None = None
    ) -> str | None:
        if material_name in self._material_cache:
            return self._material_cache[material_name].diffuse_a or None
        search: list[Path] = []
        if mesh_brf and mesh_brf.is_file():
            search.append(mesh_brf)
        materials_brf = _find_brf(
            _brf_search_paths(self.game_root, self.module_name, self.module_dir),
            "materials",
        )
        if materials_brf:
            search.append(materials_brf)
        for path in search:
            try:
                self._material_cache.update(_materials_for_brf(str(path)))
            except (EOFError, struct.error, UnicodeDecodeError, TypeError, ValueError, OSError):
                continue
            mat = self._material_cache.get(material_name)
            if mat and mat.diffuse_a:
                return mat.diffuse_a
        for rel in dict.fromkeys(self._mesh_index.values()):
            path = Path(rel)
            if not path.is_file() or path in search:
                continue
            try:
                self._material_cache.update(_materials_for_brf(str(path)))
            except (EOFError, struct.error, UnicodeDecodeError, TypeError, ValueError, OSError):
                continue
            mat = self._material_cache.get(material_name)
            if mat and mat.diffuse_a:
                return mat.diffuse_a
        mat = self._material_cache.get(material_name)
        return mat.diffuse_a if mat else None
