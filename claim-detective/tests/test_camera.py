"""Tests for camera.py vanishing-point solver (Pack 12a)."""

from __future__ import annotations

import json
import math
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import camera  # noqa: E402


def _make_camera_matrix(f: float, w: float, h: float, pitch_deg: float, roll_deg: float):
    """Build K and world->camera R for camera tilted by pitch_deg (+up) and rolled by roll_deg."""
    cx, cy = w / 2.0, h / 2.0
    K = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
    p = math.radians(pitch_deg)
    r = math.radians(roll_deg)

    # World: X right, Y forward, Z up. Level camera: cam_x = X, cam_y = -Z, cam_z = Y
    R0 = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]], dtype=np.float64)
    # Pitch around camera x-axis (positive pitch tilts forward +z up toward -y)
    Rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(p), math.sin(p)], [0.0, -math.sin(p), math.cos(p)]])
    # Roll around camera z-axis
    Rz = np.array([[math.cos(r), -math.sin(r), 0.0], [math.sin(r), math.cos(r), 0.0], [0.0, 0.0, 1.0]])
    R = Rz @ Rx @ R0
    return K, R


def _project_segment(K, R, cam_pos, p1_w, p2_w):
    def proj(pw):
        pc = R @ (np.array(pw, dtype=np.float64) - np.array(cam_pos, dtype=np.float64))
        assert pc[2] > 0.1
        uv = K @ pc
        return (float(uv[0] / uv[2]), float(uv[1] / uv[2]))

    return (proj(p1_w), proj(p2_w))


def _synthetic_grid_lines(K, R, cam_pos=(0.0, 0.0, 1.6)):
    x_lines = [
        _project_segment(K, R, cam_pos, (-2.5, 4.0, 0.0), (2.5, 4.0, 0.0)),
        _project_segment(K, R, cam_pos, (-2.5, 8.0, 0.0), (2.5, 8.0, 0.0)),
        _project_segment(K, R, cam_pos, (-2.5, 12.0, 0.0), (2.5, 12.0, 0.0)),
    ]
    y_lines = [
        _project_segment(K, R, cam_pos, (-2.0, 4.0, 0.0), (-2.0, 14.0, 0.0)),
        _project_segment(K, R, cam_pos, (2.0, 4.0, 0.0), (2.0, 14.0, 0.0)),
        _project_segment(K, R, cam_pos, (0.0, 4.0, 0.0), (0.0, 14.0, 0.0)),
    ]
    return x_lines, y_lines


@pytest.mark.parametrize(
    ("pitch", "roll"),
    [
        (10.0, 0.0),
        (-15.0, 0.0),
        (20.0, 8.0),
        (-25.0, -10.0),
        (25.0, 5.0),
    ],
)
def test_noise_free_focal_length_within_0_1_pct(pitch, roll):
    w, h, f_true = 1200.0, 900.0, 1000.0
    K, R = _make_camera_matrix(f_true, w, h, pitch, roll)
    # Note: oblique view makes both horizontal VPs finite; shift camera slightly in yaw too
    yaw = math.radians(30.0)
    Ry = np.array([[math.cos(yaw), -math.sin(yaw), 0.0], [math.sin(yaw), math.cos(yaw), 0.0], [0.0, 0.0, 1.0]])
    R_yaw = R @ Ry
    x_lines, y_lines = _synthetic_grid_lines(K, R_yaw, cam_pos=(1.5, -1.0, 1.6))

    res = camera.solve_camera(x_lines, y_lines, w, h)
    rel_err = abs(res["focal_px"] - f_true) / f_true
    assert rel_err < 0.001, f"pitch={pitch} roll={roll}: f={res['focal_px']:.2f} vs {f_true}"
    assert math.isclose(res["pitch_deg"], pitch, abs_tol=0.1)


def test_noisy_2px_error_spread_is_bounded():
    w, h, f_true = 1200.0, 900.0, 1000.0
    K, R = _make_camera_matrix(f_true, w, h, 15.0, 5.0)
    yaw = math.radians(35.0)
    Ry = np.array([[math.cos(yaw), -math.sin(yaw), 0.0], [math.sin(yaw), math.cos(yaw), 0.0], [0.0, 0.0, 1.0]])
    x_lines, y_lines = _synthetic_grid_lines(K, R @ Ry, cam_pos=(2.0, -1.0, 1.6))

    rng = random.Random(42)
    errs = []
    for _ in range(30):
        xl = [
            ((p1[0] + rng.gauss(0, 2), p1[1] + rng.gauss(0, 2)), (p2[0] + rng.gauss(0, 2), p2[1] + rng.gauss(0, 2)))
            for p1, p2 in x_lines
        ]
        yl = [
            ((p1[0] + rng.gauss(0, 2), p1[1] + rng.gauss(0, 2)), (p2[0] + rng.gauss(0, 2), p2[1] + rng.gauss(0, 2)))
            for p1, p2 in y_lines
        ]
        try:
            r = camera.solve_camera(xl, yl, w, h, residual_thresh_px=20.0)
            errs.append(abs(r["focal_px"] - f_true) / f_true)
        except ValueError:
            pass
    assert len(errs) >= 20
    assert sorted(errs)[len(errs) // 2] < 0.25


def test_refusals_and_warnings(tmp_path):
    # Fewer than 2 lines
    with pytest.raises(ValueError):
        camera.solve_camera([((0, 0), (200, 0))], [((0, 0), (0, 200)), ((50, 0), (50, 200))], 1000, 800)

    # Short line (< 5% of diagonal ~ 64 px)
    with pytest.raises(ValueError, match="short"):
        camera.solve_camera(
            [((100, 100), (110, 100)), ((100, 200), (500, 200))],
            [((200, 100), (200, 500)), ((400, 100), (400, 500))],
            1000,
            800,
        )

    # f^2 <= 0: both vanishing points on the same side of center (positive dot product)
    with pytest.raises(ValueError, match="f\\^2 <= 0"):
        camera.solve_camera(
            [((0, 0), (400, 100)), ((0, 300), (400, 250))],
            [((0, 50), (400, 120)), ((0, 400), (400, 260))],
            800,
            600,
        )

    # Nearly parallel pair (horizontal + horizontal lines -> VP at infinity)
    with pytest.raises(ValueError, match="infinity|parallel"):
        camera.solve_camera(
            [((100, 200), (700, 200)), ((100, 400), (700, 400))],
            [((100, 100), (300, 500)), ((600, 100), (400, 500))],
            800,
            600,
        )

    # High residual on 3 inconsistent lines
    with pytest.raises(ValueError, match="residual"):
        camera.solve_camera(
            [((100, 100), (500, 120)), ((100, 500), (500, 480)), ((100, 200), (500, 450))],
            [((100, 600), (300, 200)), ((700, 600), (500, 200))],
            800,
            600,
        )

    # CLI with --image, --cropped, --wide-angle
    img = tmp_path / "scene.png"
    Image.new("RGB", (1200, 900), (20, 20, 20)).save(img)
    K, R = _make_camera_matrix(1000.0, 1200.0, 900.0, 15.0, 0.0)
    yaw = math.radians(35.0)
    Ry = np.array([[math.cos(yaw), -math.sin(yaw), 0.0], [math.sin(yaw), math.cos(yaw), 0.0], [0.0, 0.0, 1.0]])
    xl, yl = _synthetic_grid_lines(K, R @ Ry, cam_pos=(2.0, -1.0, 1.6))
    x_arg = ";".join(f"{p1[0]:.2f},{p1[1]:.2f},{p2[0]:.2f},{p2[1]:.2f}" for p1, p2 in xl)
    y_arg = ";".join(f"{p1[0]:.2f},{p1[1]:.2f},{p2[0]:.2f},{p2[1]:.2f}" for p1, p2 in yl)
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "camera.py"),
            "solve",
            "--image",
            str(img),
            f"--x-lines={x_arg}",
            f"--y-lines={y_arg}",
            "--cropped",
            "--wide-angle",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout)
    assert any("cropped" in w for w in out["warnings"])
    assert any("wide-angle" in w for w in out["warnings"])


def test_vertical_lines_vs_orthogonal_fallback_and_auto_wide_angle():
    w, h, f_wide = 1200.0, 900.0, 600.0  # hfov = 2 * atan(1) = 90 deg > 75 deg
    cam_pos = (1.5, -1.0, 1.6)
    K, R = _make_camera_matrix(f_wide, w, h, 14.0, 4.0)
    yaw = math.radians(32.0)
    Ry = np.array([[math.cos(yaw), -math.sin(yaw), 0.0], [math.sin(yaw), math.cos(yaw), 0.0], [0.0, 0.0, 1.0]])
    R_yaw = R @ Ry
    xl, yl = _synthetic_grid_lines(K, R_yaw, cam_pos=cam_pos)

    res_ortho = camera.solve_camera(xl, yl, w, h)
    assert res_ortho["vertical_vp_source"] == "orthogonal_from_xy"
    assert res_ortho["hfov_deg"] > 75.0
    assert any("wide-angle" in wm for wm in res_ortho["warnings"])

    v_lines = [
        _project_segment(K, R_yaw, cam_pos, (-0.5, 5.0, 0.0), (-0.5, 5.0, 2.0)),
        _project_segment(K, R_yaw, cam_pos, (1.5, 7.0, 0.0), (1.5, 7.0, 2.2)),
    ]
    res_vert = camera.solve_camera(xl, yl, w, h, vertical_lines=v_lines)
    assert res_vert["vertical_vp_source"] == "vertical_lines"
    assert abs(res_vert["focal_px"] - f_wide) / f_wide < 0.001


def test_camera_cli_missing_dims_and_bad_image_exit_2(tmp_path):
    proc_no_dims = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "camera.py"),
            "solve",
            "--x-lines=0,100,400,200;0,300,400,250",
            "--y-lines=800,100,400,200;800,300,400,250",
        ],
        capture_output=True,
        text=True,
    )
    assert proc_no_dims.returncode == 2
    assert "width" in proc_no_dims.stderr.lower()

    proc_bad_img = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "camera.py"),
            "solve",
            "--image",
            str(tmp_path / "missing.jpg"),
            "--x-lines=0,100,400,200;0,300,400,250",
            "--y-lines=800,100,400,200;800,300,400,250",
        ],
        capture_output=True,
        text=True,
    )
    assert proc_bad_img.returncode == 2
    assert "cannot open" in proc_bad_img.stderr.lower()
