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


def test_shared_reference_error_does_not_shrink_with_100_frames():
    sys.path.insert(0, str(SCRIPTS))
    import multiframe

    def frame(i):
        return {
            "frame": i,
            "timestamp": i * 0.1,
            "sharpness": 100.0,
            "confirmed": True,
            "dropped": False,
            "pose": "standing",
            "points": {"ref_top": [100, 100], "ref_base": [100, 500], "top": [300, 140], "base": [300, 500]},
        }

    r1 = multiframe.aggregate_multiframe(
        {"frames": [frame(0)]}, method="plane", ref=2.0, err_px=0.0, tol=0.05, runs=1000, seed=1
    )
    r100 = multiframe.aggregate_multiframe(
        {"frames": [frame(i) for i in range(100)]}, method="plane", ref=2.0, err_px=0.0, tol=0.05, runs=1000, seed=1
    )
    w1 = r1["high"] - r1["low"]
    w100 = r100["high"] - r100["low"]
    assert w100 >= 0.95 * w1
    assert r1["single_frame_fallback"] is True
    assert r100["single_frame_fallback"] is False


def test_wrong_horizon_triggers_trend_warning_and_bent_excluded(tmp_path):
    sys.path.insert(0, str(SCRIPTS))
    import multiframe

    f, cam_h, true_h, true_horizon = 1000.0, 1.5, 1.8, 400.0
    ref_h, ref_z = 2.0, 3.0

    def proj(x, y, z):
        return [500.0 + f * x / z, true_horizon + f * (cam_h - y) / z]

    frames = []
    for idx, z in enumerate((3.0, 4.5, 6.0, 8.0, 10.0)):
        frames.append(
            {
                "frame": idx,
                "timestamp": idx * 0.2,
                "sharpness": 100.0,
                "confirmed": True,
                "dropped": False,
                "pose": "standing",
                "points": {
                    "ref_top": proj(-0.8, ref_h, ref_z),
                    "ref_base": proj(-0.8, 0.0, ref_z),
                    "top": proj(0.8, true_h, z),
                    "base": proj(0.8, 0.0, z),
                },
            }
        )
    # Add a bent frame whose apparent height is wildly lower; must be excluded from headline
    frames.append(
        {
            "frame": 99,
            "timestamp": 2.0,
            "sharpness": 100.0,
            "confirmed": True,
            "dropped": False,
            "pose": "bent",
            "points": {
                "ref_top": proj(-0.8, ref_h, ref_z),
                "ref_base": proj(-0.8, 0.0, ref_z),
                "top": proj(0.8, 1.0, 5.0),
                "base": proj(0.8, 0.0, 5.0),
            },
        }
    )

    res = multiframe.aggregate_multiframe(
        {"frames": frames},
        method="depth",
        ref=ref_h,
        horizon=true_horizon - 35.0,  # wrong horizon
        err_px=0.5,
        tol=0.01,
        horizon_err=2.0,
        runs=400,
        seed=1,
    )
    assert res["trend"]["flagged"] is True
    assert any("trends" in w.lower() for w in res["warnings"])
    assert res["usable_frame_count"] == 5
    assert any(e["frame"] == 99 and "bent" in e["reason"] for e in res["excluded_frames"])

    # Verify CLI timeline PNG plot creation
    fjson = tmp_path / "frames.json"
    fjson.write_text(json.dumps({"frames": frames}), encoding="utf-8")
    plot_png = tmp_path / "timeline.png"
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "multiframe.py"),
            "measure",
            str(fjson),
            "--method",
            "depth",
            "--ref",
            str(ref_h),
            "--horizon",
            str(true_horizon),
            "--err",
            "0.5",
            "--tol",
            "0.01",
            "--runs",
            "200",
            "--plot",
            str(plot_png),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout)
    assert plot_png.is_file() and plot_png.stat().st_size > 100
    assert abs(out["estimate"] - true_h) < 0.05
