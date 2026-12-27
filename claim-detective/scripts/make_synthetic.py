#!/usr/bin/env python3
"""Generate synthetic pinhole-projection benchmark cases for claim-detective."""

import argparse
import json
import random
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = BASE_DIR / "bench" / "cases"

F = 1000.0
CX = 500.0
CAM_H = 1.5
HORIZON = 400.0


def project(x, y, z):
    """Pinhole projection onto image plane (pixels)."""
    return [CX + F * x / z, HORIZON + F * (CAM_H - y) / z]


def add_noise(pt, rng, sigma):
    if sigma <= 0:
        return [round(pt[0], 4), round(pt[1], 4)]
    return [round(rng.gauss(pt[0], sigma), 4), round(rng.gauss(pt[1], sigma), 4)]


def make_case(
    case_id,
    rng,
    *,
    noise,
    ref_h,
    ref_x,
    ref_z,
    tgt_h,
    tgt_x,
    tgt_z,
    horizon_offset,
    claim,
    expected_verdict,
    extra_tags,
    err,
    tol,
    horizon_err,
):
    rt = add_noise(project(ref_x, ref_h, ref_z), rng, noise)
    rb = add_noise(project(ref_x, 0.0, ref_z), rng, noise)
    t = add_noise(project(tgt_x, tgt_h, tgt_z), rng, noise)
    b = add_noise(project(tgt_x, 0.0, tgt_z), rng, noise)
    tags = ["synthetic", "depth", *extra_tags]
    return {
        "id": case_id,
        "method": "depth",
        "args": {
            "ref": round(ref_h, 4),
            "ref_top": rt,
            "ref_base": rb,
            "top": t,
            "base": b,
            "horizon": round(HORIZON + horizon_offset, 4),
            "err": err,
            "tol": tol,
            "horizon_err": horizon_err,
        },
        "truth": round(tgt_h, 4),
        "claim": round(claim, 4) if claim is not None else None,
        "expected_verdict": expected_verdict,
        "unit": "m",
        "tags": tags,
        "source": f"synthetic pinhole f={F:g} cx={CX:g} cam_h={CAM_H:g}m horizon={HORIZON:g}",
    }


def generate_cases(seed=1, n=40, noise=3.0, include_adversarial=True):
    if n <= 0:
        raise ValueError("--n must be positive")
    if noise < 0:
        raise ValueError("--noise must be >= 0")

    rng = random.Random(seed)
    cases = []

    n_cant_tell = max(1, round(n * 0.2)) if n >= 5 else 0
    n_normal = n - n_cant_tell

    for i in range(n_normal):
        ref_h = rng.uniform(1.8, 2.2)
        ref_z = rng.uniform(2.0, 4.5)
        ref_x = rng.uniform(-1.5, -0.4)
        tgt_h = rng.uniform(0.9, 2.2)
        tgt_z = rng.uniform(2.0, 7.0)
        tgt_x = rng.uniform(0.3, 1.8)
        if i % 2 == 0:
            claim = tgt_h
            expected = "TRUE"
        else:
            direction = 1.0 if (i // 2) % 2 == 0 else -1.0
            claim = tgt_h * (1.0 + 0.35 * direction)
            expected = "FALSE"
        noise_tag = "noise-free" if noise == 0 else "noisy"
        cases.append(
            make_case(
                f"syn-depth-{i + 1:02d}",
                rng,
                noise=noise,
                ref_h=ref_h,
                ref_x=ref_x,
                ref_z=ref_z,
                tgt_h=tgt_h,
                tgt_x=tgt_x,
                tgt_z=tgt_z,
                horizon_offset=0.0,
                claim=claim,
                expected_verdict=expected,
                extra_tags=[noise_tag, "level"],
                err=max(noise, 0.0),
                tol=0.0 if noise == 0 else 0.01,
                horizon_err=0.0 if noise == 0 else 5.0,
            )
        )

    for i in range(n_cant_tell):
        # Distant, shorter targets naturally produce >10% uncertainty under 3px + horizon error.
        ref_h = rng.uniform(1.8, 2.0)
        ref_z = rng.uniform(4.5, 6.0)
        ref_x = rng.uniform(-1.5, -0.5)
        tgt_h = rng.uniform(0.5, 0.75)
        tgt_z = rng.uniform(8.5, 10.0)
        tgt_x = rng.uniform(0.4, 1.6)
        noise_tag = "noise-free" if noise == 0 else "noisy"
        cases.append(
            make_case(
                f"syn-cant-tell-{i + 1:02d}",
                rng,
                noise=noise,
                ref_h=ref_h,
                ref_x=ref_x,
                ref_z=ref_z,
                tgt_h=tgt_h,
                tgt_x=tgt_x,
                tgt_z=tgt_z,
                horizon_offset=0.0,
                claim=tgt_h,
                expected_verdict="TRUE" if noise == 0 else "CANT_TELL",
                extra_tags=[noise_tag, "level", *([] if noise == 0 else ["cant-tell"])],
                err=0.0 if noise == 0 else max(noise, 3.0),
                tol=0.0 if noise == 0 else 0.02,
                horizon_err=0.0 if noise == 0 else 15.0,
            )
        )

    if include_adversarial:
        n_bad = max(2, round(n * 0.2)) if n >= 5 else 2
        for i in range(n_bad):
            ref_h = 2.0
            ref_z = rng.uniform(2.5, 4.0)
            ref_x = rng.uniform(-1.2, -0.4)
            tgt_h = rng.uniform(0.8, 2.2)
            tgt_z = rng.uniform(6.0, 10.0)
            tgt_x = rng.uniform(0.4, 1.6)
            offset = 40.0 if i % 2 == 0 else -40.0
            cases.append(
                make_case(
                    f"syn-bad-horizon-{i + 1:02d}",
                    rng,
                    noise=noise,
                    ref_h=ref_h,
                    ref_x=ref_x,
                    ref_z=ref_z,
                    tgt_h=tgt_h,
                    tgt_x=tgt_x,
                    tgt_z=tgt_z,
                    horizon_offset=offset,
                    claim=tgt_h,
                    expected_verdict="TRUE",
                    extra_tags=["bad-horizon"],
                    err=max(noise, 0.0),
                    tol=0.0 if noise == 0 else 0.01,
                    horizon_err=0.0 if noise == 0 else 5.0,
                )
            )

    return cases


def main():
    p = argparse.ArgumentParser(description="Generate synthetic pinhole-projection benchmark cases.")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--n", type=int, default=40, help="Number of nominal (correct-horizon) cases.")
    p.add_argument("--noise", type=float, default=3.0, help="Gaussian click noise sigma in pixels.")
    p.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    p.add_argument("--no-adversarial", action="store_true")
    p.add_argument("--json", action="store_true", help="Print generation summary as JSON.")
    a = p.parse_args()

    try:
        cases = generate_cases(
            seed=a.seed,
            n=a.n,
            noise=a.noise,
            include_adversarial=not a.no_adversarial,
        )
    except ValueError as exc:
        p.error(str(exc))

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for case in cases:
        (out_dir / f"{case['id']}.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")

    summary = {
        "schema": 1,
        "seed": a.seed,
        "n_nominal": a.n,
        "noise_px": a.noise,
        "total_written": len(cases),
        "out_dir": str(out_dir),
    }
    if a.json:
        print(json.dumps(summary))
    else:
        print(f"Wrote {len(cases)} synthetic cases to {out_dir} (seed={a.seed}, noise={a.noise} px)")


if __name__ == "__main__":
    main()
