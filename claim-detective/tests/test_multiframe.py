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


def test_13a_unconfirmed_points_can_never_produce_true_or_false(tmp_path):
    """Unconfirmed points must never yield TRUE or FALSE through multiframe.py or measure.py."""
    sys.path.insert(0, str(SCRIPTS))
    import multiframe

    # Pathway 1: all frames have confirmed=False -> refused with exit 2 (no TRUE/FALSE)
    unconfirmed_manifest = {
        "frames": [
            {
                "frame": i,
                "timestamp": i * 0.2,
                "sharpness": 100.0,
                "confirmed": False,
                "dropped": False,
                "pose": "standing",
                "points": {"ref_top": [100, 100], "ref_base": [100, 500], "top": [300, 140], "base": [300, 500]},
                "point_sources": {"ref_top": "auto", "ref_base": "auto", "top": "auto", "base": "auto"},
            }
            for i in range(4)
        ]
    }
    f_unconf = tmp_path / "unconf.json"
    f_unconf.write_text(json.dumps(unconfirmed_manifest), encoding="utf-8")
    proc_mf = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "multiframe.py"),
            "measure",
            str(f_unconf),
            "--method",
            "plane",
            "--ref",
            "80",
            "--claim",
            "72",
        ],
        capture_output=True,
        text=True,
    )
    assert proc_mf.returncode == 2
    assert "TRUE" not in proc_mf.stdout and "FALSE" not in proc_mf.stdout

    # Pathway 2: confirmed=True BUT point_sources still contains 'auto' -> excluded, never TRUE/FALSE
    mixed_manifest = {
        "frames": [
            {
                "frame": 0,
                "timestamp": 0.0,
                "sharpness": 100.0,
                "confirmed": True,
                "dropped": False,
                "pose": "standing",
                "points": {"ref_top": [100, 100], "ref_base": [100, 500], "top": [300, 140], "base": [300, 500]},
                "point_sources": {"ref_top": "confirmed", "ref_base": "confirmed", "top": "auto", "base": "confirmed"},
            }
        ]
    }
    with pytest.raises(ValueError, match="No confirmed"):
        multiframe.aggregate_multiframe(mixed_manifest, method="plane", ref=80.0, claim=72.0)

    # Pathway 2b: 1 confirmed frame + 1 frame with 'auto' point_sources -> fallback triggers CANT_TELL
    partial_manifest = {
        "frames": [
            {
                "frame": 0,
                "timestamp": 0.0,
                "sharpness": 100.0,
                "confirmed": True,
                "dropped": False,
                "pose": "standing",
                "points": {"ref_top": [100, 100], "ref_base": [100, 500], "top": [300, 140], "base": [300, 500]},
                "point_sources": {
                    "ref_top": "confirmed",
                    "ref_base": "confirmed",
                    "top": "confirmed",
                    "base": "confirmed",
                },
            },
            {
                "frame": 1,
                "timestamp": 0.2,
                "sharpness": 90.0,
                "confirmed": True,
                "dropped": False,
                "pose": "standing",
                "points": {"ref_top": [100, 100], "ref_base": [100, 500], "top": [300, 140], "base": [300, 500]},
                "point_sources": {"top": "auto"},
            },
        ]
    }
    res_partial = multiframe.aggregate_multiframe(
        partial_manifest, method="plane", ref=80.0, err_px=1.0, tol=0.01, claim=72.0, runs=200
    )
    assert res_partial["verdict"] == "CANT_TELL"
    assert res_partial["single_frame_fallback"] is True
    assert "unconfirmed points" in res_partial["warnings"]

    # Pathway 3: passing a single unconfirmed frame JSON directly to measure.py --points-json -> CANT_TELL
    frame_json = tmp_path / "single_frame.json"
    frame_json.write_text(json.dumps(unconfirmed_manifest["frames"][0]), encoding="utf-8")
    proc_m = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "measure.py"),
            "plane",
            "--ref",
            "80",
            "--ref-top",
            "100,100",
            "--ref-base",
            "100,500",
            "--top",
            "300,140",
            "--base",
            "300,500",
            "--claim",
            "72",
            "--points-json",
            str(frame_json),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc_m.stdout)
    assert data["verdict"] == "CANT_TELL"
    assert "unconfirmed points" in data["warnings"]


def test_confirm_overrides_pose_drop_and_rejects_invalid_pose(tmp_path):
    fjson = tmp_path / "frames.json"
    fjson.write_text(
        json.dumps(
            {
                "frames": [
                    {
                        "frame": 0,
                        "timestamp": 0.0,
                        "sharpness": 50.0,
                        "confirmed": False,
                        "dropped": False,
                        "pose": "unknown",
                        "points": {"top": [100, 100], "base": [100, 200]},
                        "point_sources": {"top": "auto", "base": "auto"},
                    },
                    {
                        "frame": 1,
                        "timestamp": 0.2,
                        "sharpness": 120.0,
                        "confirmed": False,
                        "dropped": False,
                        "pose": "standing",
                        "points": {"top": [100, 100], "base": [100, 200]},
                        "point_sources": {"top": "auto", "base": "auto"},
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "multiframe.py"),
            "confirm",
            str(fjson),
            "--frame",
            "0",
            "--pose",
            "0=bent",
            "--drop",
            "1",
            "--json",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    updated = json.loads(fjson.read_text(encoding="utf-8"))
    f0, f1 = updated["frames"]
    assert f0["confirmed"] is True
    assert f0["pose"] == "bent"
    assert all(v == "confirmed" for v in f0["point_sources"].values())
    assert f1["dropped"] is True

    bad_pose = subprocess.run(
        [sys.executable, str(SCRIPTS / "multiframe.py"), "confirm", str(fjson), "--pose", "0=flying"],
        capture_output=True,
        text=True,
    )
    assert bad_pose.returncode == 2
    assert "invalid pose" in bad_pose.stderr.lower()


def test_under_3_usable_frames_fallback_picks_sharpest_and_tilted_measure():
    sys.path.insert(0, str(SCRIPTS))
    import multiframe

    manifest = {
        "frames": [
            {
                "frame": 0,
                "timestamp": 0.0,
                "sharpness": 40.0,
                "confirmed": True,
                "dropped": False,
                "pose": "standing",
                "points": {"ref_top": [100, 100], "ref_base": [100, 500], "top": [300, 200], "base": [300, 500]},
            },
            {
                "frame": 1,
                "timestamp": 0.2,
                "sharpness": 200.0,  # sharpest
                "confirmed": True,
                "dropped": False,
                "pose": "standing",
                "points": {"ref_top": [100, 100], "ref_base": [100, 500], "top": [300, 140], "base": [300, 500]},
            },
        ]
    }
    res = multiframe.aggregate_multiframe(manifest, method="plane", ref=80.0, err_px=0.5, tol=0.01, runs=200)
    assert res["single_frame_fallback"] is True
    assert res["active_frame_count"] == 1
    assert res["per_frame"][0]["frame"] == 1
    assert any("falling back to single-frame" in w for w in res["warnings"])

    # Also exercise tilted aggregation path with level horizon (v at infinity)
    res_t = multiframe.aggregate_multiframe(
        manifest,
        method="tilted",
        ref=2.0,
        horizon_l=(0.0, 1.0, 0.0),
        vertical_vp=(0.0, -1.0, 0.0),
        err_px=0.5,
        tol=0.01,
        runs=200,
    )
    assert res_t["method"] == "multiframe-tilted"
    assert res_t["low"] <= res_t["estimate"] <= res_t["high"]


def test_select_invalid_inputs_exit_2(tmp_path):
    p_missing = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "multiframe.py"),
            "select",
            str(tmp_path / "nope.mp4"),
            "--out",
            str(tmp_path / "o"),
        ],
        capture_output=True,
        text=True,
    )
    assert p_missing.returncode == 2
    assert "not found" in p_missing.stderr.lower()

    clip = tmp_path / "dummy.mp4"
    clip.write_bytes(b"")
    p_every = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "multiframe.py"),
            "select",
            str(clip),
            "--every",
            "-1",
            "--out",
            str(tmp_path / "o2"),
        ],
        capture_output=True,
        text=True,
    )
    assert p_every.returncode == 2
    assert "every" in p_every.stderr.lower()
