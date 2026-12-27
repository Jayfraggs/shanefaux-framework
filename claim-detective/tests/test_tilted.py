"""Tests for measure.py tilted camera height (Pack 12b)."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import camera  # noqa: E402
import measure  # noqa: E402


def _make_cam(f: float, w: float, h: float, pitch_deg: float, roll_deg: float, yaw_deg: float = 30.0):
    cx, cy = w / 2.0, h / 2.0
    K = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
    p = math.radians(pitch_deg)
    r = math.radians(roll_deg)
    y = math.radians(yaw_deg)
    R0 = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]], dtype=np.float64)
    Rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(p), math.sin(p)], [0.0, -math.sin(p), math.cos(p)]])
    Rz = np.array([[math.cos(r), -math.sin(r), 0.0], [math.sin(r), math.cos(r), 0.0], [0.0, 0.0, 1.0]])
    Ry = np.array([[math.cos(y), -math.sin(y), 0.0], [math.sin(y), math.cos(y), 0.0], [0.0, 0.0, 1.0]])
    return K, Rz @ Rx @ R0 @ Ry


def _proj(K, R, cam_pos, pw):
    pc = R @ (np.array(pw, dtype=np.float64) - np.array(cam_pos, dtype=np.float64))
    assert pc[2] > 0.1
    uv = K @ pc
    return (float(uv[0] / uv[2]), float(uv[1] / uv[2]))


@pytest.mark.parametrize(
    ("pitch", "roll"),
    [
        (-12.0, 0.0),
        (15.0, 6.0),
        (-20.0, -8.0),
        (18.0, -10.0),
    ],
)
def test_tilted_recovers_height_within_0_1_pct(pitch, roll):
    w, h, f = 1200.0, 900.0, 1000.0
    cam_pos = (1.5, -1.0, 1.6)
    K, R = _make_cam(f, w, h, pitch, roll, yaw_deg=32.0)

    x_lines = [
        (_proj(K, R, cam_pos, (-2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (2.0, 4.0, 0.0))),
        (_proj(K, R, cam_pos, (-2.0, 8.0, 0.0)), _proj(K, R, cam_pos, (2.0, 8.0, 0.0))),
    ]
    y_lines = [
        (_proj(K, R, cam_pos, (-2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (-2.0, 12.0, 0.0))),
        (_proj(K, R, cam_pos, (2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (2.0, 12.0, 0.0))),
    ]
    cam = camera.solve_camera(x_lines, y_lines, w, h)

    ref_h, tgt_h = 2.0, 1.75
    rb = _proj(K, R, cam_pos, (-0.5, 5.0, 0.0))
    rt = _proj(K, R, cam_pos, (-0.5, 5.0, ref_h))
    b = _proj(K, R, cam_pos, (1.2, 8.5, 0.0))
    t = _proj(K, R, cam_pos, (1.2, 8.5, tgt_h))

    est = measure.tilted(ref_h, rt, rb, t, b, cam["horizon_line"], cam["vertical_vp"])
    rel_err = abs(est - tgt_h) / tgt_h
    assert rel_err < 0.001, f"pitch={pitch} roll={roll}: est={est:.4f} vs {tgt_h}"


def test_level_camera_with_v_at_infinity_matches_depth():
    horizon = 400.0
    ref_h = 2.0
    rt, rb = (200.0, 200.0), (200.0, 800.0)
    t, b = (600.0, 320.0), (600.0, 700.0)
    h_depth = measure.depth(ref_h, rt, rb, t, b, horizon)
    h_tilted = measure.tilted(ref_h, rt, rb, t, b, (0.0, 1.0, -horizon), (0.0, -1.0, 0.0))
    assert math.isclose(h_tilted, h_depth, rel_tol=1e-9, abs_tol=1e-9)


def test_tilted_rejects_negative_ratio():
    # Inverted target (top below base when horizon is above) -> negative ratio
    with pytest.raises(ValueError):
        measure.tilted(2.0, (200, 200), (200, 800), (600, 750), (600, 600), (0, 1, -400), (0, -1, 0))


def test_tilted_cli_with_camera_json_and_exif_warning(tmp_path):
    w, h, f = 1200.0, 900.0, 1000.0
    cam_pos = (1.5, -1.0, 1.6)
    K, R = _make_cam(f, w, h, 14.0, 4.0, yaw_deg=32.0)
    x_lines = [
        (_proj(K, R, cam_pos, (-2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (2.0, 4.0, 0.0))),
        (_proj(K, R, cam_pos, (-2.0, 8.0, 0.0)), _proj(K, R, cam_pos, (2.0, 8.0, 0.0))),
    ]
    y_lines = [
        (_proj(K, R, cam_pos, (-2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (-2.0, 12.0, 0.0))),
        (_proj(K, R, cam_pos, (2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (2.0, 12.0, 0.0))),
    ]
    cam = camera.solve_camera(x_lines, y_lines, w, h)
    cam_file = tmp_path / "cam.json"
    cam_file.write_text(json.dumps(cam), encoding="utf-8")

    rb = _proj(K, R, cam_pos, (-0.5, 5.0, 0.0))
    rt = _proj(K, R, cam_pos, (-0.5, 5.0, 2.0))
    b = _proj(K, R, cam_pos, (1.2, 8.5, 0.0))
    t = _proj(K, R, cam_pos, (1.2, 8.5, 1.75))

    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "measure.py"),
            "tilted",
            "--ref",
            "2.0",
            f"--ref-top={rt[0]:.2f},{rt[1]:.2f}",
            f"--ref-base={rb[0]:.2f},{rb[1]:.2f}",
            f"--top={t[0]:.2f},{t[1]:.2f}",
            f"--base={b[0]:.2f},{b[1]:.2f}",
            "--camera-json",
            str(cam_file),
            "--err",
            "1.5",
            "--tol",
            "0.01",
            "--runs",
            "100",
            "--exif-focal-px",
            "2000",
            "--unit",
            "m",
            "--claim",
            "1.75",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    res = json.loads(proc.stdout)
    assert res["method"] == "tilted"
    assert res["low"] <= 1.75 <= res["high"]
    assert any("EXIF" in wmsg for wmsg in res["warnings"])
    assert "both bases on the same flat ground" in res["assumptions"]
    assert "both objects upright" in res["assumptions"]


def test_tilted_cli_refits_camera_per_mc_run_and_agreeing_exif_no_warning():
    w, h, f = 1200.0, 900.0, 1000.0
    cam_pos = (1.5, -1.0, 1.6)
    K, R = _make_cam(f, w, h, 14.0, 4.0, yaw_deg=32.0)
    xl = [
        (_proj(K, R, cam_pos, (-2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (2.0, 4.0, 0.0))),
        (_proj(K, R, cam_pos, (-2.0, 8.0, 0.0)), _proj(K, R, cam_pos, (2.0, 8.0, 0.0))),
    ]
    yl = [
        (_proj(K, R, cam_pos, (-2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (-2.0, 12.0, 0.0))),
        (_proj(K, R, cam_pos, (2.0, 4.0, 0.0)), _proj(K, R, cam_pos, (2.0, 12.0, 0.0))),
    ]
    x_arg = ";".join(f"{p1[0]:.2f},{p1[1]:.2f},{p2[0]:.2f},{p2[1]:.2f}" for p1, p2 in xl)
    y_arg = ";".join(f"{p1[0]:.2f},{p1[1]:.2f},{p2[0]:.2f},{p2[1]:.2f}" for p1, p2 in yl)
    rb = _proj(K, R, cam_pos, (-0.5, 5.0, 0.0))
    rt = _proj(K, R, cam_pos, (-0.5, 5.0, 2.0))
    b = _proj(K, R, cam_pos, (1.2, 8.5, 0.0))
    t = _proj(K, R, cam_pos, (1.2, 8.5, 1.75))

    # Deterministic err=0, tol=0 with matching EXIF focal length (1000 px) -> no EXIF warning
    proc_det = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "measure.py"),
            "tilted",
            "--ref",
            "2.0",
            f"--ref-top={rt[0]:.2f},{rt[1]:.2f}",
            f"--ref-base={rb[0]:.2f},{rb[1]:.2f}",
            f"--top={t[0]:.2f},{t[1]:.2f}",
            f"--base={b[0]:.2f},{b[1]:.2f}",
            f"--x-lines={x_arg}",
            f"--y-lines={y_arg}",
            "--width",
            str(w),
            "--height",
            str(h),
            "--err",
            "0",
            "--tol",
            "0",
            "--exif-focal-px",
            "1050",
            "--unit",
            "m",
            "--claim",
            "1.75",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    det = json.loads(proc_det.stdout)
    assert det["low"] == det["estimate"] == det["high"]
    assert abs(det["estimate"] - 1.75) / 1.75 < 0.001
    assert not any("EXIF" in wm for wm in det["warnings"])

    # With non-zero noise, refits camera per MC run; unconfirmed 'auto' point forces CANT_TELL
    proc_auto = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "measure.py"),
            "tilted",
            "--ref",
            "2.0",
            f"--ref-top={rt[0]:.2f},{rt[1]:.2f}",
            f"--ref-base={rb[0]:.2f},{rb[1]:.2f}",
            f"--top={t[0]:.2f},{t[1]:.2f}",
            f"--base={b[0]:.2f},{b[1]:.2f}",
            f"--x-lines={x_arg}",
            f"--y-lines={y_arg}",
            "--width",
            str(w),
            "--height",
            str(h),
            "--err",
            "1.0",
            "--tol",
            "0.01",
            "--runs",
            "60",
            "--point-sources",
            "top=auto",
            "--claim",
            "1.75",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    auto_res = json.loads(proc_auto.stdout)
    assert auto_res["verdict"] == "CANT_TELL"
    assert "unconfirmed points" in auto_res["warnings"]


def test_tilted_cli_refuses_when_over_5pct_mc_fits_fail():
    # Base very close to horizon line with large pixel noise causes >5% invalid fits -> exit 2
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "measure.py"),
            "tilted",
            "--ref",
            "2.0",
            "--ref-top=200,300",
            "--ref-base=200,401",
            "--top=500,300",
            "--base=500,401",
            "--horizon-line=0,1,-400",
            "--vertical-vp=0,-1,0",
            "--err",
            "15",
            "--runs",
            "80",
            "--json",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2
    assert "unstable" in proc.stderr.lower()
