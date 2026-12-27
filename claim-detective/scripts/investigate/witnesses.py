#!/usr/bin/env python3
"""Independent witness planner and disagreement analyzer (Packs 8.4a & 8.4b)."""

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.common import read_json, write_json  # noqa: E402


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def _shared_factors(w1, w2):
    shared = []
    if w1.get("reference") and w1.get("reference") == w2.get("reference"):
        shared.append("reference")
    if w1.get("frame") and w1.get("frame") == w2.get("frame"):
        shared.append("frame")
    if w1.get("horizon") is not None and w1.get("horizon") == w2.get("horizon"):
        shared.append("horizon")
    p1 = w1.get("points") or {}
    p2 = w2.get("points") or {}
    if p1 and p2:
        for k in ("ref_top", "ref_base", "top", "base"):
            if k in p1 and k in p2 and p1[k] == p2[k]:
                shared.append(f"point:{k}")
    return shared


def plan_witnesses(witnesses_list):
    """Score pairwise independence across witnesses and select up to 3 most independent."""
    if not witnesses_list:
        return {
            "schema": 1,
            "method": "witness-plan",
            "selected": [],
            "independent_count": 0,
            "pairs": [],
            "single_witness": True,
            "robustness_cap": "FRAGILE",
            "warnings": ["no witnesses provided; single witness cap (FRAGILE)"],
        }

    pairs = []
    independent_graph = {i: set() for i in range(len(witnesses_list))}
    for i in range(len(witnesses_list)):
        for j in range(i + 1, len(witnesses_list)):
            w1, w2 = witnesses_list[i], witnesses_list[j]
            shared = _shared_factors(w1, w2)
            indep = len(shared) == 0
            if indep:
                independent_graph[i].add(j)
                independent_graph[j].add(i)
            pairs.append(
                {
                    "a": w1.get("id", f"w{i + 1}"),
                    "b": w2.get("id", f"w{j + 1}"),
                    "shared": shared,
                    "independent": indep,
                }
            )

    # Greedy select up to 3 mutually independent witnesses.
    selected_idx = []
    for i in range(len(witnesses_list)):
        if all(j in independent_graph[i] for j in selected_idx):
            selected_idx.append(i)
            if len(selected_idx) == 3:
                break

    refs = {w.get("reference") for w in witnesses_list if w.get("reference")}
    warnings = []
    if len(refs) <= 1:
        warnings.append("no second reference available")
    single = len(selected_idx) <= 1
    if single:
        warnings.append("single witness: robustness capped at FRAGILE")

    return {
        "schema": 1,
        "method": "witness-plan",
        "selected": [witnesses_list[i].get("id", f"w{i + 1}") for i in selected_idx],
        "independent_count": len(selected_idx),
        "distinct_references": sorted(refs),
        "pairs": pairs,
        "single_witness": single,
        "robustness_cap": "FRAGILE" if single else "ROBUST",
        "warnings": warnings,
    }


def _load_witnesses(target):
    p = Path(target)
    if p.is_dir():
        wf = p / "witnesses.json"
        if wf.is_file():
            data = read_json(wf)
            return data.get("witnesses", data) if isinstance(data, dict) else data
        runs_dir = p / "runs"
        if runs_dir.is_dir():
            out = []
            for rp in sorted(runs_dir.glob("*.json")):
                d = read_json(rp)
                d.setdefault("id", rp.stem)
                out.append(d)
            return out
        return []
    if p.is_file():
        data = read_json(p)
        return data.get("witnesses", data) if isinstance(data, dict) else data
    die(f"Target not found: {p}")


CONFLICT_CHECK_ORDER = [
    "reference_size",
    "depth_difference",
    "camera_tilt",
    "lens_edge",
    "click_error",
    "hidden_footwear",
    "edited_media",
]


def compare_witnesses(witnesses_list, conflict_checks=None, claim=None):
    """Compare witness intervals: never average conflicts; envelope agreeing independent ones."""
    import math
    from measure import verdict as compute_verdict

    active = []
    dropped = []
    for i, w in enumerate(witnesses_list):
        wid = w.get("id", f"w{i + 1}")
        if w.get("defect"):
            # Drop only for a documented defect, and keep it visible in output.
            dropped.append(
                {
                    "id": wid,
                    "defect": str(w["defect"]),
                    "low": w.get("low"),
                    "estimate": w.get("estimate"),
                    "high": w.get("high"),
                }
            )
        else:
            active.append({**w, "id": wid})

    conflicts = []
    pair_checks = []
    for i in range(len(active)):
        for j in range(i + 1, len(active)):
            a, b = active[i], active[j]
            lo1, mid1, hi1 = float(a["low"]), float(a["estimate"]), float(a["high"])
            lo2, mid2, hi2 = float(b["low"]), float(b["estimate"]), float(b["high"])
            overlaps = not (hi1 < lo2 or hi2 < lo1)
            spread = math.hypot(max(0.5 * (hi1 - lo1), 1e-9), max(0.5 * (hi2 - lo2), 1e-9))
            gap = abs(mid1 - mid2)
            gap_ratio = gap / spread
            is_conflict = (not overlaps) and (gap_ratio > 2.0)
            entry = {
                "a": a["id"],
                "b": b["id"],
                "overlaps": overlaps,
                "median_gap": gap,
                "combined_spread": spread,
                "gap_ratio": gap_ratio,
                "conflict": is_conflict,
            }
            pair_checks.append(entry)
            if is_conflict:
                conflicts.append(entry)

    checks_in = conflict_checks or {}
    checklist_report = [
        {"check": key, "finding": checks_in.get(key, "not yet checked")} for key in CONFLICT_CHECK_ORDER
    ]

    warnings = []
    if dropped:
        warnings.append(f"{len(dropped)} witness(es) excluded due to documented defects (still listed)")

    if conflicts:
        warnings.append("unresolved conflict between witnesses: never averaged; verdict forced to CANT_TELL")
        return {
            "schema": 1,
            "method": "witness-compare",
            "status": "conflict",
            "estimate": None,
            "low": None,
            "high": None,
            "claim": claim,
            "verdict": "CANT_TELL",
            "active_witnesses": [w["id"] for w in active],
            "dropped": dropped,
            "pairs": pair_checks,
            "conflicts": conflicts,
            "investigation_order": checklist_report,
            "assumptions": ["conflicting witnesses are never averaged or dropped without a documented defect"],
            "warnings": warnings,
        }

    # Combine only agreeing, independent witnesses via plain conservative envelope.
    plan = plan_witnesses(active)
    selected_ids = set(plan["selected"])
    agreeing_indep = [w for w in active if w["id"] in selected_ids] if selected_ids else active
    if not agreeing_indep:
        return {
            "schema": 1,
            "method": "witness-compare",
            "status": "no_witnesses",
            "estimate": None,
            "low": None,
            "high": None,
            "claim": claim,
            "verdict": "CANT_TELL",
            "active_witnesses": [],
            "dropped": dropped,
            "pairs": pair_checks,
            "conflicts": [],
            "investigation_order": [],
            "assumptions": [],
            "warnings": warnings + ["no valid witnesses remain"],
        }

    env_lo = min(float(w["low"]) for w in agreeing_indep)
    env_hi = max(float(w["high"]) for w in agreeing_indep)
    env_mid = 0.5 * (env_lo + env_hi)
    unit = agreeing_indep[0].get("unit", "unit")
    return {
        "schema": 1,
        "method": "witness-compare",
        "status": "agree",
        "estimate": env_mid,
        "low": env_lo,
        "high": env_hi,
        "unit": unit,
        "claim": claim,
        "verdict": compute_verdict(env_lo, env_mid, env_hi, claim),
        "combined_ids": [w["id"] for w in agreeing_indep],
        "active_witnesses": [w["id"] for w in active],
        "dropped": dropped,
        "pairs": pair_checks,
        "conflicts": [],
        "robustness_cap": plan["robustness_cap"],
        "investigation_order": [],
        "assumptions": [
            "combined via plain conservative envelope (lowest low to highest high) of agreeing independent witnesses",
        ],
        "warnings": warnings + plan["warnings"],
    }


def cmd_plan(a):
    ws = _load_witnesses(a.target)
    res = plan_witnesses(ws)
    if a.out:
        write_json(a.out, res)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Independent witnesses ({res['independent_count']}): {', '.join(res['selected']) or 'none'}")
        for pair in res["pairs"]:
            tag = "independent" if pair["independent"] else f"shares {', '.join(pair['shared'])}"
            print(f"  {pair['a']} vs {pair['b']}: {tag}")
        for w in res["warnings"]:
            print(f"warning: {w}")


def cmd_compare(a):
    ws = _load_witnesses(a.target)
    checks = read_json(a.checks) if a.checks else None
    res = compare_witnesses(ws, conflict_checks=checks, claim=a.claim)
    if a.out:
        write_json(a.out, res)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Status: {res['status']}  verdict={res['verdict']}")
        if res["low"] is not None:
            print(f"Conservative envelope: {res['low']:.2f} to {res['high']:.2f} {res.get('unit', '')}")
        if res["dropped"]:
            print("Dropped (documented defects): " + ", ".join(f"{d['id']} ({d['defect']})" for d in res["dropped"]))
        for w in res["warnings"]:
            print(f"warning: {w}")


def main():
    p = argparse.ArgumentParser(description="Plan and compare independent measurement witnesses.")
    s = p.add_subparsers(dest="cmd", required=True)
    pp = s.add_parser("plan", help="Score independence and select up to 3 witnesses.")
    pp.add_argument("target")
    pp.add_argument("--out")
    pp.add_argument("--json", action="store_true")

    pc = s.add_parser("compare", help="Compare witness intervals and diagnose conflicts.")
    pc.add_argument("target")
    pc.add_argument("--checks", help="Optional JSON mapping conflict checklist keys to findings.")
    pc.add_argument("--claim", type=float)
    pc.add_argument("--out")
    pc.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.cmd == "plan":
        cmd_plan(a)
    else:
        cmd_compare(a)


if __name__ == "__main__":
    main()
