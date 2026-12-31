#!/usr/bin/env python3
"""PostgreSQL for the server, in engine/pgsql: the programs only, nothing gets installed.

    py -3 tools/get_postgres.py                  download it (390 MB, about 65 MB stay)
    py -3 tools/get_postgres.py --zip FILE       take a zip that is already here

The zip is the one postgresql.org points to for Windows. Any other file is refused.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "engine" / "pgsql"
VERSION = "18.7"
URL = "https://get.enterprisedb.com/postgresql/postgresql-18.7-2-windows-x64-binaries.zip"
SHA256 = "74f3740a2e7844118857f297c2067d226f8f2b0652de96022ce54bb27cd60a79"
# What one small database on this PC needs: no pgAdmin, no documentation, no extras.
KEEP = re.compile(r"pgsql/(bin/((postgres|initdb|pg_ctl|pg_dump|pg_restore|psql)\.exe|(icu\w+|zlib1|libcrypto-3-x64|"
                  r"libssl-3-x64|libiconv-2|libintl-9|liblz4|libpq|libxml2|libzstd)\.dll)"
                  r"|lib/(plpgsql|dict_snowball|libpqwalreceiver)\.dll"
                  r"|share/([^/]+|extension/plpgsql[^/]*|(timezone|timezonesets|tsearch_data)/.+)"
                  r"|(server_license|commandlinetools_3rd_party_licenses)\.txt)")


def ready(target: Path = TARGET) -> bool:
    try:
        return (target / "VERSION").read_text(encoding="ascii") == VERSION
    except OSError:
        return False


def unpack(archive: Path, target: Path = TARGET) -> None:
    digest = hashlib.sha256()
    with archive.open("rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    if digest.hexdigest() != SHA256:
        sys.exit("This is not the PostgreSQL %s this project was tested with.\n  expected SHA-256 %s\n  got              %s\n"
                 "Nothing was unpacked." % (VERSION, SHA256, digest.hexdigest()))
    new = target.with_name(target.name + ".new")
    shutil.rmtree(new, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            if not item.is_dir() and KEEP.fullmatch(item.filename) and ".." not in item.filename.split("/"):
                to = new / item.filename.split("/", 1)[1]
                to.parent.mkdir(parents=True, exist_ok=True)
                with z.open(item) as src, to.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
    (new / "VERSION").write_text(VERSION, encoding="ascii")
    shutil.rmtree(target, ignore_errors=True)
    new.replace(target)


def ensure(archive: Path | None = None, target: Path = TARGET) -> Path:
    if ready(target):
        return target
    if archive:
        unpack(archive, target)
        return target
    print("Downloading PostgreSQL %s (390 MB): %s" % (VERSION, URL), flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "pgsql.zip"
        with urllib.request.urlopen(URL, timeout=60) as r, file.open("wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        unpack(file, target)
    return target


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", type=Path)
    print(ensure(ap.parse_args().zip))
