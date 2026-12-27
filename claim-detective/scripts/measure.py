#!/usr/bin/env python3
"""Measurement tools for claim-detective. Only `grid` needs Pillow."""

import argparse, json, math, random, sys
from pathlib import Path

G = 9.80665


def pt(s):
    parts = s.split(",")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"expected x,y pair, got {s!r}")
    try:
        x, y = float(parts[0]), float(parts[1])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid coordinates {s!r}") from exc
    if not (math.isfinite(x) and math.isfinite(y)):
        raise argparse.ArgumentTypeError(f"non-finite coordinates {s!r}")
    return (x, y)


def plane(ref, rt, rb, t, b, **_):
    ref_px = math.dist(rt, rb)
    if ref_px == 0:
        raise ValueError("reference top and base must be distinct points")
    return ref * math.dist(t, b) / ref_px


def depth(ref, rt, rb, t, b, horizon):
    """Single-view height, level camera, flat ground."""
    for base, top in ((rb, rt), (b, t)):
        if base[1] <= horizon or base[1] <= top[1]:
            raise ValueError("bases must be below the horizon and below their tops")
    camera = ref * (rb[1] - horizon) / (rb[1] - rt[1])
    return camera * (b[1] - t[1]) / (b[1] - horizon)


def _tilted_scale(b, t, horizon_l, vertical_vp):
    """Compute signed height/camera-height scale ratio s(b, t) from horizon line l and vertical VP v.

    Uses the exact projective cross-ratio (b, t; h, v) where h = (b x t) x l is the horizon
    intersection along the vertical line. Works for both finite v and v at infinity.
    """
    bx, by = float(b[0]), float(b[1])
    tx, ty = float(t[0]), float(t[1])
    dx, dy = tx - bx, ty - by
    d_bt = math.hypot(dx, dy)
    if d_bt < 1e-9:
        raise ValueError("top and base points must be distinct")
    ux, uy = dx / d_bt, dy / d_bt

    # Line through b and t: (b x t)
    lb = (by - ty, tx - bx, bx * ty - by * tx)
    la, lb_c, lc = float(horizon_l[0]), float(horizon_l[1]), float(horizon_l[2])
    # Intersection h = lb x l
    hx = lb[1] * lc - lb[2] * lb_c
    hy = lb[2] * la - lb[0] * lc
    hw = lb[0] * lb_c - lb[1] * la
    if abs(hw) < 1e-12:
        raise ValueError("object line is parallel to the horizon line")
    hx /= hw
    hy /= hw

    d_bh = (hx - bx) * ux + (hy - by) * uy
    if abs(d_bh) < 1e-9:
        raise ValueError("base lies on the horizon line")

    vx, vy, vw = float(vertical_vp[0]), float(vertical_vp[1]), float(vertical_vp[2])
    if abs(vw) > 1e-8:
        vpx, vpy = vx / vw, vy / vw
        # Project v onto the vertical line through b, t
        d_hv = (vpx - hx) * ux + (vpy - hy) * uy
        d_tv = (vpx - tx) * ux + (vpy - ty) * uy
        if abs(d_tv) < 1e-9:
            raise ValueError("top lies at the vertical vanishing point")
        s = (d_bt * d_hv) / (d_bh * d_tv)
    else:
        s = d_bt / d_bh

    if not math.isfinite(s) or s <= 0:
        raise ValueError("negative or non-finite height ratio (check base/top order, horizon, and vertical VP)")
    return s


def tilted(ref, rt, rb, t, b, horizon_l, vertical_vp):
    """Single-view height for a tilted/rolled camera given horizon line l and vertical VP v.

    Assumes both bases lie on the same flat ground plane and both objects are upright.
    """
    s_ref = _tilted_scale(rb, rt, horizon_l, vertical_vp)
    s_tgt = _tilted_scale(b, t, horizon_l, vertical_vp)
    h = ref * s_tgt / s_ref
    if not math.isfinite(h) or h <= 0:
        raise ValueError("computed height must be positive")
    return h


def has_unconfirmed_points(point_sources):
    if not point_sources:
        return False
    if isinstance(point_sources, dict):
        vals = point_sources.values()
    else:
        vals = point_sources
    return any(str(v).strip().lower() == "auto" for v in vals if v is not None)


def load_point_sources(points_json=None, point_sources_arg=None):
    sources = {}
    if points_json:
        try:
            with open(points_json, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Invalid --points-json file: {exc}", file=sys.stderr)
            raise SystemExit(2)
        if not isinstance(data, dict):
            print("Invalid --points-json: expected object", file=sys.stderr)
            raise SystemExit(2)
        pts = data.get("points")
        if isinstance(pts, dict):
            for k, v in pts.items():
                if isinstance(v, dict) and "source" in v:
                    sources[k] = str(v["source"])
        if data.get("point_sources") and isinstance(data["point_sources"], dict):
            for k, v in data["point_sources"].items():
                sources[k] = str(v)
    if point_sources_arg:
        for item in point_sources_arg.split(","):
            item = item.strip()
            if not item:
                continue
            if "=" in item:
                k, v = item.split("=", 1)
                sources[k.strip()] = v.strip()
            else:
                sources[f"p{len(sources)}"] = item
    return sources


def verdict(low, mid, high, claim, point_sources=None):
    if has_unconfirmed_points(point_sources):
        return "CANT_TELL"
    if claim is None:
        return None
    if not (low <= claim <= high):
        return "FALSE"
    if (high - low) <= 0.1 * mid:
        return "TRUE"
    return "CANT_TELL"


def simulate(fn, a, n=4000):
    rng = random.Random(1)
    j = lambda p: (rng.gauss(p[0], a.err), rng.gauss(p[1], a.err))
    out = []
    for _ in range(n):
        kw = dict(
            ref=a.ref * (1 + rng.uniform(-a.tol, a.tol)), rt=j(a.ref_top), rb=j(a.ref_base), t=j(a.top), b=j(a.base)
        )
        if a.cmd == "depth":
            kw["horizon"] = rng.gauss(a.horizon, a.horizon_err)
        try:
            val = fn(**kw)
            if math.isfinite(val):
                out.append(val)
        except (ValueError, ZeroDivisionError):
            pass
    if len(out) < n * 0.95:
        print("Unstable geometry: check points and horizon", file=sys.stderr)
        raise SystemExit(2)
    out.sort()
    return tuple(out[int(len(out) * q)] for q in (0.025, 0.5, 0.975))


def simulate_with_intervals(fn, a, n=4000):
    rng = random.Random(1)

    def j(p):
        return (rng.gauss(p[0], a.err), rng.gauss(p[1], a.err))

    out = []
    for _ in range(n):
        kw = dict(
            ref=a.ref * (1 + rng.uniform(-a.tol, a.tol)),
            rt=j(a.ref_top),
            rb=j(a.ref_base),
            t=j(a.top),
            b=j(a.base),
        )
        if a.cmd == "depth":
            kw["horizon"] = rng.gauss(a.horizon, a.horizon_err)
        try:
            val = fn(**kw)
            if math.isfinite(val):
                out.append(val)
        except (ValueError, ZeroDivisionError):
            pass
    if len(out) < n * 0.95:
        print("Unstable geometry: check points and horizon", file=sys.stderr)
        raise SystemExit(2)
    out.sort()

    def q(p):
        return out[min(len(out) - 1, int(len(out) * p))]

    intervals = {
        "50": [float(q(0.25)), float(q(0.75))],
        "80": [float(q(0.10)), float(q(0.90))],
        "95": [float(q(0.025)), float(q(0.975))],
    }
    return (q(0.025), q(0.5), q(0.975)), intervals


def build_result(
    method, lo, mid, hi, unit, claim, assumptions, warnings=None, points=None, extra=None, point_sources=None
):
    warn = list(warnings or [])
    if mid != 0 and (hi - lo) > 0.1 * mid:
        warn.append("range is wide (>10% of estimate)")
    if has_unconfirmed_points(point_sources):
        warn.append("unconfirmed points")
    res = {
        "schema": 1,
        "method": method,
        "estimate": float(mid),
        "low": float(lo),
        "high": float(hi),
        "unit": unit,
        "claim": claim,
        "verdict": verdict(lo, mid, hi, claim, point_sources=point_sources),
        "assumptions": list(assumptions),
        "warnings": warn,
    }
    if points is not None:
        res["points"] = points
    if point_sources:
        res["point_sources"] = dict(point_sources)
    if extra:
        res.update(extra)
    return res


def report(lo, mid, hi, claim, point_sources=None):
    print(f"estimate {mid:.2f}   95% range {lo:.2f} to {hi:.2f} (modeled error only)")
    if has_unconfirmed_points(point_sources):
        print("warning: unconfirmed points")
        print("verdict: CAN'T TELL (unconfirmed points)")
        return
    if claim is not None:
        ok = lo <= claim <= hi
        print(f"claim {claim:g}: " + ("CONSISTENT (not proof)" if ok else "INCONSISTENT"))
        if ok and (hi - lo) > 0.1 * mid:
            print("range is wide: verdict should be CAN'T TELL")


def grid(src, dst, step):
    from PIL import Image, ImageDraw, UnidentifiedImageError

    try:
        im = Image.open(src).convert("RGB")  # pixel coords match this unrotated file
    except (OSError, UnidentifiedImageError) as exc:
        print(f"Cannot open image {src!r}: {exc}", file=sys.stderr)
        raise SystemExit(2)
    d = ImageDraw.Draw(im)
    for x in range(0, im.width, step):
        d.line([(x, 0), (x, im.height)], fill=(0, 255, 255))
        d.text((x + 2, 2), str(x), fill=(255, 0, 0))
    for y in range(0, im.height, step):
        d.line([(0, y), (im.width, y)], fill=(0, 255, 255))
        d.text((2, y + 2), str(y), fill=(255, 0, 0))
    try:
        im.save(dst)
    except (OSError, ValueError) as exc:
        print(f"Cannot save grid {dst!r}: {exc}", file=sys.stderr)
        raise SystemExit(2)


def main():
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="cmd", required=True)
    g = s.add_parser("grid")
    g.add_argument("src")
    g.add_argument("dst")
    g.add_argument("--step", type=int, default=100)
    for name in ("plane", "depth"):
        c = s.add_parser(name)
        c.add_argument("--ref", type=float, required=True)
        for f in ("ref-top", "ref-base", "top", "base"):
            c.add_argument("--" + f, type=pt, required=True)
        c.add_argument("--err", type=float, default=3)
        c.add_argument("--tol", type=float, default=0.02)
        c.add_argument("--claim", type=float)
        c.add_argument("--unit", default="unit")
        c.add_argument("--points-json", help="Optional detect.py proposal/confirmed JSON to enforce confirmation gate.")
        c.add_argument("--point-sources", help="Optional comma-separated point sources (e.g. top=auto,base=confirmed).")
        c.add_argument("--json", action="store_true")
        if name == "depth":
            c.add_argument("--horizon", type=float, required=True)
            c.add_argument("--horizon-err", type=float, default=10)
    f = s.add_parser("fall", help="drop height in metres, ignoring air drag")
    f.add_argument("--frames", type=float, required=True)
    f.add_argument("--fps", type=float, required=True)
    f.add_argument("--claim", type=float)
    f.add_argument("--unit", default="m")
    f.add_argument("--points-json", help="Optional detect.py proposal/confirmed JSON to enforce confirmation gate.")
    f.add_argument("--point-sources", help="Optional comma-separated point sources.")
    f.add_argument("--json", action="store_true")

    tl = s.add_parser("tilted", help="height for a tilted/rolled camera using horizon line and vertical VP")
    tl.add_argument("--ref", type=float, required=True)
    for fn in ("ref-top", "ref-base", "top", "base"):
        tl.add_argument("--" + fn, type=pt, required=True)
    tl.add_argument("--horizon-line", help="Homogeneous horizon line 'a,b,c'.")
    tl.add_argument("--vertical-vp", help="Homogeneous vertical vanishing point 'vx,vy,vw'.")
    tl.add_argument(
        "--x-lines", nargs="+", help="Optional 2+ horizontal x-lines 'x1,y1,x2,y2' (refits camera per MC run)."
    )
    tl.add_argument(
        "--y-lines", nargs="+", help="Optional 2+ horizontal y-lines 'x1,y1,x2,y2' (refits camera per MC run)."
    )
    tl.add_argument("--vertical-lines", nargs="+", help="Optional 2+ vertical lines 'x1,y1,x2,y2'.")
    tl.add_argument("--camera-json", help="Optional JSON output from `camera.py solve --json`.")
    tl.add_argument("--image", help="Optional image path for width/height when fitting lines.")
    tl.add_argument("--width", type=float, help="Image width override when fitting lines.")
    tl.add_argument("--height", type=float, help="Image height override when fitting lines.")
    tl.add_argument("--err", type=float, default=3.0)
    tl.add_argument("--tol", type=float, default=0.02)
    tl.add_argument("--runs", type=int, default=400)
    tl.add_argument("--seed", type=int, default=1)
    tl.add_argument("--claim", type=float)
    tl.add_argument("--unit", default="unit")
    tl.add_argument("--exif-focal-px", type=float, help="Optional EXIF focal length in pixels for cross-check.")
    tl.add_argument("--points-json", help="Optional detect.py proposal/confirmed JSON to enforce confirmation gate.")
    tl.add_argument("--point-sources", help="Optional comma-separated point sources.")
    tl.add_argument("--json", action="store_true")

    a = p.parse_args()
    if a.cmd == "grid":
        if a.step <= 0:
            p.error("--step must be positive")
        grid(a.src, a.dst, a.step)
    elif a.cmd == "fall":
        if a.fps <= 0 or a.frames < 0:
            p.error("--fps must be > 0 and --frames must be >= 0")
        sources = load_point_sources(a.points_json, a.point_sources)
        h = lambda n: 0.5 * G * (max(n, 0) / a.fps) ** 2
        lo, mid, hi = h(a.frames - 1), h(a.frames), h(a.frames + 1)
        if a.json:
            res = build_result(
                "fall",
                lo,
                mid,
                hi,
                a.unit,
                a.claim,
                assumptions=["real-time footage", "starts at rest", "no air drag"],
                point_sources=sources,
            )
            print(json.dumps(res))
        else:
            print("assumes real-time footage, starts at rest, no drag")
            report(lo, mid, hi, a.claim, point_sources=sources)
    elif a.cmd == "tilted":
        if a.ref <= 0 or a.err < 0 or a.tol < 0 or a.runs <= 0:
            p.error("--ref and --runs must be > 0, and --err and --tol must be >= 0")
        sources = load_point_sources(a.points_json, a.point_sources)
        extra_warnings = []
        extra = {"ref": float(a.ref)}
        x_lines = y_lines = v_lines = None
        cam_w = cam_h = None
        horizon_l = vertical_vp = None

        if a.camera_json:
            try:
                with open(a.camera_json, "r", encoding="utf-8") as fh:
                    cam_data = json.load(fh)
            except (OSError, json.JSONDecodeError) as exc:
                print(f"Invalid --camera-json: {exc}", file=sys.stderr)
                raise SystemExit(2)
            horizon_l = tuple(float(v) for v in cam_data["horizon_line"])
            vertical_vp = tuple(float(v) for v in cam_data["vertical_vp"])
            if cam_data.get("x_lines") and cam_data.get("y_lines") and cam_data.get("image_size"):
                x_lines = [(tuple(p1), tuple(p2)) for p1, p2 in cam_data["x_lines"]]
                y_lines = [(tuple(p1), tuple(p2)) for p1, p2 in cam_data["y_lines"]]
                v_lines = [(tuple(p1), tuple(p2)) for p1, p2 in cam_data.get("vertical_lines", [])] or None
                cam_w, cam_h = float(cam_data["image_size"][0]), float(cam_data["image_size"][1])
            extra["focal_px"] = cam_data.get("focal_px")
            extra["horizon_line"] = list(horizon_l)
            extra["vertical_vp"] = list(vertical_vp)
            extra["x_lines"] = cam_data.get("x_lines", [])
            extra["y_lines"] = cam_data.get("y_lines", [])
            extra_warnings.extend(cam_data.get("warnings", []))
        elif a.x_lines and a.y_lines:
            import camera as cam_mod

            try:
                if a.image:
                    cam_w, cam_h = cam_mod._read_image_size(Path(a.image))
                elif a.width is not None and a.height is not None:
                    cam_w, cam_h = float(a.width), float(a.height)
                else:
                    raise ValueError("Provide --image or both --width and --height with --x-lines/--y-lines")
                x_lines = cam_mod.parse_lines_args(a.x_lines)
                y_lines = cam_mod.parse_lines_args(a.y_lines)
                v_lines = cam_mod.parse_lines_args(a.vertical_lines) if a.vertical_lines else None
                cam_data = cam_mod.solve_camera(x_lines, y_lines, cam_w, cam_h, vertical_lines=v_lines)
            except (ValueError, json.JSONDecodeError) as exc:
                print(f"Camera fit failed: {exc}", file=sys.stderr)
                raise SystemExit(2)
            horizon_l = tuple(cam_data["horizon_line"])
            vertical_vp = tuple(cam_data["vertical_vp"])
            extra["focal_px"] = cam_data["focal_px"]
            extra["horizon_line"] = list(horizon_l)
            extra["vertical_vp"] = list(vertical_vp)
            extra["x_lines"] = cam_data["x_lines"]
            extra["y_lines"] = cam_data["y_lines"]
            extra_warnings.extend(cam_data.get("warnings", []))
        elif a.horizon_line and a.vertical_vp:
            try:
                horizon_l = tuple(float(v) for v in a.horizon_line.split(","))
                vertical_vp = tuple(float(v) for v in a.vertical_vp.split(","))
                if len(horizon_l) != 3 or len(vertical_vp) != 3:
                    raise ValueError("Expected 3 comma-separated floats")
            except ValueError as exc:
                print(f"Invalid --horizon-line/--vertical-vp: {exc}", file=sys.stderr)
                raise SystemExit(2)
            extra["horizon_line"] = list(horizon_l)
            extra["vertical_vp"] = list(vertical_vp)
        else:
            p.error("tilted requires --camera-json, (--x-lines and --y-lines), or (--horizon-line and --vertical-vp)")

        # Cross-check focal length with EXIF when provided (12c)
        if a.exif_focal_px and extra.get("focal_px"):
            diff_frac = abs(float(extra["focal_px"]) - a.exif_focal_px) / a.exif_focal_px
            if diff_frac > 0.20:
                extra_warnings.append(
                    f"fitted focal length ({extra['focal_px']:.0f} px) disagrees with EXIF ({a.exif_focal_px:.0f} px) by {diff_frac * 100:.1f}%"
                )

        # Deterministic point estimate when err == 0 and tol == 0
        if a.err == 0 and a.tol == 0:
            try:
                val = tilted(a.ref, a.ref_top, a.ref_base, a.top, a.base, horizon_l, vertical_vp)
            except (ValueError, ZeroDivisionError) as exc:
                print(f"Unstable geometry: {exc}", file=sys.stderr)
                raise SystemExit(2)
            lo = mid = hi = val
            intervals = {"50": [val, val], "80": [val, val], "95": [val, val]}
        else:
            rng = random.Random(a.seed)
            out = []
            cam_mod = None
            if x_lines is not None and y_lines is not None:
                import camera as cam_mod

            def jit(pt_):
                return (rng.gauss(pt_[0], a.err), rng.gauss(pt_[1], a.err))

            for _ in range(a.runs):
                try:
                    if cam_mod is not None and x_lines is not None and y_lines is not None:
                        xl_j = [(jit(p1), jit(p2)) for p1, p2 in x_lines]
                        yl_j = [(jit(p1), jit(p2)) for p1, p2 in y_lines]
                        vl_j = [(jit(p1), jit(p2)) for p1, p2 in v_lines] if v_lines else None
                        cs = cam_mod.solve_camera(
                            xl_j, yl_j, cam_w, cam_h, vertical_lines=vl_j, residual_thresh_px=25.0
                        )
                        hl_j = tuple(cs["horizon_line"])
                        vp_j = tuple(cs["vertical_vp"])
                    else:
                        hl_j = horizon_l
                        vp_j = vertical_vp
                    val = tilted(
                        a.ref * (1.0 + rng.uniform(-a.tol, a.tol)),
                        jit(a.ref_top),
                        jit(a.ref_base),
                        jit(a.top),
                        jit(a.base),
                        hl_j,
                        vp_j,
                    )
                    if math.isfinite(val):
                        out.append(val)
                except (ValueError, ZeroDivisionError):
                    pass
            if len(out) < a.runs * 0.95:
                print(
                    f"Unstable geometry: only {len(out)}/{a.runs} Monte Carlo fits succeeded (>5% failed)",
                    file=sys.stderr,
                )
                raise SystemExit(2)
            out.sort()

            def q(prob):
                return out[min(len(out) - 1, int(len(out) * prob))]

            lo, mid, hi = q(0.025), q(0.5), q(0.975)
            intervals = {
                "50": [float(q(0.25)), float(q(0.75))],
                "80": [float(q(0.10)), float(q(0.90))],
                "95": [float(q(0.025)), float(q(0.975))],
            }

        extra["intervals"] = intervals
        assumptions = [
            "both bases on the same flat ground",
            "both objects upright",
            "reference size within tolerance",
        ]
        points = {
            "ref_top": list(a.ref_top),
            "ref_base": list(a.ref_base),
            "top": list(a.top),
            "base": list(a.base),
        }
        if a.json:
            res = build_result(
                "tilted",
                lo,
                mid,
                hi,
                a.unit,
                a.claim,
                assumptions,
                warnings=extra_warnings,
                points=points,
                extra=extra,
                point_sources=sources,
            )
            print(json.dumps(res))
        else:
            report(lo, mid, hi, a.claim, point_sources=sources)
            for wmsg in extra_warnings:
                print(f"warning: {wmsg}")
    else:
        if a.ref <= 0 or a.err < 0 or a.tol < 0:
            p.error("--ref must be > 0, and --err and --tol must be >= 0")
        if a.cmd == "depth" and a.horizon_err < 0:
            p.error("--horizon-err must be >= 0")
        sources = load_point_sources(a.points_json, a.point_sources)
        if a.json:
            (lo, mid, hi), intervals = simulate_with_intervals(plane if a.cmd == "plane" else depth, a)
            assumptions = (
                ["same distance", "reference size within tolerance"]
                if a.cmd == "plane"
                else ["level camera", "flat ground", "accurate horizon line", "reference size within tolerance"]
            )
            points = {
                "ref_top": list(a.ref_top),
                "ref_base": list(a.ref_base),
                "top": list(a.top),
                "base": list(a.base),
            }
            extra = {"ref": float(a.ref), "intervals": intervals}
            if a.cmd == "depth":
                extra["horizon"] = float(a.horizon)
            res = build_result(
                a.cmd,
                lo,
                mid,
                hi,
                a.unit,
                a.claim,
                assumptions,
                points=points,
                extra=extra,
                point_sources=sources,
            )
            print(json.dumps(res))
        else:
            lo, mid, hi = simulate(plane if a.cmd == "plane" else depth, a)
            report(lo, mid, hi, a.claim, point_sources=sources)


if __name__ == "__main__":
    main()
