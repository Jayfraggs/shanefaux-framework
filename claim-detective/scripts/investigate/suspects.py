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
    ranked.append({
        "id": "observed",
        "label": "Observed measurement",
        "low": float(observed["low"]),
        "high": float(observed["high"]),
        "swing": float(obs_swing),
        "variance_share_approx": float(max(0.0, obs_share)),
    })

    for t in terms:
        tid = t["id"]
        v_lo = eval_at_terms(obs_mid, terms, {tid: float(t["low"])})
        v_hi = eval_at_terms(obs_mid, terms, {tid: float(t["high"])})
        swing = abs(v_hi - v_lo)

        t_mid = 0.5 * (float(t["low"]) + float(t["high"]))
        frozen_terms = [
            ({**x, "low": t_mid, "high": t_mid} if x["id"] == tid else x)
            for x in terms
        ]
        f_res = run_budget({**spec, "terms": frozen_terms}, n=n, seed=seed)
        f_var = ((f_res["high"] - f_res["low"]) / (2.0 * 1.96)) ** 2
        share = ((base_var - f_var) / base_var) if base_var > 1e-12 else 0.0

        ranked.append({
            "id": tid,
            "label": t.get("label") or tid.replace("_", " ").capitalize(),
            "op": t["op"],
            "low": float(t["low"]),
            "high": float(t["high"]),
            "swing": float(swing),
            "variance_share_approx": float(max(0.0, share)),
        })

    ranked.sort(key=lambda r: r["swing"], reverse=True)
    top3 = [
        f"{r['label']} can move this by {r['swing']:.1f} {unit}."
        for r in ranked[:3]
    ]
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
            print(f"  {r['id']:<18} swing={r['swing']:.2f} {res['unit']}  var_share~{r['variance_share_approx'] * 100:.1f}%")


def main():
    p = argparse.ArgumentParser(description="Rank assumptions by sensitivity.")
    s = p.add_subparsers(dest="cmd", required=True)
    pr = s.add_parser("rank", help="Rank inputs by swing and approximate variance share.")
    pr.add_argument("target", help="Case directory or budget spec JSON.")
    pr.add_argument("--out")
    pr.add_argument("--seed", type=int, default=1)
    pr.add_argument("--runs", type=int, default=2000)
    pr.add_argument("--json", action="store_true")
    a = p.parse_args()
    cmd_rank(a)


if __name__ == "__main__":
    main()
