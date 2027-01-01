#!/usr/bin/env python3
"""Install launcher loading art onto LitdumSrcA/B + LocationMP.

Does not write Workshop. Converts Textures junction into a real folder of
hardlinks to Workshop files, then drops local override DDS/BMP on top.
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P10 = WARBAND / "server/towns"
POC = WARBAND / "game/menu"
from install_paths import workshop_dir  # noqa: E402

WORKSHOP_TEX = workshop_dir() / "Textures"
BOOT_ART = LIT / "runtime" / "boot_art"
OVERRIDE_NAMES = {
    "loadscreen.dds",
    "loadscreen2.dds",
    "load_screen_2.dds",
    "warrider_logo.dds",
    "main_menu_nord.dds",
    "escape_menu.dds",
    "mp_ui_bg.dds",         # behind the engine's server list while a game connects (battle and town only)
    "mp_ui_profile.dds",    # behind its profile screen, where a lost connection ends (the same)
}
MARKER = ".boot_art_overlay"
BAR_COLOUR = 0xFF264A80        # the loading bar's filling: dark blue; the game's own is 0xFFFF6541


def _poc_on_path() -> None:
    root = str(POC)
    if root not in sys.path:
        sys.path.insert(0, root)


def art_of(place: str) -> Path:
    """Where the pictures of "map", "town" or "battle" are put."""
    return BOOT_ART if place == "map" else BOOT_ART / place


def bake_boot_art() -> Path:
    """Build loadscreen + logo DDS under runtime/boot_art, another picture every time."""
    _poc_on_path()
    from start_pause_poc import MENU_PICTURE, PLACES, _cover_resize, build_boot_logo_dds, picture, picture_for, write_dxt1_dds
    from PIL import Image

    logo = build_boot_logo_dds()
    for place in PLACES:
        art, src = art_of(place), picture_for(place)
        if src is None:
            raise FileNotFoundError("no pictures in launcher/pictures")
        art.mkdir(parents=True, exist_ok=True)
        # Not cut to 2:1: the game draws it over the whole screen, 16:9 again.
        im = Image.open(src).convert("RGB")
        write_dxt1_dds(art / "loadscreen.dds", im.resize((2048, 1024), Image.Resampling.LANCZOS))
        for name in ("loadscreen2.dds", "load_screen_2.dds", "main_menu_nord.dds"):
            shutil.copyfile(art / "loadscreen.dds", art / name)
        if place != "map":
            write_dxt1_dds(art / "mp_ui_bg.dds", join_picture(im, JOIN_TEXT[place]))
            write_dxt1_dds(art / "mp_ui_profile.dds", join_picture(im, ""))
        # Engine ESC parchment texture (1024x512).
        dark = picture(MENU_PICTURE)
        menu = Image.open(dark if dark.is_file() else src).convert("RGB")
        write_dxt1_dds(art / "escape_menu.dds", menu.resize((1024, 512), Image.Resampling.LANCZOS))
        if logo is not None and logo.is_file():
            shutil.copy2(logo, art / "warrider_logo.dds")
        _cover_resize(im, 340, 275).convert("RGB").save(art / "main.bmp", format="BMP")     # module list splash
        print("boot art baked:", place, "from", src.name)
    return BOOT_ART


JOIN_TEXT = {"battle": "Joining the battle...", "town": "Entering the town..."}


def join_picture(im, text: str):
    """The picture as the first loading screen has it: our logo in the corner
    and, for the bar that wor_native.lua puts there, a line under it."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    from start_pause_poc import _launcher_logo_png

    w, h = 1920, 1080
    im = im.convert("RGB").resize((w, h), Image.Resampling.LANCZOS).convert("RGBA")
    png = _launcher_logo_png()
    if png is not None:
        logo = Image.open(png).convert("RGBA")
        logo = logo.crop(logo.getbbox())
        size = min(430 / logo.width, 130 / logo.height)
        logo = logo.resize((round(logo.width * size), round(logo.height * size)), Image.Resampling.LANCZOS)
        im.alpha_composite(logo, (100, 32))
    if text:
        font = None
        for name in ("constanb.ttf", "georgiab.ttf", "arialbd.ttf"):
            try:
                font = ImageFont.truetype(name, 38)
                break
            except OSError:
                continue
        if font is not None:
            at = (w // 2, round(h * 0.934))
            dark = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(dark).text(at, text, font=font, anchor="mm", fill=(0, 0, 0, 255), stroke_width=5, stroke_fill=(0, 0, 0, 255))
            im.alpha_composite(dark.filter(ImageFilter.GaussianBlur(6)))
            ImageDraw.Draw(im).text(at, text, font=font, anchor="mm", fill=(240, 226, 196, 255))
    return im.convert("RGB").resize((2048, 1024), Image.Resampling.LANCZOS)


def _is_junction(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        import ctypes

        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        if attrs == -1:
            return False
        return bool(attrs & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except (AttributeError, OSError):
        return False


def _remove_junction(path: Path) -> None:
    """Remove a directory junction without deleting the target contents."""
    if not path.exists():
        return
    if not _is_junction(path):
        raise RuntimeError("refusing to remove non-junction path %s" % path)
    rc = subprocess.call(["cmd", "/c", "rmdir", str(path)])
    if path.exists():
        raise RuntimeError("junction remove failed %s rc=%s" % (path, rc))


def _workshop_tex_for(mod: Path) -> Path:
    return WORKSHOP_TEX


def overlay_textures(mod: Path, art: Path) -> None:
    """Replace Textures junction with hardlinks + local overrides (Workshop untouched)."""
    tex = mod / "Textures"
    workshop = WORKSHOP_TEX
    if not workshop.is_dir():
        raise FileNotFoundError(workshop)
    # Clean accidental marker left in Workshop from a prior junction write.
    stray = workshop / MARKER
    if stray.is_file():
        try:
            stray.unlink()
        except OSError:
            pass
    # A folder of its own: an overlay from an earlier start, or a real copy (client_a, client_b ...).
    if (not _is_junction(tex)) and tex.is_dir():
        for name in OVERRIDE_NAMES:
            if (art / name).is_file():
                _replace_file(art / name, tex / name)
        print("Textures overlay refresh", mod.name)
        return
    if _is_junction(tex):
        _remove_junction(tex)
    tex.mkdir(parents=True, exist_ok=True)
    linked = 0
    for src in workshop.iterdir():
        if not src.is_file():
            continue
        name = src.name
        if (name.lower() in OVERRIDE_NAMES and (art / name.lower()).is_file()) or name == MARKER:
            continue
        dst = tex / name
        if dst.exists() or dst.is_symlink():
            continue
        try:
            os.link(str(src), str(dst))
            linked += 1
        except OSError:      # another drive
            shutil.copy2(src, dst)
    for name in OVERRIDE_NAMES:
        src = art / name
        if not src.is_file():
            continue
        dst = tex / name
        if dst.exists() or dst.is_symlink():
            try:
                dst.unlink()
            except OSError:
                pass
        shutil.copy2(src, dst)
    mod_load = tex / "loadscreen.dds"
    ws_load = workshop / "loadscreen.dds"
    if mod_load.is_file() and ws_load.is_file():
        if mod_load.stat().st_ino == ws_load.stat().st_ino:
            raise RuntimeError("REFUSING: module loadscreen still linked to Workshop")
        if abs(mod_load.stat().st_size - ws_load.stat().st_size) < 1 and ws_load.stat().st_size > 1200000:
            # Still Litdum-sized — override did not apply.
            raise RuntimeError("override loadscreen not applied for %s" % mod.name)
    (tex / MARKER).write_text(str(workshop) + "\n", encoding="utf-8")
    print("Textures overlay", mod.name, "hardlinks=", linked, "overrides", len(OVERRIDE_NAMES))


def _replace_file(src: Path, dst: Path) -> None:
    """Unlink first: dst may be a hardlink into Workshop, never write through."""
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    shutil.copy2(src, dst)


def game_modules() -> list:
    """(module folder, place): each one a game reads its loading screen from. A
    client that is a real copy has the same module twice, and the game reads
    the one under server/."""
    homes = ((LIT / "runtime", ("LitdumSrc", "LitdumSrcA"), "map"),
             (WARBAND / "server/campaign" / "runtime", ("LitdumSrc", "LitdumSrcA"), "map"),
             (LIT / "runtime", ("LitdumBattle",), "battle"),
             (WARBAND / "server/battle" / "runtime", ("LitdumBattle",), "battle"),
             (P10 / "runtime", ("LocationMP",), "town"))
    found = {}
    for runtime, names, place in homes:
        for name in names:
            mod = runtime / "Modules" / name
            if (mod / "module.ini").is_file():
                found.setdefault(os.path.normcase(os.path.realpath(mod)), (mod, place))      # linked: once
            else:
                print("skip missing", mod)
    return list(found.values())


def coloured_bar(data: bytes, colour: int = BAR_COLOUR) -> bytes:
    """core_ui_meshes.brf with the loading bar's filling in this colour. Its
    texture is grey: the colour is a number at each of the mesh's 4 corners."""
    name = b"progressbar_handle"
    at = data.index(struct.pack("<I", len(name)) + name) + 4 + len(name) + 4         # name, flags
    at += 4 + struct.unpack_from("<I", data, at)[0]                                    # material
    corners = struct.unpack_from("<I", data, at)[0]
    at += 4 + 12 * corners + 4                                                         # positions, no bones
    if corners != 4 or struct.unpack_from("<2I", data, at - 4) != (0, 0):
        raise ValueError("progressbar_handle is not the mesh we know")
    at += 4                                                                            # no frames
    if struct.unpack_from("<I", data, at)[0] != 4:
        raise ValueError("progressbar_handle is not the mesh we know")
    places = [at + 4 + n * 28 + 4 for n in range(4)]                # a corner: position, colour, normal, uv
    if len({data[p:p + 4] for p in places}) != 1:
        raise ValueError("progressbar_handle has more than one colour")
    out = bytearray(data)
    for p in places:
        struct.pack_into("<I", out, p, colour)
    return bytes(out)


def colour_loading_bar() -> None:
    """In our own copies of CommonRes only, never in the game's."""
    for path in (common / "core_ui_meshes.brf" for common in _own_common()):
        if not path.is_file():
            continue
        old = path.read_bytes()
        new = coloured_bar(old)
        if new != old:
            fresh = path.with_suffix(".new")      # not written through: it may share the game's file
            fresh.write_bytes(new)
            os.replace(fresh, path)
            print("loading bar coloured:", path)


def install_main_bmp(mod: Path, art: Path) -> None:
    src = art / "main.bmp"
    if src.is_file():
        _replace_file(src, mod / "main.bmp")
        print("main.bmp", mod.name)


def restore_workshop_escape_menu(mod: Path) -> None:
    """Deprecated: escape_menu.dds comes from baked launcher art now."""
    return


def restore_escape_buttons(mod: Path) -> None:
    """LocationMP needs usable escape buttons (campaign hide_engine_menu stripped them)."""
    path = mod / "game_variables.txt"
    if not path.is_file():
        return
    native = WARBAND / "server/campaign" / "runtime" / "Modules" / "Native" / "game_variables.txt"
    if not native.is_file():
        return
    keys = (
        "escape_game_logo_position_x",
        "escape_game_logo_position_y",
        "escape_game_logo_size_x",
        "escape_game_logo_size_y",
        "escape_return_button_position_x",
        "escape_return_button_position_y",
        "escape_return_button_size_x",
        "escape_return_button_size_y",
        "escape_return_button_text_color",
        "escape_return_button_highlight_text_color",
        "escape_options_button_position_x",
        "escape_options_button_position_y",
        "escape_options_button_size_x",
        "escape_options_button_size_y",
        "escape_options_button_text_color",
        "escape_options_button_highlight_text_color",
        "escape_save_exit_button_position_x",
        "escape_save_exit_button_position_y",
        "escape_save_exit_button_size_x",
        "escape_save_exit_button_size_y",
        "escape_save_exit_button_text_color",
        "escape_save_exit_button_highlight_text_color",
        "escape_save_button_position_x",
        "escape_save_button_position_y",
        "escape_save_button_size_x",
        "escape_save_button_size_y",
        "escape_save_button_text_color",
        "escape_save_button_highlight_text_color",
        "escape_save_as_button_position_x",
        "escape_save_as_button_position_y",
        "escape_save_as_button_size_x",
        "escape_save_as_button_size_y",
        "escape_save_as_button_text_color",
        "escape_save_as_button_highlight_text_color",
        "escape_exit_button_position_x",
        "escape_exit_button_position_y",
        "escape_exit_button_size_x",
        "escape_exit_button_size_y",
        "escape_exit_button_text_color",
        "escape_exit_button_highlight_text_color",
    )
    nat = {}
    for line in native.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in line or line.strip().startswith("#"):
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k in keys:
            nat[k] = v.strip()
    if not nat:
        return
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k = line.split("=", 1)[0].strip()
            if k in nat:
                out.append("%s = %s" % (k, nat[k]))
                continue
        out.append(line)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("restored escape buttons", mod.name)


def _own_common() -> list:
    """Our own copies of CommonRes; a link to the game's folder is left alone."""
    found = []
    for part in ("campaign", "battle", "towns"):
        path = Path(os.path.realpath(WARBAND / "server" / part / "runtime" / "CommonRes"))
        if path.is_dir() and path.parent.name == "runtime" and path not in found:
            found.append(path)
    return found


def dress_escape_menu(mod: Path) -> None:
    """Board, pictures and buttons of the Esc menu on the map (esc_menu.py)."""
    import esc_menu

    common = Path(os.path.realpath(mod.parent.parent / "CommonRes"))
    if common not in _own_common():
        return
    try:
        esc_menu.install(mod, common)
    except OSError as exc:                      # another game has a file open: the next start does it
        print("WARN Esc menu: %r" % exc)
    esc_menu.set_variables(mod)


def install_engine_texts(mod: Path) -> None:
    """WSE2's words for its own screens ("STR NOT FOUND" in Options without them):
    they come with the engine, but the game looks for them in the module."""
    texts = mod / "languages"
    if _is_junction(texts):                     # the Workshop's folder
        return
    for src in (WARBAND / "engine" / "wse2_dist" / "languages").glob("*/wse2.csv"):
        dst = texts / src.parent.name / src.name
        if not dst.is_file() or dst.stat().st_size != src.stat().st_size:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


def dress_modules() -> Path:
    """Everything that stays inside our own folders."""
    art = bake_boot_art()
    for mod, place in game_modules():
        overlay_textures(mod, art_of(place))
        install_main_bmp(mod, art_of(place))
        install_engine_texts(mod)
        if place != "battle":
            # Campaign + LocationMP: usable Return/Options/Quit on ESC.
            restore_escape_buttons(mod)
        if place == "map":
            dress_escape_menu(mod)
    try:
        colour_loading_bar()
    except (OSError, ValueError) as exc:        # another game has it open: the next start does it
        print("WARN loading bar: %r" % exc)
    return art


def install_all() -> None:
    art = dress_modules()
    # Session-wide early boot splash (Warband / Phase7 shared Textures).
    _poc_on_path()
    from start_pause_poc import apply_shared_boot_art

    apply_shared_boot_art(art / "loadscreen.dds")


if __name__ == "__main__":
    try:
        install_all()
    except Exception as exc:
        sys.stderr.write("%s\n" % exc)
        raise SystemExit(1)
    raise SystemExit(0)
