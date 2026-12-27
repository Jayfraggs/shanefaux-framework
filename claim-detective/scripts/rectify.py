#!/usr/bin/env python3
"""Perspective correction (homography) measurement tool for claim-detective."""

import argparse
import json
import math
import random
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
try:
    from measure import has_unconfirmed_points, load_point_sources, verdict as compute_verdict
except ImportError:

    def has_unconfirmed_points(point_sources):
        vals = point_sources.values() if isinstance(point_sources, dict) else (point_sources or [])
        return any(str(v).strip().lower() == "auto" for v in vals if v is not None)

    def load_point_sources(points_json=None, point_sources_arg=None):
        return {}

    def compute_verdict(low, mid, high, claim, point_sources=None):
        if has_unconfirmed_points(point_sources):
            return "CANT_TELL"
        if claim is None:
            return None
        if not (low <= claim <= high):
            return "FALSE"
        if (high - low) <= 0.1 * mid:
            return "TRUE"
        return "CANT_TELL"


PLANE_ASSUMPTION = (
    "valid only for points ON this plane (e.g., a person standing in front of a wall is not on the wall plane)"
)


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def parse_points_list(s, expected, name):
    tokens = s.strip().split()
    if len(tokens) != expected:
        raise argparse.ArgumentTypeError(f"{name} expects {expected} 'x,y' points, got {len(tokens)}")
    pts = []
    for tok in tokens:
        parts = tok.split(",")
        if len(parts) != 2:
            raise argparse.ArgumentTypeError(f"expected x,y pair in {name}, got {tok!r}")
        try:
            x, y = float(parts[0]), float(parts[1])
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"invalid coordinates {tok!r}") from exc
        if not (math.isfinite(x) and math.isfinite(y)):
            raise argparse.ArgumentTypeError(f"non-finite coordinates {tok!r}")
        pts.append((x, y))
    return pts


def parse_corners(s):
    return parse_points_list(s, 4, "--corners")


def parse_measure(s):
    return parse_points_list(s, 2, "--measure")


def polygon_area(pts):
    area2 = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area2 += x1 * y2 - x2 * y1
    return 0.5 * abs(area2)


def validate_quad(corners, img_w=None, img_h=None, check_area=True):
    """Validate 4 corners ordered TL, TR, BR, BL in image coords (y down).

    Raises ValueError with a specific reason when invalid.
    """
    if len(corners) != 4:
        raise ValueError("must provide exactly 4 corners")

    crosses = []
    sin_angles = []
    for i in range(4):
        p0 = corners[i]
        p1 = corners[(i + 1) % 4]
        p2 = corners[(i + 2) % 4]
        e1x, e1y = p1[0] - p0[0], p1[1] - p0[1]
        e2x, e2y = p2[0] - p1[0], p2[1] - p1[1]
        l1 = math.hypot(e1x, e1y)
        l2 = math.hypot(e2x, e2y)
        if l1 < 2.0 or l2 < 2.0:
            raise ValueError("corners are coincident or nearly coincident")
        cross = e1x * e2y - e1y * e2x
        crosses.append(cross)
        sin_angles.append(abs(cross) / (l1 * l2))

    if min(sin_angles) < 0.05:
        raise ValueError("corners are nearly collinear")

    # In image coords (y down), clockwise TL->TR->BR->BL yields all positive cross products.
    all_pos = all(c > 0 for c in crosses)
    all_neg = all(c < 0 for c in crosses)
    if all_neg:
        raise ValueError("corners are wrongly ordered (expected TL TR BR BL clockwise)")
    if not all_pos:
        raise ValueError("corners are non-convex or self-intersecting")

    area = polygon_area(corners)
    if area <= 1e-6:
        raise ValueError("quad has zero area")

    if check_area and img_w is not None and img_h is not None:
        img_area = float(img_w) * float(img_h)
        if img_area <= 0 or area < 0.01 * img_area:
            pct = (area / img_area * 100.0) if img_area > 0 else 0.0
            raise ValueError(f"quad covers only {pct:.2f}% of the image (minimum 1%)")

    return area


def compute_homography(corners, width, height):
    src = np.array(corners, dtype=np.float32)
    dst = np.array([[0.0, 0.0], [width, 0.0], [width, height], [0.0, height]], dtype=np.float32)
    H = cv2.getPerspectiveTransform(src, dst)
    if not np.all(np.isfinite(H)) or abs(float(np.linalg.det(H))) < 1e-12:
        raise ValueError("degenerate homography matrix")
    return H


def map_point(H, pt):
    x, y = pt
    denom = float(H[2, 0] * x + H[2, 1] * y + H[2, 2])
    if not math.isfinite(denom) or abs(denom) < 1e-9:
        raise ValueError("point maps to infinity under homography")
    u = float((H[0, 0] * x + H[0, 1] * y + H[0, 2]) / denom)
    v = float((H[1, 0] * x + H[1, 1] * y + H[1, 2]) / denom)
    if not (math.isfinite(u) and math.isfinite(v)):
        raise ValueError("mapped coordinates are non-finite")
    return (u, v)


def measure_homography(corners, width, height, p1, p2):
    validate_quad(corners, check_area=False)
    H = compute_homography(corners, width, height)
    m1 = map_point(H, p1)
    m2 = map_point(H, p2)
    return math.hypot(m2[0] - m1[0], m2[1] - m1[1]), m1, m2, H


def simulate(corners, width, height, p1, p2, err, tol, n=4000, seed=1):
    rng = random.Random(seed)
    j = lambda p: (rng.gauss(p[0], err), rng.gauss(p[1], err))
    out = []
    for _ in range(n):
        c_sim = [j(c) for c in corners]
        p1_sim = j(p1)
        p2_sim = j(p2)
        w_sim = width * (1.0 + rng.uniform(-tol, tol))
        h_sim = height * (1.0 + rng.uniform(-tol, tol))
        if w_sim <= 0 or h_sim <= 0:
            continue
        try:
            d, _, _, _ = measure_homography(c_sim, w_sim, h_sim, p1_sim, p2_sim)
            if math.isfinite(d):
                out.append(d)
        except (ValueError, ZeroDivisionError, cv2.error):
            pass
    if len(out) < n * 0.95:
        pct_bad = (1.0 - len(out) / n) * 100.0
        raise ValueError(f"degenerate geometry: {pct_bad:.1f}% of simulations failed (limit 5%)")
    out.sort()
    return tuple(out[int(len(out) * q)] for q in (0.025, 0.5, 0.975)), len(out)


def check_wide_angle_exif(image_path):
    """Return warning string if EXIF indicates a short / wide-angle focal length."""
    try:
        im = Image.open(image_path)
        exif = im.getexif()
        if not exif:
            return None
        # Check Exif sub-IFD (0x8769) where focal length tags live in JPEGs.
        try:
            exif_ifd = exif.get_ifd(0x8769)
        except Exception:
            exif_ifd = {}

        fl_35 = exif_ifd.get(41989) or exif.get(41989)  # FocalLengthIn35mmFilm
        if fl_35 is not None:
            val = float(fl_35)
            if 0 < val < 24.0:
                return (
                    f"wide-angle EXIF focal length ({val:.0f} mm eq < 24 mm); lens distortion may bend straight lines"
                )
            return None

        fl = exif_ifd.get(37386) or exif.get(37386)  # FocalLength
        if fl is not None:
            val = float(fl)
            if 0 < val < 20.0:
                return f"short EXIF focal length ({val:.1f} mm); check for wide-angle lens distortion"
    except Exception:
        return None
    return None


def save_preview(img_bgr, corners, width, height, p1, p2, m1, m2, dist_val, unit, out_path):
    # Scale preview plane so the rectangle spans ~600 px on its long side.
    scale = 600.0 / max(width, height)
    min_u = min(0.0, m1[0], m2[0])
    max_u = max(width, m1[0], m2[0])
    min_v = min(0.0, m1[1], m2[1])
    max_v = max(height, m1[1], m2[1])
    pad_u = 0.08 * max(width, max_u - min_u)
    pad_v = 0.08 * max(height, max_v - min_v)
    ox = -(min_u - pad_u) * scale
    oy = -(min_v - pad_v) * scale
    out_w = max(64, int(round((max_u - min_u + 2 * pad_u) * scale)))
    out_h = max(64, int(round((max_v - min_v + 2 * pad_v) * scale)))
    # Clamp runaway extrapolation previews to a sensible max image dimension.
    if max(out_w, out_h) > 2400:
        shrink = 2400.0 / max(out_w, out_h)
        scale *= shrink
        ox = -(min_u - pad_u) * scale
        oy = -(min_v - pad_v) * scale
        out_w = max(64, int(round((max_u - min_u + 2 * pad_u) * scale)))
        out_h = max(64, int(round((max_v - min_v + 2 * pad_v) * scale)))

    src = np.array(corners, dtype=np.float32)
    dst = np.array(
        [
            [ox, oy],
            [ox + width * scale, oy],
            [ox + width * scale, oy + height * scale],
            [ox, oy + height * scale],
        ],
        dtype=np.float32,
    )
    H_px = cv2.getPerspectiveTransform(src, dst)
    flat = cv2.warpPerspective(img_bgr, H_px, (out_w, out_h))

    # Draw reference rectangle outline (cyan)
    rect_pts = dst.astype(np.int32).reshape((-1, 1, 2))
    cv2.polylines(flat, [rect_pts], True, (255, 229, 0), 2)

    # Draw measured line (yellow)
    mp1 = (int(round(ox + m1[0] * scale)), int(round(oy + m1[1] * scale)))
    mp2 = (int(round(ox + m2[0] * scale)), int(round(oy + m2[1] * scale)))
    cv2.line(flat, mp1, mp2, (0, 0, 0), 5)
    cv2.line(flat, mp1, mp2, (0, 214, 255), 3)
    for mp in (mp1, mp2):
        cv2.circle(flat, mp, 5, (0, 0, 0), -1)
        cv2.circle(flat, mp, 3, (0, 214, 255), -1)
    mx, my = (mp1[0] + mp2[0]) // 2, (mp1[1] + mp2[1]) // 2
    label = f"{dist_val:.2f} {unit}".strip()
    cv2.putText(flat, label, (mx + 8, my - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4)
    cv2.putText(flat, label, (mx + 8, my - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 214, 255), 2)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), flat)


def main():
    p = argparse.ArgumentParser(description="Measure lengths on a flat plane via perspective correction.")
    p.add_argument("--image", required=True)
    p.add_argument("--corners", type=parse_corners, required=True, help="4 corners 'x,y x,y x,y x,y' (TL TR BR BL)")
    p.add_argument("--width", type=float, required=True)
    p.add_argument("--height", type=float, required=True)
    p.add_argument("--unit", default="in")
    p.add_argument("--measure", type=parse_measure, required=True, help="2 points 'x,y x,y' on the plane")
    p.add_argument("--err", type=float, default=3.0)
    p.add_argument("--tol", type=float, default=0.02)
    p.add_argument("--claim", type=float)
    p.add_argument("--preview", help="Write flattened preview PNG with measured line.")
    p.add_argument("--wide-angle", action="store_true", help="Flag image as wide-angle (adds distortion warning).")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--runs", type=int, default=4000)
    p.add_argument("--points-json", help="Optional detect.py proposal/confirmed JSON to enforce confirmation gate.")
    p.add_argument("--point-sources", help="Optional comma-separated point sources (e.g. top=auto,base=confirmed).")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()

    img_path = Path(a.image)
    if not img_path.is_file():
        die(f"Image not found: {img_path}")
    if a.width <= 0 or a.height <= 0 or a.err < 0 or a.tol < 0 or a.runs < 100:
        die("--width/--height must be > 0, --err/--tol >= 0, and --runs >= 100")

    img = cv2.imread(str(img_path))
    if img is None:
        die(f"Could not read image: {img_path}")
    img_h, img_w = img.shape[:2]

    try:
        quad_area = validate_quad(a.corners, img_w=img_w, img_h=img_h, check_area=True)
        nominal_dist, m1, m2, _ = measure_homography(a.corners, a.width, a.height, a.measure[0], a.measure[1])
        (lo, mid, hi), valid_runs = simulate(
            a.corners,
            a.width,
            a.height,
            a.measure[0],
            a.measure[1],
            err=a.err,
            tol=a.tol,
            n=a.runs,
            seed=a.seed,
        )
    except (ValueError, cv2.error) as exc:
        die(str(exc))

    assumptions = [
        PLANE_ASSUMPTION,
        "flat surface (no bowing or warping)",
        "reference rectangle dimensions within tolerance",
    ]
    warnings = []
    if mid != 0 and (hi - lo) > 0.1 * mid:
        warnings.append("range is wide (>10% of estimate)")

    # Extrapolation check
    extrap_far = False
    extrap_any = False
    for u, v in (m1, m2):
        du = max(0.0, -u, u - a.width)
        dv = max(0.0, -v, v - a.height)
        if du > 0 or dv > 0:
            extrap_any = True
        if du > 0.25 * a.width or dv > 0.25 * a.height:
            extrap_far = True
    if extrap_far:
        warnings.append("measured point is far outside the reference rectangle; extrapolation grows error")
    elif extrap_any:
        warnings.append("measured point is outside the reference rectangle; error grows with extrapolation")

    if a.wide_angle:
        warnings.append("image flagged as wide-angle; lens distortion may bend straight lines")
    else:
        exif_warn = check_wide_angle_exif(img_path)
        if exif_warn:
            warnings.append(exif_warn)

    sources = load_point_sources(a.points_json, a.point_sources)
    unconfirmed = has_unconfirmed_points(sources)
    if unconfirmed:
        warnings.append("unconfirmed points")

    if a.preview:
        save_preview(img, a.corners, a.width, a.height, a.measure[0], a.measure[1], m1, m2, mid, a.unit, a.preview)

    res = {
        "schema": 1,
        "method": "homography",
        "estimate": float(mid),
        "low": float(lo),
        "high": float(hi),
        "unit": a.unit,
        "claim": a.claim,
        "verdict": compute_verdict(lo, mid, hi, a.claim, point_sources=sources),
        "assumptions": assumptions,
        "warnings": warnings,
        "corners": [list(c) for c in a.corners],
        "points": {"top": list(a.measure[0]), "base": list(a.measure[1])},
        "width": float(a.width),
        "height": float(a.height),
        "nominal": float(nominal_dist),
        "mapped_points": [list(m1), list(m2)],
        "quad_coverage": float(quad_area / (img_w * img_h)),
        "valid_runs": valid_runs,
    }
    if sources:
        res["point_sources"] = dict(sources)
    if a.preview:
        res["preview"] = str(a.preview)

    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"estimate {mid:.2f} {a.unit}   95% range {lo:.2f} to {hi:.2f} {a.unit} (modeled error only)")
        if a.claim is not None:
            print(f"claim {a.claim:g}: {res['verdict']}")
        print("assumes: " + "; ".join(assumptions))
        for w_msg in warnings:
            print(f"warning: {w_msg}")


if __name__ == "__main__":
    main()
