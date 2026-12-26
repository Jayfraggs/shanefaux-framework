#!/usr/bin/env python3
"""Measurement tools for claim-detective. Only `grid` needs Pillow."""
import argparse, math, random

G = 9.80665
pt = lambda s: tuple(float(v) for v in s.split(","))

def plane(ref, rt, rb, t, b, **_):
    return ref * math.dist(t, b) / math.dist(rt, rb)

def depth(ref, rt, rb, t, b, horizon):
    """Single-view height, level camera, flat ground."""
    for base, top in ((rb, rt), (b, t)):
        if base[1] <= horizon or base[1] <= top[1]:
            raise ValueError("bases must be below the horizon and below their tops")
    camera = ref * (rb[1] - horizon) / (rb[1] - rt[1])
    return camera * (b[1] - t[1]) / (b[1] - horizon)

def simulate(fn, a, n=4000):
    rng = random.Random(1)
    j = lambda p: (rng.gauss(p[0], a.err), rng.gauss(p[1], a.err))
    out = []
    for _ in range(n):
        kw = dict(ref=a.ref * (1 + rng.uniform(-a.tol, a.tol)),
                  rt=j(a.ref_top), rb=j(a.ref_base), t=j(a.top), b=j(a.base))
        if a.cmd == "depth":
            kw["horizon"] = rng.gauss(a.horizon, a.horizon_err)
        try:
            out.append(fn(**kw))
        except (ValueError, ZeroDivisionError):
            pass
    if len(out) < n * 0.95:
        raise SystemExit("Unstable geometry: check points and horizon")
    out.sort()
    return tuple(out[int(len(out) * q)] for q in (0.025, 0.5, 0.975))

def report(lo, mid, hi, claim):
    print(f"estimate {mid:.2f}   95% range {lo:.2f} to {hi:.2f} (modeled error only)")
    if claim is not None:
        ok = lo <= claim <= hi
        print(f"claim {claim:g}: " + ("CONSISTENT (not proof)" if ok else "INCONSISTENT"))
        if ok and (hi - lo) > 0.1 * mid:
            print("range is wide: verdict should be CAN'T TELL")

def grid(src, dst, step):
    from PIL import Image, ImageDraw
    im = Image.open(src).convert("RGB")  # pixel coords match this unrotated file
    d = ImageDraw.Draw(im)
    for x in range(0, im.width, step):
        d.line([(x, 0), (x, im.height)], fill=(0, 255, 255)); d.text((x + 2, 2), str(x), fill=(255, 0, 0))
    for y in range(0, im.height, step):
        d.line([(0, y), (im.width, y)], fill=(0, 255, 255)); d.text((2, y + 2), str(y), fill=(255, 0, 0))
    im.save(dst)

def main():
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="cmd", required=True)
    g = s.add_parser("grid"); g.add_argument("src"); g.add_argument("dst"); g.add_argument("--step", type=int, default=100)
    for name in ("plane", "depth"):
        c = s.add_parser(name)
        c.add_argument("--ref", type=float, required=True)
        for f in ("ref-top", "ref-base", "top", "base"):
            c.add_argument("--" + f, type=pt, required=True)
        c.add_argument("--err", type=float, default=3)
        c.add_argument("--tol", type=float, default=0.02)
        c.add_argument("--claim", type=float)
        if name == "depth":
            c.add_argument("--horizon", type=float, required=True)
            c.add_argument("--horizon-err", type=float, default=10)
    f = s.add_parser("fall", help="drop height in metres, ignoring air drag")
    f.add_argument("--frames", type=float, required=True); f.add_argument("--fps", type=float, required=True)
    f.add_argument("--claim", type=float)
    a = p.parse_args()
    if a.cmd == "grid":
        grid(a.src, a.dst, a.step)
    elif a.cmd == "fall":
        h = lambda n: 0.5 * G * (max(n, 0) / a.fps) ** 2
        print("assumes real-time footage, starts at rest, no drag")
        report(h(a.frames - 1), h(a.frames), h(a.frames + 1), a.claim)
    else:
        report(*simulate(plane if a.cmd == "plane" else depth, a), a.claim)

if __name__ == "__main__":
    main()
