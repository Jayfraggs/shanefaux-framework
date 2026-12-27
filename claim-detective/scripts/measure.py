#!/usr/bin/env python3
"""Measurement tools for claim-detective. Only `grid` needs Pillow."""

import argparse, json, math, random, sys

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
