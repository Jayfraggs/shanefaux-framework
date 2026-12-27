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
    line = np.cross([p1[0], p1[1], 1.0], [p2[0], p2[1], 1.0])
    n = math.hypot(float(line[0]), float(line[1]))
    if n < 1e-9:
        raise ValueError("pair endpoints coincide")
    return line / n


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
    norm_pairs = [((pair[0][0] - mean[0]) / scale, (pair[0][1] - mean[1]) / scale) for pair in pairs]
    norm_pairs2 = [((pair[1][0] - mean[0]) / scale, (pair[1][1] - mean[1]) / scale) for pair in pairs]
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
            "flat ground and single distant light source (sun)"
            if kind == "shadows"
            else "flat mirror or still water plane",
            "click error modeled as isotropic Gaussian noise",
            "a consistent result does not prove footage is real",
        ],
        "warnings": warnings,
    }


def _quad_fit(t_rel, vals):
    X = np.column_stack([np.ones_like(t_rel), t_rel, 0.5 * (t_rel**2)])
    beta, _, _, _ = np.linalg.lstsq(X, vals, rcond=None)
    pred = X @ beta
    ss_res = float(np.sum((vals - pred) ** 2))
    ss_tot = float(np.sum((vals - np.mean(vals)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
    return beta, r2


def check_fall_clue(timestamps, y_m, light_object=False, perspective_skewed=False):
    assumptions = [f"real-time footage, free fall g={G} m/s^2, vertical motion facing camera"]
    if light_object:
        assumptions.append("air drag is likely significant for light objects")
    if perspective_skewed or len(timestamps) < 4:
        return {
            "schema": 1,
            "method": "clue-fall",
            "status": "not testable",
            "assumptions": assumptions,
            "warnings": ["perspective-skewed plane or too few frames; fall clue not testable"],
        }
    t = np.asarray(timestamps, dtype=np.float64)
    y = np.asarray(y_m, dtype=np.float64)
    by, r2 = _quad_fit(t - t[0], y)
    a_fit = abs(float(by[2]))
    gap_pct = abs(a_fit - G) / G * 100.0
    ok = gap_pct <= (25.0 if light_object else 10.0) and r2 >= 0.98
    return {
        "schema": 1,
        "method": "clue-fall",
        "status": "consistent" if ok else "inconsistent",
        "a_fit": a_fit,
        "gravity_ref": G,
        "gap_pct": gap_pct,
        "r_squared": r2,
        "assumptions": assumptions,
        "warnings": [] if ok else [f"fitted acceleration {a_fit:.2f} m/s^2 differs from g ({gap_pct:.1f}%)"],
    }


def check_projectile_clue(timestamps, x_m, y_m, perspective_skewed=False):
    assumptions = [
        "motion plane faces camera",
        "negligible drag",
        "constant horizontal velocity, parabolic vertical path",
    ]
    if perspective_skewed or len(timestamps) < 4:
        return {
            "schema": 1,
            "method": "clue-projectile",
            "status": "not testable",
            "assumptions": assumptions,
            "warnings": ["perspective-skewed plane or too few frames; projectile clue not testable"],
        }
    t = np.asarray(timestamps, dtype=np.float64)
    t_rel = t - t[0]
    x = np.asarray(x_m, dtype=np.float64)
    y = np.asarray(y_m, dtype=np.float64)
    bx, _ = _quad_fit(t_rel, x)
    by, r2_y = _quad_fit(t_rel, y)
    # Horizontal velocity roughly constant => |ax * T| small compared to |vx|
    dur = max(float(t_rel[-1]), 1e-6)
    horiz_change = abs(float(bx[2]) * dur) / max(abs(float(bx[1])), 1e-3)
    ay_ok = abs(abs(float(by[2])) - G) / G <= 0.15
    ok = horiz_change <= 0.15 and ay_ok and r2_y >= 0.98
    return {
        "schema": 1,
        "method": "clue-projectile",
        "status": "consistent" if ok else "inconsistent",
        "ax": float(bx[2]),
        "ay": float(by[2]),
        "r_squared_y": r2_y,
        "horiz_vel_drift": horiz_change,
        "assumptions": assumptions,
        "warnings": [] if ok else ["trajectory departs from constant-vx, constant-g parabola"],
    }


def check_pendulum_clue(length_m, observed_period_s, swing_angle_deg=10.0, tol_frac=0.05):
    assumptions = [
        f"small-angle pendulum T = 2*pi*sqrt(L/g) with g={G} m/s^2",
        "useful as an independent clock check",
    ]
    if length_m <= 0 or observed_period_s <= 0 or abs(swing_angle_deg) > 20.0:
        return {
            "schema": 1,
            "method": "clue-pendulum",
            "status": "not testable",
            "assumptions": assumptions,
            "warnings": ["small-angle approximation requires swing angle <= 20 deg and positive length/period"],
        }
    t_pred = 2.0 * math.pi * math.sqrt(length_m / G)
    rel_err = abs(observed_period_s - t_pred) / t_pred
    ok = rel_err <= tol_frac
    return {
        "schema": 1,
        "method": "clue-pendulum",
        "status": "consistent" if ok else "inconsistent",
        "predicted_period_s": t_pred,
        "observed_period_s": float(observed_period_s),
        "rel_error": rel_err,
        "clock_ratio": t_pred / observed_period_s,
        "assumptions": assumptions,
        "warnings": [] if ok else [f"observed period {observed_period_s:.3f}s differs from expected {t_pred:.3f}s"],
    }


def check_collision_clue(m1_range, m2_range, u1, u2, v1, v2, facing_camera=True, tol_rel=0.05):
    assumptions = ["isolated 1D collision in a plane facing camera", "masses lie within stated ranges"]
    if (not facing_camera) or not m1_range or not m2_range or len(m1_range) != 2 or len(m2_range) != 2:
        return {
            "schema": 1,
            "method": "clue-collision",
            "status": "not testable",
            "assumptions": assumptions,
            "warnings": ["collision not testable unless plane faces camera and both masses have stated ranges"],
        }
    # Check whether ANY (m1, m2) in [lo, hi] x [lo, hi] conserves momentum within tol_rel.
    m1_grid = np.linspace(float(m1_range[0]), float(m1_range[1]), 25)
    m2_grid = np.linspace(float(m2_range[0]), float(m2_range[1]), 25)
    best_res = float("inf")
    scale_p = max(
        abs(float(m1_range[1]) * u1) + abs(float(m2_range[1]) * u2),
        abs(float(m1_range[1]) * v1) + abs(float(m2_range[1]) * v2),
        1e-6,
    )
    for m1 in m1_grid:
        for m2 in m2_grid:
            p0 = m1 * u1 + m2 * u2
            p1 = m1 * v1 + m2 * v2
            best_res = min(best_res, abs(p1 - p0))
    ok = (best_res / scale_p) <= tol_rel
    return {
        "schema": 1,
        "method": "clue-collision",
        "status": "consistent" if ok else "inconsistent",
        "min_momentum_residual": best_res,
        "relative_residual": best_res / scale_p,
        "assumptions": assumptions,
        "warnings": [] if ok else ["no mass pair in stated ranges conserves momentum"],
    }


DEFAULT_CLUE_MAP = SCRIPTS_DIR.parent / "references" / "clue_map.json"


def apply_clues_to_board(case_dir, clue_results, clue_map_path=DEFAULT_CLUE_MAP):
    """Apply clue results to cases/<id>/theories.json under Pack 8.5c rules."""
    from investigate import theories as th

    cmap = read_json(clue_map_path)["mappings"]
    case_p = Path(case_dir)
    if not (case_p / "theories.json").is_file():
        th.init_board(case_p)

    # Tally independent clue votes per theory.
    votes = {}  # tid -> {"supports": [clue_id], "weakens": [clue_id]}
    skipped = []
    for i, clue in enumerate(clue_results):
        method = clue.get("method")
        status = clue.get("status")
        if status == "not testable":
            skipped.append(method)
            continue
        entry = cmap.get(method, {}).get(status)
        if not entry:
            continue
        cid = clue.get("id") or f"{method}#{i + 1}"
        for tid in entry.get("supports", []):
            votes.setdefault(tid, {"supports": [], "weakens": []})["supports"].append(cid)
        for tid in entry.get("weakens", []):
            votes.setdefault(tid, {"supports": [], "weakens": []})["weakens"].append(cid)

    updates = []
    disputed_ids = []
    for tid, v in votes.items():
        sup_n = len(set(v["supports"]))
        wk_n = len(set(v["weakens"]))
        if sup_n > 0 and wk_n > 0:
            # Conflicting clues leave theory live and marked disputed.
            disputed_ids.append(tid)
            res = th.update_theory(
                case_p,
                tid,
                "weakened",
                observation=f"conflicting clues: supports={v['supports']} weakens={v['weakens']}",
                disputed=True,
            )
            updates.append(res["theory"])
        elif wk_n >= 2:
            # Two independent clues may rule out a theory.
            res = th.update_theory(
                case_p,
                tid,
                "ruled_out",
                observation=f"two independent clues weaken theory: {v['weakens']}",
                falsifiable=True,
            )
            updates.append(res["theory"])
        elif wk_n == 1:
            res = th.update_theory(
                case_p,
                tid,
                "weakened",
                observation=f"single clue weakens theory: {v['weakens']}",
            )
            updates.append(res["theory"])
        elif sup_n >= 1:
            res = th.update_theory(
                case_p,
                tid,
                "supported",
                observation=f"clue(s) support theory: {v['supports']}",
            )
            updates.append(res["theory"])

    return {
        "schema": 1,
        "method": "clue-apply",
        "updated_theories": [u["id"] for u in updates],
        "disputed": disputed_ids,
        "skipped_not_testable": skipped,
        "assumptions": [
            "one clue can weaken a theory; ruling out requires a direct test or two independent clues",
            "a consistent result does not prove footage is real",
        ],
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
    p = argparse.ArgumentParser(description="Physics clues checker (shadows, reflections, pendulum, apply).")
    s = p.add_subparsers(dest="cmd", required=True)
    for name in ("shadows", "reflections"):
        sub = s.add_parser(name)
        sub.add_argument("pairs_json", help="JSON file with list of [[x1,y1],[x2,y2]] pairs.")
        sub.add_argument("--err", type=float, default=3.0)
        sub.add_argument("--out")
        sub.add_argument("--json", action="store_true")

    ppend = s.add_parser("pendulum")
    ppend.add_argument("--length", type=float, required=True)
    ppend.add_argument("--period", type=float, required=True)
    ppend.add_argument("--angle", type=float, default=10.0)
    ppend.add_argument("--out")
    ppend.add_argument("--json", action="store_true")

    papp = s.add_parser("apply", help="Apply saved clue JSON results to a case's theory board.")
    papp.add_argument("case_dir")
    papp.add_argument("clues_json")
    papp.add_argument("--map", default=str(DEFAULT_CLUE_MAP))
    papp.add_argument("--json", action="store_true")

    a = p.parse_args()
    try:
        if a.cmd in ("shadows", "reflections"):
            pairs = _load_pairs(a.pairs_json)
            res = check_ray_convergence(pairs, kind=a.cmd, err_px=a.err)
        elif a.cmd == "pendulum":
            res = check_pendulum_clue(a.length, a.period, a.angle)
        else:
            raw = read_json(a.clues_json)
            clist = raw.get("clues", raw) if isinstance(raw, dict) else raw
            res = apply_clues_to_board(a.case_dir, clist, a.map)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        die(str(exc))
    if getattr(a, "out", None):
        write_json(a.out, res)
    print(json.dumps(res, indent=2) if a.json else res.get("verdict_text", res.get("status", "ok")))


if __name__ == "__main__":
    main()
