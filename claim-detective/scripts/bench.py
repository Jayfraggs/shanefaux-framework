#!/usr/bin/env python3
"""Benchmark runner and comparator for claim-detective measurement tools."""

import argparse
import datetime as dt
import json
import statistics
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CASES_DIR = BASE_DIR / "bench" / "cases"
DEFAULT_RESULTS_DIR = BASE_DIR / "bench" / "results"
DEFAULT_MEASURE = BASE_DIR / "scripts" / "measure.py"
DEFAULT_RECTIFY = BASE_DIR / "scripts" / "rectify.py"
DEFAULT_PHYSICS = BASE_DIR / "scripts" / "physics.py"


def fmt_point(pt):
    if not isinstance(pt, (list, tuple)) or len(pt) != 2:
        raise ValueError(f"point must be a 2-element list, got {pt!r}")
    return f"{pt[0]},{pt[1]}"


def resolve_case_image(image_field, cases_dir):
    p = Path(image_field)
    if p.is_absolute():
        return p
    if cases_dir is not None:
        for base in (Path(cases_dir).parent, Path(cases_dir)):
            cand = base / p
            if cand.is_file():
                return cand
    return BASE_DIR / "bench" / p


def build_command(measure_script, case, cases_dir=None):
    method = case["method"]
    args = case["args"]
    if method in ("projectile", "collision", "buoyancy"):
        physics_script = Path(measure_script).with_name("physics.py")
        if not physics_script.is_file():
            physics_script = DEFAULT_PHYSICS
        cmd = [sys.executable, str(physics_script), method, "--json"]
        if "claim" in case and case["claim"] is not None:
            cmd.append(f"--claim={case['claim']}")
        for k, v in args.items():
            if v is None:
                continue
            flag = "--" + k.replace("_", "-")
            if isinstance(v, bool):
                if v:
                    cmd.append(flag)
            else:
                cmd.append(f"{flag}={v}")
        return cmd

    if method == "homography":
        rectify_script = Path(measure_script).with_name("rectify.py")
        if not rectify_script.is_file():
            rectify_script = DEFAULT_RECTIFY
        img_path = resolve_case_image(case["image"], cases_dir)
        corners_str = " ".join(fmt_point(pt) for pt in args["corners"])
        measure_str = " ".join(fmt_point(pt) for pt in args["measure"])
        cmd = [
            sys.executable,
            str(rectify_script),
            "--json",
            f"--image={img_path}",
            f"--corners={corners_str}",
            f"--width={args['width']}",
            f"--height={args['height']}",
            f"--measure={measure_str}",
        ]
        if "unit" in case and case["unit"] is not None:
            cmd.append(f"--unit={case['unit']}")
        if "claim" in case and case["claim"] is not None:
            cmd.append(f"--claim={case['claim']}")
        for opt in ("err", "tol", "seed", "runs"):
            if opt in args and args[opt] is not None:
                cmd.append(f"--{opt}={args[opt]}")
        if args.get("wide_angle"):
            cmd.append("--wide-angle")
        return cmd

    cmd = [sys.executable, str(measure_script), method, "--json"]
    if "unit" in case and case["unit"] is not None:
        cmd.append(f"--unit={case['unit']}")
    if "claim" in case and case["claim"] is not None:
        cmd.append(f"--claim={case['claim']}")

    if method in ("plane", "depth"):
        for key in ("ref",):
            cmd.append(f"--{key}={args[key]}")
        for key in ("ref_top", "ref_base", "top", "base"):
            cmd.append(f"--{key.replace('_', '-')}={fmt_point(args[key])}")
        for opt in ("err", "tol"):
            if opt in args and args[opt] is not None:
                cmd.append(f"--{opt}={args[opt]}")
        if method == "depth":
            cmd.append(f"--horizon={args['horizon']}")
            if "horizon_err" in args and args["horizon_err"] is not None:
                cmd.append(f"--horizon-err={args['horizon_err']}")
    elif method == "fall":
        cmd.extend([f"--frames={args['frames']}", f"--fps={args['fps']}"])
    else:
        raise ValueError(f"unsupported method: {method!r}")
    return cmd


def load_cases(cases_dir, tag=None):
    cases_path = Path(cases_dir)
    if not cases_path.is_dir():
        print(f"Cases directory not found: {cases_path}", file=sys.stderr)
        raise SystemExit(2)
    files = sorted(cases_path.glob("*.json"))
    cases = []
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Failed to read case {path}: {exc}", file=sys.stderr)
            raise SystemExit(2)
        for required in ("id", "method", "args", "truth"):
            if required not in data:
                print(f"Case {path} missing required field {required!r}", file=sys.stderr)
                raise SystemExit(2)
        if tag is not None and tag not in data.get("tags", []):
            continue
        cases.append(data)
    return cases


def compute_metrics(records):
    succeeded = [r for r in records if r["status"] == "ok"]
    failures = [
        {
            "id": r["id"],
            "method": r["method"],
            "tags": r["tags"],
            "reason": r["error"],
            "exit_code": r["exit_code"],
        }
        for r in records
        if r["status"] != "ok"
    ]
    abs_pct_errors = [r["abs_pct_error"] for r in succeeded if r["abs_pct_error"] is not None]
    covered = [r["covered"] for r in succeeded]
    verdict_checked = [r for r in succeeded if r.get("expected_verdict") is not None]
    verdict_ok = [r for r in verdict_checked if r["verdict"] == r["expected_verdict"]]
    false_confident = sum(
        1 for r in verdict_checked if r["verdict"] in ("TRUE", "FALSE") and r["verdict"] != r["expected_verdict"]
    )
    return {
        "count": len(records),
        "succeeded": len(succeeded),
        "failed": len(failures),
        "median_abs_pct_error": statistics.median(abs_pct_errors) if abs_pct_errors else None,
        "worst_abs_pct_error": max(abs_pct_errors) if abs_pct_errors else None,
        "coverage": (sum(1 for c in covered if c) / len(covered)) if covered else None,
        "verdict_accuracy": (len(verdict_ok) / len(verdict_checked)) if verdict_checked else None,
        "verdict_checked": len(verdict_checked),
        "false_confident": false_confident,
        "failures": failures,
    }


def summarize(records):
    by_method = {}
    by_tag = {}
    for r in records:
        by_method.setdefault(r["method"], []).append(r)
        for t in r.get("tags", []):
            by_tag.setdefault(t, []).append(r)
    return {
        "overall": compute_metrics(records),
        "by_method": {k: compute_metrics(v) for k, v in sorted(by_method.items())},
        "by_tag": {k: compute_metrics(v) for k, v in sorted(by_tag.items())},
    }


def run_case(measure_script, case, cases_dir=None):
    base = {
        "id": case["id"],
        "method": case["method"],
        "tags": list(case.get("tags", [])),
        "truth": case["truth"],
        "claim": case.get("claim"),
        "expected_verdict": case.get("expected_verdict"),
        "unit": case.get("unit"),
    }
    try:
        cmd = build_command(measure_script, case, cases_dir=cases_dir)
    except (KeyError, ValueError) as exc:
        return {**base, "status": "error", "exit_code": None, "error": f"bad case args: {exc}"}

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except Exception as exc:
        return {**base, "status": "error", "exit_code": None, "error": str(exc)}

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
        return {**base, "status": "error", "exit_code": proc.returncode, "error": err}

    try:
        out = json.loads(proc.stdout)
        est = float(out["estimate"])
        lo = float(out["low"])
        hi = float(out["high"])
        verd = out["verdict"]
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        return {**base, "status": "error", "exit_code": proc.returncode, "error": f"invalid JSON output: {exc}"}

    truth = float(case["truth"])
    abs_pct_error = (abs(est - truth) / abs(truth) * 100.0) if truth != 0 else None
    return {
        **base,
        "status": "ok",
        "exit_code": 0,
        "estimate": est,
        "low": lo,
        "high": hi,
        "verdict": verd,
        "abs_pct_error": abs_pct_error,
        "covered": lo <= truth <= hi,
        "assumptions": out.get("assumptions", []),
        "warnings": out.get("warnings", []),
    }


def fmt_pct(val):
    return "n/a" if val is None else f"{val:.2f}%"


def fmt_share(val):
    return "n/a" if val is None else f"{val * 100:.1f}%"


def print_metrics_block(label, m):
    print(
        f"  {label:<18} n={m['count']:<3} ok={m['succeeded']:<3} fail={m['failed']:<2} "
        f"med={fmt_pct(m['median_abs_pct_error']):<7} worst={fmt_pct(m['worst_abs_pct_error']):<7} "
        f"cov={fmt_share(m['coverage']):<6} vacc={fmt_share(m['verdict_accuracy']):<6} "
        f"fc={m['false_confident']}"
    )


def print_report(payload):
    s = payload["summary"]
    print(f"Bench run: {payload['timestamp']} ({len(payload['cases'])} cases)")
    print_metrics_block("OVERALL", s["overall"])
    if s["by_method"]:
        print("By method:")
        for k, m in s["by_method"].items():
            print_metrics_block(k, m)
    if s["by_tag"]:
        print("By tag:")
        for k, m in s["by_tag"].items():
            print_metrics_block(k, m)
    failures = s["overall"]["failures"]
    if failures:
        print("Failures:")
        for f in failures:
            print(f"  - {f['id']} ({f['method']}): {f['reason']}")


def cmd_run(a):
    cases = load_cases(a.cases_dir, tag=a.tag)
    if not cases:
        msg = f"No cases found in {a.cases_dir}" + (f" with tag {a.tag!r}" if a.tag else "")
        print(msg, file=sys.stderr)
        raise SystemExit(2)
    measure_script = Path(a.measure)
    if not measure_script.is_file():
        print(f"Measure script not found: {measure_script}", file=sys.stderr)
        raise SystemExit(2)

    records = [run_case(measure_script, case, cases_dir=a.cases_dir) for case in cases]
    now = dt.datetime.now(dt.timezone.utc)
    ts = now.strftime("%Y%m%dT%H%M%S_%fZ")
    payload = {
        "schema": 1,
        "timestamp": ts,
        "tag_filter": a.tag,
        "measure_script": str(measure_script),
        "summary": summarize(records),
        "cases": records,
    }

    results_dir = Path(a.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / f"{ts}.json"
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    payload["saved_to"] = str(out_path)

    if a.json:
        print(json.dumps(payload, indent=2))
    else:
        print_report(payload)
        print(f"Saved to {out_path}")


def load_result(path_str):
    p = Path(path_str)
    if not p.is_file():
        print(f"Result file not found: {p}", file=sys.stderr)
        raise SystemExit(2)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        _ = data["summary"]["overall"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(f"Invalid result file {p}: {exc}", file=sys.stderr)
        raise SystemExit(2)
    return data


def cmd_compare(a):
    old = load_result(a.old)
    new = load_result(a.new)
    om = old["summary"]["overall"]
    nm = new["summary"]["overall"]

    fc_delta = nm["false_confident"] - om["false_confident"]
    med_old = om["median_abs_pct_error"]
    med_new = nm["median_abs_pct_error"]
    if med_old is not None and med_new is not None:
        med_delta = med_new - med_old
    else:
        med_delta = None

    regressed = False
    reasons = []
    if fc_delta > 0:
        regressed = True
        reasons.append(f"false-confident rose from {om['false_confident']} to {nm['false_confident']}")
    if med_delta is not None and med_delta > 0.5:
        regressed = True
        reasons.append(f"median abs pct error worsened by {med_delta:.2f} points ({med_old:.2f}% -> {med_new:.2f}%)")
    if med_old is not None and med_new is None:
        regressed = True
        reasons.append("new run produced no valid median error")

    print(f"Compare: {a.old} -> {a.new}")
    print(f"  false_confident:      {om['false_confident']} -> {nm['false_confident']} (delta {fc_delta:+d})")
    print(
        f"  median_abs_pct_error: {fmt_pct(med_old)} -> {fmt_pct(med_new)}"
        + (f" (delta {med_delta:+.2f} pp)" if med_delta is not None else "")
    )
    print(f"  worst_abs_pct_error:  {fmt_pct(om['worst_abs_pct_error'])} -> {fmt_pct(nm['worst_abs_pct_error'])}")
    print(f"  coverage:             {fmt_share(om['coverage'])} -> {fmt_share(nm['coverage'])}")
    print(f"  verdict_accuracy:     {fmt_share(om['verdict_accuracy'])} -> {fmt_share(nm['verdict_accuracy'])}")
    print(f"  failures:             {om['failed']} -> {nm['failed']}")

    if regressed:
        print("REGRESSION: " + "; ".join(reasons))
        raise SystemExit(1)
    print("OK: no regression")


def format_totals_summary(payload, label="Benchmark totals"):
    """Render aggregate metrics only — never case IDs, paths, or per-case values."""
    m = payload["summary"]["overall"]
    lines = [
        f"### {label}",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Cases | {m['count']} |",
        f"| Succeeded | {m['succeeded']} |",
        f"| Failed | {m['failed']} |",
        f"| Median abs % error | {fmt_pct(m['median_abs_pct_error'])} |",
        f"| Worst abs % error | {fmt_pct(m['worst_abs_pct_error'])} |",
        f"| 95% coverage | {fmt_share(m['coverage'])} |",
        f"| Verdict accuracy | {fmt_share(m['verdict_accuracy'])} |",
        f"| False-confident | {m['false_confident']} |",
    ]
    return "\n".join(lines) + "\n"


def cmd_summary(a):
    data = load_result(a.result)
    sys.stdout.write(format_totals_summary(data, label=a.label))


def main():
    p = argparse.ArgumentParser(description="Benchmark runner for claim-detective.")
    s = p.add_subparsers(dest="cmd", required=True)

    r = s.add_parser("run", help="Run benchmark cases and save results.")
    r.add_argument("--tag", help="Only run cases containing this tag.")
    r.add_argument("--json", action="store_true", help="Print JSON output.")
    r.add_argument("--cases-dir", default=str(DEFAULT_CASES_DIR))
    r.add_argument("--results-dir", default=str(DEFAULT_RESULTS_DIR))
    r.add_argument("--measure", default=str(DEFAULT_MEASURE))

    c = s.add_parser("compare", help="Compare two saved benchmark result files.")
    c.add_argument("old")
    c.add_argument("new")

    sm = s.add_parser("summary", help="Print aggregate-only Markdown summary (no case IDs or paths).")
    sm.add_argument("result")
    sm.add_argument("--label", default="Benchmark totals")

    a = p.parse_args()
    if a.cmd == "run":
        cmd_run(a)
    elif a.cmd == "compare":
        cmd_compare(a)
    else:
        cmd_summary(a)


if __name__ == "__main__":
    main()
