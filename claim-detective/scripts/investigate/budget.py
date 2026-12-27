#!/usr/bin/env python3
"""Error budget engine for claim-detective (Pack 8.1a).

Turns a measured 'as seen' interval into a corrected estimate with a waterfall table.
Uses 4000 seeded Monte Carlo draws, shared random draws per `group`, and rejects
double-counted terms already declared in `includes[]`.
"""

import argparse
import json
import random
import sys
from pathlib import Path

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.common import read_json, write_json  # noqa: E402
from measure import verdict as compute_verdict  # noqa: E402

VALID_OPS = {"add", "subtract", "scale"}
VALID_EVIDENCE = {"seen", "inferred", "unknown"}


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def sample_observed(observed, rng, n):
    if observed.get("samples"):
        raw = [float(x) for x in observed["samples"]]
        return [rng.choice(raw) for _ in range(n)]
    lo = float(observed["low"])
    mid = float(observed["mid"])
    hi = float(observed["high"])
    if not (lo <= mid <= hi):
        raise ValueError(f"observed must satisfy low <= mid <= high, got {lo}, {mid}, {hi}")
    if lo == mid == hi:
        return [mid] * n
    sig_lo = (mid - lo) / 1.96
    sig_hi = (hi - mid) / 1.96
    out = []
    for _ in range(n):
        z = rng.gauss(0.0, 1.0)
        out.append(mid + z * (sig_hi if z >= 0 else sig_lo))
    return out


def validate_terms(terms, includes):
    inc_set = {str(x).strip().lower() for x in (includes or [])}
    seen_ids = set()
    for t in terms:
        tid = str(t["id"])
        if tid.lower() in seen_ids:
            raise ValueError(f"duplicate term id: {tid!r}")
        seen_ids.add(tid.lower())
        if tid.lower() in inc_set:
            raise ValueError(f"double-counted term: {tid!r} is already included in measurement (includes[])")
        grp = t.get("group")
        if grp and str(grp).lower() in inc_set:
            raise ValueError(f"double-counted term group: {grp!r} (term {tid!r}) is already included in measurement")
        op = t.get("op")
        if op not in VALID_OPS:
            raise ValueError(f"term {tid!r}: invalid op {op!r} (expected one of {sorted(VALID_OPS)})")
        ev = t.get("evidence", "unknown")
        if ev not in VALID_EVIDENCE:
            raise ValueError(f"term {tid!r}: invalid evidence {ev!r} (expected one of {sorted(VALID_EVIDENCE)})")
        t_lo, t_hi = float(t["low"]), float(t["high"])
        if t_lo > t_hi:
            raise ValueError(f"term {tid!r}: low ({t_lo}) > high ({t_hi})")
        if op == "scale" and t_lo <= 0:
            raise ValueError(f"term {tid!r}: scale factor must be > 0")


def apply_term(val, term, u):
    t_lo, t_hi = float(term["low"]), float(term["high"])
    draw = t_lo + u * (t_hi - t_lo)
    op = term["op"]
    if op == "add":
        return val + draw
    if op == "subtract":
        return val - draw
    return val * draw


def percentiles(arr):
    s = np.sort(np.asarray(arr, dtype=np.float64))
    return (
        float(np.percentile(s, 2.5)),
        float(np.percentile(s, 50.0)),
        float(np.percentile(s, 97.5)),
    )


def run_budget(spec, n=4000, seed=1):
    observed = spec["observed"]
    quantity = spec.get("quantity", "corrected_value")
    unit = observed.get("unit", "cm")
    includes = spec.get("includes") or []
    terms = spec.get("terms") or []
    claim = spec.get("claim")
    force_cant_tell = bool(spec.get("force_cant_tell", False))

    validate_terms(terms, includes)

    rng = random.Random(seed)
    obs_samples = sample_observed(observed, rng, n)
    obs_lo, obs_mid, obs_hi = percentiles(obs_samples)

    # Generate shared uniform [0, 1] draws per group (or per term if ungrouped).
    group_draws = {}
    for t in terms:
        key = f"group:{t['group']}" if t.get("group") else f"term:{t['id']}"
        if key not in group_draws:
            group_draws[key] = [rng.random() for _ in range(n)]

    # Apply terms sequentially while tracking waterfall step shifts and widths.
    curr = list(obs_samples)
    prev_lo, prev_mid, prev_hi = obs_lo, obs_mid, obs_hi
    waterfall = []
    warnings = list(spec.get("warnings") or [])

    for t in terms:
        key = f"group:{t['group']}" if t.get("group") else f"term:{t['id']}"
        us = group_draws[key]
        nxt = [apply_term(v, t, u) for v, u in zip(curr, us)]
        n_lo, n_mid, n_hi = percentiles(nxt)
        waterfall.append(
            {
                "id": t["id"],
                "op": t["op"],
                "low": float(t["low"]),
                "high": float(t["high"]),
                "group": t.get("group"),
                "evidence": t.get("evidence", "unknown"),
                "source": t.get("source", "assumption"),
                "basis": t.get("basis", ""),
                "typical_shift": n_mid - prev_mid,
                "width_added": (n_hi - n_lo) - (prev_hi - prev_lo),
                "after_low": n_lo,
                "after_mid": n_mid,
                "after_high": n_hi,
            }
        )
        curr = nxt
        prev_lo, prev_mid, prev_hi = n_lo, n_mid, n_hi

    corr_lo, corr_mid, corr_hi = prev_lo, prev_mid, prev_hi
    point_sources = spec.get("point_sources")
    verd = (
        "CANT_TELL"
        if force_cant_tell
        else compute_verdict(corr_lo, corr_mid, corr_hi, claim, point_sources=point_sources)
    )
    if force_cant_tell and "cannot determine height" not in " ".join(warnings).lower():
        warnings.append("forced CANT_TELL by missing required visibility")

    assumptions = list(
        spec.get("assumptions")
        or [
            "correction ranges are starting assumptions unless cited otherwise",
            "terms in the same group share one random draw to avoid double counting",
        ]
    )
    for t in terms:
        if t.get("source", "assumption") == "assumption":
            assumptions.append(f"{t['id']}: {t['low']}..{t['high']} ({t['op']}, source=assumption)")

    return {
        "schema": 1,
        "method": "error-budget",
        "quantity": quantity,
        "estimate": float(corr_mid),
        "low": float(corr_lo),
        "high": float(corr_hi),
        "unit": unit,
        "claim": claim,
        "verdict": verd,
        "as_seen": {
            "low": float(observed["low"]),
            "mid": float(observed["mid"]),
            "high": float(observed["high"]),
            "unit": unit,
        },
        "corrected": {"low": float(corr_lo), "mid": float(corr_mid), "high": float(corr_hi), "unit": unit},
        "includes": list(includes),
        "waterfall": waterfall,
        "assumptions": assumptions,
        "warnings": warnings,
        "seed": seed,
        "runs": n,
    }


def main():
    p = argparse.ArgumentParser(description="Apply Monte Carlo error budget to a measured value.")
    p.add_argument("spec", help="Path to budget input JSON.")
    p.add_argument("--out", help="Optional path to save output JSON.")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--runs", type=int, default=4000)
    p.add_argument("--json", action="store_true")
    a = p.parse_args()

    spec_path = Path(a.spec)
    if not spec_path.is_file():
        die(f"Budget spec not found: {spec_path}")
    try:
        spec = read_json(spec_path)
        res = run_budget(spec, n=a.runs, seed=a.seed)
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
        die(str(exc))

    if a.out:
        write_json(a.out, res)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        seen = res["as_seen"]
        corr = res["corrected"]
        print(f"As seen:           {seen['mid']:.2f} {seen['unit']} ({seen['low']:.2f} to {seen['high']:.2f})")
        print(
            f"Corrected ({res['quantity']}): {corr['mid']:.2f} {corr['unit']} ({corr['low']:.2f} to {corr['high']:.2f})"
        )
        if res["waterfall"]:
            print("Waterfall:")
            for row in res["waterfall"]:
                print(
                    f"  {row['id']:<18} {row['op']:<8} {row['low']}..{row['high']}  shift={row['typical_shift']:+.2f}  dWidth={row['width_added']:+.2f}  [{row['evidence']}]"
                )
        if res["claim"] is not None:
            print(f"Verdict: {res['verdict']} (claim {res['claim']:g})")


if __name__ == "__main__":
    main()
