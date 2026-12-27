"""Core math unit tests and synthetic fixture smoke tests (Pack 10.1)."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import measure  # noqa: E402
from fixtures.make import make_pinhole_scene, make_test_clip, make_test_image  # noqa: E402


def test_depth_recovers_target_at_other_distance():
    scene = make_pinhole_scene(ref_h=2.0, ref_z=3.0, target_h=1.8, target_z=5.0)
    est = measure.depth(
        scene["ref"],
        scene["ref_top"],
        scene["ref_base"],
        scene["top"],
        scene["base"],
        scene["horizon"],
    )
    assert math.isclose(est, 1.8, abs_tol=1e-9)


def test_plane_exact_ratio():
    est = measure.plane(2.0, (100, 100), (100, 500), (400, 140), (400, 500))
    assert math.isclose(est, 1.8, abs_tol=1e-9)


def test_fall_36_frames_at_30fps():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "measure.py"), "fall", "--frames", "36", "--fps", "30", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["method"] == "fall"
    assert round(data["estimate"], 2) == 7.06
    assert data["low"] < data["estimate"] < data["high"]


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(ref=2.0, rt=(100, 200), rb=(100, 350), t=(300, 250), b=(300, 500), horizon=400),
        dict(ref=2.0, rt=(100, 200), rb=(100, 500), t=(300, 520), b=(300, 500), horizon=400),
        dict(ref=2.0, rt=(100, 400), rb=(100, 400), t=(300, 250), b=(300, 500), horizon=400),
    ],
)
def test_depth_bad_geometry_raises(kwargs):
    with pytest.raises(ValueError):
        measure.depth(**kwargs)


def test_plane_zero_reference_raises():
    with pytest.raises(ValueError):
        measure.plane(2.0, (100, 100), (100, 100), (300, 100), (300, 200))


def test_make_test_image_creates_png(tmp_path):
    scene = make_pinhole_scene()
    img_path = make_test_image(tmp_path / "scene.png", scene=scene)
    assert img_path.exists()
    assert img_path.stat().st_size > 0


@pytest.mark.ffmpeg
def test_make_test_clip_creates_mp4(tmp_path):
    clip = make_test_clip(tmp_path / "fall.mp4", frames=10, fps=30)
    assert clip.exists()
    assert clip.stat().st_size > 0
