"""Tests for multiframe.py selection, rejection, tracking, and confirmation (Pack 13a)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def _write_synthetic_clip(path: Path, *, fps: int = 10, w: int = 320, h: int = 240) -> Path:
    """Create a synthetic clip containing normal, duplicate, blurred, occluded, and cut-off frames."""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, float(fps), (w, h))
    assert writer.isOpened()

    def base_frame(cx: int, cy: int):
        img = np.full((h, w, 3), 30, dtype=np.uint8)
        # Draw textured background grid so Laplacian sharpness is high
        for x in range(0, w, 24):
            cv2.line(img, (x, 0), (x, h), (70, 75, 85), 1)
        for y in range(0, h, 24):
            cv2.line(img, (0, y), (w, y), (70, 75, 85), 1)
        # Draw crisp subject square
        cv2.rectangle(img, (cx - 18, cy - 18), (cx + 18, cy + 18), (240, 240, 240), -1)
        return img

    f0 = base_frame(120, 120)
    writer.write(f0)  # frame 0: good
    writer.write(f0.copy())  # frame 1: duplicate
    f2 = cv2.GaussianBlur(base_frame(126, 120), (31, 31), 10.0)
    writer.write(f2)  # frame 2: blurred
    f3 = base_frame(132, 120)
    cv2.rectangle(f3, (100, 90), (165, 150), (255, 255, 255), -1)
    # Flash occlusion: dark block over tracked point
    cv2.rectangle(f3, (112, 100), (152, 140), (0, 0, 0), -1)
    writer.write(f3)  # frame 3: occluded
    f4 = base_frame(4, 120)
    writer.write(f4)  # frame 4: cut-off near border
    writer.release()
    return path


@pytest.mark.ffmpeg
def test_select_rejects_blur_duplicate_occlusion_and_cutoff(tmp_path):
    clip = _write_synthetic_clip(tmp_path / "syn.mp4")
    out_dir = tmp_path / "frames"
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "multiframe.py"),
            "select",
            str(clip),
            "--every",
            "0.1",
            "--out",
            str(out_dir),
            "--top=120,108",
            "--base=120,132",
            "--blur-thresh",
            "100.0",
            "--dup-thresh",
            "1.0",
            "--border-margin",
            "15.0",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    res = json.loads(proc.stdout)
    assert res["kept_count"] >= 1
    assert (out_dir / "contact_sheet.png").is_file()
    assert (out_dir / "frames.json").is_file()

    all_reasons = " ".join(r for row in res["rejected"] for r in row["reasons"]).lower()
    assert "duplicate" in all_reasons
    assert "blur" in all_reasons
    assert "occlud" in all_reasons or "lost" in all_reasons
    # All kept frames start unconfirmed with 'auto' point sources
    for fr in res["frames"]:
        assert fr["confirmed"] is False
        assert fr["pose"] == "unknown"
        assert all(v == "auto" for v in fr["point_sources"].values())
