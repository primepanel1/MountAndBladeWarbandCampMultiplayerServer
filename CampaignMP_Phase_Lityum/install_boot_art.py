#!/usr/bin/env python3
"""Install launcher loading art onto LitdumSrcA/B + LocationMP.

Does not write Workshop. Converts Textures junction into a real folder of
hardlinks to Workshop files, then drops local override DDS/BMP on top.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P10 = WARBAND / "CampaignMP_Phase10"
POC = WARBAND / "CampaignMP_PausePoC"
PRIME = WARBAND / "LAUNCHER_PRIME"
# Same Steam library as this install; the default Steam path otherwise.
WORKSHOP_TEX = Path(__file__).resolve().parent.joinpath(
    "../../../../workshop/content/48700/1518700104/Textures").resolve()
if not WORKSHOP_TEX.is_dir():
    WORKSHOP_TEX = Path(
        r"C:\Program Files (x86)\Steam\steamapps\workshop\content\48700\1518700104\Textures"
    )
BOOT_ART = LIT / "runtime" / "boot_art"
OVERRIDE_NAMES = {
    "loadscreen.dds",
    "loadscreen2.dds",
    "load_screen_2.dds",
    "warrider_logo.dds",
    "main_menu_nord.dds",
    "escape_menu.dds",
}
MARKER = ".boot_art_overlay"


def _poc_on_path() -> None:
    root = str(POC)
    if root not in sys.path:
        sys.path.insert(0, root)


def bake_boot_art() -> Path:
    """Build loadscreen + logo DDS under runtime/boot_art."""
    _poc_on_path()
    from start_pause_poc import (
        _cover_resize,
        _esc_bg_sources,
        build_boot_logo_dds,
        write_dxt1_dds,
        write_dxt1_transparent,
    )
    from PIL import Image

    BOOT_ART.mkdir(parents=True, exist_ok=True)
    src = next((p for p in _esc_bg_sources() if p.is_file()), None)
    if src is None:
        raise FileNotFoundError("no launcher background art in LAUNCHER_PRIME")
    im = Image.open(src)
    wide = _cover_resize(im, 2048, 1024)
    for name in ("loadscreen.dds", "loadscreen2.dds", "load_screen_2.dds", "main_menu_nord.dds"):
        write_dxt1_dds(BOOT_ART / name, wide)
    # Engine ESC parchment texture (1024x512) — our launcher art, not Litdum tomb scene.
    esc = _cover_resize(im, 1024, 512)
    write_dxt1_dds(BOOT_ART / "escape_menu.dds", esc)
    logo = build_boot_logo_dds()
    if logo is not None and logo.is_file():
        shutil.copy2(logo, BOOT_ART / "warrider_logo.dds")
    # Module list splash (main.bmp)
    logo_png = PRIME / "launcher_logo.png"
    bg = src
    canvas = Image.new("RGB", (340, 275), (12, 10, 8))
    base = _cover_resize(Image.open(bg), 340, 275).convert("RGB")
    canvas.paste(base, (0, 0))
    if logo_png.is_file():
        mark = Image.open(logo_png).convert("RGBA")
        bbox = mark.getbbox()
        if bbox:
            mark = mark.crop(bbox)
        mw = 220
        scale = mw / float(mark.width)
        mh = max(1, int(round(mark.height * scale)))
        mark = mark.resize((mw, mh), Image.Resampling.LANCZOS)
        canvas.paste(mark, ((340 - mw) // 2, (275 - mh) // 2), mark)
    canvas.save(BOOT_ART / "main.bmp", format="BMP")
    print("boot art baked:", BOOT_ART, "from", src.name)
    return BOOT_ART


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
    if (not _is_junction(tex)) and tex.is_dir() and (tex / MARKER).is_file():
        for name in OVERRIDE_NAMES:
            src = art / name
            if src.is_file():
                shutil.copy2(src, tex / name)
        print("Textures overlay refresh", mod.name)
        return
    if _is_junction(tex):
        _remove_junction(tex)
    elif tex.exists():
        raise RuntimeError("Textures exists but is not junction/overlay: %s" % tex)
    tex.mkdir(parents=True, exist_ok=True)
    linked = 0
    for src in workshop.iterdir():
        if not src.is_file():
            continue
        name = src.name
        if name.lower() in OVERRIDE_NAMES or name == MARKER:
            continue
        dst = tex / name
        if dst.exists() or dst.is_symlink():
            continue
        try:
            os.link(str(src), str(dst))
            linked += 1
        except OSError:
            pass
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


def install_battle_art_in_bundles() -> None:
    """Bundle LitdumBattle folders are real copies: swap the art files in place."""
    jobs = []
    for bundle in ("server", "client_a", "client_b"):
        lit = WARBAND.parent / bundle / "CampaignMP_Phase_Lityum"
        art = lit / "runtime" / "boot_art"
        if not (art / "loadscreen.dds").is_file():
            art = BOOT_ART
        # Client bundles run the battle from a separate Phase8 copy (no junction).
        for mod in (
            lit / "runtime" / "Modules" / "LitdumBattle",
            WARBAND.parent / bundle / "CampaignMP_Phase8" / "runtime" / "Modules" / "LitdumBattle",
        ):
            if _is_junction(mod):
                continue
            jobs.append((bundle, mod, art))
    for bundle, mod, art in jobs:
        if not (mod / "module.ini").is_file():
            print("skip missing", mod)
            continue
        n = 0
        for name in sorted(OVERRIDE_NAMES):
            if (art / name).is_file() and (mod / "Textures").is_dir():
                _replace_file(art / name, mod / "Textures" / name)
                n += 1
        if (art / "main.bmp").is_file():
            _replace_file(art / "main.bmp", mod / "main.bmp")
        print("battle art", bundle, mod.parent.parent.parent.name, "files=", n, "from", art.parent.parent.parent.name)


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
    native = WARBAND / "CampaignMP_Phase7" / "runtime" / "Modules" / "Native" / "game_variables.txt"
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


def install_all() -> None:
    art = bake_boot_art()
    mods = [
        LIT / "runtime" / "Modules" / "LitdumSrc",
        LIT / "runtime" / "Modules" / "LitdumSrcA",
        LIT / "runtime" / "Modules" / "LitdumSrcB",
        # Battle client module: its Textures junction pointed at the Workshop
        # Litdum art (foggy "DIPLOMACY & LITDUM" load screen in battles).
        LIT / "runtime" / "Modules" / "LitdumBattle",
        P10 / "runtime" / "Modules" / "LocationMP",
    ]
    for mod in mods:
        if not (mod / "module.ini").is_file():
            print("skip missing", mod)
            continue
        overlay_textures(mod, art)
        install_main_bmp(mod, art)
        if mod.name == "LitdumBattle":
            continue
        # Campaign + LocationMP: usable Return/Options/Quit on ESC.
        restore_escape_buttons(mod)
    # Session-wide early boot splash (Warband / Phase7 shared Textures).
    _poc_on_path()
    from start_pause_poc import apply_shared_boot_art

    apply_shared_boot_art(art / "loadscreen.dds")
    install_battle_art_in_bundles()


if __name__ == "__main__":
    try:
        install_all()
    except Exception as exc:
        sys.stderr.write("%s\n" % exc)
        raise SystemExit(1)
    raise SystemExit(0)
