"""Stilize eşya ikonlarını test et."""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt5.QtWidgets import QApplication

from mount_launcher.services.item_icons import ItemIconProvider

OUT = Path(__file__).resolve().parent.parent / "assets" / "item_icons" / "_test"

ITEMS = [
    ("itm_vaegir_mask", "vaegir mask"),
    ("itm_plate_armor", "plate armor"),
    ("itm_war_bow", "war bow"),
    ("itm_bread", "bread"),
    ("itm_courser", "courser"),
]


def main() -> None:
    app = QApplication(sys.argv)
    OUT.mkdir(parents=True, exist_ok=True)
    provider = ItemIconProvider()

    for item_id, item_name in ITEMS:
        pm = provider.pixmap_for({"item_id": item_id, "item_name": item_name})
        path = OUT / f"{item_id}.png"
        pm.save(str(path), "PNG")
        print(item_id, pm.width(), "x", pm.height(), "->", path.name)


if __name__ == "__main__":
    main()
