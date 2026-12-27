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
            pairs.append({
                "a": w1.get("id", f"w{i+1}"),
                "b": w2.get("id", f"w{j+1}"),
                "shared": shared,
                "independent": indep,
            })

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
        "selected": [witnesses_list[i].get("id", f"w{i+1}") for i in selected_idx],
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


def main():
    p = argparse.ArgumentParser(description="Plan independent measurement witnesses.")
    s = p.add_subparsers(dest="cmd", required=True)
    pp = s.add_parser("plan", help="Score independence and select up to 3 witnesses.")
    pp.add_argument("target")
    pp.add_argument("--out")
    pp.add_argument("--json", action="store_true")
    a = p.parse_args()
    cmd_plan(a)


if __name__ == "__main__":
    main()
