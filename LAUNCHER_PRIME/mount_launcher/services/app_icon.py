"""Launcher + WSE2 window/taskbar icon from launcher_logo.png."""

from __future__ import annotations

import ctypes
import struct
import sys
from pathlib import Path

from mount_launcher.config import APP_TITLE, BASE_DIR

APP_ID = "Krallik.Baslatici.1"
PNG_NAME = "launcher_logo.png"
ICO_NAME = "launcher.ico"
WSE2_EXES = (
    "mb_warband_wse2.exe",
    "mb_warband_wse2_a.exe",
    "mb_warband_wse2_b.exe",
    "mb_warband_wse2_p8a.exe",
    "mb_warband_wse2_p8b.exe",
)

RT_ICON = 3
RT_GROUP_ICON = 14
LANG_NEUTRAL = 0
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
GCLP_HICON = -14
GCLP_HICONSM = -34


def png_path() -> Path:
    return BASE_DIR / PNG_NAME


def ico_path() -> Path:
    return BASE_DIR / ICO_NAME


def find_icon_file() -> Path | None:
    ico = ico_path()
    if ico.is_file():
        return ico
    png = png_path()
    if png.is_file():
        return png
    return None


def set_app_user_model_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except OSError:
        pass


ICON_GEN = "5"
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _gen_stamp() -> Path:
    return BASE_DIR / "launcher.ico.gen"


def _flood_knockout(img, thresh: int = 22):
    """Clear only background black connected to the edges. Keep dark stone inside the crest."""
    try:
        import numpy as np
        from collections import deque
        from PIL import Image

        arr = np.array(img)
        h, w = arr.shape[:2]
        dark = (arr[:, :, 0] <= thresh) & (arr[:, :, 1] <= thresh) & (arr[:, :, 2] <= thresh)
        seen = np.zeros((h, w), dtype=np.uint8)
        q = deque()
        for x in range(w):
            q.append((0, x))
            q.append((h - 1, x))
        for y in range(h):
            q.append((y, 0))
            q.append((y, w - 1))
        while q:
            y, x = q.popleft()
            if y < 0 or x < 0 or y >= h or x >= w or seen[y, x]:
                continue
            seen[y, x] = 1
            if not dark[y, x]:
                continue
            arr[y, x, 3] = 0
            q.append((y - 1, x))
            q.append((y + 1, x))
            q.append((y, x - 1))
            q.append((y, x + 1))
        return Image.fromarray(arr)
    except Exception:
        return img


def _crop_square(img, pad_ratio: float = 0.02, min_short_fill: float = 0.52, max_side_crop: float = 0.10):
    """Fit the crest into a square icon. Wide wordmarks get a slight zoom-in so
    they do not look like a thin strip on the taskbar / title bar."""
    from PIL import Image

    bbox = img.getbbox()
    if not bbox:
        return img
    left, top, right, bottom = bbox
    bw, bh = right - left, bottom - top
    if bw < 1 or bh < 1:
        return img
    short, long = min(bw, bh), max(bw, bh)
    side_fit = long
    side_fill = int(round(short / max(0.35, min_short_fill)))
    side_zoom_cap = int(round(long * (1.0 - 2.0 * max(0.0, max_side_crop))))
    side = min(side_fit, max(side_fill, side_zoom_cap, short))
    pad = max(1, int(side * pad_ratio))
    side += pad * 2
    cx = (left + right) // 2
    cy = (top + bottom) // 2
    x0 = cx - side // 2
    y0 = cy - side // 2
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(img, (-x0, -y0), img)
    return canvas


def _scale(img, size: int):
    from PIL import Image, ImageFilter

    resample = getattr(Image, "Resampling", Image).LANCZOS
    out = img.resize((size, size), resample)
    if size <= 48:
        out = out.filter(ImageFilter.UnsharpMask(radius=1.1, percent=140, threshold=2))
    return out


def prepare_master():
    from PIL import Image

    png = png_path()
    if not png.is_file():
        return None
    img = Image.open(png).convert("RGBA")
    img = _flood_knockout(img)
    return _crop_square(img)


def _bmp_dib(img) -> bytes:
    w, h = img.size
    pixels = img.tobytes("raw", "BGRA")
    stride = w * 4
    xor = b"".join(pixels[y * stride : (y + 1) * stride] for y in range(h - 1, -1, -1))
    and_row = ((w + 31) // 32) * 4
    mask = b"\x00" * (and_row * h)
    header = struct.pack(
        "<IIIHHIIIIII",
        40,
        w,
        h * 2,
        1,
        32,
        0,
        len(xor),
        0,
        0,
        0,
        0,
    )
    return header + xor + mask


def _write_ico(path: Path, images) -> None:
    entries = []
    blobs = []
    offset = 6 + 16 * len(images)
    for size, img in images:
        if size >= 64:
            from io import BytesIO

            buf = BytesIO()
            img.save(buf, format="PNG", optimize=True)
            blob = buf.getvalue()
            bpp = 32
        else:
            blob = _bmp_dib(img)
            bpp = 32
        width = 0 if size >= 256 else size
        height = 0 if size >= 256 else size
        entries.append((width, height, bpp, offset, len(blob)))
        blobs.append(blob)
        offset += len(blob)
    out = struct.pack("<HHH", 0, 1, len(images))
    for width, height, bpp, off, size in entries:
        out += struct.pack("<BBBBHHII", width, height, 0, 0, 1, bpp, size, off)
    out += b"".join(blobs)
    path.write_bytes(out)


def ensure_ico() -> Path | None:
    png = png_path()
    ico = ico_path()
    stamp = _gen_stamp()
    if not png.is_file():
        return ico if ico.is_file() else None
    fresh = (
        ico.is_file()
        and stamp.is_file()
        and stamp.read_text(encoding="ascii").strip() == ICON_GEN
        and ico.stat().st_mtime >= png.stat().st_mtime
    )
    if fresh:
        return ico
    try:
        master = prepare_master()
        if master is None:
            return ico if ico.is_file() else None
        sized = [(size, _scale(master, size)) for size in ICON_SIZES]
        _write_ico(ico, sized)
        stamp.write_text(ICON_GEN + "\n", encoding="ascii")
        return ico
    except Exception:
        return ico if ico.is_file() else None


def load_qicon():
    from PyQt5.QtGui import QIcon, QImage, QPixmap

    ensure_ico()
    try:
        master = prepare_master()
    except Exception:
        master = None
    if master is None:
        path = find_icon_file()
        if path is None:
            return QIcon()
        pix = QPixmap(str(path))
        return QIcon() if pix.isNull() else QIcon(pix)
    icon = QIcon()
    for size in ICON_SIZES:
        im = _scale(master, size)
        qim = QImage(im.tobytes("raw", "RGBA"), size, size, QImage.Format_RGBA8888).copy()
        icon.addPixmap(QPixmap.fromImage(qim))
    return icon


def _extract_icon(ico: Path, cx: int, cy: int):
    user32 = ctypes.windll.user32
    fn = user32.PrivateExtractIconsW
    fn.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p,
        ctypes.wintypes.UINT,
        ctypes.wintypes.UINT,
    ]
    fn.restype = ctypes.wintypes.UINT
    handle = ctypes.c_void_p()
    n = fn(str(ico), 0, int(cx), int(cy), ctypes.byref(handle), None, 1, 0)
    return handle.value if n and handle.value else None


def apply_hwnd_icon(hwnd) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    ico = ensure_ico()
    if ico is None or not ico.is_file():
        return False
    user32 = ctypes.windll.user32
    SendMessageW = user32.SendMessageW
    SendMessageW.argtypes = [
        ctypes.wintypes.HWND,
        ctypes.wintypes.UINT,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    SendMessageW.restype = ctypes.c_size_t
    hbig = _extract_icon(ico, 256, 256) or _extract_icon(ico, 48, 48)
    hsm = _extract_icon(ico, 32, 32) or _extract_icon(ico, 16, 16)
    if not hbig:
        return False
    SendMessageW(hwnd, WM_SETICON, ICON_BIG, hbig)
    SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hsm or hbig)
    try:
        user32.SetClassLongPtrW(hwnd, GCLP_HICON, hbig)
        user32.SetClassLongPtrW(hwnd, GCLP_HICONSM, hsm or hbig)
    except OSError:
        try:
            user32.SetClassLongW(hwnd, GCLP_HICON, hbig)
            user32.SetClassLongW(hwnd, GCLP_HICONSM, hsm or hbig)
        except OSError:
            pass
    try:
        user32.SetWindowTextW(hwnd, APP_TITLE)
    except OSError:
        pass
    return True


def _parse_ico(data: bytes):
    reserved, itype, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or itype != 1 or count < 1:
        raise ValueError("not an ico")
    images = []
    for i in range(count):
        off = 6 + i * 16
        width, height, colors, _res, planes, bpp, size, img_off = struct.unpack_from(
            "<BBBBHHII", data, off
        )
        blob = data[img_off : img_off + size]
        images.append((width, height, planes, bpp, colors, blob))
    return images


def patch_exe_icon(exe: Path, ico: Path) -> bool:
    if sys.platform != "win32" or not exe.is_file() or not ico.is_file():
        return False
    try:
        images = _parse_ico(ico.read_bytes())
    except (OSError, ValueError, struct.error):
        return False
    kernel32 = ctypes.windll.kernel32
    kernel32.BeginUpdateResourceW.argtypes = [ctypes.c_wchar_p, ctypes.wintypes.BOOL]
    kernel32.BeginUpdateResourceW.restype = ctypes.c_void_p
    kernel32.UpdateResourceW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.wintypes.WORD,
        ctypes.c_void_p,
        ctypes.wintypes.DWORD,
    ]
    kernel32.UpdateResourceW.restype = ctypes.wintypes.BOOL
    kernel32.EndUpdateResourceW.argtypes = [ctypes.c_void_p, ctypes.wintypes.BOOL]
    kernel32.EndUpdateResourceW.restype = ctypes.wintypes.BOOL

    handle = kernel32.BeginUpdateResourceW(str(exe), False)
    if not handle:
        return False

    def rid(n: int):
        return ctypes.c_void_p(n)

    ok = True
    for idx, (_w, _h, planes, bpp, colors, blob) in enumerate(images, start=1):
        buf = ctypes.create_string_buffer(blob, len(blob))
        if not kernel32.UpdateResourceW(
            handle, rid(RT_ICON), rid(idx), LANG_NEUTRAL, buf, len(blob)
        ):
            ok = False
            break
    if ok:
        group = struct.pack("<HHH", 0, 1, len(images))
        for idx, (width, height, planes, bpp, colors, blob) in enumerate(images, start=1):
            group += struct.pack(
                "<BBBBHHIH",
                width,
                height,
                colors,
                0,
                planes or 1,
                bpp or 32,
                len(blob),
                idx,
            )
        gbuf = ctypes.create_string_buffer(group, len(group))
        if not kernel32.UpdateResourceW(
            handle, rid(RT_GROUP_ICON), rid(1), LANG_NEUTRAL, gbuf, len(group)
        ):
            ok = False
    kernel32.EndUpdateResourceW(handle, False if ok else True)
    return ok


def patch_wse2_exes(runtime_dir: Path) -> int:
    ico = ensure_ico()
    if ico is None:
        return 0
    n = 0
    for name in WSE2_EXES:
        exe = runtime_dir / name
        if not exe.is_file():
            continue
        if patch_exe_icon(exe, ico):
            n += 1
    return n
