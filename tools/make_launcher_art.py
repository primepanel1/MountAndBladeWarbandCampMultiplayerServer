"""Make the launcher's screen art from the Workshop mod's own textures.

The images belong to the mod, so they are not in the repo. Existing files are
kept unless --force is given.
"""
from __future__ import annotations

import sys
from pathlib import Path

DEV = Path(__file__).resolve().parents[1]
PROFILE = DEV / "LAUNCHER_PRIME" / "profile"

# output: (texture, crop box or None for the whole texture)
ART = {
    "face_gen_window.png": ("face_gen_window.dds", None),
    "inventory_window_b.png": ("inventory_window.dds", None),
    "party_window_b.png": ("party_window.dds", None),
    "character_window_litdum.png": ("character_window.dds", None),
    "party_oval.png": ("interface.dds", (18, 1081, 1220, 1239)),
    "party_row_n.png": ("interface.dds", (34, 1954, 913, 2039)),
}


def make(force: bool = False) -> int:
    from PIL import Image

    sys.path.insert(0, str(DEV / "LAUNCHER_PRIME"))
    from mount_launcher.services.brf_reader import WORKSHOP_LITDUM

    made = 0
    PROFILE.mkdir(parents=True, exist_ok=True)
    for name, (texture, box) in ART.items():
        dst = PROFILE / name
        if dst.is_file() and not force:
            continue
        image = Image.open(WORKSHOP_LITDUM / "Textures" / texture).convert("RGBA")
        (image.crop(box) if box else image).save(dst)
        made += 1
    return made


if __name__ == "__main__":
    print("launcher images made: %d" % make("--force" in sys.argv[1:]))
