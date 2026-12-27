#!/usr/bin/env python3
"""Build claim-detective.zip from an explicit allow-list plus SHA-256 checksum."""

from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ALLOWED_TOP_FILES = ("SKILL.md", "requirements-ai.txt")
ALLOWED_SUBDIRS = ("references", "schema", "scripts")
ALLOWED_SUFFIXES = {
    "references": {".json", ".md"},
    "schema": {".json"},
    "scripts": {".py"},
}
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".ruff_cache", "models", "bench", "tests"}
MEDIA_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".mp4", ".mov", ".webp", ".gif"}


def collect_allowlisted_files(base_dir: Path = BASE_DIR) -> list[tuple[Path, str]]:
    """Return sorted (abs_path, arcname) pairs strictly matching the release allow-list."""
    entries: list[tuple[Path, str]] = []
    for name in ALLOWED_TOP_FILES:
        p = base_dir / name
        if p.is_file():
            entries.append((p, f"claim-detective/{name}"))

    for sub in ALLOWED_SUBDIRS:
        sub_dir = base_dir / sub
        if not sub_dir.is_dir():
            continue
        allowed_ext = ALLOWED_SUFFIXES[sub]
        for p in sorted(sub_dir.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(base_dir)
            if any(part in SKIP_DIRS for part in rel.parts):
                continue
            if p.suffix.lower() in MEDIA_EXTS or p.suffix.lower() not in allowed_ext:
                continue
            entries.append((p, f"claim-detective/{rel.as_posix()}"))

    entries.sort(key=lambda pair: pair[1])
    return entries


def build_release_zip(out_zip: Path, base_dir: Path = BASE_DIR) -> tuple[Path, Path]:
    """Create deterministic release zip from allow-list and write <zip>.sha256."""
    entries = collect_allowlisted_files(base_dir)
    if not entries:
        raise ValueError(f"No allow-listed release files found in {base_dir}")

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arcname in entries:
            info = zipfile.ZipInfo(filename=arcname, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, src.read_bytes())

    digest = hashlib.sha256(out_zip.read_bytes()).hexdigest()
    sha_path = out_zip.with_name(f"{out_zip.name}.sha256")
    sha_path.write_text(f"{digest}  {out_zip.name}\n", encoding="utf-8")
    return out_zip, sha_path


def main() -> None:
    p = argparse.ArgumentParser(description="Build allow-listed claim-detective.zip + SHA-256 checksum.")
    p.add_argument("--out", default="dist/claim-detective.zip", help="Output zip path.")
    p.add_argument("--base-dir", default=str(BASE_DIR), help="Path to claim-detective directory.")
    a = p.parse_args()
    try:
        zpath, spath = build_release_zip(Path(a.out), Path(a.base_dir))
    except (OSError, ValueError) as exc:
        print(f"Release build failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
    print(f"Built {zpath} and {spath}")


if __name__ == "__main__":
    main()
