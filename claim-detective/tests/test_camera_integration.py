"""Integration and synthetic depth-vs-tilted benchmark test (Pack 12c)."""

from __future__ import annotations

import json
import math
import statistics
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import camera  # noqa: E402
import measure  # noqa: E402


def _make_cam(f, w, h, pitch_deg, roll_deg, yaw_deg=32.0):
    cx, cy = w / 2.0, h / 2.0
    K = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
    p, r, y = map(math.radians, (pitch_deg, roll_deg, yaw_deg))
    R0 = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]], dtype=np.float64)
    Rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(p), math.sin(p)], [0.0, -math.sin(p), math.cos(p)]])
    Rz = np.array([[math.cos(r), -math.sin(r), 0.0], [math.sin(r), math.cos(r), 0.0], [0.0, 0.0, 1.0]])
    Ry = np.array([[math.cos(y), -math.sin(y), 0.0], [math.sin(y), math.cos(y), 0.0], [0.0, 0.0, 1.0]])
    return K, Rz @ Rx @ R0 @ Ry


def _proj(K, R, cam_pos, pw):
    pc = R @ (np.array(pw, dtype=np.float64) - np.array(cam_pos, dtype=np.float64))
    uv = K @ pc
    return (float(uv[0] / uv[2]), float(uv[1] / uv[2]))


def test_card_draws_tilted_lines_and_horizon(tmp_path):
    img = tmp_path / "scene.png"
    Image.new("RGB", (800, 600), (20, 24, 30)).save(img)

    base_res = {
        "schema": 1,
        "method": "tilted",
        "estimate": 1.8,
        "low": 1.74,
        "high": 1.86,
        "unit": "m",
        "claim": 1.8,
        "verdict": "TRUE",
        "assumptions": ["both bases on the same flat ground", "both objects upright"],
        "warnings": [],
        "points": {"ref_top": [150, 200], "ref_base": [150, 500], "top": [500, 250], "base": [500, 500]},
        "ref": 2.0,
    }
    full_res = dict(
        base_res,
        horizon_line=[0.08, 0.9968, -280.0],
        x_lines=[[[50, 500], [350, 320]], [[100, 550], [450, 340]]],
        y_lines=[[[700, 500], [400, 320]], [[650, 550], [350, 350]]],
    )
    r_base = tmp_path / "base.json"
    r_full = tmp_path / "full.json"
    r_base.write_text(json.dumps(base_res), encoding="utf-8")
    r_full.write_text(json.dumps(full_res), encoding="utf-8")
    c_base = tmp_path / "c_base.png"
    c_full = tmp_path / "c_full.png"

    for rj, cp in ((r_base, c_base), (r_full, c_full)):
        subprocess.run(
            [sys.executable, str(SCRIPTS / "card.py"), "--image", str(img), "--result", str(rj), "--out", str(cp)],
            check=True,
            capture_output=True,
            text=True,
        )
    assert np.asarray(Image.open(c_base)).tobytes() != np.asarray(Image.open(c_full)).tobytes()


def test_tilted_beats_level_depth_on_tilted_rolled_synthetic_cases():
    w, h, f = 1200.0, 900.0, 1000.0
    cam_pos = (1.5, -1.0, 1.6)
    depth_errs = []
    tilted_errs = []
    for pitch, roll in ((15.0, 8.0), (-18.0, 10.0), (20.0, -9.0), (-15.0, -7.0)):
        K, R = _make_cam(f, w, h, pitch, roll)
        xl = [
            (_proj(K, R, cam_pos, (-2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (2.0, 4.0, 0.0))),
            (_proj(K, R, cam_pos, (-2.0, 8.0, 0.0)), _proj(K, R, cam_pos, (2.0, 8.0, 0.0))),
        ]
        yl = [
            (_proj(K, R, cam_pos, (-2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (-2.0, 12.0, 0.0))),
            (_proj(K, R, cam_pos, (2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (2.0, 12.0, 0.0))),
        ]
        cam = camera.solve_camera(xl, yl, w, h)
        ref_h, tgt_h = 2.0, 1.75
        rb = _proj(K, R, cam_pos, (-0.5, 5.0, 0.0))
        rt = _proj(K, R, cam_pos, (-0.5, 5.0, ref_h))
        b = _proj(K, R, cam_pos, (1.2, 8.5, 0.0))
        t = _proj(K, R, cam_pos, (1.2, 8.5, tgt_h))

        h_tilt = measure.tilted(ref_h, rt, rb, t, b, cam["horizon_line"], cam["vertical_vp"])
        tilted_errs.append(abs(h_tilt - tgt_h) / tgt_h * 100.0)
        try:
            h_dep = measure.depth(ref_h, rt, rb, t, b, cam["horizon_y_center"])
            depth_errs.append(abs(h_dep - tgt_h) / tgt_h * 100.0)
        except ValueError:
            depth_errs.append(float("inf"))

    assert statistics.median(tilted_errs) < 0.1
    assert statistics.median(tilted_errs) < statistics.median(depth_errs)


def test_card_renders_tilted_without_horizon_line_fallback(tmp_path):
    img = tmp_path / "scene.png"
    Image.new("RGB", (640, 480), (20, 24, 30)).save(img)
    res_file = tmp_path / "tilted_no_h.json"
    res_file.write_text(
        json.dumps(
            {
                "schema": 1,
                "method": "tilted",
                "estimate": 1.8,
                "low": 1.74,
                "high": 1.86,
                "unit": "m",
                "claim": 1.8,
                "verdict": "TRUE",
                "assumptions": ["both bases on the same flat ground", "both objects upright"],
                "warnings": [],
                "points": {"ref_top": [120, 120], "ref_base": [120, 420], "top": [400, 160], "base": [400, 420]},
                "ref": 2.0,
            }
        ),
        encoding="utf-8",
    )
    out_card = tmp_path / "card.png"
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "card.py"),
            "--image",
            str(img),
            "--result",
            str(res_file),
            "--out",
            str(out_card),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert out_card.is_file() and out_card.stat().st_size > 100
