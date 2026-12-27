#!/usr/bin/env python3
"""Physics clues checker for claim-detective (Packs 8.5a, 8.5b, 8.5c)."""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import numpy as np

G = 9.80665
SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.common import read_json, write_json  # noqa: E402


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def _line_from_pair(p1, p2):
    """Return unit-normal homogeneous line a*x + b*y + c = 0."""
    l = np.cross([p1[0], p1[1], 1.0], [p2[0], p2[1], 1.0])
    n = math.hypot(float(l[0]), float(l[1]))
    if n < 1e-9:
        raise ValueError("pair endpoints coincide")
    return l / n


def _angle_between_dirs_deg(d1, d2):
    n1 = math.hypot(d1[0], d1[1])
    n2 = math.hypot(d2[0], d2[1])
    if n1 < 1e-9 or n2 < 1e-9:
        return 0.0
    cos_t = abs((d1[0] * d2[0] + d1[1] * d2[1]) / (n1 * n2))
    cos_t = max(0.0, min(1.0, cos_t))
    return math.degrees(math.acos(cos_t))


def _fit_vanishing_point_and_residuals(pairs):
    """Fit homogeneous intersection v via SVD on lines; handles parallel rays (vz ~ 0)."""
    # Hartley-style centering & scaling keeps SVD numerically well-conditioned.
    pts = np.asarray([p for pair in pairs for p in pair], dtype=np.float64)
    mean = np.mean(pts, axis=0)
    scale = float(np.mean(np.linalg.norm(pts - mean, axis=1)))
    if scale < 1e-6:
        raise ValueError("degenerate point pairs")
    norm_pairs = [
        ((pair[0][0] - mean[0]) / scale, (pair[0][1] - mean[1]) / scale)
        for pair in pairs
    ]
    norm_pairs2 = [
        ((pair[1][0] - mean[0]) / scale, (pair[1][1] - mean[1]) / scale)
        for pair in pairs
    ]
    lines = np.vstack([_line_from_pair(a, b) for a, b in zip(norm_pairs, norm_pairs2)])

    # Leave-one-out fit prevents one bad outlier pair from pulling the vanishing point onto itself.
    residuals = []
    for i in range(len(lines)):
        if len(lines) >= 4:
            sub = np.delete(lines, i, axis=0)
        else:
            sub = lines
        _, _, vt = np.linalg.svd(sub)
        v_loo = vt[-1]
        a, b = norm_pairs[i], norm_pairs2[i]
        mid = (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]))
        obs_dir = (b[0] - a[0], b[1] - a[1])
        if abs(v_loo[2]) < 1e-3:
            # Point at infinity (parallel rays): direction is (-v_y? no, line normal is (a,b), so dir is (v_x, v_y)!)
            # Since a*vx + b*vy = 0 for a point at infinity (vx, vy, 0), (vx, vy) IS the ray direction!
            fit_dir = (float(v_loo[0]), float(v_loo[1]))
        else:
            vx, vy = float(v_loo[0] / v_loo[2]), float(v_loo[1] / v_loo[2])
            fit_dir = (vx - mid[0], vy - mid[1])
        residuals.append(_angle_between_dirs_deg(obs_dir, fit_dir))

    _, _, vt_full = np.linalg.svd(lines)
    v_norm = vt_full[-1]
    at_infinity = abs(float(v_norm[2])) < 1e-3
    if at_infinity:
        vp = [float(v_norm[0]), float(v_norm[1]), 0.0]
    else:
        vp = [
            float(v_norm[0] / v_norm[2] * scale + mean[0]),
            float(v_norm[1] / v_norm[2] * scale + mean[1]),
            1.0,
        ]
    return vp, at_infinity, residuals


def check_ray_convergence(pairs, kind="shadows", err_px=3.0, n_sim=300, seed=1):
    """Check whether 3+ shadow or reflection point pairs converge to one vanishing point."""
    warnings = [
        "uneven ground, several lamps, nearby light sources, lens distortion, or curved mirrors can break convergence"
    ]
    if len(pairs) < 3:
        return {
            "schema": 1,
            "method": f"clue-{kind}",
            "status": "not testable",
            "verdict_text": "not testable",
            "pairs": len(pairs),
            "residuals_deg": [],
            "threshold_deg": None,
            "assumptions": ["need at least 3 pairs; 2 lines always intersect so they prove nothing"],
            "warnings": warnings,
        }

    vp, at_inf, resids = _fit_vanishing_point_and_residuals(pairs)

    # Simulate click noise on the observed pair lengths to derive angular threshold.
    rng = random.Random(seed)
    sim_max_ang = []
    lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairs]
    for _ in range(n_sim):
        ang_errs = []
        for l_px in lengths:
            # Transverse endpoint jitter of sqrt(2)*err over length l_px.
            jitter = rng.gauss(0.0, math.sqrt(2.0) * err_px)
            ang_errs.append(math.degrees(math.atan2(abs(jitter), max(l_px, 1.0))))
        sim_max_ang.append(max(ang_errs))
    # Give a small floor so noise-free checks still catch real misalignments cleanly.
    threshold = max(1.5, float(np.percentile(sim_max_ang, 97.5)) * 1.5)

    worst_idx = int(np.argmax(resids))
    worst_val = float(resids[worst_idx])
    consistent = worst_val <= threshold
    verdict_text = "consistent" if consistent else f"inconsistent: check pair {worst_idx + 1}"

    return {
        "schema": 1,
        "method": f"clue-{kind}",
        "status": "consistent" if consistent else "inconsistent",
        "verdict_text": verdict_text,
        "pairs": len(pairs),
        "vanishing_point": vp,
        "parallel_rays": at_inf,
        "residuals_deg": [round(r, 4) for r in resids],
        "worst_pair": worst_idx + 1,
        "worst_residual_deg": round(worst_val, 4),
        "threshold_deg": round(threshold, 4),
        "assumptions": [
            "flat ground and single distant light source (sun)" if kind == "shadows" else "flat mirror or still water plane",
            "click error modeled as isotropic Gaussian noise",
            "a consistent result does not prove footage is real",
        ],
        "warnings": warnings,
    }


def _load_pairs(path):
    data = read_json(path)
    raw = data.get("pairs", data) if isinstance(data, dict) else data
    out = []
    for item in raw:
        if len(item) != 2:
            raise ValueError("each pair must contain 2 [x, y] points")
        out.append(((float(item[0][0]), float(item[0][1])), (float(item[1][0]), float(item[1][1]))))
    return out


def main():
    p = argparse.ArgumentParser(description="Physics clues checker (shadows, reflections).")
    s = p.add_subparsers(dest="cmd", required=True)
    for name in ("shadows", "reflections"):
        sub = s.add_parser(name)
        sub.add_argument("pairs_json", help="JSON file with list of [[x1,y1],[x2,y2]] pairs.")
        sub.add_argument("--err", type=float, default=3.0)
        sub.add_argument("--out")
        sub.add_argument("--json", action="store_true")
    a = p.parse_args()
    try:
        pairs = _load_pairs(a.pairs_json)
        res = check_ray_convergence(pairs, kind=a.cmd, err_px=a.err)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        die(str(exc))
    if a.out:
        write_json(a.out, res)
    print(json.dumps(res, indent=2) if a.json else res["verdict_text"])


if __name__ == "__main__":
    main()
