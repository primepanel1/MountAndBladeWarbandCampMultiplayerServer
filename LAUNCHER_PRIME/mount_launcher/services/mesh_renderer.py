"""Eşya ikonları — BRF mesh'ten face-textured yazılım render + yedek siluet."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from mount_launcher.services.brf_reader import BrfMeshData

ICON_SIZE = 128


def _load_dds_rgba(path: Path) -> np.ndarray | None:
    try:
        img = Image.open(path).convert("RGBA")
        return np.asarray(img, dtype=np.uint8)
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Face-textured software rasterizer
# ---------------------------------------------------------------------------

def _best_angles(positions: np.ndarray) -> tuple[float, float]:
    """Choose isometric camera angles based on mesh shape (thin=side view)."""
    dims = positions.max(axis=0) - positions.min(axis=0)
    longest = int(dims.argmax())
    aspect = float(dims.max() / max(dims[dims.argsort()[1]], 1e-6))
    if aspect > 5.0:
        # Long thin object — rotate so the long axis fills screen height
        if longest == 2:   # Z-axis long (bow, sword, lance)
            return 80.0, 8.0
        elif longest == 0:  # X-axis long
            return 5.0, 80.0
        else:               # Y-axis long (uncommon)
            return 15.0, 5.0
    return 20.0, 15.0  # default isometric


def _rot_matrix(angle_y_deg: float, angle_x_deg: float) -> np.ndarray:
    ry = np.deg2rad(angle_y_deg)
    rx = np.deg2rad(angle_x_deg)
    Ry = np.array([
        [np.cos(ry), 0, np.sin(ry)],
        [0,          1, 0          ],
        [-np.sin(ry),0, np.cos(ry) ],
    ], dtype=np.float32)
    Rx = np.array([
        [1, 0,           0          ],
        [0, np.cos(rx), -np.sin(rx) ],
        [0, np.sin(rx),  np.cos(rx) ],
    ], dtype=np.float32)
    return Rx @ Ry


def _render_mesh_icon(
    mesh: BrfMeshData,
    texture: np.ndarray | None,
    size: int = ICON_SIZE,
    angle_y: float | None = None,
    angle_x: float | None = None,
) -> Image.Image | None:
    """Face-textured render with painter's algorithm + diffuse shading."""
    if not mesh.positions or not mesh.faces:
        return None

    pos = np.array(mesh.positions, dtype=np.float32)   # (V, 3)
    faces = np.array(mesh.faces, dtype=np.int32)        # (F, 3)
    uvs = np.array(mesh.uvs, dtype=np.float32) if mesh.uvs else None  # (V, 2)

    # Validate face indices
    valid = (faces >= 0).all(axis=1) & (faces < len(pos)).all(axis=1)
    faces = faces[valid]
    if len(faces) == 0:
        return None

    # Normalize: center + scale so longest bbox edge = 1
    bbox_min = pos.min(axis=0)
    bbox_max = pos.max(axis=0)
    center = (bbox_min + bbox_max) * 0.5
    extent = float((bbox_max - bbox_min).max())
    if extent < 1e-6:
        return None
    norm = (pos - center) / (extent * 0.58)  # fills ~86% of [-1,1]

    # Pick camera angles automatically if not supplied
    if angle_y is None or angle_x is None:
        angle_y, angle_x = _best_angles(pos)

    # Rotate to isometric-ish view
    R = _rot_matrix(angle_y, angle_x)
    rot = norm @ R.T  # (V, 3)

    # Orthographic → screen coords
    margin = 0.06
    half = size * (1 - 2 * margin) / 2
    cx = cy = size / 2.0
    sx = rot[:, 0] * half + cx
    sy = -rot[:, 1] * half + cy  # flip Y (screen down = mesh down)

    # Per-face data
    f0, f1, f2 = faces[:, 0], faces[:, 1], faces[:, 2]
    v0r, v1r, v2r = rot[f0], rot[f1], rot[f2]

    # Face normals
    edge1 = v1r - v0r
    edge2 = v2r - v0r
    normals = np.cross(edge1, edge2)  # (F, 3)
    nlen = np.linalg.norm(normals, axis=1, keepdims=True)
    nlen = np.where(nlen < 1e-8, 1.0, nlen)
    normals /= nlen

    # Diffuse + ambient
    light = np.array([0.35, 0.75, 0.55], dtype=np.float32)
    light /= np.linalg.norm(light)
    diffuse = np.clip(normals @ light, 0.0, 1.0)   # (F,)
    ambient = 0.38
    brightness = ambient + (1.0 - ambient) * diffuse  # (F,)

    # Depth sort (painter's — back to front)
    face_z = rot[faces, 2].mean(axis=1)
    order = np.argsort(-face_z)

    # Prepare texture lookup
    th = tw = 0
    if texture is not None:
        th, tw = texture.shape[:2]

    # Per-face UV centroid
    if uvs is not None and len(uvs) > 0:
        uv_c = (uvs[f0] + uvs[f1] + uvs[f2]) / 3.0  # (F, 2)
        uv_c = uv_c % 1.0
    else:
        uv_c = None

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    for fi in order:
        f = faces[fi]
        pts = [
            (float(sx[f[0]]), float(sy[f[0]])),
            (float(sx[f[1]]), float(sy[f[1]])),
            (float(sx[f[2]]), float(sy[f[2]])),
        ]

        # Skip degenerate (zero-area) triangles
        dx1 = pts[1][0] - pts[0][0]; dy1 = pts[1][1] - pts[0][1]
        dx2 = pts[2][0] - pts[0][0]; dy2 = pts[2][1] - pts[0][1]
        if abs(dx1 * dy2 - dx2 * dy1) < 0.5:
            continue

        # Base color
        if texture is not None and uv_c is not None and th > 0:
            u = float(uv_c[fi, 0])
            v = float(uv_c[fi, 1])
            tx = min(int(u * tw), tw - 1)
            ty = min(int(v * th), th - 1)
            cr, cg, cb, ca = (
                int(texture[ty, tx, 0]),
                int(texture[ty, tx, 1]),
                int(texture[ty, tx, 2]),
                int(texture[ty, tx, 3]),
            )
            if ca < 20:
                continue
        else:
            cr, cg, cb = 168, 142, 96

        # Apply lighting
        bri = float(brightness[fi])
        r = min(255, int(cr * bri))
        g = min(255, int(cg * bri))
        b = min(255, int(cb * bri))

        draw.polygon(pts, fill=(r, g, b, 255))

    return img


def _render_hull_icon(
    mesh: BrfMeshData,
    texture: np.ndarray | None,
    size: int = ICON_SIZE,
) -> Image.Image | None:
    """Silhouette render for thin/elongated meshes.

    Projects to 2D, takes convex hull, then Gaussian-expands the silhouette
    so even hair-thin weapons (sword, bow, lance) become visible icons.
    """
    try:
        from scipy.spatial import ConvexHull
    except ImportError:
        return None

    pos = np.array(mesh.positions, dtype=np.float32)
    if len(pos) < 4:
        return None

    bbox_min = pos.min(axis=0)
    bbox_max = pos.max(axis=0)
    center   = (bbox_min + bbox_max) * 0.5
    extent   = float((bbox_max - bbox_min).max())
    if extent < 1e-6:
        return None

    # For very thin items, use a diagonal 45° view so the object fills the icon
    dims = bbox_max - bbox_min
    aspect = float(dims.max() / max(sorted(dims)[1], 1e-6))
    if aspect > 4.0:
        # Diagonal "showcase" angle — item fills the icon diagonally
        angle_y, angle_x = 30.0, 35.0
    else:
        angle_y, angle_x = _best_angles(pos)

    norm = (pos - center) / (extent * 0.60)
    R    = _rot_matrix(angle_y, angle_x)
    rot  = norm @ R.T

    margin = 0.06
    half = size * (1 - 2 * margin) / 2
    cx_s = cy_s = size / 2.0
    sx = rot[:, 0] * half + cx_s
    sy = -rot[:, 1] * half + cy_s

    pts2d = np.stack([sx, sy], axis=1)
    try:
        hull = ConvexHull(pts2d)
    except Exception:
        return None

    hull_pts = [(float(pts2d[i, 0]), float(pts2d[i, 1])) for i in hull.vertices]
    if len(hull_pts) < 3:
        return None

    # Draw raw hull onto mask layer
    mask_img = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask_img).polygon(hull_pts, fill=255)

    # Compute coverage; if mask is thin, expand by Gaussian blur + threshold
    mask_arr = np.asarray(mask_img, dtype=np.uint8)
    coverage = float((mask_arr > 0).mean())

    if coverage < 0.04:
        # Expand thin silhouette so it becomes visible
        blur_r = max(4, int(size * 0.07))
        mask_img = mask_img.filter(ImageFilter.GaussianBlur(radius=blur_r))
        mask_arr = np.asarray(mask_img)
        threshold = mask_arr.max() * 0.25 if mask_arr.max() > 0 else 64
        mask_arr = np.where(mask_arr >= threshold, 255, 0).astype(np.uint8)
        mask_img = Image.fromarray(mask_arr, "L")

    # Average texture color for fill
    base = sample_mesh_color(mesh, texture)
    fr, fg, fb = base

    # Build RGBA: colored fill + highlight
    result = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    color_layer = Image.new("RGB", (size, size), (fr, fg, fb))

    # Highlight: lighter upper half
    hi_r, hi_g, hi_b = min(255, fr + 55), min(255, fg + 55), min(255, fb + 55)
    dk_r, dk_g, dk_b = max(0, fr - 45), max(0, fg - 45), max(0, fb - 45)

    for y in range(size):
        t = y / size
        row_r = int(hi_r * (1 - t) + dk_r * t)
        row_g = int(hi_g * (1 - t) + dk_g * t)
        row_b = int(hi_b * (1 - t) + dk_b * t)
        ImageDraw.Draw(color_layer).line(
            [(0, y), (size - 1, y)], fill=(row_r, row_g, row_b)
        )

    result = Image.merge("RGBA", (*color_layer.split(), mask_img))

    # Gold outline
    draw_res = ImageDraw.Draw(result)
    draw_res.polygon(hull_pts, outline=(210, 175, 50, 220))

    return result


def sample_mesh_color(mesh: BrfMeshData, texture: np.ndarray | None) -> tuple[int, int, int]:
    if texture is not None and mesh.uvs:
        th, tw = texture.shape[:2]
        u = float(np.mean([uv[0] for uv in mesh.uvs])) % 1.0
        v = float(np.mean([uv[1] for uv in mesh.uvs])) % 1.0
        tx = min(int(u * tw) % tw, tw - 1)
        ty = min(int(v * th) % th, th - 1)
        r = int(texture[ty, tx, 0])
        g = int(texture[ty, tx, 1])
        b = int(texture[ty, tx, 2])
        a = int(texture[ty, tx, 3])
        if a > 20 and (r + g + b) > 30:
            return r, g, b
    return 168, 142, 96


# ---------------------------------------------------------------------------
# Stylized silhouette (fallback — no mesh)
# ---------------------------------------------------------------------------

def _category(item_id: str, item_name: str) -> str:
    text = f"{item_id} {item_name}".lower()
    rules = (
        ("helmet", ("helmet", "mask", "hood", "cap", "helm")),
        ("armor",  ("armor", "brigandine", "robe", "outfit", "plate", "mail", "surcoat")),
        ("boot",   ("boot", "greaves", "chausses")),
        ("glove",  ("gauntlet", "glove", "mitten")),
        ("horse",  ("horse", "courser", "charger", "saddle", "mount")),
        ("bow",    ("bow",)),
        ("arrow",  ("arrow", "bolt", "quiver")),
        ("sword",  ("sword", "blade", "scimitar", "katana", "sabre")),
        ("axe",    ("axe", "cleaver", "pick")),
        ("spear",  ("spear", "lance", "pike", "javelin")),
        ("shield", ("shield",)),
        ("food",   ("bread", "meat", "grain", "cheese", "food", "fruit")),
    )
    for cat, keys in rules:
        if any(k in text for k in keys):
            return cat
    return "generic"


def _stylized_fallback(item_id: str, item_name: str, size: int) -> Image.Image:
    """Draw a recognisable silhouette when no BRF mesh is available."""
    from PyQt5.QtCore import Qt, QPoint
    from PyQt5.QtGui import (
        QColor, QImage, QLinearGradient, QPainter, QPen, QPixmap,
    )

    cat = _category(item_id, item_name)
    base = (168, 142, 96)

    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)

    pad = 6
    side = size - pad * 2
    p.setPen(QPen(QColor(212, 175, 55, 200), 2))
    p.setBrush(QColor(28, 22, 16, 210))
    p.drawRoundedRect(pad, pad, side, side, 8, 8)

    fill  = QColor(base[0], base[1], base[2], 255)
    dark  = QColor(max(0, base[0] - 45), max(0, base[1] - 45), max(0, base[2] - 45), 255)
    light = QColor(min(255, base[0] + 35), min(255, base[1] + 35), min(255, base[2] + 35), 255)
    grad = QLinearGradient(0, pad, 0, size - pad)
    grad.setColorAt(0.0, light)
    grad.setColorAt(1.0, dark)
    p.setPen(QPen(QColor(255, 255, 255, 60), 1))
    p.setBrush(grad)

    cx, cy = size // 2, size // 2
    if cat == "helmet":
        p.drawEllipse(cx - 34, cy - 38, 68, 58)
        p.drawRect(cx - 28, cy - 8, 56, 22)
    elif cat == "armor":
        p.drawRoundedRect(cx - 30, cy - 34, 60, 72, 10, 10)
        p.drawRect(cx - 22, cy - 26, 44, 48)
    elif cat == "boot":
        p.drawRoundedRect(cx - 22, cy - 10, 26, 44, 6, 6)
        p.drawRoundedRect(cx - 4, cy - 10, 26, 44, 6, 6)
    elif cat == "glove":
        p.drawEllipse(cx - 34, cy - 18, 68, 40)
    elif cat == "horse":
        p.setBrush(fill)
        p.drawEllipse(cx - 38, cy - 8, 76, 36)
        p.drawEllipse(cx - 18, cy - 32, 36, 36)
    elif cat == "bow":
        p.setPen(QPen(fill, 4))
        p.drawArc(cx - 30, cy - 36, 60, 72, 60 * 16, 240 * 16)
        p.drawLine(cx - 8, cy - 34, cx - 8, cy + 34)
    elif cat == "arrow":
        p.setPen(QPen(fill, 3))
        p.drawLine(cx, cy - 36, cx, cy + 36)
        p.drawLine(cx - 12, cy - 28, cx, cy - 36)
        p.drawLine(cx + 12, cy - 28, cx, cy - 36)
    elif cat in ("sword", "axe", "spear"):
        p.setPen(QPen(fill, 4))
        p.drawLine(cx, cy - 38, cx, cy + 30)
        if cat == "sword":
            p.drawLine(cx - 18, cy + 8, cx + 18, cy + 8)
        elif cat == "axe":
            p.setBrush(fill)
            p.drawPolygon(
                QPoint(cx + 6, cy - 20),
                QPoint(cx + 34, cy - 8),
                QPoint(cx + 6, cy + 4),
            )
        else:
            p.drawLine(cx - 10, cy + 30, cx + 10, cy + 30)
    elif cat == "shield":
        p.drawRoundedRect(cx - 26, cy - 34, 52, 68, 12, 12)
    elif cat == "food":
        p.drawEllipse(cx - 28, cy - 16, 56, 36)
    else:
        p.drawRoundedRect(cx - 26, cy - 26, 52, 52, 10, 10)

    p.end()
    qimg = pm.toImage().convertToFormat(QImage.Format_RGBA8888)
    ptr = qimg.bits()
    ptr.setsize(qimg.byteCount())
    return Image.frombytes("RGBA", (size, size), bytes(ptr), "raw", "RGBA")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def render_stylized_icon(
    item_id: str,
    item_name: str,
    mesh: BrfMeshData | None = None,
    texture: np.ndarray | None = None,
    size: int = ICON_SIZE,
) -> Image.Image:
    """Return a PIL RGBA icon.  Uses face-textured render when mesh present."""
    rendered: Image.Image | None = None
    if mesh is not None:
        rendered = _render_mesh_icon(mesh, texture, size)

        # If very low coverage, fall back to convex-hull silhouette
        if rendered is not None:
            arr = np.asarray(rendered)
            if float((arr[:, :, 3] > 0).mean()) < 0.03:
                rendered = None

        if rendered is None:
            rendered = _render_hull_icon(mesh, texture, size)

    if rendered is not None:
        return rendered

    return _stylized_fallback(item_id, item_name, size)


def _slot_background(size: int) -> Image.Image:
    from PIL import ImageDraw as ID
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ID.Draw(img)
    pad = 3
    d.rounded_rectangle(
        [pad, pad, size - pad - 1, size - pad - 1],
        radius=7,
        fill=(22, 17, 12, 230),
        outline=(180, 145, 40, 200),
        width=2,
    )
    return img


def _vignette(size: int) -> Image.Image:
    """Soft dark vignette over the rendered icon."""
    from PIL import ImageDraw as ID
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    steps = 14
    for i in range(steps):
        t = i / steps
        alpha = int(80 * (1 - t) ** 2)
        pad = i * 2
        ID.Draw(img).rounded_rectangle(
            [pad, pad, size - pad - 1, size - pad - 1],
            radius=max(1, 7 - i),
            fill=(0, 0, 0, 0),
            outline=(0, 0, 0, alpha),
            width=1,
        )
    return img


# Eski API — backward compat
def render_mesh_icon(
    mesh: BrfMeshData,
    size: int = ICON_SIZE,
    texture: np.ndarray | None = None,
    item_id: str = "",
    item_name: str = "",
) -> Image.Image:
    return render_stylized_icon(item_id, item_name, mesh, texture, size)
