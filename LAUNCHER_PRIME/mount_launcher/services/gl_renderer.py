"""Hardware OpenGL icon renderer using moderngl.

Renders a Warband BRF mesh with its DDS texture exactly as the game would,
using an orthographic camera at a fixed isometric viewpoint.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from mount_launcher.services.brf_reader import BrfMeshData

# ── GLSL shaders ─────────────────────────────────────────────────────────────

_VERT_SRC = """
#version 330
uniform mat4 mvp;
uniform mat3 normal_mat;

in vec3 in_pos;
in vec2 in_uv;
in vec3 in_normal;

out vec2 v_uv;
out float v_light;

void main() {
    gl_Position = mvp * vec4(in_pos, 1.0);
    v_uv = in_uv;

    // Use absolute normal so back-faces are lit too (double-sided)
    vec3 n = normalize(normal_mat * in_normal);
    if (dot(n, vec3(0.0, 0.0, 1.0)) < 0.0) n = -n;

    // Three-point lighting similar to Warband's item preview
    vec3 key   = normalize(vec3( 0.4,  0.7,  0.6));
    vec3 fill  = normalize(vec3(-0.5,  0.4,  0.5));
    vec3 rim   = normalize(vec3( 0.2, -0.5, -0.6));

    float key_i  = max(dot(n, key),  0.0) * 0.80;
    float fill_i = max(dot(n, fill), 0.0) * 0.35;
    float rim_i  = max(dot(n, rim),  0.0) * 0.15;
    float ambient = 0.48;
    v_light = clamp(ambient + key_i + fill_i + rim_i, 0.0, 1.25);
}
"""

_FRAG_SRC = """
#version 330
uniform sampler2D tex;
uniform bool use_texture;

in vec2 v_uv;
in float v_light;

out vec4 out_color;

void main() {
    vec4 base;
    if (use_texture) {
        base = texture(tex, v_uv);
        // Warband DDS: alpha = specular mask, not transparency.
        // Discard only truly zero-alpha cutout pixels.
        if (base.a < 0.02 && base.r < 0.02 && base.g < 0.02 && base.b < 0.02) discard;
    } else {
        base = vec4(0.66, 0.56, 0.37, 1.0);
    }
    out_color = vec4(base.rgb * v_light, 1.0);  // always fully opaque
}
"""

# ── Matrix helpers ────────────────────────────────────────────────────────────

def _ortho(l, r, b, t, near, far) -> np.ndarray:
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = 2.0 / (r - l)
    m[1, 1] = 2.0 / (t - b)
    m[2, 2] = -2.0 / (far - near)
    m[3, 3] = 1.0
    m[0, 3] = -(r + l) / (r - l)
    m[1, 3] = -(t + b) / (t - b)
    m[2, 3] = -(far + near) / (far - near)
    return m


def _rot_y(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([
        [c,  0, s, 0],
        [0,  1, 0, 0],
        [-s, 0, c, 0],
        [0,  0, 0, 1],
    ], dtype=np.float32)


def _rot_x(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([
        [1, 0,  0, 0],
        [0, c, -s, 0],
        [0, s,  c, 0],
        [0, 0,  0, 1],
    ], dtype=np.float32)


def _scale4(sx, sy, sz) -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = sx; m[1, 1] = sy; m[2, 2] = sz
    return m


def _translate4(tx, ty, tz) -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[0, 3] = tx; m[1, 3] = ty; m[2, 3] = tz
    return m


# ── Per-item angle presets ────────────────────────────────────────────────────

def _view_angles(positions: np.ndarray, item_type: int = 0) -> tuple[float, float]:
    """Choose camera angles from raw BRF mesh geometry + optional item type hint.

    The renderer uses _rot_y(angle_y) and _rot_x(-angle_x).
    Camera looks along -Z, so faces with +Z normals are visible by default.

    item_type values (from item_kinds1.txt flags):
      1=horse, 2=1h_wpn, 3=2h_wpn, 4=polearm, 5=arrows, 6=bolts,
      7=shield, 8=bow, 9=crossbow, 10=thrown,
      11=goods, 12=head_armor, 13=body_armor, 14=foot_armor, 15=hand_armor
    """
    # ── Type-based presets (highest priority) ────────────────────────────────
    if item_type == 1:      # horse / animal — 3/4 front-left shows full body
        return 45.0, 15.0
    if item_type == 12:     # head armour
        return 180.0, 255.0
    if item_type == 13:     # body armour — front-ish, slight 3/4
        return 18.0, 8.0
    if item_type == 14:     # boots
        return 30.0, 20.0
    if item_type == 15:     # gloves
        return 35.0, 25.0
    if item_type in (2, 3, 10):  # 1h / 2h / thrown — blade diagonal
        return 35.0, 28.0
    if item_type == 4:      # polearm
        return 40.0, 32.0
    if item_type in (5, 6):  # arrows / bolts (quiver)
        return 40.0, 25.0
    if item_type in (8, 9):  # bow / crossbow
        return 20.0, 25.0
    if item_type == 7:      # shield — face toward camera
        return 12.0, -80.0

    dims = positions.max(axis=0) - positions.min(axis=0)   # (dx, dy, dz)
    sorted_dims = np.sort(dims)                             # ascending
    longest  = int(dims.argmax())
    shortest = int(dims.argmin())
    ratio_long = float(sorted_dims[2] / max(sorted_dims[1], 1e-6))   # longest ÷ middle
    ratio_flat = float(sorted_dims[2] / max(sorted_dims[0], 1e-6))   # longest ÷ shortest

    # ── Elongated (sword, lance, bow) ─────────────────────────────────────────
    if ratio_long > 5.0 and longest == 2:      # long along Z (blade runs depth-wise)
        return 30.0, 30.0
    if ratio_long > 5.0:                        # long along X or Y
        return 15.0, 30.0

    # ── Flat with Y as thin axis: round shield, kite shield ──────────────────
    # Face normals point in ±Y.  _rot_x(80°) rotates -Y → -Z (toward camera).
    # angle_x = -80  →  Rx = _rot_x(-(-80)) = _rot_x(80°)  ✓
    if ratio_flat > 2.5 and shortest == 1:
        return 12.0, -80.0

    # ── Default isometric (armour, greaves, food…) ───────────────────────────
    return 22.0, 18.0


# ── Main render function ──────────────────────────────────────────────────────

_ctx = None          # reused across calls
_prog = None


def _get_ctx():
    global _ctx, _prog
    if _ctx is None:
        import moderngl
        _ctx = moderngl.create_standalone_context()
        _ctx.enable(moderngl.DEPTH_TEST)
        _prog = _ctx.program(vertex_shader=_VERT_SRC, fragment_shader=_FRAG_SRC)
    return _ctx, _prog


def render_item_icon_gl(
    mesh: "BrfMeshData",
    texture_rgba: np.ndarray | None,
    size: int = 128,
    angle_y: float | None = None,
    angle_x: float | None = None,
) -> "Image.Image | None":
    """Render mesh with hardware OpenGL. Returns PIL RGBA image or None.

    angle_y: horizontal rotation in degrees (None = auto from mesh shape)
    angle_x: vertical tilt in degrees     (None = auto from mesh shape)
    """
    try:
        from PIL import Image
        import moderngl

        ctx, prog = _get_ctx()

        # ── Geometry ──────────────────────────────────────────────────────────
        positions = np.array(mesh.positions, dtype=np.float32)   # (V, 3)
        normals   = np.array(mesh.normals,   dtype=np.float32)   # (V, 3)
        uvs       = np.array(mesh.uvs,       dtype=np.float32)   # (V, 2)
        faces     = np.array(mesh.faces,     dtype=np.uint32)    # (F, 3)

        if len(positions) == 0 or len(faces) == 0:
            return None

        # Validate indices
        valid = (faces < len(positions)).all(axis=1)
        faces = faces[valid]
        if len(faces) == 0:
            return None

        # Normalize mesh to fit in [-1, 1]^3
        bbox_min = positions.min(axis=0)
        bbox_max = positions.max(axis=0)
        center   = (bbox_min + bbox_max) * 0.5
        dims     = bbox_max - bbox_min
        extent   = float(dims.max())
        if extent < 1e-8:
            return None

        # Inflate hair-thin axes so swords/lances stay visible in a 128px icon
        min_frac = 0.10
        inflate = np.ones(3, dtype=np.float32)
        for i in range(3):
            frac = float(dims[i] / extent)
            if 0.0 < frac < min_frac:
                inflate[i] = min_frac / frac

        scale = 1.0 / (extent * 0.55)
        T = _translate4(-center[0], -center[1], -center[2])
        S = _scale4(scale * float(inflate[0]), scale * float(inflate[1]), scale * float(inflate[2]))

        # Use provided angles or fall back to auto-detection
        if angle_y is None or angle_x is None:
            auto_y, auto_x = _view_angles(positions)
            if angle_y is None:
                angle_y = auto_y
            if angle_x is None:
                angle_x = auto_x
        Ry  = _rot_y(angle_y)
        Rx  = _rot_x(-angle_x)      # negative = tilt top toward viewer

        # Fit orthographic frustum to the projected XY AABB (fills the icon)
        model = Rx @ Ry @ S @ T
        ones = np.ones((len(positions), 1), dtype=np.float32)
        hom = np.hstack([positions, ones]) @ model.T
        half_x = float(np.max(np.abs(hom[:, 0])))
        half_y = float(np.max(np.abs(hom[:, 1])))
        pad = 1.08 * max(half_x, half_y, 1e-4)
        ortho = _ortho(-pad, pad, -pad, pad, -10.0, 10.0)

        mvp = ortho @ model
        # Normal matrix (inverse-transpose of upper-left 3×3)
        model33 = model[:3, :3]
        try:
            normal_mat = np.linalg.inv(model33).T.astype(np.float32)
        except np.linalg.LinAlgError:
            normal_mat = model33.astype(np.float32)

        # Interleave: pos(3) + uv(2) + normal(3) = 8 floats per vertex
        vertex_data = np.hstack([positions, uvs, normals]).astype(np.float32)
        index_data  = faces.astype(np.uint32).flatten()

        vbo = ctx.buffer(vertex_data.tobytes())
        ibo = ctx.buffer(index_data.tobytes())
        vao = ctx.vertex_array(
            prog,
            [(vbo, "3f 2f 3f", "in_pos", "in_uv", "in_normal")],
            index_buffer=ibo,
            index_element_size=4,
        )

        # ── Texture ──────────────────────────────────────────────────────────
        use_tex = False
        gl_tex  = None
        if texture_rgba is not None:
            th, tw = texture_rgba.shape[:2]
            gl_tex = ctx.texture((tw, th), 4, texture_rgba.tobytes())
            gl_tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            gl_tex.build_mipmaps()
            gl_tex.use(location=0)
            use_tex = True

        # ── Framebuffer ───────────────────────────────────────────────────────
        fbo = ctx.framebuffer(
            color_attachments=[ctx.texture((size, size), 4)],
            depth_attachment=ctx.depth_renderbuffer((size, size)),
        )
        fbo.use()
        fbo.clear(0.0, 0.0, 0.0, 0.0)

        # ── Uniforms ─────────────────────────────────────────────────────────
        prog["mvp"].write(mvp.T.tobytes())                     # column-major
        prog["normal_mat"].write(normal_mat.tobytes())
        prog["tex"] = 0
        prog["use_texture"] = use_tex

        vao.render()

        # ── Read pixels ───────────────────────────────────────────────────────
        raw = fbo.read(components=4, dtype="f1")
        img = Image.frombytes("RGBA", (size, size), raw)
        # Flip vertically (OpenGL origin = bottom-left)
        img = img.transpose(Image.FLIP_TOP_BOTTOM)

        # Cleanup
        vao.release(); vbo.release(); ibo.release()
        fbo.color_attachments[0].release()
        fbo.depth_attachment.release()
        fbo.release()
        if gl_tex:
            gl_tex.release()

        # Check coverage; thin weapons (bow, sword) are naturally sparse
        arr = np.asarray(img)
        cov = float((arr[:, :, 3] > 10).mean())
        if cov < 0.002:
            return None

        # Warband armor DDS are often very dark; lift midtones for icon readability
        opaque = arr[:, :, 3] > 10
        if opaque.any():
            mean_rgb = float(arr[:, :, :3][opaque].mean())
            if mean_rgb < 55.0 and mean_rgb > 0.5:
                boost = min(2.4, 70.0 / mean_rgb)
                lifted = np.clip(arr[:, :, :3].astype(np.float32) * boost, 0, 255).astype(np.uint8)
                arr = arr.copy()
                arr[:, :, :3] = lifted
                img = Image.fromarray(arr, "RGBA")

        return img

    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        return None


def render_character_gl(
    layers: "list[tuple[BrfMeshData, np.ndarray | None, np.ndarray | None]]",
    size: int = 420,
    angle_y: float = 0.0,
    angle_x: float = 8.0,
    ortho_bounds: "tuple[float,float,float,float] | None" = None,
    render_w: "int | None" = None,
    render_h: "int | None" = None,
    fit_slack: float = 0.60,
) -> "Image.Image | None":
    """Render multiple BRF meshes together (character portrait).

    layers: list of (BrfMeshData, texture_rgba_or_None, offset_xyz_or_None).
      offset_xyz is a length-3 float array added to every vertex before the
      global MVP, used to move head-space meshes up to sit on the body.
    angle_y: horizontal Y-rotation of the whole character.
    angle_x: vertical tilt (positive = tilt top toward viewer).
    ortho_bounds: (left, right, bottom, top) in normalised world space.
      None → auto-fit the full character.  Pass a custom tuple to crop
      to a portrait sub-region (e.g. waist-up with arms cropped).
    render_w / render_h: output dimensions. When both are given the
      ortho_bounds are automatically aspect-ratio-corrected so that the
      world is not distorted.  Defaults to size × size (square).
    fit_slack: larger = smaller character in frame (inventory ~0.90).
    """
    try:
        from PIL import Image
        import moderngl

        ctx, prog = _get_ctx()

        # ── Compute global bounding box across all meshes ─────────────────────
        all_pos: list[np.ndarray] = []
        layer_data = []
        for entry in layers:
            mesh, tex_rgba = entry[0], entry[1]
            offset = entry[2] if len(entry) > 2 else None
            if not mesh.positions or not mesh.faces:
                continue
            pos = np.array(mesh.positions, dtype=np.float32)
            nor = np.array(mesh.normals,   dtype=np.float32)
            uvs = np.array(mesh.uvs,       dtype=np.float32)
            faces = np.array(mesh.faces,   dtype=np.uint32)
            valid = (faces < len(pos)).all(axis=1)
            faces = faces[valid]
            if len(faces) == 0:
                continue
            if offset is not None:
                pos = pos + np.asarray(offset, dtype=np.float32)
            all_pos.append(pos)
            layer_data.append((pos, nor, uvs, faces, tex_rgba))

        if not layer_data:
            return None

        combined = np.vstack(all_pos)
        bbox_min = combined.min(axis=0)
        bbox_max = combined.max(axis=0)
        center   = (bbox_min + bbox_max) * 0.5
        extent   = float((bbox_max - bbox_min).max())
        if extent < 1e-8:
            return None
        slack = max(0.45, float(fit_slack))
        scale = 1.0 / (extent * slack)

        T  = _translate4(-center[0], -center[1], -center[2])
        S  = _scale4(scale, scale, scale)
        Ry = _rot_y(angle_y)
        Rx = _rot_x(-angle_x)

        out_w = render_w if render_w else size
        out_h = render_h if render_h else size

        if ortho_bounds is not None:
            l, r, b, t = ortho_bounds
            # When both dimensions given, correct ortho so world is undistorted:
            # map the specified bounds to the output pixel dimensions.
            if render_w and render_h:
                cx   = (l + r) * 0.5
                cy   = (b + t) * 0.5
                half = max((r - l), (t - b)) * 0.5
                ar   = out_w / out_h
                l, r = cx - half * ar, cx + half * ar
                b, t = cy - half,      cy + half
        else:
            ar   = out_w / out_h
            l, r = -1.1 * ar, 1.1 * ar
            b, t = -1.1, 1.1
        ortho     = _ortho(l, r, b, t, -10.0, 10.0)
        mvp       = ortho @ Rx @ Ry @ S @ T
        model33   = (Rx @ Ry @ S @ T)[:3, :3]
        try:
            normal_mat = np.linalg.inv(model33).T.astype(np.float32)
        except np.linalg.LinAlgError:
            normal_mat = model33

        # ── Framebuffer (shared for all layers) ───────────────────────────────
        fbo = ctx.framebuffer(
            color_attachments=[ctx.texture((out_w, out_h), 4)],
            depth_attachment=ctx.depth_renderbuffer((out_w, out_h)),
        )
        fbo.use()
        fbo.clear(0.0, 0.0, 0.0, 0.0)

        prog["mvp"].write(mvp.T.tobytes())
        prog["normal_mat"].write(normal_mat.tobytes())
        prog["tex"] = 0

        released: list = []

        for pos, nor, uvs, faces, tex_rgba in layer_data:
            vdata = np.hstack([pos, uvs, nor]).astype(np.float32)
            vbo   = ctx.buffer(vdata.tobytes())
            ibo   = ctx.buffer(faces.flatten().tobytes())
            vao   = ctx.vertex_array(
                prog,
                [(vbo, "3f 2f 3f", "in_pos", "in_uv", "in_normal")],
                index_buffer=ibo,
                index_element_size=4,
            )
            gl_tex = None
            if tex_rgba is not None:
                th, tw = tex_rgba.shape[:2]
                gl_tex = ctx.texture((tw, th), 4, tex_rgba.tobytes())
                gl_tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
                gl_tex.build_mipmaps()
                gl_tex.use(location=0)
            prog["use_texture"] = gl_tex is not None
            vao.render()
            released.extend([vao, vbo, ibo])
            if gl_tex:
                released.append(gl_tex)

        # ── Read pixels ───────────────────────────────────────────────────────
        raw = fbo.read(components=4, dtype="f1")
        img = Image.frombytes("RGBA", (out_w, out_h), raw)
        img = img.transpose(Image.FLIP_TOP_BOTTOM)

        fbo.color_attachments[0].release()
        fbo.depth_attachment.release()
        fbo.release()
        for obj in released:
            obj.release()

        arr = np.asarray(img)
        if float((arr[:, :, 3] > 10).mean()) < 0.01:
            return None

        return img

    except Exception:
        import traceback
        traceback.print_exc()
        return None
