#!/usr/bin/env python3
"""Confidence scoreboard metrics and reporting for claim-detective (Pack 11a & 11b)."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import statistics
import subprocess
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


def _git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return "unknown"


def suggest_error_terms(bucket: dict, by_method: dict | None = None) -> list[str]:
    """Suggest error terms to review when observed 95% coverage is under 90%. Never alters ranges."""
    cov = bucket.get("coverage")
    if cov is None or cov >= 0.90:
        return []
    tips = [
        "Observed 95% coverage is below 90% — review error-term assumptions manually (ranges are never changed automatically):",
    ]
    bias = bucket.get("signed_bias")
    if bias is not None and abs(bias) > 0:
        tips.append(
            "- Check for systematic bias (horizon line offset, camera tilt, footwear, or reference-size error)."
        )
    if by_method:
        if "depth" in by_method and (by_method["depth"].get("coverage") or 1.0) < 0.90:
            tips.append("- `depth`: consider reviewing `--horizon-err` and `--err` (click error).")
        if "plane" in by_method and (by_method["plane"].get("coverage") or 1.0) < 0.90:
            tips.append(
                "- `plane`: consider reviewing `--tol` (reference size tolerance) and same-distance assumption."
            )
        if "homography" in by_method and (by_method["homography"].get("coverage") or 1.0) < 0.90:
            tips.append("- `homography`: consider reviewing corner click `--err` and wide-angle lens distortion.")
    if len(tips) == 1:
        tips.append(
            "- Consider reviewing click error (`--err`), reference tolerance (`--tol`), and horizon/camera error."
        )
    return tips


def append_history(history_path: Path, score: dict, *, commit: str | None = None, date_str: str | None = None) -> dict:
    """Append scoreboard snapshot to history.jsonl and report if case_set_hash changed."""
    prior: list[dict] = []
    if history_path.is_file():
        for line in history_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                prior.append(json.loads(line))

    cur_hash = score["case_set_hash"]
    changed = bool(prior and prior[-1].get("case_set_hash") != cur_hash)
    prev_hash = prior[-1].get("case_set_hash") if prior else None
    entry = {
        "date": date_str or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": commit or _git_commit(),
        "case_set_hash": cur_hash,
        "real_holdout_n": score["real"]["holdout"]["n"],
        "real_holdout_coverage": score["real"]["holdout"]["coverage"],
        "synthetic_holdout_n": score["synthetic"]["holdout"]["n"],
        "synthetic_holdout_coverage": score["synthetic"]["holdout"]["coverage"],
        "false_confident_real": score["real"]["holdout"]["false_confident"],
        "false_confident_synthetic": score["synthetic"]["holdout"]["false_confident"],
    }
    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    return {"entry": entry, "case_set_changed": changed, "previous_hash": prev_hash, "history_count": len(prior) + 1}


def render_calibration_chart(
    calibration: dict, out_path: Path, title: str = "Calibration: Nominal vs Observed Coverage"
) -> Path:
    """Render a clean RGB PNG calibration plot (nominal 50, 80, 95% vs observed coverage) using Pillow."""
    from PIL import Image, ImageDraw

    w, h = 640, 440
    left, right, top, bottom = 80, 40, 60, 70
    pw, ph = w - left - right, h - top - bottom
    im = Image.new("RGB", (w, h), (17, 19, 24))
    d = ImageDraw.Draw(im)

    d.text((left, 20), title, fill=(241, 245, 249))

    # Grid and axes
    for pct in (0, 25, 50, 75, 100):
        y = top + ph - (pct / 100.0) * ph
        d.line([(left, y), (left + pw, y)], fill=(45, 55, 72), width=1)
        d.text((left - 44, y - 6), f"{pct}%", fill=(148, 163, 184))
    for pct in (50, 80, 95):
        x = left + (pct / 100.0) * pw
        d.line([(x, top), (x, top + ph)], fill=(45, 55, 72), width=1)
        d.text((x - 12, top + ph + 12), f"{pct}%", fill=(148, 163, 184))

    d.rectangle([(left, top), (left + pw, top + ph)], outline=(100, 116, 139), width=2)
    # Ideal diagonal
    d.line([(left, top + ph), (left + pw, top)], fill=(100, 116, 139), width=2)

    pts = []
    for lvl in ("50", "80", "95"):
        row = calibration.get(lvl, {})
        obs = row.get("observed")
        nom = row.get("nominal", int(lvl) / 100.0)
        if obs is not None:
            px = left + nom * pw
            py = top + ph - obs * ph
            pts.append((px, py, lvl, obs, row.get("n", 0)))

    if len(pts) >= 2:
        d.line([(p[0], p[1]) for p in pts], fill=(0, 229, 255), width=3)
    for px, py, lvl, obs, n_obs in pts:
        d.ellipse([(px - 6, py - 6), (px + 6, py + 6)], fill=(255, 214, 0), outline=(17, 19, 24), width=2)
        d.text((px - 22, max(top + 2, py - 20)), f"{obs * 100:.0f}% (n={n_obs})", fill=(255, 214, 0))

    d.text((left + pw // 2 - 60, h - 30), "Nominal coverage", fill=(203, 213, 225))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, format="PNG")
    return out_path


def _fmt_pct(val: float | None) -> str:
    return "n/a" if val is None else f"{val * 100:.1f}%"


def _fmt_num(val: float | None) -> str:
    return "n/a" if val is None else f"{val:.3g}"


def format_scoreboard_markdown(score: dict, *, history_info: dict | None = None) -> str:
    """Format SCOREBOARD.md without leaking private case IDs or failure strings."""
    rh = score["real"]["holdout"]
    sh = score["synthetic"]["holdout"]
    lines = ["# Confidence Scoreboard", ""]

    if rh["n"] == 0:
        headline = "Truth inside the 95% range in 0 of 0 held-out real cases (too few cases — no percentage headline)."
    elif rh["too_few_cases"]:
        headline = (
            f"Truth inside the 95% range in {rh['covered']} of {rh['n']} held-out real cases "
            "(too few cases — no percentage headline)."
        )
    else:
        wlo, whi = rh["wilson_95"]
        headline = (
            f"Truth inside the 95% range in {rh['covered']} of {rh['n']} held-out real cases "
            f"({_fmt_pct(rh['coverage'])}, 95% Wilson interval {_fmt_pct(wlo)} to {_fmt_pct(whi)})."
        )
    lines.extend([f"**{headline}**", ""])

    if history_info and history_info.get("case_set_changed"):
        lines.extend(
            [
                f"> **Warning:** case set changed (`{history_info['previous_hash']}` -> `{score['case_set_hash']}`). "
                "Do not compare trends across different case sets without accounting for the change.",
                "",
            ]
        )

    lines.extend(
        [
            "## Holdout Summary (Real and Synthetic Separated)",
            "",
            "| Domain | n | Covered | Coverage | 95% Wilson | Median Rel Width | Median Abs Err | P90 Abs Err | Signed Bias | False-Confident | CANT_TELL Rate | Refusals | Crashes |",
            "| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for label, b in (("Real (holdout)", rh), ("Synthetic (holdout)", sh)):
        wlo, whi = b["wilson_95"]
        cov_s = "too few cases" if b["too_few_cases"] else _fmt_pct(b["coverage"])
        wil_s = "n/a" if wlo is None else f"{_fmt_pct(wlo)}–{_fmt_pct(whi)}"
        lines.append(
            f"| {label} | {b['n']} | {b['covered']} | {cov_s} | {wil_s} | "
            f"{_fmt_num(b['median_rel_width'])} | {_fmt_num(b['median_abs_error'])} | "
            f"{_fmt_num(b['p90_abs_error'])} | {_fmt_num(b['signed_bias'])} | "
            f"{b['false_confident']} | {_fmt_pct(b['cant_tell_rate'])} | {b['refusals']} | {b['crashes']} |"
        )
    lines.append("")

    # Suggestions if holdout coverage < 90%
    for label, dom in (("Real", score["real"]), ("Synthetic", score["synthetic"])):
        tips = suggest_error_terms(dom["holdout"], dom.get("by_method"))
        if tips:
            lines.append(f"## Review Suggestions ({label})")
            lines.append("")
            lines.extend(tips)
            lines.append("")

    # Calibration table
    cal_source = rh["calibration"] if rh["n"] > 0 else sh["calibration"]
    lines.extend(
        [
            "## Calibration",
            "",
            "| Nominal | Covered | n | Observed |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for lvl in ("50", "80", "95"):
        row = cal_source.get(lvl, {})
        lines.append(f"| {lvl}% | {row.get('covered', 0)} | {row.get('n', 0)} | {_fmt_pct(row.get('observed'))} |")
    lines.append("")
    lines.append(f"Case-set hash: `{score['case_set_hash']}` (totals only for private data).")
    return "\n".join(lines) + "\n"


def cmd_report(a: argparse.Namespace) -> None:
    sp = Path(a.score)
    if not sp.is_file():
        print(f"Scoreboard file not found: {sp}", file=sys.stderr)
        raise SystemExit(2)
    try:
        score = json.loads(sp.read_text(encoding="utf-8"))
        _ = score["real"]["holdout"]
        _ = score["synthetic"]["holdout"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(f"Invalid scoreboard file {sp}: {exc}", file=sys.stderr)
        raise SystemExit(2)

    hist_info = None
    if a.history:
        hist_info = append_history(Path(a.history), score, commit=a.commit, date_str=a.date)

    md = format_scoreboard_markdown(score, history_info=hist_info)
    out_md = Path(a.out)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(md, encoding="utf-8")

    chart_path = Path(a.chart) if a.chart else out_md.with_suffix(".png")
    cal_bucket = score["real"]["holdout"] if score["real"]["holdout"]["n"] > 0 else score["synthetic"]["holdout"]
    render_calibration_chart(cal_bucket["calibration"], chart_path)

    if a.json:
        print(json.dumps({"report": str(out_md), "chart": str(chart_path), "history": hist_info}, indent=2))
    else:
        print(f"Wrote report to {out_md} and calibration chart to {chart_path}")


def main() -> None:
    p = argparse.ArgumentParser(description="Confidence scoreboard metrics and reporting for claim-detective.")
    s = p.add_subparsers(dest="cmd", required=True)

    c = s.add_parser("compute", help="Compute scoreboard metrics from bench result JSON file(s).")
    c.add_argument("results", nargs="+", help="One or more bench result JSON files.")
    c.add_argument("--out", required=True, help="Output scoreboard JSON path.")
    c.add_argument("--private", action="store_true", help="Omit case IDs and failure reasons (totals only).")
    c.add_argument("--json", action="store_true", help="Print scoreboard JSON to stdout.")

    r = s.add_parser("report", help="Render SCOREBOARD.md, calibration PNG chart, and optional history.jsonl.")
    r.add_argument("score", help="Input scoreboard JSON created by `compute`.")
    r.add_argument("--out", required=True, help="Output Markdown report path.")
    r.add_argument("--chart", help="Output PNG calibration chart path (defaults to <out>.png).")
    r.add_argument("--history", help="Optional history.jsonl path to append snapshot and check case-set hash.")
    r.add_argument("--commit", help="Optional git commit label override for history.")
    r.add_argument("--date", help="Optional ISO date string override for history.")
    r.add_argument("--json", action="store_true", help="Print summary JSON to stdout.")

    a = p.parse_args()
    if a.cmd == "compute":
        cmd_compute(a)
    else:
        cmd_report(a)


if __name__ == "__main__":
    main()
