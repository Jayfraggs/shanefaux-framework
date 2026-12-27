#!/usr/bin/env python3
"""Physics verification toolkit for claim-detective (projectile, collision, buoyancy, units, check)."""

import argparse
import csv
import json
import math
import random
import re
import sys
from pathlib import Path

import numpy as np
import pint

G = 9.80665
RHO_AIR = 1.225
RHO_HELIUM = 0.169
RHO_WATER = 1000.0
RHO_SEAWATER = 1025.0

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LIMITS = BASE_DIR / "references" / "limits.json"
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from measure import verdict as compute_verdict  # noqa: E402

UREG = pint.UnitRegistry()
QTY_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*\+-\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s+(.+?)\s*$"
)
VEC2_SPLIT_RE = re.compile(r"^\s*([^,]+),([^,\s]+)\s+(.+?)\s*$")

FLUID_DENSITIES = {
    "water": (RHO_WATER, "1000 kg/m^3 (~4 C freshwater, 1 atm)"),
    "seawater": (RHO_SEAWATER, "1025 kg/m^3 (~15 C seawater, 35 PSU)"),
    "air": (RHO_AIR, "1.225 kg/m^3 (ISA sea level, 15 C)"),
}


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def parse_unc_qty(raw, expected_dim=None, name="value", allow_zero_unc=True):
    """Parse 'value+-uncertainty unit' into SI magnitude. Rejects bare numbers."""
    m = QTY_RE.match(raw)
    if not m:
        raise ValueError(f"{name}: expected 'value+-uncertainty unit' (bare numbers rejected), got {raw!r}")
    val = float(m.group(1))
    unc = float(m.group(2))
    unit_str = m.group(3).strip()
    if not (math.isfinite(val) and math.isfinite(unc)):
        raise ValueError(f"{name}: non-finite number in {raw!r}")
    if unc < 0:
        raise ValueError(f"{name}: uncertainty must be >= 0, got {unc}")
    if not allow_zero_unc and unc == 0:
        raise ValueError(f"{name}: uncertainty must be > 0")
    try:
        q_val = UREG.Quantity(val, unit_str)
        q_unc = UREG.Quantity(unc, unit_str)
    except Exception as exc:
        raise ValueError(f"{name}: invalid unit {unit_str!r}: {exc}") from exc

    if expected_dim is not None:
        exp_q = UREG.Quantity(1.0, expected_dim)
        if not q_val.is_compatible_with(exp_q):
            raise ValueError(
                f"{name}: dimension mismatch: got {q_val.dimensionality} ({unit_str}), "
                f"expected {exp_q.dimensionality} ({expected_dim})"
            )
    si_val = q_val.to_base_units()
    si_unc = q_unc.to_base_units()
    return {
        "raw": raw,
        "val": float(si_val.magnitude),
        "unc": float(abs(si_unc.magnitude)),
        "unit": str(si_val.units),
        "orig_unit": unit_str,
    }


def parse_vec2_qty(raw, expected_dim="m/s", name="vector"):
    """Parse 'vx+-du,vy+-du unit' or 'vx,vy+-du unit' into two SI components."""
    m = VEC2_SPLIT_RE.match(raw)
    if not m:
        raise ValueError(f"{name}: expected 'x+-u,y+-u unit' or 'x,y+-u unit', got {raw!r}")
    s1, s2, unit_str = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
    if "+-" in s1 and "+-" in s2:
        qx = parse_unc_qty(f"{s1} {unit_str}", expected_dim=expected_dim, name=f"{name}.x")
        qy = parse_unc_qty(f"{s2} {unit_str}", expected_dim=expected_dim, name=f"{name}.y")
    elif "+-" in s2 and "+-" not in s1:
        _, unc_str = s2.split("+-", 1)
        qx = parse_unc_qty(f"{s1}+-{unc_str} {unit_str}", expected_dim=expected_dim, name=f"{name}.x")
        qy = parse_unc_qty(f"{s2} {unit_str}", expected_dim=expected_dim, name=f"{name}.y")
    else:
        raise ValueError(f"{name}: missing '+-uncertainty' in {raw!r}")
    return qx, qy


def parse_plain_pair(raw, name="normal"):
    parts = raw.split(",")
    if len(parts) != 2:
        raise ValueError(f"{name}: expected 'x,y', got {raw!r}")
    x, y = float(parts[0]), float(parts[1])
    norm = math.hypot(x, y)
    if norm == 0 or not math.isfinite(norm):
        raise ValueError(f"{name}: must be a non-zero finite vector")
    return (x / norm, y / norm)


def sample_uniform(rng, q):
    if q["unc"] == 0:
        return q["val"]
    return rng.uniform(q["val"] - q["unc"], q["val"] + q["unc"])


def percentiles(samples):
    arr = np.sort(np.asarray(samples, dtype=np.float64))
    lo = float(np.percentile(arr, 2.5))
    mid = float(np.percentile(arr, 50.0))
    hi = float(np.percentile(arr, 97.5))
    return lo, mid, hi


def terminal_velocity(mass, diameter, cd, rho=RHO_AIR):
    area = math.pi * (diameter / 2.0) ** 2
    if mass <= 0 or area <= 0 or cd <= 0 or rho <= 0:
        raise ValueError("mass, diameter, cd, and rho must be > 0 for terminal velocity")
    return math.sqrt(2.0 * mass * G / (rho * area * cd))


def proj_closed_form(speed, angle_rad, height):
    vx = speed * math.cos(angle_rad)
    vy = speed * math.sin(angle_rad)
    disc = vy * vy + 2.0 * G * height
    if disc < 0:
        raise ValueError("trajectory never reaches y=0")
    t_flight = (vy + math.sqrt(disc)) / G
    horiz = vx * t_flight
    apex = height + (max(vy, 0.0) ** 2) / (2.0 * G)
    return {"range": horiz, "time": t_flight, "apex": apex}


def proj_rk4_once(speed, angle_rad, height, mass, diameter, cd, wind, dt, rho=RHO_AIR):
    area = math.pi * (diameter / 2.0) ** 2
    k_drag = 0.5 * rho * cd * area / mass

    def deriv(vx, vy):
        vrx = vx - wind
        vry = vy
        vmag = math.hypot(vrx, vry)
        ax = -k_drag * vmag * vrx
        ay = -G - k_drag * vmag * vry
        return ax, ay

    x, y = 0.0, height
    vx = speed * math.cos(angle_rad)
    vy = speed * math.sin(angle_rad)
    t = 0.0
    apex = height
    max_steps = int(200.0 / dt) + 100

    for _ in range(max_steps):
        if y < 0.0 and t > 0.0:
            break
        px, py, _pvx, _pvy, pt = x, y, vx, vy, t

        ax1, ay1 = deriv(vx, vy)
        x1, y1, vx1, vy1 = vx, vy, ax1, ay1

        vx_m1, vy_m1 = vx + 0.5 * dt * vx1, vy + 0.5 * dt * vy1
        ax2, ay2 = deriv(vx_m1, vy_m1)
        x2, y2, vx2, vy2 = vx_m1, vy_m1, ax2, ay2

        vx_m2, vy_m2 = vx + 0.5 * dt * vx2, vy + 0.5 * dt * vy2
        ax3, ay3 = deriv(vx_m2, vy_m2)
        x3, y3, vx3, vy3 = vx_m2, vy_m2, ax3, ay3

        vx_e, vy_e = vx + dt * vx3, vy + dt * vy3
        ax4, ay4 = deriv(vx_e, vy_e)
        x4, y4, vx4, vy4 = vx_e, vy_e, ax4, ay4

        x += (dt / 6.0) * (x1 + 2 * x2 + 2 * x3 + x4)
        y += (dt / 6.0) * (y1 + 2 * y2 + 2 * y3 + y4)
        vx += (dt / 6.0) * (vx1 + 2 * vx2 + 2 * vx3 + vx4)
        vy += (dt / 6.0) * (vy1 + 2 * vy2 + 2 * vy3 + vy4)
        t += dt
        if y > apex:
            apex = y
        if y < 0.0:
            frac = py / max(py - y, 1e-12)
            x = px + frac * (x - px)
            t = pt + frac * (t - pt)
            break

    return {"range": x, "time": t, "apex": apex, "final_vx": vx, "final_vy": vy, "final_speed": math.hypot(vx, vy)}


def proj_rk4_converged(speed, angle_rad, height, mass, diameter, cd, wind, rho=RHO_AIR, tol=0.001):
    dt = 0.04
    prev = proj_rk4_once(speed, angle_rad, height, mass, diameter, cd, wind, dt, rho=rho)
    steps_used = 1
    rel_diff = float("inf")
    for _ in range(10):
        dt *= 0.5
        curr = proj_rk4_once(speed, angle_rad, height, mass, diameter, cd, wind, dt, rho=rho)
        steps_used += 1
        denom = max(abs(curr["range"]), 1e-6)
        rel_diff = abs(curr["range"] - prev["range"]) / denom
        prev = curr
        if rel_diff < tol:
            break
    return {**prev, "dt_final": dt, "refinements": steps_used, "rel_diff": rel_diff}


def solve_projectile_angle(speed, height, target, eval_fn):
    """Bracket and bisect all launch angles in [0, 90] deg yielding range == target."""
    if target < 0:
        return []
    angles = np.linspace(0.0, 89.9, 180)
    vals = [eval_fn(speed, math.radians(float(deg)), height)["range"] - target for deg in angles]
    roots = []
    for i in range(len(angles) - 1):
        f1, f2 = vals[i], vals[i + 1]
        if abs(f1) < 1e-6:
            roots.append(float(angles[i]))
            continue
        if f1 * f2 < 0:
            lo_a, hi_a = float(angles[i]), float(angles[i + 1])
            for _ in range(50):
                mid_a = 0.5 * (lo_a + hi_a)
                fm = eval_fn(speed, math.radians(mid_a), height)["range"] - target
                if f1 * fm <= 0:
                    hi_a = mid_a
                else:
                    lo_a = mid_a
                    f1 = fm
            roots.append(0.5 * (lo_a + hi_a))
    # Deduplicate nearby roots
    dedup = []
    for r in roots:
        if not dedup or abs(r - dedup[-1]) > 0.25:
            dedup.append(r)
    return dedup


def solve_projectile_speed(angle_rad, height, target, eval_fn):
    if target < 0:
        return None
    if math.cos(angle_rad) <= 1e-6:
        return None
    lo_s, hi_s = 0.0, 20.0
    while eval_fn(hi_s, angle_rad, height)["range"] < target:
        hi_s *= 2.0
        if hi_s > 1e5:
            return None
    for _ in range(60):
        mid_s = 0.5 * (lo_s + hi_s)
        if eval_fn(mid_s, angle_rad, height)["range"] < target:
            lo_s = mid_s
        else:
            hi_s = mid_s
    return 0.5 * (lo_s + hi_s)


def fit_track_csv(csv_path, scale_ref_px=None, scale_ref_len=None):
    t_list, x_list, y_list = [], [], []
    with open(csv_path, "r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("status", "ok") != "ok":
                continue
            t_list.append(float(row["timestamp"]))
            x_list.append(float(row["x"]))
            y_list.append(float(row["y"]))
    if len(t_list) < 4:
        raise ValueError(f"track CSV needs at least 4 rows, got {len(t_list)}")
    t = np.asarray(t_list, dtype=np.float64)
    t_rel = t - t[0]
    scale = (scale_ref_len / scale_ref_px) if (scale_ref_px and scale_ref_len) else 1.0
    x = np.asarray(x_list, dtype=np.float64) * scale
    y = np.asarray(y_list, dtype=np.float64) * scale
    X = np.column_stack([np.ones_like(t_rel), t_rel, 0.5 * t_rel**2])
    bx, _, _, _ = np.linalg.lstsq(X, x, rcond=None)
    by, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
    return {
        "samples": len(t_list),
        "vx0": float(bx[1]),
        "ax": float(bx[2]),
        "vy0": float(by[1]),
        "ay": float(by[2]),
        "scale_applied": float(scale),
        "scaled_to_units": bool(scale_ref_px and scale_ref_len),
    }


def make_result(method, lo, mid, hi, unit, claim, assumptions, warnings, inputs, equations, extra=None):
    res = {
        "schema": 1,
        "method": method,
        "estimate": float(mid) if mid is not None else None,
        "low": float(lo) if lo is not None else None,
        "high": float(hi) if hi is not None else None,
        "unit": unit,
        "claim": claim,
        "verdict": compute_verdict(lo, mid, hi, claim)
        if (lo is not None and mid is not None and hi is not None)
        else None,
        "assumptions": list(assumptions),
        "warnings": list(warnings),
        "inputs": inputs,
        "equations": list(equations),
    }
    if extra:
        res.update(extra)
    return res


def print_result(res):
    if res["estimate"] is not None:
        print(
            f"estimate {res['estimate']:.4g} {res['unit']}   95% range {res['low']:.4g} to {res['high']:.4g} {res['unit']}"
        )
    if res.get("claim") is not None:
        print(f"claim {res['claim']:g}: {res['verdict']}")
    print("equations: " + "; ".join(res["equations"]))
    print("assumes: " + "; ".join(res["assumptions"]))
    for w in res["warnings"]:
        print(f"warning: {w}")


def cmd_projectile(a):
    try:
        q_speed = parse_unc_qty(a.speed, "m/s", "speed")
        q_angle = parse_unc_qty(a.angle, "rad", "angle")
        q_height = parse_unc_qty(a.height, "m", "height")
        if q_speed["val"] < 0 or (q_speed["val"] - q_speed["unc"]) < 0:
            raise ValueError("speed must be non-negative")
        ang_deg = math.degrees(q_angle["val"])
        if ang_deg < -90.0 or ang_deg > 90.0:
            raise ValueError(f"angle must be between -90 and 90 deg, got {ang_deg:.2f} deg")
        q_wind = (
            parse_unc_qty(a.wind, "m/s", "wind")
            if a.wind
            else {"raw": "0+-0 m/s", "val": 0.0, "unc": 0.0, "unit": "m/s"}
        )
        q_target = parse_unc_qty(a.target, "m", "target") if a.target else None
        if a.solve in ("speed", "angle") and q_target is None:
            raise ValueError(f"--solve {a.solve} requires --target")

        use_drag = bool(a.drag)
        if use_drag:
            if not (a.mass and a.diameter and a.cd):
                raise ValueError("--drag requires --mass, --diameter, and --cd")
            q_mass = parse_unc_qty(a.mass, "kg", "mass")
            q_diam = parse_unc_qty(a.diameter, "m", "diameter")
            q_cd = parse_unc_qty(a.cd, "dimensionless", "cd")
            if q_mass["val"] <= 0 or (q_mass["val"] - q_mass["unc"]) <= 0:
                raise ValueError("mass must be positive")
            if q_diam["val"] <= 0 or (q_diam["val"] - q_diam["unc"]) <= 0:
                raise ValueError("diameter must be positive")
            if q_cd["val"] < 0 or (q_cd["val"] - q_cd["unc"]) < 0:
                raise ValueError("cd must be non-negative")
        else:
            q_mass = q_diam = q_cd = None
    except ValueError as exc:
        die(str(exc))

    rng = random.Random(a.seed)
    inputs = {
        "speed": q_speed,
        "angle": q_angle,
        "height": q_height,
        "wind": q_wind,
        "drag": use_drag,
    }
    if use_drag:
        inputs.update({"mass": q_mass, "diameter": q_diam, "cd": q_cd})
    if q_target:
        inputs["target"] = q_target

    assumptions = [
        f"g = {G} m/s^2 (flat Earth, constant gravity)",
        f"air density = {RHO_AIR} kg/m^3 (ISA sea level, 15 C)" if use_drag else "no air drag (vacuum trajectory)",
        "rigid non-spinning projectile",
    ]
    warnings = []
    equations = (
        ["RK4: F_drag = 0.5*rho*Cd*A*|v_rel|*v_rel", "a = (F_drag/m) + (0, -g)"]
        if use_drag
        else ["x = v*cos(theta)*t", "y = h + v*sin(theta)*t - 0.5*g*t^2"]
    )
    extra = {}

    if a.track:
        try:
            fit = fit_track_csv(a.track, a.scale_ref_px, a.scale_ref_len)
        except (OSError, ValueError) as exc:
            die(f"track fit failed: {exc}")
        extra["track_fit"] = fit
        warnings.append("motion plane must be roughly square to the camera for valid projectile fit")
        if fit["scaled_to_units"]:
            gap = abs(fit["ay"] - G) / G * 100.0
            extra["track_g_gap_pct"] = gap
            if gap > 10.0:
                warnings.append(
                    f"fitted vertical acceleration {fit['ay']:.2f} differs from g={G} m/s^2 "
                    f"({gap:.1f}% gap); check playback speed, scale, drag, perspective, or editing"
                )

    def eval_single(s, ang, h, m=None, d=None, cd=None, w=0.0):
        if use_drag:
            return proj_rk4_converged(s, ang, h, m, d, cd, w)
        return proj_closed_form(s, ang, h)

    if a.solve in ("range", "time", "apex"):
        samples = []
        conv = None
        for i in range(a.runs):
            s = sample_uniform(rng, q_speed)
            ang = sample_uniform(rng, q_angle)
            h = sample_uniform(rng, q_height)
            w = sample_uniform(rng, q_wind)
            if use_drag:
                m = sample_uniform(rng, q_mass)
                d = sample_uniform(rng, q_diam)
                cd = sample_uniform(rng, q_cd)
                if i == 0:
                    # Verify step-size convergence once at nominal values.
                    conv = proj_rk4_converged(
                        q_speed["val"],
                        q_angle["val"],
                        q_height["val"],
                        q_mass["val"],
                        q_diam["val"],
                        q_cd["val"],
                        q_wind["val"],
                    )
                res_i = proj_rk4_once(s, ang, h, m, d, cd, w, dt=conv["dt_final"])
            else:
                res_i = proj_closed_form(s, ang, h)
            samples.append(res_i[a.solve])
        lo, mid, hi = percentiles(samples)
        unit = "m" if a.solve in ("range", "apex") else "s"
        if conv is not None:
            extra["convergence"] = {
                "dt_final": conv["dt_final"],
                "refinements": conv["refinements"],
                "rel_diff": conv["rel_diff"],
            }
            if q_cd["val"] > 0:
                extra["terminal_velocity_mps"] = terminal_velocity(q_mass["val"], q_diam["val"], q_cd["val"])
    elif a.solve == "angle":

        def nom_fn(s, ang, h):
            if use_drag:
                return proj_rk4_converged(s, ang, h, q_mass["val"], q_diam["val"], q_cd["val"], q_wind["val"])
            return proj_closed_form(s, ang, h)

        roots = solve_projectile_angle(q_speed["val"], q_height["val"], q_target["val"], nom_fn)
        if not roots:
            warnings.append("target is unreachable under these assumptions")
            res = make_result(
                "projectile-angle",
                None,
                None,
                None,
                "deg",
                a.claim,
                assumptions,
                warnings,
                inputs,
                equations,
                extra={**extra, "reachable": False, "angles_deg": []},
            )
            res["verdict"] = "FALSE" if a.claim is not None else None
            print(json.dumps(res, indent=2) if a.json else "unreachable\n" + "\n".join(warnings))
            return
        extra["reachable"] = True
        extra["angles_deg"] = [round(r, 4) for r in roots]
        lo = mid = hi = float(roots[0])
        unit = "deg"
        if len(roots) >= 2:
            hi = float(roots[-1])
            warnings.append(
                f"two launch angles reach {q_target['val']:.2f} m: {roots[0]:.2f} deg and {roots[1]:.2f} deg"
            )
    else:  # solve == speed

        def nom_fn(s, ang, h):
            if use_drag:
                return proj_rk4_converged(s, ang, h, q_mass["val"], q_diam["val"], q_cd["val"], q_wind["val"])
            return proj_closed_form(s, ang, h)

        req = solve_projectile_speed(q_angle["val"], q_height["val"], q_target["val"], nom_fn)
        if req is None:
            warnings.append("target is unreachable under these assumptions")
            res = make_result(
                "projectile-speed",
                None,
                None,
                None,
                "m/s",
                a.claim,
                assumptions,
                warnings,
                inputs,
                equations,
                extra={**extra, "reachable": False},
            )
            print(json.dumps(res, indent=2) if a.json else "unreachable")
            return
        # Propagate uncertainty for required speed (closed-form fast path or 200 samples for drag).
        n_s = 200 if use_drag else min(a.runs, 1000)
        s_samples = []
        for _ in range(n_s):
            ang = sample_uniform(rng, q_angle)
            h = sample_uniform(rng, q_height)
            tgt = sample_uniform(rng, q_target)
            if use_drag:
                m = sample_uniform(rng, q_mass)
                d = sample_uniform(rng, q_diam)
                cd = sample_uniform(rng, q_cd)
                w = sample_uniform(rng, q_wind)
                fn = lambda s, a_, h_: proj_rk4_once(s, a_, h_, m, d, cd, w, dt=0.02)
            else:
                fn = proj_closed_form
            r_s = solve_projectile_speed(ang, h, tgt, fn)
            if r_s is not None:
                s_samples.append(r_s)
        lo, mid, hi = percentiles(s_samples) if s_samples else (req, req, req)
        extra["reachable"] = True
        unit = "m/s"

    res = make_result(
        f"projectile-{a.solve}",
        lo,
        mid,
        hi,
        unit,
        a.claim,
        assumptions,
        warnings,
        inputs,
        equations,
        extra=extra,
    )
    print(json.dumps(res, indent=2) if a.json else "")
    if not a.json:
        print_result(res)


def cmd_collision(a):
    try:
        m1 = parse_unc_qty(a.m1, "kg", "m1")
        m2 = parse_unc_qty(a.m2, "kg", "m2")
        if m1["val"] <= 0 or (m1["val"] - m1["unc"]) <= 0:
            raise ValueError("m1 must be positive")
        if m2["val"] <= 0 or (m2["val"] - m2["unc"]) <= 0:
            raise ValueError("m2 must be positive")

        is_2d = bool(a.is_2d)
        audit_mode = a.v1 is not None and a.v2 is not None
        if (a.e is None) and not audit_mode:
            raise ValueError("provide either --e or both --v1 and --v2")
        if (a.e is not None) and (a.v1 is not None or a.v2 is not None):
            raise ValueError("provide either --e OR observed --v1/--v2, not both")

        if is_2d:
            u1x, u1y = parse_vec2_qty(a.u1, "m/s", "u1")
            u2x, u2y = parse_vec2_qty(a.u2, "m/s", "u2")
            nx, ny = parse_plain_pair(a.normal or "1,0", "normal")
            v1_vec = parse_vec2_qty(a.v1, "m/s", "v1") if audit_mode else None
            v2_vec = parse_vec2_qty(a.v2, "m/s", "v2") if audit_mode else None
        else:
            u1 = parse_unc_qty(a.u1, "m/s", "u1")
            u2 = parse_unc_qty(a.u2, "m/s", "u2")
            v1_obs = parse_unc_qty(a.v1, "m/s", "v1") if audit_mode else None
            v2_obs = parse_unc_qty(a.v2, "m/s", "v2") if audit_mode else None

        q_e = parse_unc_qty(a.e, "dimensionless", "e") if a.e is not None else None
        if q_e is not None and (q_e["val"] < 0 or (q_e["val"] - q_e["unc"]) < 0):
            raise ValueError("restitution e must be non-negative")
        q_dur = parse_unc_qty(a.duration, "s", "duration") if a.duration else None
        if q_dur is not None and (q_dur["val"] <= 0 or (q_dur["val"] - q_dur["unc"]) <= 0):
            raise ValueError("duration must be positive")
    except ValueError as exc:
        die(str(exc))

    rng = random.Random(a.seed)
    assumptions = [
        "rigid bodies, isolated system (no external horizontal impulse during contact)",
        "instantaneous contact unless --duration provided",
    ]
    warnings = []
    equations = [
        "p_before = m1*u1 + m2*u2",
        "e = -(v2 - v1) / (u2 - u1) along contact normal",
        "delta_KE = KE_after - KE_before",
    ]
    inputs = {"m1": m1, "m2": m2, "2d": is_2d}

    if is_2d:
        inputs.update({"u1": [u1x, u1y], "u2": [u2x, u2y], "normal": [nx, ny]})
        tx, ty = -ny, nx
        v1x_s, v1y_s, v2x_s, v2y_s = [], [], [], []
        ke_change_s, e_s, p_res_s, imp_s, f_avg_s = [], [], [], [], []
        for _ in range(a.runs):
            mm1, mm2 = sample_uniform(rng, m1), sample_uniform(rng, m2)
            ax1, ay1 = sample_uniform(rng, u1x), sample_uniform(rng, u1y)
            ax2, ay2 = sample_uniform(rng, u2x), sample_uniform(rng, u2y)
            u1n, u1t = ax1 * nx + ay1 * ny, ax1 * tx + ay1 * ty
            u2n, u2t = ax2 * nx + ay2 * ny, ax2 * tx + ay2 * ty
            if audit_mode:
                bx1, by1 = sample_uniform(rng, v1_vec[0]), sample_uniform(rng, v1_vec[1])
                bx2, by2 = sample_uniform(rng, v2_vec[0]), sample_uniform(rng, v2_vec[1])
                v1n = bx1 * nx + by1 * ny
                v2n = bx2 * nx + by2 * ny
                px_r = (mm1 * bx1 + mm2 * bx2) - (mm1 * ax1 + mm2 * ax2)
                py_r = (mm1 * by1 + mm2 * by2) - (mm1 * ay1 + mm2 * ay2)
                p_res_s.append(math.hypot(px_r, py_r))
                ke0 = 0.5 * mm1 * (ax1**2 + ay1**2) + 0.5 * mm2 * (ax2**2 + ay2**2)
                ke1 = 0.5 * mm1 * (bx1**2 + by1**2) + 0.5 * mm2 * (bx2**2 + by2**2)
                ke_change_s.append(ke1 - ke0)
                if abs(u2n - u1n) > 1e-9:
                    e_s.append(-(v2n - v1n) / (u2n - u1n))
                v1x_s.append(bx1)
                v1y_s.append(by1)
                v2x_s.append(bx2)
                v2y_s.append(by2)
                imp = mm1 * math.hypot(bx1 - ax1, by1 - ay1)
            else:
                ee = sample_uniform(rng, q_e)
                v1n = (mm1 * u1n + mm2 * u2n - mm2 * ee * (u1n - u2n)) / (mm1 + mm2)
                v2n = (mm1 * u1n + mm2 * u2n + mm1 * ee * (u1n - u2n)) / (mm1 + mm2)
                bx1, by1 = v1n * nx + u1t * tx, v1n * ny + u1t * ty
                bx2, by2 = v2n * nx + u2t * tx, v2n * ny + u2t * ty
                ke0 = 0.5 * mm1 * (ax1**2 + ay1**2) + 0.5 * mm2 * (ax2**2 + ay2**2)
                ke1 = 0.5 * mm1 * (bx1**2 + by1**2) + 0.5 * mm2 * (bx2**2 + by2**2)
                ke_change_s.append(ke1 - ke0)
                e_s.append(ee)
                p_res_s.append(0.0)
                v1x_s.append(bx1)
                v1y_s.append(by1)
                v2x_s.append(bx2)
                v2y_s.append(by2)
                imp = mm1 * math.hypot(bx1 - ax1, by1 - ay1)
            imp_s.append(imp)
            if q_dur:
                f_avg_s.append(imp / sample_uniform(rng, q_dur))
        extra = {
            "v1": {"x": percentiles(v1x_s), "y": percentiles(v1y_s)},
            "v2": {"x": percentiles(v2x_s), "y": percentiles(v2y_s)},
            "ke_change_j": percentiles(ke_change_s),
            "ke_loss_j": percentiles([-x for x in ke_change_s]),
            "momentum_residual": percentiles(p_res_s),
            "implied_e": percentiles(e_s) if e_s else None,
        }
        if audit_mode and e_s:
            lo, mid, hi = percentiles(e_s)
            unit = "dimensionless"
        else:
            lo, mid, hi = percentiles(v2x_s)
            unit = "m/s"
    else:
        inputs.update({"u1": u1, "u2": u2})
        v1_s, v2_s, ke_change_s, e_s, p_res_s, imp_s, f_avg_s = [], [], [], [], [], [], []
        for _ in range(a.runs):
            mm1, mm2 = sample_uniform(rng, m1), sample_uniform(rng, m2)
            uu1, uu2 = sample_uniform(rng, u1), sample_uniform(rng, u2)
            if audit_mode:
                vv1, vv2 = sample_uniform(rng, v1_obs), sample_uniform(rng, v2_obs)
                p_res_s.append((mm1 * vv1 + mm2 * vv2) - (mm1 * uu1 + mm2 * uu2))
                if abs(uu2 - uu1) > 1e-9:
                    e_s.append(-(vv2 - vv1) / (uu2 - uu1))
            else:
                ee = sample_uniform(rng, q_e)
                vv1 = (mm1 * uu1 + mm2 * uu2 - mm2 * ee * (uu1 - uu2)) / (mm1 + mm2)
                vv2 = (mm1 * uu1 + mm2 * uu2 + mm1 * ee * (uu1 - uu2)) / (mm1 + mm2)
                p_res_s.append(0.0)
                e_s.append(ee)
            ke0 = 0.5 * mm1 * uu1**2 + 0.5 * mm2 * uu2**2
            ke1 = 0.5 * mm1 * vv1**2 + 0.5 * mm2 * vv2**2
            v1_s.append(vv1)
            v2_s.append(vv2)
            ke_change_s.append(ke1 - ke0)
            imp = mm1 * (vv1 - uu1)
            imp_s.append(imp)
            if q_dur:
                f_avg_s.append(abs(imp) / sample_uniform(rng, q_dur))

        ke_lo, ke_mid, ke_hi = percentiles(ke_change_s)
        extra = {
            "v1_mps": list(percentiles(v1_s)),
            "v2_mps": list(percentiles(v2_s)),
            "ke_change_j": [ke_lo, ke_mid, ke_hi],
            "ke_loss_j": [-ke_hi, -ke_mid, -ke_lo],
            "momentum_residual": list(percentiles(p_res_s)),
            "implied_e": list(percentiles(e_s)) if e_s else None,
        }
        if audit_mode and e_s:
            lo, mid, hi = percentiles(e_s)
            unit = "dimensionless"
        else:
            lo, mid, hi = percentiles(v2_s)
            unit = "m/s"

    if q_dur:
        imp_stats = percentiles(imp_s)
        f_stats = percentiles(f_avg_s)
        extra["impulse_ns"] = list(imp_stats)
        extra["average_force_n"] = list(f_stats)
        extra["force_note"] = "average force over collision duration, NOT peak force"
        warnings.append("reported force is AVERAGE force over duration, not peak impact force")

    # Flag super-elastic e > 1 or kinetic energy gain beyond uncertainty.
    ke_lo = extra["ke_change_j"][0]
    e_lo = extra["implied_e"][0] if extra["implied_e"] else None
    flagged = False
    if e_lo is not None and e_lo > 1.0 + 1e-9:
        flagged = True
        warnings.append(
            f"implied restitution e={extra['implied_e'][1]:.3f} > 1 (inconsistent with passive collision); "
            "possible sources: explosive, spring, motor, external push, or bad measurement"
        )
    if ke_lo > 1e-9:
        flagged = True
        warnings.append(
            f"kinetic energy GAIN of {extra['ke_change_j'][1]:.3f} J beyond uncertainty; "
            "possible sources: explosive, spring, motor, external push, or bad measurement"
        )
    extra["energy_gain_flagged"] = flagged

    res = make_result(
        "collision-audit" if audit_mode else "collision-solve",
        lo,
        mid,
        hi,
        unit,
        a.claim,
        assumptions,
        warnings,
        inputs,
        equations,
        extra=extra,
    )
    print(json.dumps(res, indent=2) if a.json else "")
    if not a.json:
        print_result(res)


def cmd_buoyancy(a):
    try:
        lift_mode = a.lift is not None
        if lift_mode and (a.mass is not None or a.volume is not None):
            raise ValueError("use either (--mass and --volume) OR (--lift and --gas), not both")
        if not lift_mode and (a.mass is None or a.volume is None):
            raise ValueError("provide (--mass and --volume) OR (--lift and --gas)")
    except ValueError as exc:
        die(str(exc))

    rng = random.Random(a.seed)
    assumptions = [
        f"g = {G} m/s^2",
        "surface tension, motion, and dynamic lift are ignored",
    ]
    warnings = []

    if lift_mode:
        try:
            q_lift = parse_unc_qty(a.lift, "kg", "lift")
            if q_lift["val"] <= 0 or (q_lift["val"] - q_lift["unc"]) <= 0:
                raise ValueError("lift mass must be positive")
            q_env = (
                parse_unc_qty(a.envelope_mass, "kg", "envelope-mass")
                if a.envelope_mass
                else {"raw": "0+-0 kg", "val": 0.0, "unc": 0.0, "unit": "kg"}
            )
            if q_env["val"] < 0 or (q_env["val"] - q_env["unc"]) < 0:
                raise ValueError("envelope mass must be non-negative")
        except ValueError as exc:
            die(str(exc))
        gas = a.gas
        if gas == "helium":
            rho_gas = RHO_HELIUM
            assumptions.append(
                f"air density = {RHO_AIR} kg/m^3, helium density = {RHO_HELIUM} kg/m^3 (~15 C, sea level)"
            )
        else:
            t_k = a.gas_temp + 273.15
            if t_k <= 288.15:
                die("--gas-temp must be above ambient 15 C for hot-air lift")
            rho_gas = RHO_AIR * (288.15 / t_k)
            assumptions.append(
                f"air density = {RHO_AIR} kg/m^3 (~15 C), hot air at {a.gas_temp:g} C -> {rho_gas:.3f} kg/m^3"
            )

        samples = [
            (sample_uniform(rng, q_lift) + sample_uniform(rng, q_env)) / (RHO_AIR - rho_gas) for _ in range(a.runs)
        ]
        lo, mid, hi = percentiles(samples)
        res = make_result(
            "buoyancy-lift",
            lo,
            mid,
            hi,
            "m^3",
            a.claim,
            assumptions,
            warnings,
            inputs={"lift": q_lift, "envelope_mass": q_env, "gas": gas, "rho_air": RHO_AIR, "rho_gas": rho_gas},
            equations=["V = (m_lift + m_envelope) / (rho_air - rho_gas)"],
        )
    else:
        try:
            q_mass = parse_unc_qty(a.mass, "kg", "mass")
            q_vol = parse_unc_qty(a.volume, "m^3", "volume")
            if q_mass["val"] < 0 or (q_mass["val"] - q_mass["unc"]) < 0:
                raise ValueError("mass must be non-negative")
            if q_vol["val"] <= 0 or (q_vol["val"] - q_vol["unc"]) <= 0:
                raise ValueError("volume must be positive")
            if a.fluid in FLUID_DENSITIES:
                rho_f, f_desc = FLUID_DENSITIES[a.fluid]
            else:
                qf = parse_unc_qty(a.fluid, "kg/m^3", "fluid")
                if qf["val"] <= 0:
                    raise ValueError("fluid density must be positive")
                rho_f, f_desc = qf["val"], f"{qf['val']} kg/m^3 (custom)"
        except ValueError as exc:
            die(str(exc))

        assumptions.append(f"fluid density = {f_desc}")
        dens_s, sub_s, bf_s = [], [], []
        for _ in range(a.runs):
            m = sample_uniform(rng, q_mass)
            v = sample_uniform(rng, q_vol)
            avg_d = m / v
            dens_s.append(avg_d)
            sub_s.append(min(1.0, avg_d / rho_f))
            bf_s.append(rho_f * v * G)
        d_stats = percentiles(dens_s)
        sub_stats = percentiles(sub_s)
        bf_stats = percentiles(bf_s)
        floats = bool(d_stats[1] < rho_f)
        res = make_result(
            "buoyancy",
            sub_stats[0],
            sub_stats[1],
            sub_stats[2],
            "fraction",
            a.claim,
            assumptions,
            warnings,
            inputs={"mass": q_mass, "volume": q_vol, "fluid": a.fluid, "rho_fluid": rho_f},
            equations=["rho_avg = m / V", "submerged = min(1, rho_avg / rho_fluid)", "F_buoy_full = rho_fluid * V * g"],
            extra={
                "avg_density_kg_m3": list(d_stats),
                "floats": floats,
                "buoyant_force_full_n": list(bf_stats),
                "submerged_fraction": list(sub_stats),
            },
        )
    print(json.dumps(res, indent=2) if a.json else "")
    if not a.json:
        print_result(res)


def cmd_units(a):
    if a.mode == "check":
        expr = a.expr
        expect = a.expect
        try:
            q = UREG.parse_expression(expr)
            exp_q = UREG.Quantity(1.0, expect)
            if not q.is_compatible_with(exp_q):
                die(
                    f"Dimension mismatch: expression has dimension {q.dimensionality} ({q.units}), "
                    f"expected {exp_q.dimensionality} ({expect})",
                    code=2,
                )
            converted = q.to(expect)
        except SystemExit:
            raise
        except pint.DimensionalityError as exc:
            die(f"Dimension mismatch: {exc}", code=2)
        except Exception as exc:
            die(f"Invalid unit expression: {exc}", code=2)
        res = make_result(
            "units-check",
            float(converted.magnitude),
            float(converted.magnitude),
            float(converted.magnitude),
            str(converted.units),
            None,
            ["parsed via Pint expression parser (no eval)"],
            [],
            {"expression": expr, "expect": expect},
            [f"{expr} = {converted.magnitude:g} {converted.units}"],
        )
    else:
        expr = a.expr
        to_unit = a.to
        try:
            q = UREG.parse_expression(expr)
            exp_q = UREG.Quantity(1.0, to_unit)
            if not q.is_compatible_with(exp_q):
                die(
                    f"Dimension mismatch: {q.dimensionality} ({q.units}) cannot convert to "
                    f"{exp_q.dimensionality} ({to_unit})",
                    code=2,
                )
            converted = q.to(to_unit)
        except SystemExit:
            raise
        except pint.DimensionalityError as exc:
            die(f"Dimension mismatch: {exc}", code=2)
        except Exception as exc:
            die(f"Invalid unit conversion: {exc}", code=2)
        res = make_result(
            "units-convert",
            float(converted.magnitude),
            float(converted.magnitude),
            float(converted.magnitude),
            str(converted.units),
            None,
            ["parsed via Pint expression parser (no eval)"],
            [],
            {"expression": expr, "to": to_unit},
            [f"{expr} -> {converted.magnitude:g} {converted.units}"],
        )
    print(json.dumps(res, indent=2) if a.json else f"{converted.magnitude:.6g} {converted.units}")


def cmd_check(a):
    limits_path = Path(a.limits)
    if not limits_path.is_file():
        die(f"Limits file not found: {limits_path}")
    data = json.loads(limits_path.read_text(encoding="utf-8"))
    entries = data.get("limits", [])
    if a.list:
        for e in entries:
            print(f"{e['id']:<18} {e['value']} {e['unit']:<8} — {e['quantity']} ({e['source']})")
        return
    if not a.quantity or not a.value:
        die("Provide --quantity and --value (or --list)")
    entry = next((e for e in entries if e["id"] == a.quantity), None)
    if entry is None:
        die(f"Unknown quantity {a.quantity!r}. Available: {', '.join(e['id'] for e in entries)}")
    try:
        q_in = parse_unc_qty(a.value, entry["unit"], "value")
    except ValueError as exc:
        die(str(exc))

    ref_si = float(UREG.Quantity(entry["value"], entry["unit"]).to_base_units().magnitude)
    ratio = q_in["val"] / ref_si if ref_si != 0 else None
    exceeds = abs(q_in["val"]) > abs(ref_si) * 1.05 or (q_in["val"] - q_in["unc"]) > abs(ref_si)
    warnings = []
    if exceeds:
        warnings.append(
            f"value exceeds recorded reference ({entry['value']} {entry['unit']}); "
            "label as 'extraordinary', not impossible"
        )
    res = make_result(
        "physics-check",
        q_in["val"] - q_in["unc"],
        q_in["val"],
        q_in["val"] + q_in["unc"],
        q_in["unit"],
        ref_si,
        [
            "exceeding a recorded limit is 'extraordinary', not impossible",
            f"reference source: {entry['source']} ({entry['date']})",
            f"conditions: {entry['conditions']}",
        ],
        warnings,
        inputs={"quantity": a.quantity, "value": q_in},
        equations=[f"ratio = value / ref = {ratio:.4g}" if ratio is not None else "ratio = n/a"],
        extra={"reference": entry, "ratio": ratio, "extraordinary": bool(exceeds)},
    )
    print(json.dumps(res, indent=2) if a.json else "")
    if not a.json:
        print_result(res)


def main():
    p = argparse.ArgumentParser(description="Physics verification toolkit for claim-detective.")
    s = p.add_subparsers(dest="cmd", required=True)

    pp = s.add_parser("projectile", help="Projectile motion (closed form or adaptive RK4 drag).")
    pp.add_argument("--speed", required=True)
    pp.add_argument("--angle", required=True)
    pp.add_argument("--height", required=True)
    pp.add_argument("--drag", action="store_true")
    pp.add_argument("--mass")
    pp.add_argument("--diameter")
    pp.add_argument("--cd")
    pp.add_argument("--wind")
    pp.add_argument("--solve", choices=("range", "time", "apex", "speed", "angle"), default="range")
    pp.add_argument("--target")
    pp.add_argument("--track")
    pp.add_argument("--scale-ref-px", type=float)
    pp.add_argument("--scale-ref-len", type=float)
    pp.add_argument("--claim", type=float)
    pp.add_argument("--seed", type=int, default=1)
    pp.add_argument("--runs", type=int, default=4000)
    pp.add_argument("--json", action="store_true")

    pc = s.add_parser("collision", help="1D/2D collision solver and energy/restitution auditor.")
    pc.add_argument("--m1", required=True)
    pc.add_argument("--u1", required=True)
    pc.add_argument("--m2", required=True)
    pc.add_argument("--u2", required=True)
    pc.add_argument("--e")
    pc.add_argument("--v1")
    pc.add_argument("--v2")
    pc.add_argument("--2d", dest="is_2d", action="store_true")
    pc.add_argument("--normal")
    pc.add_argument("--duration")
    pc.add_argument("--claim", type=float)
    pc.add_argument("--seed", type=int, default=1)
    pc.add_argument("--runs", type=int, default=4000)
    pc.add_argument("--json", action="store_true")

    pb = s.add_parser("buoyancy", help="Float/sink fraction or gas lift volume.")
    pb.add_argument("--mass")
    pb.add_argument("--volume")
    pb.add_argument("--fluid", default="water")
    pb.add_argument("--lift")
    pb.add_argument("--gas", choices=("helium", "hot-air"), default="helium")
    pb.add_argument("--envelope-mass")
    pb.add_argument("--gas-temp", type=float, default=100.0)
    pb.add_argument("--claim", type=float)
    pb.add_argument("--seed", type=int, default=1)
    pb.add_argument("--runs", type=int, default=4000)
    pb.add_argument("--json", action="store_true")

    # Units supports both `units "100 km/h" --to "m/s"` and `units check "expr" --expect J`
    pu = s.add_parser("units", help="Safe Pint unit conversion and expression checking.")
    pu.add_argument("first", help="Expression to convert, or 'check'.")
    pu.add_argument("second", nargs="?", help="Expression when using 'check'.")
    pu.add_argument("--to")
    pu.add_argument("--expect")
    pu.add_argument("--json", action="store_true")

    pk = s.add_parser("check", help="Compare value against references/limits.json.")
    pk.add_argument("--quantity")
    pk.add_argument("--value")
    pk.add_argument("--limits", default=str(DEFAULT_LIMITS))
    pk.add_argument("--list", action="store_true")
    pk.add_argument("--json", action="store_true")

    a = p.parse_args()
    if a.cmd == "units":
        if a.first == "check":
            if not a.second or not a.expect:
                p.error("usage: physics.py units check <expr> --expect <unit>")
            a.mode, a.expr = "check", a.second
        else:
            if not a.to:
                p.error("usage: physics.py units <expr> --to <unit>")
            a.mode, a.expr = "convert", a.first
        cmd_units(a)
    elif a.cmd == "projectile":
        cmd_projectile(a)
    elif a.cmd == "collision":
        cmd_collision(a)
    elif a.cmd == "buoyancy":
        cmd_buoyancy(a)
    else:
        cmd_check(a)


if __name__ == "__main__":
    main()
