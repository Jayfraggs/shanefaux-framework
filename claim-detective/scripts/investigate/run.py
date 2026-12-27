#!/usr/bin/env python3
"""Investigator-mode pipeline orchestrator status tracker (Pack 9)."""

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.common import read_json  # noqa: E402

STEPS = [
    ("intake_seal", "Intake and seal claim"),
    ("blind_measure", "Blind measure (neutral task + confirmed points)"),
    ("witnesses", "Plan / compare independent witnesses"),
    ("lock_reveal", "Lock inputs and reveal claim"),
    ("error_budget", "Apply error budget corrections"),
    ("suspects", "Rank suspects and compute flip points"),
    ("theories_clues", "Update theory board and physics clues"),
    ("experiment", "Safe home experiment (optional)"),
    ("report_card", "Build case file (case.md) and evidence card"),
]


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def evaluate_status(case_dir):
    cp = Path(case_dir)
    if not cp.is_dir():
        raise FileNotFoundError(f"Case directory not found: {cp}")

    case_j = read_json(cp / "case.json") if (cp / "case.json").is_file() else {}
    sealed_ok = (cp / "sealed.json").is_file() and bool(case_j.get("claim_hash"))
    points_ok = (cp / "points.json").is_file()
    witnesses_ok = (cp / "witnesses.json").is_file() or (cp / "witnesses_compare.json").is_file()
    locked_ok = bool(case_j.get("locked")) and bool(case_j.get("lock_hash"))
    revealed_ok = bool(case_j.get("revealed"))
    budget_ok = (cp / "budget_result.json").is_file()
    suspects_ok = (cp / "suspects.json").is_file() and (cp / "flips.json").is_file()
    theories_ok = (cp / "theories.json").is_file()
    exp_ok = (cp / "experiment_results.json").is_file()
    report_ok = (cp / "case.md").is_file() and (cp / "card.png").is_file()

    checks = {
        "intake_seal": (sealed_ok, None),
        "blind_measure": (points_ok, "intake_seal" if not sealed_ok else None),
        "witnesses": (witnesses_ok, "blind_measure" if not points_ok else None),
        "lock_reveal": (locked_ok and revealed_ok, "blind_measure" if not points_ok else None),
        "error_budget": (budget_ok, "lock_reveal" if not (locked_ok and revealed_ok) else None),
        "suspects": (suspects_ok, "error_budget" if not budget_ok else None),
        "theories_clues": (theories_ok, "lock_reveal" if not (locked_ok and revealed_ok) else None),
        "experiment": (exp_ok, None),  # optional
        "report_card": (report_ok, "error_budget" if not budget_ok else None),
    }

    rows = []
    done = []
    blocked = []
    next_step = None
    for key, label in STEPS:
        is_done, blocker = checks[key]
        optional = key == "experiment"
        if is_done:
            state = "done"
            done.append(key)
        elif blocker:
            state = "blocked"
            blocked.append({"step": key, "blocked_by": blocker})
        else:
            state = "optional_pending" if optional else "pending"
            if next_step is None and not optional:
                next_step = key
        rows.append(
            {
                "step": key,
                "label": label,
                "state": state,
                "blocked_by": blocker if not is_done else None,
                "optional": optional,
            }
        )

    return {
        "schema": 1,
        "method": "investigate-status",
        "case_dir": str(cp),
        "done": done,
        "blocked": blocked,
        "next_step": next_step or "complete",
        "steps": rows,
        "assumptions": ["no step is skipped silently; optional experiment is marked explicitly"],
    }


def main():
    p = argparse.ArgumentParser(description="Investigator-mode status orchestrator.")
    s = p.add_subparsers(dest="cmd", required=True)
    ps = s.add_parser("status", help="Show done, blocked, and next step for a case directory.")
    ps.add_argument("case_dir")
    ps.add_argument("--json", action="store_true")
    a = p.parse_args()

    try:
        res = evaluate_status(a.case_dir)
    except FileNotFoundError as exc:
        die(str(exc))

    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Case: {res['case_dir']}  next={res['next_step']}")
        for r in res["steps"]:
            extra = f" (blocked by {r['blocked_by']})" if r["state"] == "blocked" else ""
            print(f"  [{r['state']:<16}] {r['step']:<15} {r['label']}{extra}")


if __name__ == "__main__":
    main()
