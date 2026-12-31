"""Warband bitmap font (Textures/font.dds + Data/font_data.xml)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import QLabel

from mount_launcher.services.mesh_renderer import _load_dds_rgba
from mount_launcher.services.warband import find_warband_exe

# Sabit orta kalınlık — ince/kalın salınımı yok
DEFAULT_WEIGHT = 0.55


@lru_cache(maxsize=1)
def _atlas_and_glyphs() -> tuple[np.ndarray, dict[int, dict], int, int] | None:
    exe = find_warband_exe("")
    roots = []
    if exe:
        roots.append(exe.parent)
    roots.append(Path(r"c:\Program Files (x86)\Steam\steamapps\common\MountBlade Warband"))
    dds = xml = None
    for root in roots:
        cand_dds = root / "Textures" / "font.dds"
        cand_xml = root / "Data" / "font_data.xml"
        if cand_dds.is_file() and cand_xml.is_file():
            dds, xml = cand_dds, cand_xml
            break
    if dds is None or xml is None:
        return None
    arr = _load_dds_rgba(dds)
    if arr is None:
        return None
    root = ET.parse(xml).getroot()
    font_size = int(root.attrib.get("font_size") or 70)
    line_spacing = int(root.attrib.get("line_spacing") or 100)
    glyphs: dict[int, dict] = {}
    for ch in root.find("FontDetails") or []:
        if ch.tag != "character":
            continue
        code = int(ch.attrib["code"])
        if "u" not in ch.attrib:
            glyphs[code] = {
                "space": True,
                "postshift": int(float(ch.attrib.get("postshift") or 18)),
            }
            continue
        u = int(float(ch.attrib["u"]))
        v = int(float(ch.attrib["v"]))
        w = int(float(ch.attrib["w"]))
        h = int(float(ch.attrib["h"]))
        glyphs[code] = {
            "space": False,
            "u": u,
            "v": v,
            "w": w,
            "h": h,
            "preshift": int(float(ch.attrib.get("preshift") or 0)),
            "yadjust": int(float(ch.attrib.get("yadjust") or 0)),
            "postshift": int(float(ch.attrib.get("postshift") or (w - u))),
        }
    return arr, glyphs, font_size, line_spacing


def render_warband_text(
    text: str,
    *,
    scale: float = 0.25,
    color: tuple[int, int, int] = (26, 20, 16),
    max_width: int | None = None,
    outline: tuple[int, int, int] | None = None,
    weight: float = DEFAULT_WEIGHT,
) -> QPixmap:
    """Bitmap font. weight 0=ince … 0.5=orta … 1=kalın."""
    packed = _atlas_and_glyphs()
    if not packed or not text:
        return QPixmap()
    atlas, glyphs, font_size, line_spacing = packed
    ah, aw = atlas.shape[:2]
    weight = max(0.0, min(1.0, float(weight)))

    lines = text.split("\n")
    scale = max(0.12, float(scale))

    def _line_width(line: str, sc: float) -> int:
        x = 0
        for ch in line:
            g = glyphs.get(ord(ch)) or glyphs.get(ord("?"))
            if not g:
                x += int(18 * sc)
                continue
            if g.get("space"):
                x += int(g["postshift"] * sc)
                continue
            x += int(g["preshift"] * sc)
            x += int(g["postshift"] * sc)
        return max(1, x)

    line_w = [_line_width(line, scale) for line in lines]
    total_w = max(line_w)
    if max_width and total_w > max_width > 20:
        scale = max(0.12, scale * (max_width / total_w) * 0.98)
        line_w = [_line_width(line, scale) for line in lines]
        total_w = max(line_w)

    row_h = max(1, int(line_spacing * scale * 0.68))
    total_h = row_h * len(lines)
    pad = 2
    canvas = Image.new("RGBA", (total_w + pad * 2, total_h + pad * 2), (0, 0, 0, 0))
    cr, cg, cb = color

    fill_mul = 0.90 + 0.16 * weight
    thr = 9.0 - 3.0 * weight
    outline_mul = 0.28 + 0.22 * weight
    # Orta: ince 1px outline; weight<0.3 ise outline yok
    auto_outline = (16, 12, 10) if weight >= 0.35 else None
    use_outline = outline if outline is not None else auto_outline

    def _blit_line(base_x: int, base_y: int, line: str, rgb: tuple[int, int, int], a_mul: float) -> None:
        x = base_x
        rr, gg, bb = rgb
        baseline = base_y + int(font_size * scale)
        for ch in line:
            g = glyphs.get(ord(ch)) or glyphs.get(ord("?"))
            if not g:
                x += int(18 * scale)
                continue
            if g.get("space"):
                x += int(g["postshift"] * scale)
                continue
            x += int(g["preshift"] * scale)
            u0, v0, u1, v1 = g["u"], g["v"], g["w"], g["h"]
            u0 = max(0, min(aw - 1, u0))
            u1 = max(u0 + 1, min(aw, u1))
            v0 = max(0, min(ah - 1, v0))
            v1 = max(v0 + 1, min(ah, v1))
            glyph = atlas[v0:v1, u0:u1]
            if glyph.size == 0:
                x += int(g["postshift"] * scale)
                continue
            alpha = glyph[..., 3].astype(np.float32)
            alpha = np.clip((alpha - thr) * fill_mul * a_mul, 0, 255).astype(np.uint8)
            rgba = np.zeros((glyph.shape[0], glyph.shape[1], 4), dtype=np.uint8)
            rgba[..., 0] = rr
            rgba[..., 1] = gg
            rgba[..., 2] = bb
            rgba[..., 3] = alpha
            gw = max(1, int((u1 - u0) * scale))
            gh = max(1, int((v1 - v0) * scale))
            img = Image.fromarray(rgba, "RGBA").resize((gw, gh), Image.BILINEAR)
            paste_y = baseline - int(g["yadjust"] * scale)
            canvas.alpha_composite(img, (x, max(0, paste_y)))
            x += int(g["postshift"] * scale)

    for li, line in enumerate(lines):
        cy = pad + li * row_h
        if use_outline is not None:
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                _blit_line(pad + dx, cy + dy, line, use_outline, outline_mul)
        _blit_line(pad, cy, line, (cr, cg, cb), 1.0)

    data = canvas.tobytes("raw", "RGBA")
    qimg = QImage(data, canvas.width, canvas.height, QImage.Format_RGBA8888)
    return QPixmap.fromImage(qimg.copy())


class WarbandLabel(QLabel):
    """Bitmap-font label (oyunun font.dds)."""

    def __init__(
        self,
        text: str = "",
        parent=None,
        *,
        scale: float = 0.25,
        color=(26, 20, 16),
        align=Qt.AlignLeft | Qt.AlignVCenter,
        outline=None,
        weight: float = DEFAULT_WEIGHT,
    ):
        super().__init__(parent)
        self._wb_text = text
        self._scale = scale
        self._color = color
        self._outline = outline
        self._weight = weight
        self._align = align
        self.setStyleSheet("background: transparent; border: none;")
        self.setAlignment(align)
        self._refresh()

    def set_warband_text(self, text: str) -> None:
        self._wb_text = text
        self._refresh()

    def setText(self, text: str) -> None:  # noqa: N802
        self.set_warband_text(text)

    def text(self) -> str:
        return self._wb_text

    def set_color(self, color: tuple[int, int, int]) -> None:
        self._color = color
        self._refresh()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        mw = self.width() if self.width() > 12 else None
        pm = render_warband_text(
            self._wb_text,
            scale=self._scale,
            color=self._color,
            max_width=mw,
            outline=self._outline,
            weight=self._weight,
        )
        if pm.isNull():
            super().setText(self._wb_text)
            return
        super().setText("")
        self.setPixmap(pm)
