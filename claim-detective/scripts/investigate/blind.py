#!/usr/bin/env python3
"""Blind measuring for claim-detective: seal, lock, and reveal with hash verification.

- `seal`:   store claimed value in cases/<id>/sealed.json with random salt;
            case.json holds only the SHA-256 hash.
- `lock`:   hash points, reference choice, method, and tolerances into points.json & case.json.
- `reveal`: only after lock; verify both hashes, then judge with measure.verdict().
Any change or run recorded after reveal is saved as a NEW run unconditionally marked
`"post_reveal": true` (cannot be cleared via CLI). Never overwrites an existing run.
"""

import argparse
import json
import secrets
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.blind_check import evaluate_blind_status  # noqa: E402
from investigate.common import (  # noqa: E402
    append_log,
    canonical_json,
    read_json,
    sha256_file,
    sha256_text,
    utc_now,
    utc_stamp,
    write_json,
)
from measure import verdict as compute_verdict  # noqa: E402


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def claim_hash(claim, unit, salt):
    return sha256_text(canonical_json({"claim": float(claim), "unit": str(unit), "salt": str(salt)}))


def lock_manifest_hash(manifest):
    return sha256_text(canonical_json(manifest))


def unique_run_path(runs_dir, suffix):
    runs_path = Path(runs_dir)
    runs_path.mkdir(parents=True, exist_ok=True)
    cand = runs_path / f"{utc_stamp()}_{suffix}.json"
    idx = 1
    while cand.exists():
        cand = runs_path / f"{utc_stamp()}_{suffix}_{idx}.json"
        idx += 1
    return cand


def cmd_seal(a):
    case_dir = Path(a.case_dir)
    case_path = case_dir / "case.json"
    sealed_path = case_dir / "sealed.json"

    if sealed_path.exists():
        die(f"Case is already sealed: {sealed_path} (refusing to overwrite sealed claim)")
    if case_path.exists():
        existing = read_json(case_path)
        if existing.get("claim_hash"):
            die(f"case.json already contains a claim_hash: {case_path}")

    media_entries = []
    for m in a.media or []:
        mp = Path(m)
        if not mp.is_file():
            die(f"Media file not found: {mp}")
        media_entries.append({"path": str(mp), "sha256": sha256_file(mp)})

    salt = secrets.token_hex(32)
    c_val = float(a.claim)
    c_hash = claim_hash(c_val, a.unit, salt)
    now = utc_now()

    sealed = {
        "schema": 1,
        "claim": c_val,
        "unit": a.unit,
        "claim_text": a.claim_text,
        "salt": salt,
        "sealed_at": now,
    }
    write_json(sealed_path, sealed, mode=0o600)

    case_data = {
        "schema": 1,
        "id": case_dir.name,
        "claim_hash": c_hash,
        "unit": a.unit,
        "media": media_entries,
        "created": now,
        "locked": False,
        "lock_hash": None,
        "revealed": False,
        "original_run": None,
    }
    write_json(case_path, case_data)
    (case_dir / "runs").mkdir(parents=True, exist_ok=True)
    # Log only the hash — never write the plaintext claim into log.jsonl before reveal.
    append_log(
        case_dir,
        "blind-seal",
        {"unit": a.unit, "media_count": len(media_entries)},
        {"claim_hash": c_hash, "sealed_file": "sealed.json"},
    )

    out = {
        "schema": 1,
        "action": "seal",
        "case_id": case_data["id"],
        "claim_hash": c_hash,
        "unit": a.unit,
        "sealed_at": now,
    }
    print(json.dumps(out, indent=2) if a.json else f"Sealed claim for case {case_data['id']} (hash={c_hash[:16]}...)")


def cmd_lock(a):
    case_dir = Path(a.case_dir)
    case_path = case_dir / "case.json"
    if not case_path.is_file():
        die(f"case.json not found in {case_dir}; run `seal` first")
    case_data = read_json(case_path)

    pts_in_path = Path(a.points)
    if not pts_in_path.is_file():
        die(f"Points file not found: {pts_in_path}")
    try:
        raw_pts = read_json(pts_in_path)
    except (OSError, json.JSONDecodeError) as exc:
        die(f"Invalid points JSON: {exc}")

    # Normalize points payload if wrapping a detect.py proposal or raw dict.
    pts_obj = raw_pts.get("points", raw_pts) if isinstance(raw_pts, dict) else raw_pts

    manifest = {
        "method": a.method,
        "ref": float(a.ref) if a.ref is not None else None,
        "tol": float(a.tol),
        "err": float(a.err),
        "horizon": float(a.horizon) if a.horizon is not None else None,
        "horizon_err": float(a.horizon_err) if a.horizon_err is not None else None,
        "points": pts_obj,
    }
    l_hash = lock_manifest_hash(manifest)
    now = utc_now()

    if case_data.get("revealed"):
        # Any change after reveal is saved as a NEW run marked post_reveal.
        run_path = unique_run_path(case_dir / "runs", "post_reveal_lock")
        payload = {
            "schema": 1,
            "method": a.method,
            "estimate": None,
            "low": None,
            "high": None,
            "unit": case_data.get("unit"),
            "claim": None,
            "verdict": None,
            "assumptions": ["change recorded after reveal; original locked run preserved"],
            "warnings": ["post_reveal change"],
            "post_reveal": True,
            "original_lock_hash": case_data.get("lock_hash"),
            "original_run": case_data.get("original_run"),
            "lock_hash": l_hash,
            "manifest": manifest,
            "created_at": now,
        }
        write_json(run_path, payload)
        append_log(
            case_dir,
            "blind-post-reveal-lock",
            {"method": a.method, "ref": manifest["ref"]},
            {"post_reveal": True, "run": str(run_path), "lock_hash": l_hash},
        )
        out = {
            "schema": 1,
            "action": "lock-post-reveal",
            "post_reveal": True,
            "run": str(run_path),
            "lock_hash": l_hash,
            "original_lock_hash": case_data.get("lock_hash"),
        }
        print(json.dumps(out, indent=2) if a.json else f"Post-reveal change saved to {run_path} (post_reveal=True)")
        return

    if case_data.get("locked"):
        die(f"Case is already locked (lock_hash={case_data['lock_hash'][:16]}...); refusing to overwrite lock")

    points_record = {
        "schema": 1,
        "confirmed_by": a.confirmed_by,
        "locked_at": now,
        "locked_hash": l_hash,
        "manifest": manifest,
        "points": pts_obj,
    }
    write_json(case_dir / "points.json", points_record)

    case_data["locked"] = True
    case_data["lock_hash"] = l_hash
    case_data["locked_at"] = now
    write_json(case_path, case_data)

    append_log(
        case_dir,
        "blind-lock",
        {"method": a.method, "ref": manifest["ref"], "tol": manifest["tol"], "err": manifest["err"]},
        {"lock_hash": l_hash, "points_file": "points.json"},
    )
    out = {
        "schema": 1,
        "action": "lock",
        "case_id": case_data["id"],
        "lock_hash": l_hash,
        "locked_at": now,
    }
    print(json.dumps(out, indent=2) if a.json else f"Locked measurement inputs (lock_hash={l_hash[:16]}...)")


def verify_case_hashes(case_dir, case_data):
    sealed_path = case_dir / "sealed.json"
    points_path = case_dir / "points.json"
    if not sealed_path.is_file():
        die(f"sealed.json missing in {case_dir}")
    if not points_path.is_file():
        die(f"points.json missing in {case_dir}")

    sealed = read_json(sealed_path)
    points_rec = read_json(points_path)

    recomputed_claim_hash = claim_hash(sealed["claim"], sealed["unit"], sealed["salt"])
    if recomputed_claim_hash != case_data.get("claim_hash"):
        die("Integrity check failed: sealed claim hash mismatch (claim or salt was edited)")

    # Verify both points.json['points'] AND manifest['points'] match the locked hash.
    manifest = dict(points_rec["manifest"])
    if points_rec.get("points") != manifest.get("points"):
        die("Integrity check failed: points.json was edited after lock")

    recomputed_lock_hash = lock_manifest_hash(manifest)
    if recomputed_lock_hash != case_data.get("lock_hash") or recomputed_lock_hash != points_rec.get("locked_hash"):
        die("Integrity check failed: lock hash mismatch (points, reference, method, or tolerances were edited)")

    return sealed, points_rec


def cmd_reveal(a):
    case_dir = Path(a.case_dir)
    case_path = case_dir / "case.json"
    if not case_path.is_file():
        die(f"case.json not found in {case_dir}")
    case_data = read_json(case_path)

    if not case_data.get("locked") or not case_data.get("lock_hash"):
        die("Cannot reveal before lock: run `blind.py lock` first")

    sealed, _points_rec = verify_case_hashes(case_dir, case_data)

    run_in_path = Path(a.run)
    if not run_in_path.is_file():
        die(f"Run result JSON not found: {run_in_path}")
    try:
        run_data = read_json(run_in_path)
        lo = float(run_data["low"])
        mid = float(run_data["estimate"])
        hi = float(run_data["high"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        die(f"Invalid run result JSON: {exc}")

    already_revealed = bool(case_data.get("revealed"))
    claim_val = float(sealed["claim"])
    point_sources = run_data.get("point_sources")
    judged = compute_verdict(lo, mid, hi, claim_val, point_sources=point_sources)

    blind_status, blind_reasons = evaluate_blind_status(
        intake_session=a.intake_session,
        measurer_session=a.measurer_session,
        task_text=a.task,
        caption_visible=a.caption_visible,
    )

    warnings = list(run_data.get("warnings") or [])
    if already_revealed and "post_reveal run" not in warnings:
        warnings.append("post_reveal run (recorded after initial reveal; original preserved)")
    if blind_status != "blind":
        warnings.append("not_blind: " + "; ".join(blind_reasons))

    out_run = {
        **run_data,
        "claim": claim_val,
        "verdict": judged,
        "warnings": warnings,
        "claim_hash": case_data["claim_hash"],
        "lock_hash": case_data["lock_hash"],
        "revealed_at": utc_now(),
        "blind_status": blind_status,
        "blind_reasons": blind_reasons,
        # Unconditionally enforced — cannot be cleared by CLI or input JSON.
        "post_reveal": already_revealed,
    }
    if already_revealed and case_data.get("original_run"):
        orig_p = Path(case_data["original_run"])
        if orig_p.is_file():
            orig_data = read_json(orig_p)
            out_run["original_result"] = {
                "path": str(orig_p),
                "estimate": orig_data.get("estimate"),
                "low": orig_data.get("low"),
                "high": orig_data.get("high"),
                "verdict": orig_data.get("verdict"),
                "unit": orig_data.get("unit"),
            }

    suffix = "post_reveal" if already_revealed else "revealed"
    saved_path = unique_run_path(case_dir / "runs", suffix)
    write_json(saved_path, out_run)

    if not already_revealed:
        case_data["revealed"] = True
        case_data["original_run"] = str(saved_path)
        case_data["revealed_at"] = out_run["revealed_at"]
        write_json(case_path, case_data)

    append_log(
        case_dir,
        "blind-post-reveal" if already_revealed else "blind-reveal",
        {"input_run": str(run_in_path), "lock_hash": case_data["lock_hash"]},
        {
            "saved_run": str(saved_path),
            "claim": claim_val,
            "verdict": judged,
            "post_reveal": already_revealed,
        },
    )

    out_run["saved_to"] = str(saved_path)
    if a.json:
        print(json.dumps(out_run, indent=2))
    else:
        tag = " [POST-REVEAL]" if already_revealed else ""
        print(f"Revealed{tag}: claim {claim_val:g} {sealed['unit']} -> {judged}  (saved to {saved_path})")


def main():
    p = argparse.ArgumentParser(description="Blind measuring: seal, lock, and reveal.")
    s = p.add_subparsers(dest="cmd", required=True)

    ps = s.add_parser("seal", help="Seal claim value with random salt; store only SHA-256 in case.json.")
    ps.add_argument("--case-dir", required=True)
    ps.add_argument("--claim", type=float, required=True)
    ps.add_argument("--unit", default="in")
    ps.add_argument("--claim-text")
    ps.add_argument("--media", action="append", help="Optional media file(s) to hash into case.json.")
    ps.add_argument("--json", action="store_true")

    pl = s.add_parser("lock", help="Lock points, reference choice, method, and tolerances.")
    pl.add_argument("--case-dir", required=True)
    pl.add_argument("--points", required=True, help="JSON file with clicked/confirmed points.")
    pl.add_argument(
        "--method",
        required=True,
        choices=("plane", "depth", "fall", "homography", "projectile", "collision", "buoyancy"),
    )
    pl.add_argument("--ref", type=float)
    pl.add_argument("--tol", type=float, default=0.02)
    pl.add_argument("--err", type=float, default=3.0)
    pl.add_argument("--horizon", type=float)
    pl.add_argument("--horizon-err", type=float)
    pl.add_argument("--confirmed-by", default="human")
    pl.add_argument("--json", action="store_true")

    pr = s.add_parser("reveal", help="Verify seal and lock hashes, then judge run result against claim.")
    pr.add_argument("--case-dir", required=True)
    pr.add_argument("--run", required=True, help="Result JSON file (shared contract).")
    pr.add_argument("--intake-session", help="Session ID that saw and sealed the claim.")
    pr.add_argument("--measurer-session", help="Fresh session ID that performed the measurement.")
    pr.add_argument("--task", help="Neutral task text given to the measurer.")
    pr.add_argument("--caption-visible", action="store_true", help="Flag that claim caption remained visible on media.")
    pr.add_argument("--json", action="store_true")

    a = p.parse_args()
    if a.cmd == "seal":
        cmd_seal(a)
    elif a.cmd == "lock":
        cmd_lock(a)
    else:
        cmd_reveal(a)


if __name__ == "__main__":
    main()
