import json
import math
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
VIDEO = SCRIPTS / "video.py"
MEASURE = SCRIPTS / "measure.py"
G = 9.80665


def run_cli(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def write_clip(path, frames, fps=30.0):
    h, w = frames[0].shape[:2]
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (w, h))
    assert writer.isOpened()
    for fr in frames:
        writer.write(fr)
    writer.release()


def draw_target(img, cx, cy):
    x, y = int(round(cx)), int(round(cy))
    cv2.circle(img, (x, y), 10, (20, 20, 20), -1)
    cv2.circle(img, (x, y), 6, (235, 235, 235), 2)
    cv2.circle(img, (x, y), 2, (20, 20, 20), -1)


def make_textured_bg(w, h):
    bg = np.full((h, w, 3), 210, dtype=np.uint8)
    for gx in range(40, w, 80):
        for gy in range(40, h, 80):
            cv2.rectangle(bg, (gx - 6, gy - 6), (gx + 6, gy + 6), (90, 90, 120), -1)
            cv2.circle(bg, (gx, gy), 2, (240, 240, 240), -1)
    return bg


def shift_bg(bg, dx, dy):
    m = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(bg, m, (bg.shape[1], bg.shape[0]), borderMode=cv2.BORDER_REFLECT)


def test_info_and_duplicates(tmp_path):
    clip = tmp_path / "dups.mp4"
    frames = []
    for i in range(10):
        img = np.full((240, 320, 3), 200, dtype=np.uint8)
        # Keep frames 3==2 and 7==6 as duplicates.
        pos = i
        if i == 3:
            pos = 2
        elif i == 7:
            pos = 6
        draw_target(img, 50 + pos * 20, 120)
        frames.append(img)
    write_clip(clip, frames, fps=30.0)

    r = run_cli(str(VIDEO), "info", str(clip), "--json")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["resolution"] == [320, 240]
    assert data["frame_count"] == 10
    assert data["duplicate_frame_count"] == 2
    assert data["avg_fps"] == pytest.approx(30.0, rel=0.05)
    assert data["timestamps"]["count"] == 10
    assert data["variable_frame_rate"] is False


def test_sharp_and_exact_extract(tmp_path):
    clip = tmp_path / "sharp_extract.mp4"
    frames = []
    for i in range(12):
        # Distinct background brightness per frame to verify exact sequential extraction.
        img = np.full((240, 320, 3), 30 + i * 15, dtype=np.uint8)
        if i == 5:
            # Sharp checkerboard in frame 5
            for r_i in range(0, 240, 16):
                for c_i in range(0, 320, 16):
                    if ((r_i // 16) + (c_i // 16)) % 2 == 0:
                        img[r_i : r_i + 16, c_i : c_i + 16] = 250
        else:
            img = cv2.GaussianBlur(img, (15, 15), 5)
        frames.append(img)
    write_clip(clip, frames, fps=30.0)

    out_dir = tmp_path / "frames"
    r_s = run_cli(
        str(VIDEO), "sharp", str(clip), "--start", "0", "--end", "1", "--top", "3", "--out", str(out_dir), "--json"
    )
    assert r_s.returncode == 0, r_s.stderr
    sdata = json.loads(r_s.stdout)
    assert len(sdata["frames"]) == 3
    assert sdata["frames"][0]["frame"] == 5
    fname = Path(sdata["frames"][0]["path"]).name
    assert "00005" in fname and "s.png" in fname

    out_ex = tmp_path / "exact_8.png"
    r_e = run_cli(str(VIDEO), "extract", str(clip), "--frame", "8", "--out", str(out_ex), "--json")
    assert r_e.returncode == 0, r_e.stderr
    ex_img = cv2.imread(str(out_ex))
    # Frame 8 brightness is 30 + 8 * 15 = 150
    assert abs(float(np.mean(ex_img)) - 150.0) < 5.0


def test_falling_dot_recovers_gravity_within_3_pct(tmp_path):
    clip = tmp_path / "fall.mp4"
    fps = 30.0
    px_per_m = 100.0
    x0, y0 = 320.0, 50.0
    frames = []
    for i in range(25):  # 0..24 => t = 0..0.8s, drop = 0.5*9.81*0.64 = 3.14 m = 314 px
        t = i / fps
        y = y0 + 0.5 * G * (t**2) * px_per_m
        img = np.full((480, 640, 3), 220, dtype=np.uint8)
        draw_target(img, x0, y)
        frames.append(img)
    write_clip(clip, frames, fps=fps)

    csv_path = tmp_path / "fall_track.csv"
    overlay_path = tmp_path / "fall_overlay.png"
    r_t = run_cli(
        str(VIDEO),
        "track",
        str(clip),
        "--start-frame",
        "0",
        "--end-frame",
        "24",
        "--point",
        f"{x0},{y0}",
        "--out",
        str(csv_path),
        "--overlay",
        str(overlay_path),
        "--json",
    )
    assert r_t.returncode == 0, r_t.stderr
    tdata = json.loads(r_t.stdout)
    assert tdata["lost"] is False
    assert tdata["tracked_frames"] == 25
    assert overlay_path.is_file()

    r_m = run_cli(
        str(VIDEO),
        "motion",
        str(csv_path),
        "--scale-ref-px",
        str(px_per_m),
        "--scale-ref-len",
        "1.0",
        "--fit",
        "fall",
        "--json",
    )
    assert r_m.returncode == 0, r_m.stderr
    mdata = json.loads(r_m.stdout)
    err_pct = abs(mdata["estimate"] - G) / G * 100.0
    assert err_pct < 3.0, f"expected <3% gravity error, got {err_pct:.2f}% ({mdata['estimate']:.3f})"
    assert "real-time footage" in mdata["assumptions"]
    assert any("reference's plane" in a for a in mdata["assumptions"])

    # Wrong scale must trigger honesty warning naming all five causes.
    r_bad = run_cli(
        str(VIDEO),
        "motion",
        str(csv_path),
        "--scale-ref-px",
        str(px_per_m * 0.5),
        "--scale-ref-len",
        "1.0",
        "--fit",
        "fall",
        "--json",
    )
    assert r_bad.returncode == 0
    bdata = json.loads(r_bad.stdout)
    joined = " ".join(bdata["warnings"]).lower()
    for cause in ("playback speed", "scale", "drag", "perspective", "editing"):
        assert cause in joined, f"missing cause {cause!r} in warnings: {bdata['warnings']}"


def test_constant_horizontal_speed_within_2_pct(tmp_path):
    clip = tmp_path / "horiz.mp4"
    fps = 30.0
    px_per_m = 100.0
    speed_mps = 2.0
    x0, y0 = 60.0, 200.0
    frames = []
    for i in range(25):  # 0..0.8s => travels 160 px
        t = i / fps
        x = x0 + speed_mps * t * px_per_m
        img = np.full((360, 640, 3), 220, dtype=np.uint8)
        draw_target(img, x, y0)
        frames.append(img)
    write_clip(clip, frames, fps=fps)

    csv_path = tmp_path / "horiz_track.csv"
    r_t = run_cli(
        str(VIDEO),
        "track",
        str(clip),
        "--start-frame",
        "0",
        "--end-frame",
        "24",
        "--point",
        f"{x0},{y0}",
        "--out",
        str(csv_path),
        "--json",
    )
    assert r_t.returncode == 0, r_t.stderr
    assert json.loads(r_t.stdout)["lost"] is False

    r_m = run_cli(
        str(VIDEO),
        "motion",
        str(csv_path),
        "--scale-ref-px",
        str(px_per_m),
        "--scale-ref-len",
        "1.0",
        "--json",
    )
    assert r_m.returncode == 0, r_m.stderr
    mdata = json.loads(r_m.stdout)
    err_pct = abs(mdata["estimate"] - speed_mps) / speed_mps * 100.0
    assert err_pct < 2.0, f"expected <2% speed error, got {err_pct:.2f}% ({mdata['estimate']:.3f})"


def test_shaking_camera_warns_and_refuses_without_stabilize(tmp_path):
    clip = tmp_path / "shake.mp4"
    fps = 30.0
    px_per_m = 100.0
    speed_mps = 1.5
    base_bg = make_textured_bg(640, 360)
    frames = []
    for i in range(20):
        t = i / fps
        cam_dx = 12.0 * math.sin(2.0 * math.pi * i / 12.0)  # up to 12 px camera shake
        cam_dy = 6.0 * math.cos(2.0 * math.pi * i / 15.0)
        img = shift_bg(base_bg, cam_dx, cam_dy)
        # World target moves horizontally at speed_mps, shifted by camera motion.
        tx = 150.0 + speed_mps * t * px_per_m + cam_dx
        ty = 180.0 + cam_dy
        draw_target(img, tx, ty)
        frames.append(img)
    write_clip(clip, frames, fps=fps)

    # First frame has cam_dx=0, cam_dy=6
    x0, y0 = 150.0, 186.0
    csv_raw = tmp_path / "shake_raw.csv"
    r_t = run_cli(
        str(VIDEO),
        "track",
        str(clip),
        "--start-frame",
        "0",
        "--end-frame",
        "19",
        "--point",
        f"{x0},{y0}",
        "--out",
        str(csv_raw),
        "--json",
    )
    assert r_t.returncode == 0, r_t.stderr
    tdata = json.loads(r_t.stdout)
    assert tdata["camera_shake"] is True
    assert tdata["max_bg_shift_px"] > 3.0
    assert any("camera movement" in w.lower() for w in tdata["warnings"])

    # motion without stabilization must refuse with exit code 2.
    r_refuse = run_cli(
        str(VIDEO),
        "motion",
        str(csv_raw),
        "--scale-ref-px",
        str(px_per_m),
        "--scale-ref-len",
        "1.0",
    )
    assert r_refuse.returncode == 2
    assert "camera movement" in r_refuse.stderr.lower()

    # Re-track with --stabilize -> motion succeeds.
    csv_stab = tmp_path / "shake_stab.csv"
    r_ts = run_cli(
        str(VIDEO),
        "track",
        str(clip),
        "--start-frame",
        "0",
        "--end-frame",
        "19",
        "--point",
        f"{x0},{y0}",
        "--out",
        str(csv_stab),
        "--stabilize",
        "--json",
    )
    assert r_ts.returncode == 0, r_ts.stderr
    tsdata = json.loads(r_ts.stdout)
    assert tsdata["stabilized"] is True

    r_ms = run_cli(
        str(VIDEO),
        "motion",
        str(csv_stab),
        "--scale-ref-px",
        str(px_per_m),
        "--scale-ref-len",
        "1.0",
        "--json",
    )
    assert r_ms.returncode == 0, r_ms.stderr
    msdata = json.loads(r_ms.stdout)
    assert msdata["stabilized"] is True
    assert abs(msdata["estimate"] - speed_mps) / speed_mps < 0.08


def test_object_leaving_frame_reports_lost(tmp_path):
    clip = tmp_path / "leave.mp4"
    frames = []
    for i in range(20):
        img = np.full((240, 320, 3), 220, dtype=np.uint8)
        cx = 220.0 + i * 12.0  # crosses x=320 around frame 9
        draw_target(img, cx, 120.0)
        frames.append(img)
    write_clip(clip, frames, fps=30.0)

    csv_path = tmp_path / "leave.csv"
    r_t = run_cli(
        str(VIDEO),
        "track",
        str(clip),
        "--start-frame",
        "0",
        "--end-frame",
        "19",
        "--point",
        "220,120",
        "--out",
        str(csv_path),
        "--json",
    )
    assert r_t.returncode == 0, r_t.stderr
    tdata = json.loads(r_t.stdout)
    assert tdata["lost"] is True
    assert tdata["lost_frame"] is not None
    assert 5 <= tdata["lost_frame"] <= 12
    assert tdata["tracked_frames"] == tdata["lost_frame"]


def test_existing_fall_command_unchanged():
    r = run_cli(str(MEASURE), "fall", "--frames", "36", "--fps", "30", "--claim", "10")
    assert r.returncode == 0
    assert "assumes real-time footage, starts at rest, no drag" in r.stdout
    assert "estimate " in r.stdout
    assert "claim 10: INCONSISTENT" in r.stdout
