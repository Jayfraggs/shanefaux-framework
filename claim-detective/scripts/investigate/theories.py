#!/usr/bin/env python3
"""Rival explanations theory board for claim-detective (Pack 8.3a)."""

import argparse
import json
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
DEFAULT_THEORIES = SCRIPTS_DIR.parent / "references" / "theories.json"
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.common import append_log, read_json, utc_now, write_json  # noqa: E402

VALID_STATUS = {"untested", "supported", "weakened", "ruled_out"}
INTENT_RE = re.compile(
    r"\b(intentionally|deliberately|lying|lied|deceive|deceiving|fraud|scam|scammer|malicious|on purpose)\b",
    re.IGNORECASE,
)


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def init_board(case_dir, theories_path=DEFAULT_THEORIES):
    defaults = read_json(theories_path)["theories"]
    board = {
        "schema": 1,
        "updated_at": utc_now(),
        "theories": [{**t, "evidence": [], "disputed": False} for t in defaults],
    }
    board_path = Path(case_dir) / "theories.json"
    write_json(board_path, board)
    append_log(case_dir, "theory-init", {"source": str(theories_path)}, {"count": len(defaults)})
    return board


def update_theory(case_dir, theory_id, status, run_path=None, observation=None, falsifiable=False, disputed=False):
    if status not in VALID_STATUS:
        raise ValueError(f"invalid status {status!r} (expected one of {sorted(VALID_STATUS)})")
    if not run_path and not (observation and str(observation).strip()):
        raise ValueError("status change requires linked --run or --observation (file, frame, region)")
    if observation and not run_path:
        low_obs = observation.lower()
        if "nothing odd" in low_obs or "looks fine" in low_obs or "looks normal" in low_obs:
            if status == "ruled_out":
                raise ValueError(
                    "cannot rule out a theory with 'nothing odd' — needs a test that could have gone the other way"
                )

    if status == "ruled_out" and not run_path and not falsifiable:
        raise ValueError("ruled_out requires a linked run or an explicitly falsifiable test (--falsifiable)")

    case_p = Path(case_dir)
    board_path = case_p / "theories.json"
    if not board_path.is_file():
        board = init_board(case_p)
    else:
        board = read_json(board_path)

    entry = next((t for t in board["theories"] if t["id"] == theory_id), None)
    if entry is None:
        raise ValueError(f"unknown theory id: {theory_id!r}")

    old_status = entry["status"]
    ev_record = {
        "time": utc_now(),
        "from_status": old_status,
        "to_status": status,
        "run": str(run_path) if run_path else None,
        "observation": observation,
        "falsifiable": bool(falsifiable or run_path),
    }
    entry["status"] = status
    entry["disputed"] = bool(disputed)
    entry.setdefault("evidence", []).append(ev_record)
    board["updated_at"] = utc_now()

    live_count = sum(1 for t in board["theories"] if t["status"] != "ruled_out")
    warnings = []
    if live_count < 2:
        warnings.append(
            f"fewer than two live theories remain ({live_count}); ensure alternatives were genuinely tested"
        )

    write_json(board_path, board)
    append_log(
        case_p,
        "theory-update",
        {"id": theory_id, "to_status": status, "run": ev_record["run"], "observation": observation},
        {"from_status": old_status, "live_count": live_count, "disputed": entry["disputed"]},
    )
    return {"theory": entry, "live_count": live_count, "warnings": warnings}


def add_custom_theory(case_dir, theory_id, statement, predicts, counts_against):
    if INTENT_RE.search(statement) or INTENT_RE.search(predicts) or INTENT_RE.search(counts_against):
        raise ValueError("theories about a person's intent are not allowed")
    case_p = Path(case_dir)
    board_path = case_p / "theories.json"
    board = read_json(board_path) if board_path.is_file() else init_board(case_p)
    if any(t["id"] == theory_id for t in board["theories"]):
        raise ValueError(f"theory id already exists: {theory_id!r}")
    entry = {
        "id": theory_id,
        "statement": statement,
        "predicts": predicts,
        "counts_against": counts_against,
        "tests": [],
        "needed_media": "",
        "status": "untested",
        "evidence": [],
        "disputed": False,
    }
    board["theories"].append(entry)
    board["updated_at"] = utc_now()
    write_json(board_path, board)
    append_log(case_p, "theory-add", {"id": theory_id, "statement": statement}, {"status": "untested"})
    return entry


def main():
    p = argparse.ArgumentParser(description="Manage rival explanations theory board.")
    s = p.add_subparsers(dest="cmd", required=True)

    pi = s.add_parser("init", help="Initialize cases/<id>/theories.json with default rival theories.")
    pi.add_argument("case_dir")
    pi.add_argument("--json", action="store_true")

    pu = s.add_parser("update", help="Update a theory status with linked evidence.")
    pu.add_argument("case_dir")
    pu.add_argument("--id", required=True)
    pu.add_argument("--status", required=True, choices=sorted(VALID_STATUS))
    pu.add_argument("--run")
    pu.add_argument("--observation")
    pu.add_argument("--falsifiable", action="store_true")
    pu.add_argument("--disputed", action="store_true")
    pu.add_argument("--json", action="store_true")

    ps = s.add_parser("show", help="Display current theory board.")
    ps.add_argument("case_dir")
    ps.add_argument("--json", action="store_true")

    a = p.parse_args()
    try:
        if a.cmd == "init":
            board = init_board(a.case_dir)
            print(json.dumps(board, indent=2) if a.json else f"Initialized {len(board['theories'])} theories")
        elif a.cmd == "update":
            res = update_theory(
                a.case_dir,
                a.id,
                a.status,
                run_path=a.run,
                observation=a.observation,
                falsifiable=a.falsifiable,
                disputed=a.disputed,
            )
            print(json.dumps(res, indent=2) if a.json else f"{a.id} -> {a.status} (live={res['live_count']})")
        else:
            bp = Path(a.case_dir) / "theories.json"
            if not bp.is_file():
                die(f"No theories.json in {a.case_dir}")
            board = read_json(bp)
            if a.json:
                print(json.dumps(board, indent=2))
            else:
                for t in board["theories"]:
                    d_tag = " [DISPUTED]" if t.get("disputed") else ""
                    print(f"  {t['id']:<24} {t['status']:<10}{d_tag}  {t['statement']}")
    except ValueError as exc:
        die(str(exc))


if __name__ == "__main__":
    main()
