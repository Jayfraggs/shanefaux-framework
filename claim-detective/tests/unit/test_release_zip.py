"""Tests verifying claim-detective.zip release allow-list and checksum (Pack 10.6)."""

from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_release  # noqa: E402


def test_release_zip_allowlist_and_exclusions(tmp_path):
    out_zip = tmp_path / "claim-detective.zip"
    zip_path, sha_path = build_release.build_release_zip(out_zip, base_dir=ROOT)

    assert zip_path.is_file()
    assert sha_path.is_file()

    expected_sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    sha_line = sha_path.read_text(encoding="utf-8").strip()
    assert sha_line == f"{expected_sha}  claim-detective.zip"

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()

    assert "claim-detective/SKILL.md" in names
    assert any(n.startswith("claim-detective/scripts/") and n.endswith(".py") for n in names)
    assert any(n.startswith("claim-detective/references/") for n in names)
    assert any(n.startswith("claim-detective/schema/") for n in names)

    forbidden_exts = (".jpg", ".jpeg", ".png", ".heic", ".mp4", ".mov", ".pyc")
    forbidden_parts = ("/bench/", "/tests/", "/models/", "__pycache__", ".pytest_cache", ".ruff_cache")
    for name in names:
        assert not name.lower().endswith(forbidden_exts), f"media/cache leaked: {name}"
        assert not any(part in name for part in forbidden_parts), f"disallowed path leaked: {name}"
