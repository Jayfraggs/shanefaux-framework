#!/usr/bin/env python3
"""Confidence scoreboard metrics and reporting for claim-detective (Pack 11a & 11b)."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

Z_95 = 1.959963984540054
MIN_HEADLINE_N = 20
VERDICT_LABELS = ("TRUE", "FALSE", "CANT_TELL")


def wilson_interval_95(k: int, n: int, z: float = Z_95) -> tuple[float | None, float | None]:
    """Return the Wilson score 95% confidence interval for k successes out of n trials."""
    if n <= 0:
        return (None, None)
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def percentile(values: list[float], q: float) -> float | None:
    """Linear-interpolated percentile for q in [0, 1]."""
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return s[lo]
    frac = pos - lo
    return s[lo] + frac * (s[hi] - s[lo])


def classify_domain(case: dict) -> str:
    """Never pool real and synthetic cases."""
    tags = [str(t).lower() for t in case.get("tags", [])]
    if case.get("domain") in ("real", "synthetic"):
        return str(case["domain"])
    if "synthetic" in tags or str(case.get("source", "")).lower().startswith("synthetic"):
        return "synthetic"
    return "real"


def classify_split(case: dict) -> str:
    sp = str(case.get("split", "holdout")).strip().lower()
    if sp == "tune":
        return "tune"
    return "holdout"


def is_refusal(case: dict) -> bool:
    status = str(case.get("status", "")).lower()
    if status == "refusal":
        return True
    if status == "error":
        code = case.get("exit_code")
        err = str(case.get("error", "")).lower()
        return code == 2 or "unstable" in err or "refus" in err or "bad case" in err
    return False


def compute_bucket(records: list[dict], *, include_ids: bool = True) -> dict:
    """Compute calibration, error, verdict matrix, and refusal/crash stats for one bucket."""
    n_total = len(records)
    refusals = [r for r in records if is_refusal(r)]
    crashes = [r for r in records if r.get("status") != "ok" and not is_refusal(r)]
    ok_rows = [r for r in records if r.get("status") == "ok"]

    n_eval = len(ok_rows)
    covered_count = 0
    rel_widths: list[float] = []
    abs_errors: list[float] = []
    signed_biases: list[float] = []

    verdict_matrix: dict[str, dict[str, int]] = {exp: {got: 0 for got in VERDICT_LABELS} for exp in VERDICT_LABELS}
    verdict_checked = 0
    false_confident = 0
    cant_tell_count = 0

    for r in ok_rows:
        lo = float(r["low"])
        hi = float(r["high"])
        est = float(r["estimate"])
        truth = float(r["truth"])
        if lo <= truth <= hi:
            covered_count += 1
        denom = abs(est) if est != 0 else abs(truth)
        if denom > 0:
            rel_widths.append((hi - lo) / denom)
        abs_errors.append(abs(est - truth))
        signed_biases.append(est - truth)

        got_v = r.get("verdict")
        if got_v == "CANT_TELL":
            cant_tell_count += 1
        exp_v = r.get("expected_verdict")
        if exp_v in VERDICT_LABELS and got_v in VERDICT_LABELS:
            verdict_matrix[exp_v][got_v] += 1
            verdict_checked += 1
            if got_v in ("TRUE", "FALSE") and got_v != exp_v:
                false_confident += 1

    cov = (covered_count / n_eval) if n_eval > 0 else None
    w_lo, w_hi = wilson_interval_95(covered_count, n_eval)
    too_few = n_eval < MIN_HEADLINE_N

    failure_list = []
    if include_ids:
        for r in refusals:
            failure_list.append({"id": r.get("id"), "kind": "refusal", "reason": r.get("error", "")})
        for r in crashes:
            failure_list.append({"id": r.get("id"), "kind": "crash", "reason": r.get("error", "")})

    # Optional nominal interval coverage (50, 80, 95) for calibration chart (11b)
    calibration = {}
    for lvl in (50, 80, 95):
        key = f"ci_{lvl}"
        hit = 0
        tot = 0
        for r in ok_rows:
            iv = r.get("intervals", {}).get(str(lvl)) or r.get(key)
            if isinstance(iv, (list, tuple)) and len(iv) == 2:
                tot += 1
                if float(iv[0]) <= float(r["truth"]) <= float(iv[1]):
                    hit += 1
            elif lvl == 95:
                tot += 1
                if float(r["low"]) <= float(r["truth"]) <= float(r["high"]):
                    hit += 1
        calibration[str(lvl)] = {
            "nominal": lvl / 100.0,
            "covered": hit,
            "n": tot,
            "observed": (hit / tot) if tot > 0 else None,
        }

    return {
        "n": n_eval,
        "n_total": n_total,
        "too_few_cases": too_few,
        "message": "too few cases" if too_few else None,
        "covered": covered_count,
        "coverage": cov,
        "wilson_95": [w_lo, w_hi],
        "median_rel_width": statistics.median(rel_widths) if rel_widths else None,
        "median_abs_error": statistics.median(abs_errors) if abs_errors else None,
        "p90_abs_error": percentile(abs_errors, 0.90),
        "signed_bias": statistics.median(signed_biases) if signed_biases else None,
        "verdict_checked": verdict_checked,
        "verdict_table": verdict_matrix,
        "false_confident": false_confident,
        "cant_tell_rate": (cant_tell_count / n_eval) if n_eval > 0 else None,
        "refusals": len(refusals),
        "crashes": len(crashes),
        "failures": failure_list,
        "calibration": calibration,
    }


def _dedupe_cases(result_paths: list[Path]) -> list[dict]:
    """Load one or more bench result JSON files, keeping one entry per case ID (latest timestamp wins)."""
    by_id: dict[str, tuple[str, dict]] = {}
    for p in result_paths:
        data = json.loads(p.read_text(encoding="utf-8"))
        ts = str(data.get("timestamp", ""))
        cases = data.get("cases", [])
        if not isinstance(cases, list):
            raise ValueError(f"Invalid result file {p}: 'cases' must be a list")
        for c in cases:
            cid = str(c.get("id", "")).strip()
            if not cid:
                raise ValueError(f"Case missing 'id' in {p}")
            prev = by_id.get(cid)
            if prev is None or ts >= prev[0]:
                by_id[cid] = (ts, c)
    return [by_id[k][1] for k in sorted(by_id)]


def case_set_hash(records: list[dict]) -> str:
    ids = sorted(str(r.get("id", "")) for r in records)
    return hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()[:16]


def _summarize_domain(records: list[dict], *, include_ids: bool = True) -> dict:
    by_method: dict[str, list[dict]] = {}
    by_tag: dict[str, list[dict]] = {}
    by_split: dict[str, list[dict]] = {"holdout": [], "tune": []}
    for r in records:
        sp = classify_split(r)
        by_split[sp].append(r)
        by_method.setdefault(str(r.get("method", "unknown")), []).append(r)
        for t in r.get("tags", []):
            by_tag.setdefault(str(t), []).append(r)
    return {
        "overall": compute_bucket(records, include_ids=include_ids),
        "holdout": compute_bucket(by_split["holdout"], include_ids=include_ids),
        "tune": compute_bucket(by_split["tune"], include_ids=include_ids),
        "by_method": {k: compute_bucket(v, include_ids=include_ids) for k, v in sorted(by_method.items())},
        "by_tag": {k: compute_bucket(v, include_ids=include_ids) for k, v in sorted(by_tag.items())},
    }


def compute_scoreboard(result_paths: list[Path], *, private: bool = False) -> dict:
    """Compute separate real and synthetic scoreboards from deduplicated bench results."""
    all_cases = _dedupe_cases(result_paths)
    real_cases = [c for c in all_cases if classify_domain(c) == "real"]
    syn_cases = [c for c in all_cases if classify_domain(c) == "synthetic"]
    include_ids = not private

    return {
        "schema": 1,
        "method": "scoreboard-metrics",
        "private": private,
        "case_set_hash": case_set_hash(all_cases),
        "total_unique_cases": len(all_cases),
        "real": _summarize_domain(real_cases, include_ids=include_ids),
        "synthetic": _summarize_domain(syn_cases, include_ids=include_ids),
        "assumptions": [
            "real and synthetic cases are never pooled",
            "each unique case id is counted once (latest timestamp wins)",
            "headline coverage uses split='holdout' only and requires n >= 20",
        ],
        "warnings": [
            *(
                ["real holdout: too few cases (n < 20)"]
                if len([c for c in real_cases if classify_split(c) == "holdout" and c.get("status") == "ok"])
                < MIN_HEADLINE_N
                else []
            ),
            *(
                ["synthetic holdout: too few cases (n < 20)"]
                if len([c for c in syn_cases if classify_split(c) == "holdout" and c.get("status") == "ok"])
                < MIN_HEADLINE_N
                else []
            ),
        ],
    }


def cmd_compute(a: argparse.Namespace) -> None:
    paths = [Path(p) for p in a.results]
    for p in paths:
        if not p.is_file():
            print(f"Result file not found: {p}", file=sys.stderr)
            raise SystemExit(2)
    try:
        score = compute_scoreboard(paths, private=a.private)
    except (OSError, json.JSONDecodeError, ValueError, KeyError, TypeError) as exc:
        print(f"Failed to compute scoreboard: {exc}", file=sys.stderr)
        raise SystemExit(2)

    out_path = Path(a.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(score, indent=2) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(score, indent=2))
    else:
        for domain in ("real", "synthetic"):
            ov = score[domain]["holdout"]
            if ov["n"] == 0 and ov["n_total"] == 0:
                print(f"{domain}: n=0 (too few cases)")
            elif ov["too_few_cases"]:
                print(f"{domain} (holdout): n={ov['n']} — too few cases (covered {ov['covered']}/{ov['n']})")
            else:
                lo, hi = ov["wilson_95"]
                print(
                    f"{domain} (holdout): {ov['covered']}/{ov['n']} "
                    f"({ov['coverage'] * 100:.1f}%, 95% Wilson {lo * 100:.1f}%–{hi * 100:.1f}%)"
                )
        print(f"Saved scoreboard to {out_path}")


def main() -> None:
    p = argparse.ArgumentParser(description="Confidence scoreboard metrics for claim-detective.")
    s = p.add_subparsers(dest="cmd", required=True)

    c = s.add_parser("compute", help="Compute scoreboard metrics from bench result JSON file(s).")
    c.add_argument("results", nargs="+", help="One or more bench result JSON files.")
    c.add_argument("--out", required=True, help="Output scoreboard JSON path.")
    c.add_argument("--private", action="store_true", help="Omit case IDs and failure reasons (totals only).")
    c.add_argument("--json", action="store_true", help="Print scoreboard JSON to stdout.")

    a = p.parse_args()
    if a.cmd == "compute":
        cmd_compute(a)


if __name__ == "__main__":
    main()
