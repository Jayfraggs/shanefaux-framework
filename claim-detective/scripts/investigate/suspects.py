#!/usr/bin/env python3
"""Sensitivity ranking and flip-point analysis for claim-detective (Packs 8.2a & 8.2b)."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.budget import apply_term, run_budget  # noqa: E402
from investigate.common import read_json, write_json  # noqa: E402


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def load_spec(target):
    p = Path(target)
    if p.is_dir():
        for name in ("budget.json", "budget_spec.json"):
            cand = p / name
            if cand.is_file():
                return read_json(cand)
        die(f"No budget.json found in case directory {p}")
    if p.is_file():
        return read_json(p)
    die(f"Target not found: {p}")


def eval_at_terms(obs_val, terms, overrides):
    val = float(obs_val)
    for t in terms:
        tid = t["id"]
        if tid in overrides:
            x = float(overrides[tid])
            op = t["op"]
            if op == "add":
                val += x
            elif op == "subtract":
                val -= x
            else:
                val *= x
        else:
            val = apply_term(val, t, 0.5)
    return val


def rank_suspects(spec, n=2000, seed=1):
    observed = spec["observed"]
    unit = observed.get("unit", "cm")
    terms = spec.get("terms") or []
    obs_mid = float(observed["mid"])

    base_res = run_budget(spec, n=n, seed=seed)
    base_var = ((base_res["high"] - base_res["low"]) / (2.0 * 1.96)) ** 2

    ranked = []
    # Observed measurement itself
    obs_swing = abs(float(observed["high"]) - float(observed["low"]))
    frozen_obs = {**spec, "observed": {"low": obs_mid, "mid": obs_mid, "high": obs_mid, "unit": unit}}
    f_obs_res = run_budget(frozen_obs, n=n, seed=seed)
    f_obs_var = ((f_obs_res["high"] - f_obs_res["low"]) / (2.0 * 1.96)) ** 2
    obs_share = ((base_var - f_obs_var) / base_var) if base_var > 1e-12 else 0.0
    ranked.append(
        {
            "id": "observed",
            "label": "Observed measurement",
            "low": float(observed["low"]),
            "high": float(observed["high"]),
            "swing": float(obs_swing),
            "variance_share_approx": float(max(0.0, obs_share)),
        }
    )

    for t in terms:
        tid = t["id"]
        v_lo = eval_at_terms(obs_mid, terms, {tid: float(t["low"])})
        v_hi = eval_at_terms(obs_mid, terms, {tid: float(t["high"])})
        swing = abs(v_hi - v_lo)

        t_mid = 0.5 * (float(t["low"]) + float(t["high"]))
        frozen_terms = [({**x, "low": t_mid, "high": t_mid} if x["id"] == tid else x) for x in terms]
        f_res = run_budget({**spec, "terms": frozen_terms}, n=n, seed=seed)
        f_var = ((f_res["high"] - f_res["low"]) / (2.0 * 1.96)) ** 2
        share = ((base_var - f_var) / base_var) if base_var > 1e-12 else 0.0

        ranked.append(
            {
                "id": tid,
                "label": t.get("label") or tid.replace("_", " ").capitalize(),
                "op": t["op"],
                "low": float(t["low"]),
                "high": float(t["high"]),
                "swing": float(swing),
                "variance_share_approx": float(max(0.0, share)),
            }
        )

    ranked.sort(key=lambda r: r["swing"], reverse=True)
    top3 = [f"{r['label']} can move this by {r['swing']:.1f} {unit}." for r in ranked[:3]]
    return {
        "schema": 1,
        "method": "sensitivity-rank",
        "unit": unit,
        "ranked": ranked,
        "top_3": top3,
        "assumptions": [
            "one-at-a-time swings hold all other inputs at their medians",
            "variance shares are approximate and need not sum to 100%",
        ],
        "warnings": [],
    }


def _term_search_bounds(t):
    lo, hi = float(t["low"]), float(t["high"])
    mid = 0.5 * (lo + hi)
    half = max(0.5 * (hi - lo), 1e-6)
    s_lo = mid - 2.0 * half * 2.0  # 2x configured range outward from mid
    s_hi = mid + 2.0 * half * 2.0
    if t["op"] == "scale":
        s_lo = max(0.01, s_lo)
    elif lo >= 0:
        s_lo = max(0.0, lo - (hi - lo))
        s_hi = hi + (hi - lo)
    return s_lo, s_hi


def _verdict_at_override(spec, overrides):
    obs = spec["observed"]
    terms = spec.get("terms") or []
    claim = spec.get("claim")
    if claim is None:
        return None
    val_lo = eval_at_terms(obs["low"], terms, overrides)
    val_mid = eval_at_terms(obs["mid"], terms, overrides)
    val_hi = eval_at_terms(obs["high"], terms, overrides)
    lo_s, hi_s = min(val_lo, val_hi), max(val_lo, val_hi)
    from measure import verdict as compute_verdict

    return compute_verdict(lo_s, val_mid, hi_s, float(claim), point_sources=spec.get("point_sources"))


def find_flip_points(spec, n=2000, seed=1):
    claim = spec.get("claim")
    if claim is None:
        raise ValueError("flip-point analysis requires `claim` in spec")
    unit = spec["observed"].get("unit", "cm")
    terms = spec.get("terms") or []
    base_res = run_budget(spec, n=n, seed=seed)
    base_verdict = base_res["verdict"]
    term_map = {t["id"]: t for t in terms}

    ranked_info = rank_suspects(spec, n=min(n, 1000), seed=seed)["ranked"]
    top_terms = [r for r in ranked_info if r["id"] in term_map][:3]

    single_flips = []
    fragile_reasons = []
    for r in top_terms:
        t = term_map[r["id"]]
        s_lo, s_hi = _term_search_bounds(t)
        xs = np.linspace(s_lo, s_hi, 121)
        vs = [_verdict_at_override(spec, {t["id"]: float(x)}) for x in xs]
        flip_val = None
        new_v = None
        for i in range(len(xs) - 1):
            if vs[i] != base_verdict and vs[i] is not None:
                flip_val = float(xs[i])
                new_v = vs[i]
                break
            if vs[i + 1] != vs[i]:
                # Bisect exact transition within 0.001
                a, b = float(xs[i]), float(xs[i + 1])
                va = vs[i]
                for _ in range(40):
                    m = 0.5 * (a + b)
                    vm = _verdict_at_override(spec, {t["id"]: m})
                    if vm == va:
                        a = m
                    else:
                        b = m
                flip_val = 0.5 * (a + b)
                new_v = vs[i + 1]
                break
        if flip_val is not None:
            msg = f"The claim survives only if {r['label']} is near {flip_val:.2f} {unit} (flips {base_verdict} -> {new_v})."
            fragile_reasons.append(f"{r['id']} flips verdict at {flip_val:.2f}")
        else:
            msg = f"No plausible value changes the verdict (searched 2x configured range [{s_lo:.2f}, {s_hi:.2f}])."
        single_flips.append(
            {
                "id": r["id"],
                "label": r["label"],
                "search_range": [s_lo, s_hi],
                "flip_value": flip_val,
                "flipped_to": new_v,
                "summary": msg,
            }
        )

    # Pairwise flips among top 3 terms (checks corners of their configured ranges).
    pair_flips = []
    for i in range(len(top_terms)):
        for j in range(i + 1, len(top_terms)):
            t1 = term_map[top_terms[i]["id"]]
            t2 = term_map[top_terms[j]["id"]]
            hit = None
            for v1 in (float(t1["low"]), float(t1["high"])):
                for v2 in (float(t2["low"]), float(t2["high"])):
                    vm = _verdict_at_override(spec, {t1["id"]: v1, t2["id"]: v2})
                    if vm != base_verdict:
                        hit = {"pair": [t1["id"], t2["id"]], "values": [v1, v2], "flipped_to": vm}
                        break
                if hit:
                    break
            if hit:
                pair_flips.append(hit)
                if not any(sf["id"] in hit["pair"] and sf["flip_value"] is not None for sf in single_flips):
                    fragile_reasons.append(
                        f"pair ({hit['pair'][0]}={hit['values'][0]:.2f}, {hit['pair'][1]}={hit['values'][1]:.2f}) flips to {hit['flipped_to']}"
                    )

    robustness = "FRAGILE" if fragile_reasons else "ROBUST"
    if robustness == "FRAGILE" and not fragile_reasons:
        fragile_reasons.append("sensitive input flips verdict within search bounds")

    return {
        "schema": 1,
        "method": "flip-points",
        "unit": unit,
        "base_verdict": base_verdict,
        "robustness": robustness,
        "robustness_reason": "; ".join(fragile_reasons)
        if fragile_reasons
        else "no single or pairwise plausible change flips the verdict",
        "single_flips": single_flips,
        "pair_flips": pair_flips,
        "assumptions": ["search covers up to 2x the configured range for each top suspect"],
        "warnings": [] if robustness == "ROBUST" else [f"FRAGILE: {'; '.join(fragile_reasons)}"],
    }


def cmd_rank(a):
    spec = load_spec(a.target)
    res = rank_suspects(spec, n=a.runs, seed=a.seed)
    if a.out:
        write_json(a.out, res)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        for line in res["top_3"]:
            print(line)
        print("All inputs:")
        for r in res["ranked"]:
            print(
                f"  {r['id']:<18} swing={r['swing']:.2f} {res['unit']}  var_share~{r['variance_share_approx'] * 100:.1f}%"
            )


def cmd_flip(a):
    spec = load_spec(a.target)
    try:
        res = find_flip_points(spec, n=a.runs, seed=a.seed)
    except ValueError as exc:
        die(str(exc))
    if a.out:
        write_json(a.out, res)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"{res['robustness']}: {res['robustness_reason']}")
        for sf in res["single_flips"]:
            print(f"  - {sf['summary']}")
        for pf in res["pair_flips"]:
            print(f"  - pair {pf['pair']} at {pf['values']} flips to {pf['flipped_to']}")


def main():
    p = argparse.ArgumentParser(description="Rank assumptions and find verdict flip points.")
    s = p.add_subparsers(dest="cmd", required=True)
    for name in ("rank", "flip"):
        sub = s.add_parser(name)
        sub.add_argument("target", help="Case directory or budget spec JSON.")
        sub.add_argument("--out")
        sub.add_argument("--seed", type=int, default=1)
        sub.add_argument("--runs", type=int, default=2000)
        sub.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.cmd == "rank":
        cmd_rank(a)
    else:
        cmd_flip(a)


if __name__ == "__main__":
    main()
