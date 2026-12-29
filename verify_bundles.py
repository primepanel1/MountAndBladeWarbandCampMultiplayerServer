#!/usr/bin/env python3
"""Compare the dev tree against the built bundles and report copy gaps.

The dev phase runtimes reach their engine assets through junctions, so a missing
file only shows up after those links are resolved. This walks the source with
links followed and diffs it against the bundle by relative path and size.

  py -3 verify_bundles.py                 both bundles
  py -3 verify_bundles.py --target server only the server bundle
  py -3 verify_bundles.py --show 40       list more offenders per pair
"""

from __future__ import annotations

import argparse
from pathlib import Path

DEV = Path(__file__).resolve().parent
INSTALL = DEV.parent
SRC = DEV  # phase sources under dev\

# Churn that is expected to differ; comparing it only produces noise.
PRUNE = {"Logs", "Dumps", "save", "__pycache__", ".git", "lua", "Profiles", "appdata",
         # Modules are copied by name, not wholesale, so they get their own pairs.
         "Modules"}
PRUNE_SUFFIX = {".log", ".pyc"}
PRUNE_NAMES = {"rgl_log.txt", "dedicated_rgl_log.txt", "profiles.dat"}

SERVER_PAIRS = (
    ("CampaignMP_Phase8/runtime", "CampaignMP_Phase8/runtime"),
    ("CampaignMP_Phase10/runtime", "CampaignMP_Phase10/runtime"),
    ("CampaignMP_Phase11", "CampaignMP_Phase11"),
    ("CampaignMP_Phase_Lityum/external_controller", "CampaignMP_Phase_Lityum/external_controller"),
    ("CampaignMP_Phase7/external_controller", "CampaignMP_Phase7/external_controller"),
)

CLIENT_PAIRS = (
    ("CampaignMP_Phase7/runtime", "CampaignMP_Phase7/runtime"),
    ("CampaignMP_Phase8/runtime", "CampaignMP_Phase8/runtime"),
    ("CampaignMP_Phase10/runtime", "CampaignMP_Phase10/runtime"),
    ("CampaignMP_Phase11", "CampaignMP_Phase11"),
    ("LAUNCHER_PRIME", "LAUNCHER_PRIME"),
    ("CampaignMP_Phase_Lityum/external_controller", "CampaignMP_Phase_Lityum/external_controller"),
)

# Only the modules each bundle is supposed to ship. Anything else living in the
# dev tree's Modules folder (Diplomacy43Plus, LocationCampA, ...) is unrelated.
SERVER_MODULES = {
    "CampaignMP_Phase8/runtime": ("LitdumBattle", "Native", "Phase8Battle"),
    "CampaignMP_Phase10/runtime": ("LocationMP",),
    "CampaignMP_Phase_Lityum/runtime": ("LitdumBattle",),
}

CLIENT_MODULES = {
    "CampaignMP_Phase7/runtime": (
        "Native",
        "RemotePlayerPhase7A",
        "RemotePlayerPhase7B",
        "WSE2PoCConnect",
        "LitdumSrc",
        "LitdumSrcA",
        "LitdumSrcB",
    ),
    "CampaignMP_Phase8/runtime": ("LitdumBattle", "Native", "Phase8Battle"),
    "CampaignMP_Phase10/runtime": ("LocationMP",),
    "CampaignMP_Phase_Lityum/runtime": ("LitdumSrc", "LitdumSrcA", "LitdumSrcB", "LitdumBattle"),
}


def with_modules(pairs: tuple, modules: dict) -> tuple:
    out = list(pairs)
    for runtime, names in modules.items():
        for name in names:
            rel = "%s/Modules/%s" % (runtime, name)
            out.append((rel, rel))
    return tuple(out)


def skip(entry: Path) -> bool:
    return (
        entry.name in PRUNE_NAMES
        or entry.suffix.lower() in PRUNE_SUFFIX
    )


def index(root: Path) -> dict[str, int]:
    """Relative path -> size, following junctions the way robocopy does."""
    out: dict[str, int] = {}
    if not root.exists():
        return out
    seen: set[str] = set()
    stack = [root]
    while stack:
        cur = stack.pop()
        try:
            real = str(cur.resolve())
        except OSError:
            continue
        if real in seen:
            continue
        seen.add(real)
        try:
            entries = list(cur.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir():
                    if entry.name not in PRUNE:
                        stack.append(entry)
                elif entry.is_file() and not skip(entry):
                    out[entry.relative_to(root).as_posix()] = entry.stat().st_size
            except OSError:
                continue
    return out


def compare(label: str, src: Path, dst: Path, show: int) -> tuple[int, int]:
    if not src.exists():
        print("  %-46s source missing, skipped" % label)
        return 0, 0
    if not dst.exists():
        print("  %-46s BUNDLE FOLDER MISSING" % label)
        return -1, 0
    a = index(src)
    b = index(dst)
    missing = sorted(k for k in a if k not in b)
    resized = sorted(k for k in a if k in b and a[k] != b[k])
    flag = "OK " if not missing and not resized else "!! "
    print("  %s%-44s %5d files, %d missing, %d size-mismatch"
          % (flag, label, len(a), len(missing), len(resized)))
    for name in missing[:show]:
        print("        missing  %s  (%d bytes)" % (name, a[name]))
    if len(missing) > show:
        print("        ... %d more missing" % (len(missing) - show))
    for name in resized[:show]:
        print("        differs  %s  (%d -> %d)" % (name, a[name], b[name]))
    if len(resized) > show:
        print("        ... %d more mismatched" % (len(resized) - show))
    return len(missing), len(resized)


def run(bundle: str, pairs: tuple[tuple[str, str], ...], show: int) -> int:
    out = INSTALL / bundle
    print("\n=== %s bundle -> %s ===" % (bundle.upper(), out))
    if not out.is_dir():
        print("  bundle not built")
        return 1
    total_missing = 0
    for src_rel, dst_rel in pairs:
        miss, _ = compare(src_rel, SRC / src_rel, out / dst_rel, show)
        total_missing += max(miss, 0)
    return total_missing


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=("server", "client", "both"), default="both")
    ap.add_argument("--show", type=int, default=15, help="offenders listed per pair")
    args = ap.parse_args()

    bad = 0
    if args.target in ("server", "both"):
        bad += run("server", with_modules(SERVER_PAIRS, SERVER_MODULES), args.show)
    if args.target in ("client", "both"):
        # Prefer split slots; fall back to legacy client\
        for name in ("client_a", "client_b", "client"):
            if (INSTALL / name).is_dir():
                bad += run(name, with_modules(CLIENT_PAIRS, CLIENT_MODULES), args.show)

    print("\n" + "=" * 58)
    print("total missing files: %d" % bad)
    print("=" * 58)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
