#!/usr/bin/env python3
"""Camera solver using vanishing points from perpendicular horizontal lines (Pack 12a)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

MIN_LINE_DIAG_FRAC = 0.05
DEFAULT_RESIDUAL_THRESH_PX = 5.0
MAX_PARALLEL_SIN = 0.05


def parse_line_token(tok: str) -> tuple[tuple[float, float], tuple[float, float]]:
    """Parse 'x1,y1,x2,y2' into ((x1, y1), (x2, y2))."""
    parts = [p.strip() for p in tok.replace(";", ",").split(",") if p.strip()]
    if len(parts) != 4:
        raise ValueError(f"Expected 'x1,y1,x2,y2' for line, got {tok!r}")
    vals = [float(v) for v in parts]
    if not all(math.isfinite(v) for v in vals):
        raise ValueError(f"Non-finite coordinates in line {tok!r}")
    return (vals[0], vals[1]), (vals[2], vals[3])


def parse_lines_args(raw_list: list[str] | None) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Accept repeatable args, semicolon-separated lists, or JSON arrays of [[x1,y1],[x2,y2]]."""
    if not raw_list:
        return []
    out: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for item in raw_list:
        s = item.strip()
        if not s:
            continue
        if s.startswith("["):
            data = json.loads(s)
            for row in data:
                p1, p2 = row[0], row[1]
                out.append(((float(p1[0]), float(p1[1])), (float(p2[0]), float(p2[1]))))
        elif ";" in s:
            for sub in s.split(";"):
                if sub.strip():
                    out.append(parse_line_token(sub))
        else:
            out.append(parse_line_token(s))
    return out


def _normalize_line_2d(p1: tuple[float, float], p2: tuple[float, float]) -> np.ndarray:
    """Homogeneous line through p1, p2 normalized so hypot(a, b) == 1."""
    line = np.cross(np.array([p1[0], p1[1], 1.0]), np.array([p2[0], p2[1], 1.0]))
    n = math.hypot(float(line[0]), float(line[1]))
    if n < 1e-12:
        raise ValueError("Line endpoints must be distinct")
    return line / n


def fit_vanishing_point(
    lines: list[tuple[tuple[float, float], tuple[float, float]]],
    cx: float,
    cy: float,
    scale: float,
    *,
    diag: float | None = None,
    min_len_frac: float = MIN_LINE_DIAG_FRAC,
    residual_thresh_px: float = DEFAULT_RESIDUAL_THRESH_PX,
    label: str = "direction",
) -> tuple[np.ndarray, float]:
    """Fit homogeneous vanishing point in original pixel coordinates via normalized SVD least squares.

    Allows points at infinity (z == 0). Returns (vp_px_homogeneous, max_residual_px).
    """
    if len(lines) < 2:
        raise ValueError(f"Need at least 2 lines for {label}, got {len(lines)}")

    if diag is not None:
        min_len = min_len_frac * diag
        for i, (p1, p2) in enumerate(lines):
            length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            if length < min_len:
                raise ValueError(
                    f"Line {i + 1} in {label} is too short ({length:.1f} px < {min_len:.1f} px, 5% of diagonal)"
                )

    norm_lines = []
    px_lines = []
    for p1, p2 in lines:
        px_lines.append(_normalize_line_2d(p1, p2))
        q1 = ((p1[0] - cx) / scale, (p1[1] - cy) / scale)
        q2 = ((p2[0] - cx) / scale, (p2[1] - cy) / scale)
        norm_lines.append(_normalize_line_2d(q1, q2))

    A = np.vstack(norm_lines)
    _, _, vt = np.linalg.svd(A)
    v_norm = vt[-1]
    v_norm = v_norm / np.linalg.norm(v_norm)

    # Convert back to pixel homogeneous coords: x_px = cx + scale * (xn/wn), y_px = cy + scale * (yn/wn)
    # In homogeneous form: [scale * xn + cx * wn, scale * yn + cy * wn, wn]
    T_inv = np.array(
        [
            [scale, 0.0, cx],
            [0.0, scale, cy],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    v_px = T_inv @ v_norm
    v_px = v_px / np.linalg.norm(v_px)

    # Measure perpendicular residual in pixels (for finite VP) or directional angle residual (for VP at infinity)
    max_res = 0.0
    if abs(float(v_norm[2])) > 1e-6:
        vx, vy = float(v_px[0] / v_px[2]), float(v_px[1] / v_px[2])
        for lp in px_lines:
            res = abs(float(lp[0] * vx + lp[1] * vy + lp[2]))
            if res > max_res:
                max_res = res
    else:
        # Point at infinity: measure endpoint distance from parallel direction line through midpoint
        d_vec = np.array([float(v_norm[0]), float(v_norm[1])], dtype=np.float64)
        dn = np.linalg.norm(d_vec)
        if dn > 0:
            d_vec /= dn
            for p1, p2 in lines:
                mid = np.array([(p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0])
                normal = np.array([-d_vec[1], d_vec[0]])
                res = abs(float(np.dot(np.array(p1) - mid, normal)))
                if res > max_res:
                    max_res = res

    if len(lines) >= 3 and max_res > residual_thresh_px:
        raise ValueError(
            f"Lines for {label} have high residual ({max_res:.2f} px > {residual_thresh_px:.2f} px); check clicks"
        )
    return v_px, max_res


def solve_camera(
    x_lines: list[tuple[tuple[float, float], tuple[float, float]]],
    y_lines: list[tuple[tuple[float, float], tuple[float, float]]],
    width: float,
    height: float,
    *,
    vertical_lines: list[tuple[tuple[float, float], tuple[float, float]]] | None = None,
    residual_thresh_px: float = DEFAULT_RESIDUAL_THRESH_PX,
    cropped: bool = False,
    wide_angle: bool = False,
) -> dict:
    """Solve focal length, rotation (pitch/roll), FOV, horizon line, and vertical VP from vanishing points."""
    if width <= 0 or height <= 0:
        raise ValueError("Image width and height must be positive")
    cx, cy = width / 2.0, height / 2.0
    diag = math.hypot(width, height)
    scale = diag / 2.0

    v1_px, res1 = fit_vanishing_point(
        x_lines, cx, cy, scale, diag=diag, residual_thresh_px=residual_thresh_px, label="x-lines"
    )
    v2_px, res2 = fit_vanishing_point(
        y_lines, cx, cy, scale, diag=diag, residual_thresh_px=residual_thresh_px, label="y-lines"
    )

    if abs(float(v1_px[2])) < 1e-6 or abs(float(v2_px[2])) < 1e-6:
        raise ValueError("Unstable focal length: vanishing point at infinity for one or both horizontal directions")

    d1 = np.array([v1_px[0] / v1_px[2] - cx, v1_px[1] / v1_px[2] - cy], dtype=np.float64)
    d2 = np.array([v2_px[0] / v2_px[2] - cx, v2_px[1] / v2_px[2] - cy], dtype=np.float64)
    n1 = float(np.linalg.norm(d1))
    n2 = float(np.linalg.norm(d2))
    if n1 < 1e-6 or n2 < 1e-6:
        raise ValueError("Unstable focal length: vanishing point coincides with image center")

    sin_ang = abs(float(d1[0] * d2[1] - d1[1] * d2[0])) / (n1 * n2)
    if sin_ang < MAX_PARALLEL_SIN:
        raise ValueError("Unstable focal length: x and y vanishing points are nearly parallel/collinear with center")

    f_sq = -float(np.dot(d1, d2))
    if f_sq <= 0.0 or not math.isfinite(f_sq):
        raise ValueError("Invalid focal length (f^2 <= 0): check that x and y directions are perpendicular")
    f_px = math.sqrt(f_sq)

    K = np.array([[f_px, 0.0, cx], [0.0, f_px, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
    K_inv = np.linalg.inv(K)

    r1 = K_inv @ (v1_px / v1_px[2])
    r1 /= np.linalg.norm(r1)
    r2 = K_inv @ (v2_px / v2_px[2])
    r2 /= np.linalg.norm(r2)
    r3 = np.cross(r1, r2)
    r3 /= np.linalg.norm(r3)
    # Orient r3 consistently with image "up" (-y) when camera is roughly upright
    if r3[1] > 0:
        r3 = -r3
        r2 = -r2

    # Orthonormalize rotation matrix via SVD
    R_raw = np.column_stack([r1, r2, r3])
    U, _, Vt = np.linalg.svd(R_raw)
    R = U @ Vt
    if np.linalg.det(R) < 0:
        U[:, -1] *= -1
        R = U @ Vt

    # In camera frame (x right, y down, z forward), world-up unit vector is r3_cam = R[:, 2].
    # Camera viewing axis (+z) elevation (pitch) above horizontal plane:
    # Since dot(cam_forward, world_up) = r3_cam[2] (for cam_forward = [0,0,1]),
    # Wait: world_up in cam coords = R @ [0,0,1]? Wait: r3_cam is the image of [0,0,1] in cam coords.
    up_cam = R[:, 2]
    # Upward camera pitch tilts forward axis toward world_up => positive sin(pitch)
    pitch_deg = math.degrees(math.asin(max(-1.0, min(1.0, float(up_cam[2])))))

    # Horizon line in pixel homogeneous coordinates: l = v1 x v2 normalized so hypot(a, b) == 1
    horizon_l = np.cross(v1_px / v1_px[2], v2_px / v2_px[2])
    hn = math.hypot(float(horizon_l[0]), float(horizon_l[1]))
    if hn < 1e-12:
        raise ValueError("Degenerate horizon line from vanishing points")
    horizon_l = horizon_l / hn
    # Roll angle from horizon slope (a*x + b*y + c = 0 -> dy/dx = -a/b)
    roll_deg = math.degrees(math.atan2(-float(horizon_l[0]), float(horizon_l[1])))
    # Normalize roll into (-90, 90]
    if roll_deg > 90.0:
        roll_deg -= 180.0
    elif roll_deg <= -90.0:
        roll_deg += 180.0

    # Horizon y at image center x = cx
    horizon_y_center = float(-(horizon_l[0] * cx + horizon_l[2]) / horizon_l[1]) if abs(horizon_l[1]) > 1e-9 else None

    res_v = 0.0
    if vertical_lines:
        v_vert_px, res_v = fit_vanishing_point(
            vertical_lines,
            cx,
            cy,
            scale,
            diag=diag,
            residual_thresh_px=residual_thresh_px,
            label="vertical-lines",
        )
        vert_source = "vertical_lines"
    else:
        v_vert_px = K @ up_cam
        v_vert_px = v_vert_px / np.linalg.norm(v_vert_px)
        vert_source = "orthogonal_from_xy"

    hfov_deg = math.degrees(2.0 * math.atan(width / (2.0 * f_px)))
    vfov_deg = math.degrees(2.0 * math.atan(height / (2.0 * f_px)))

    warnings = [
        "directions assumed perpendicular and horizontal",
    ]
    if cropped:
        warnings.append("cropped image: principal-point-at-center assumption may not hold")
    if wide_angle or hfov_deg > 75.0:
        warnings.append("wide-angle distortion: straight lines near edges may bend")

    return {
        "schema": 1,
        "method": "camera-vp",
        "image_size": [int(round(width)), int(round(height))],
        "principal_point": [cx, cy],
        "focal_px": float(f_px),
        "hfov_deg": float(hfov_deg),
        "vfov_deg": float(vfov_deg),
        "pitch_deg": float(pitch_deg),
        "roll_deg": float(roll_deg),
        "rotation_matrix": [[float(x) for x in row] for row in R],
        "vp_x": [float(x) for x in v1_px],
        "vp_y": [float(x) for x in v2_px],
        "vertical_vp": [float(x) for x in v_vert_px],
        "vertical_vp_source": vert_source,
        "horizon_line": [float(x) for x in horizon_l],
        "horizon_y_center": horizon_y_center,
        "residuals_px": {"x": float(res1), "y": float(res2), "vertical": float(res_v)},
        "x_lines": [[list(p1), list(p2)] for p1, p2 in x_lines],
        "y_lines": [[list(p1), list(p2)] for p1, p2 in y_lines],
        "vertical_lines": [[list(p1), list(p2)] for p1, p2 in (vertical_lines or [])],
        "assumptions": [
            "square pixels, zero skew",
            "principal point at image center",
            "x-lines and y-lines are perpendicular horizontal directions",
        ],
        "warnings": warnings,
    }


def _read_image_size(path: Path) -> tuple[float, float]:
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(path) as im:
            return float(im.width), float(im.height)
    except (OSError, UnidentifiedImageError) as exc:
        raise ValueError(f"Cannot open image {path}: {exc}") from exc


def main() -> None:
    p = argparse.ArgumentParser(description="Solve camera focal length, pose, and horizon from vanishing points.")
    s = p.add_subparsers(dest="cmd", required=True)

    sv = s.add_parser("solve", help="Fit vanishing points from perpendicular horizontal line pairs.")
    sv.add_argument("--x-lines", nargs="+", required=True, help="2+ lines as 'x1,y1,x2,y2' (or semicolon-separated).")
    sv.add_argument("--y-lines", nargs="+", required=True, help="2+ lines as 'x1,y1,x2,y2' (or semicolon-separated).")
    sv.add_argument("--vertical-lines", nargs="+", help="Optional 2+ vertical lines as 'x1,y1,x2,y2'.")
    sv.add_argument("--image", help="Path to image (used for width/height; unrotated).")
    sv.add_argument("--width", type=float, help="Image width override (if --image omitted).")
    sv.add_argument("--height", type=float, help="Image height override (if --image omitted).")
    sv.add_argument("--residual-thresh", type=float, default=DEFAULT_RESIDUAL_THRESH_PX)
    sv.add_argument("--cropped", action="store_true", help="Flag image as cropped.")
    sv.add_argument("--wide-angle", action="store_true", help="Flag image as wide-angle.")
    sv.add_argument("--json", action="store_true", help="Print JSON result.")

    a = p.parse_args()
    try:
        if a.image:
            w, h = _read_image_size(Path(a.image))
        elif a.width is not None and a.height is not None:
            w, h = a.width, a.height
        else:
            raise ValueError("Provide --image or both --width and --height")

        x_lines = parse_lines_args(a.x_lines)
        y_lines = parse_lines_args(a.y_lines)
        v_lines = parse_lines_args(a.vertical_lines) if a.vertical_lines else None
        res = solve_camera(
            x_lines,
            y_lines,
            w,
            h,
            vertical_lines=v_lines,
            residual_thresh_px=a.residual_thresh,
            cropped=a.cropped,
            wide_angle=a.wide_angle,
        )
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"Camera solve failed: {exc}", file=sys.stderr)
        raise SystemExit(2)

    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(
            f"f={res['focal_px']:.1f}px  hfov={res['hfov_deg']:.1f}deg  "
            f"pitch={res['pitch_deg']:.2f}deg  roll={res['roll_deg']:.2f}deg"
        )
        for wmsg in res["warnings"]:
            print(f"warning: {wmsg}")


if __name__ == "__main__":
    main()
