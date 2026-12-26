#!/usr/bin/env python3
"""Copies web/ (single source of truth) into cloud/public/ while preserving cloud-only _headers and robots.txt."""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "web"
DST = ROOT / "cloud" / "public"
KEEP_IN_DST = {"_headers", "robots.txt"}


def main() -> None:
    if not SRC.is_dir():
        raise SystemExit(f"Source directory not found: {SRC}")
    DST.mkdir(parents=True, exist_ok=True)

    # Preserve cloud-only static files
    preserved: dict[str, bytes] = {}
    for name in KEEP_IN_DST:
        p = DST / name
        if p.is_file():
            preserved[name] = p.read_bytes()

    # Remove stale files not in web/ or KEEP_IN_DST
    for item in list(DST.iterdir()):
        if item.name in KEEP_IN_DST:
            continue
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()

    # Copy everything from web/ (skipping OS junk)
    for item in SRC.iterdir():
        if item.name in {".DS_Store", "Thumbs.db"}:
            continue
        target = DST / item.name
        if item.is_dir():
            shutil.copytree(item, target, ignore=shutil.ignore_patterns(".DS_Store", "Thumbs.db"))
        else:
            shutil.copy2(item, target)

    # Restore preserved cloud-only files
    for name, data in preserved.items():
        (DST / name).write_bytes(data)

    # Normalize CRLF -> LF on vendored CSS so diffs stay clean
    for css_path in DST.rglob("*.css"):
        raw = css_path.read_bytes()
        if b"\r\n" in raw:
            css_path.write_bytes(raw.replace(b"\r\n", b"\n"))

    print(f"Synced {SRC} -> {DST} (preserved: {', '.join(sorted(preserved)) or 'none'})")


if __name__ == "__main__":
    main()
