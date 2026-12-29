#!/usr/bin/env python3
"""No-op / safety: encounter auto-notify is compiled into menus from module_remote_player.py.

Do not inject raw script ids (they shift after every dual compile).
"""
from __future__ import annotations

import sys


def main() -> int:
    print("patch_encounter_notify: skipped — use build_litdum_dual.py (menus already notify on open)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
