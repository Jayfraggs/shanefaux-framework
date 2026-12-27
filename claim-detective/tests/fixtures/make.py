"""Deterministic synthetic fixture builders (pinhole scenes, images, clips)."""

from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

F_PX = 1000.0
CX_PX = 500.0
CAM_HEIGHT_M = 1.5
HORIZON_Y = 400.0


def project_point(
    x: float,
    y: float,
    z: float,
    *,
    f: float = F_PX,
    cx: float = CX_PX,
    cam_h: float = CAM_HEIGHT_M,
    horizon: float = HORIZON_Y,
) -> tuple[float, float]:
    """Project 3D ground-frame point (x, y, z) in metres onto pixel coordinates."""
    if z <= 0:
        raise ValueError("depth z must be > 0")
    return (cx + f * x / z, horizon + f * (cam_h - y) / z)


def make_pinhole_scene(
    *,
    ref_h: float = 2.0,
    ref_x: float = -0.8,
    ref_z: float = 3.0,
    target_h: float = 1.8,
    target_x: float = 0.9,
    target_z: float = 5.0,
    f: float = F_PX,
    cx: float = CX_PX,
    cam_h: float = CAM_HEIGHT_M,
    horizon: float = HORIZON_Y,
    noise_px: float = 0.0,
    seed: int = 1,
) -> dict:
    """Return a seeded pinhole scene dict suitable for measure.depth."""
    rng = random.Random(seed)

    def maybe_jitter(pt: tuple[float, float]) -> tuple[float, float]:
        if noise_px <= 0:
            return pt
        return (rng.gauss(pt[0], noise_px), rng.gauss(pt[1], noise_px))

    return {
        "ref": ref_h,
        "truth": target_h,
        "horizon": horizon,
        "f": f,
        "cx": cx,
        "cam_h": cam_h,
        "ref_top": maybe_jitter(project_point(ref_x, ref_h, ref_z, f=f, cx=cx, cam_h=cam_h, horizon=horizon)),
        "ref_base": maybe_jitter(project_point(ref_x, 0.0, ref_z, f=f, cx=cx, cam_h=cam_h, horizon=horizon)),
        "top": maybe_jitter(project_point(target_x, target_h, target_z, f=f, cx=cx, cam_h=cam_h, horizon=horizon)),
        "base": maybe_jitter(project_point(target_x, 0.0, target_z, f=f, cx=cx, cam_h=cam_h, horizon=horizon)),
    }


def make_test_image(
    out_path: str | Path,
    *,
    width: int = 1000,
    height: int = 800,
    scene: dict | None = None,
) -> Path:
    """Generate a synthetic RGB PNG depicting a floor horizon and vertical bars."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    scene = scene or make_pinhole_scene()
    img = Image.new("RGB", (width, height), (28, 34, 44))
    draw = ImageDraw.Draw(img)
    hy = int(round(scene["horizon"]))
    draw.rectangle([(0, hy), (width, height)], fill=(54, 62, 74))
    draw.line([(0, hy), (width, hy)], fill=(140, 155, 175), width=2)
    draw.line([scene["ref_base"], scene["ref_top"]], fill=(0, 229, 255), width=8)
    draw.line([scene["base"], scene["top"]], fill=(255, 214, 0), width=8)
    img.save(path)
    return path


def make_test_clip(
    out_path: str | Path,
    *,
    width: int = 320,
    height: int = 240,
    fps: int = 30,
    frames: int = 15,
    mode: str = "fall",
) -> Path:
    """Generate a short deterministic MP4 clip with a moving bright circle via ffmpeg."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frames_dir = path.parent / f".{path.stem}_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for i in range(frames):
        t = i / fps
        img = Image.new("RGB", (width, height), (20, 24, 32))
        draw = ImageDraw.Draw(img)
        if mode == "fall":
            x = width * 0.5
            y = 30.0 + 0.5 * 600.0 * t * t
        else:
            x = 40.0 + 180.0 * t
            y = height * 0.5 + 20.0 * math.sin(4.0 * math.pi * t)
        r = 12
        draw.ellipse([(x - r, y - r), (x + r, y + r)], fill=(255, 255, 255))
        img.save(frames_dir / f"frame_{i:04d}.png")
    cmd = [
        "ffmpeg",
        "-y",
        "-framerate",
        str(fps),
        "-i",
        str(frames_dir / "frame_%04d.png"),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-loglevel",
        "error",
        str(path),
    ]
    subprocess.run(cmd, check=True)
    return path
