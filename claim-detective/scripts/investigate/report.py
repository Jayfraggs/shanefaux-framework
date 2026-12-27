#!/usr/bin/env python3
"""Case-file markdown report and video script generator (Packs 8.8a & 8.8b)."""
import argparse
import json
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.common import read_json  # noqa: E402

SECRET_PATTERNS = [
    re.compile(r"\b(?:GPS\w*|SerialNumber|LensSerialNumber|InternalSerialNumber|BodySerialNumber)\s*[:=]\s*[^\s,;]+", re.IGNORECASE),
    re.compile(r"\b(?:GPSLatitude|GPSLongitude|GPSPosition|SerialNumber|LensSerialNumber|InternalSerialNumber|BodySerialNumber)\b", re.IGNORECASE),
    re.compile(r"-?\d{1,3}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}"),  # raw lat,lon coordinates
]


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def _strip_private(text):
    out = str(text)
    for pat in SECRET_PATTERNS:
        out = pat.sub("[REDACTED]", out)
    return out


def _collect_numbers(obj, bucket):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        bucket.add(round(float(obj), 4))
        bucket.add(round(float(obj), 2))
        bucket.add(round(float(obj), 1))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if any(s in k.lower() for s in ("gps", "serial", "latitude", "longitude", "salt", "hash")):
                continue
            _collect_numbers(v, bucket)
    elif isinstance(obj, list):
        for item in obj:
            _collect_numbers(item, bucket)


def load_case_bundle(case_dir):
    cp = Path(case_dir)
    if not cp.is_dir():
        raise FileNotFoundError(f"Case directory not found: {cp}")
    case_json = read_json(cp / "case.json") if (cp / "case.json").is_file() else {"id": cp.name}
    runs = []
    runs_dir = cp / "runs"
    if runs_dir.is_dir():
        for rp in sorted(runs_dir.glob("*.json")):
            d = read_json(rp)
            d["_run_id"] = rp.stem
            runs.append(d)
    theories = read_json(cp / "theories.json") if (cp / "theories.json").is_file() else None
    budget = read_json(cp / "budget_result.json") if (cp / "budget_result.json").is_file() else None
    suspects = read_json(cp / "suspects.json") if (cp / "suspects.json").is_file() else None
    flips = read_json(cp / "flips.json") if (cp / "flips.json").is_file() else None
    witnesses = read_json(cp / "witnesses_compare.json") if (cp / "witnesses_compare.json").is_file() else None
    clues = read_json(cp / "clues.json") if (cp / "clues.json").is_file() else None
    forensics = read_json(cp / "forensics.json") if (cp / "forensics.json").is_file() else None
    return {
        "case": case_json,
        "runs": runs,
        "theories": theories,
        "budget": budget,
        "suspects": suspects,
        "flips": flips,
        "witnesses": witnesses,
        "clues": clues,
        "forensics": forensics,
    }


def verify_numbers_in_runs(numbers_to_check, bundle):
    """Fail if any asserted numeric claim is absent from the case's runs/results."""
    known = set()
    for r in bundle["runs"]:
        _collect_numbers(r, known)
    for key in ("budget", "suspects", "flips", "witnesses", "clues"):
        if bundle.get(key):
            _collect_numbers(bundle[key], known)
    missing = []
    for num in numbers_to_check:
        val = float(num)
        if not any(abs(val - k) <= 0.05 for k in known):
            missing.append(val)
    if missing:
        raise ValueError(f"report build failed: number(s) absent from case runs: {missing}")


def build_case_report(case_dir, assert_numbers=None):
    bundle = load_case_bundle(case_dir)
    if assert_numbers:
        verify_numbers_in_runs(assert_numbers, bundle)

    case_data = bundle["case"]
    runs = bundle["runs"]
    latest = runs[-1] if runs else None
    rid = latest["_run_id"] if latest else "none"

    budget = bundle["budget"]
    flips = bundle["flips"]
    suspects = bundle["suspects"]
    theories = bundle["theories"]
    witnesses = bundle["witnesses"]
    clues = bundle["clues"]
    forensics = bundle["forensics"]

    unit = (budget or latest or {}).get("unit", "")
    claim_val = (budget or latest or {}).get("claim")
    verdict = (budget or latest or {}).get("verdict") or "CANT_TELL"
    rob = (flips or {}).get("robustness") or (latest or {}).get("robustness") or "FRAGILE"
    rob_reason = (flips or {}).get("robustness_reason") or "not yet evaluated"
    blind = (latest or {}).get("blind_status") or "not_blind"

    lines = [f"# Case File: {case_data.get('id', Path(case_dir).name)}", ""]

    # 1. Claim
    lines.append("## 1. Claim")
    if claim_val is not None:
        lines.append(f"- Recorded claim: `{claim_val:g} {unit}` [run:{rid}]")
    elif case_data.get("claim_hash"):
        lines.append(f"- Claim sealed (not yet revealed); hash `{case_data['claim_hash'][:16]}...`")
    else:
        lines.append("- not done")
    lines.append("")

    # 2. Verdict
    lines.append("## 2. Verdict")
    if latest or budget:
        lines.append(f"- **Verdict:** `{verdict}` ({rob}: {_strip_private(rob_reason)})")
        lines.append(f"- **Blind status:** `{blind}`")
        lines.append(f"- Source: [run:{rid}]")
    else:
        lines.append("- not done")
    lines.append("")

    # 3. Estimate as seen and corrected
    lines.append("## 3. Estimate (As Seen and Corrected)")
    if budget and budget.get("as_seen") and budget.get("corrected"):
        s = budget["as_seen"]
        c = budget["corrected"]
        lines.append(f"- As seen: `{s['mid']:.2f} {s['unit']}` (`{s['low']:.2f}` to `{s['high']:.2f}`) [run:budget]")
        lines.append(f"- Corrected ({budget.get('quantity', 'value')}): `{c['mid']:.2f} {c['unit']}` (`{c['low']:.2f}` to `{c['high']:.2f}`) [run:budget]")
    elif latest and latest.get("estimate") is not None:
        lines.append(f"- As seen: `{latest['estimate']:.2f} {unit}` (`{latest['low']:.2f}` to `{latest['high']:.2f}`) [run:{rid}]")
        lines.append("- Corrected: not done")
    else:
        lines.append("- not done")
    lines.append("")

    # 4. Evidence
    lines.append("## 4. Evidence")
    media = case_data.get("media") or []
    if media or forensics:
        for m in media:
            lines.append(f"- Media: `{m['path']}` (sha256 `{m['sha256'][:16]}...`)")
        if forensics:
            priv = forensics.get("privacy") or {}
            loc_note = "location data present (redacted)" if priv.get("location_present") else "no location recorded"
            ser_note = "serial number present (redacted)" if priv.get("serial_numbers_present") else "no serial recorded"
            lines.append(f"- Metadata summary (recorded, never proven): {loc_note}; {ser_note}")
            for w in forensics.get("warnings") or []:
                lines.append(f"  - Warning: {_strip_private(w)}")
    else:
        lines.append("- not done")
    lines.append("")

    # 5. Error budget waterfall
    lines.append("## 5. Error Budget Waterfall")
    if budget and budget.get("waterfall"):
        lines.append("| Term | Op | Range | Shift | Width Added | Evidence |")
        lines.append("| --- | --- | --- | ---: | ---: | --- |")
        for row in budget["waterfall"]:
            lines.append(
                f"| `{row['id']}` | {row['op']} | {row['low']}..{row['high']} | "
                f"{row['typical_shift']:+.2f} | {row['width_added']:+.2f} | {row['evidence']} |"
            )
    else:
        lines.append("- not done")
    lines.append("")

    # 6. Biggest suspect and flip value
    lines.append("## 6. Biggest Suspect and Flip Value")
    if suspects or flips:
        for line in (suspects or {}).get("top_3") or []:
            lines.append(f"- {_strip_private(line)} [run:suspects]")
        for sf in (flips or {}).get("single_flips") or []:
            lines.append(f"- {_strip_private(sf['summary'])} [run:flips]")
    else:
        lines.append("- not done")
    lines.append("")

    # 7. Theory board
    lines.append("## 7. Theory Board")
    if theories and theories.get("theories"):
        for t in theories["theories"]:
            d = " [DISPUTED]" if t.get("disputed") else ""
            lines.append(f"- `{t['id']}`: **{t['status']}**{d} — {t['statement']}")
    else:
        lines.append("- not done")
    lines.append("")

    # 8. Witnesses
    lines.append("## 8. Witnesses")
    if witnesses:
        lines.append(f"- Status: `{witnesses.get('status')}` (verdict `{witnesses.get('verdict')}`) [run:witnesses]")
        for d in witnesses.get("dropped") or []:
            lines.append(f"  - Dropped `{d['id']}` (defect: {_strip_private(d['defect'])})")
    else:
        lines.append("- not done")
    lines.append("")

    # 9. Physics clues
    lines.append("## 9. Physics Clues")
    if clues:
        clist = clues.get("clues", clues) if isinstance(clues, dict) else clues
        for c in clist:
            lines.append(f"- `{c.get('method')}`: `{c.get('verdict_text', c.get('status'))}` [run:clues]")
    else:
        lines.append("- not done")
    lines.append("")

    # 10. What would change the verdict
    lines.append("## 10. What Would Change the Verdict")
    if flips and flips.get("single_flips"):
        for sf in flips["single_flips"]:
            lines.append(f"- {_strip_private(sf['summary'])}")
    else:
        lines.append("- not done")
    lines.append("")

    # 11. How to check it yourself
    lines.append("## 11. How to Check It Yourself")
    lines.append("- Re-run the scripts in `claim-detective/scripts/` against the hashed media listed above and compare with `cases/<id>/runs/`.")
    lines.append("- Check every assumption and try varying the largest suspect term.")
    lines.append("")

    return _strip_private("\n".join(lines))


def main():
    p = argparse.ArgumentParser(description="Build markdown case file report from case directory.")
    s = p.add_subparsers(dest="cmd", required=False)

    pb = s.add_parser("build", help="Build case.md from case directory.")
    pb.add_argument("case_dir")
    pb.add_argument("--out", required=True)
    pb.add_argument("--assert-number", type=float, action="append")

    # Also accept direct `report.py case/ --out case.md` form per 8.8a spec.
    if len(sys.argv) >= 2 and sys.argv[1] not in ("build", "-h", "--help"):
        direct = argparse.ArgumentParser(description="Build markdown case file report.")
        direct.add_argument("case_dir")
        direct.add_argument("--out", required=True)
        direct.add_argument("--assert-number", type=float, action="append")
        a = direct.parse_args()
    else:
        a = p.parse_args()
        if not getattr(a, "case_dir", None):
            p.print_help()
            raise SystemExit(2)

    try:
        md = build_case_report(a.case_dir, assert_numbers=a.assert_number)
    except (FileNotFoundError, ValueError) as exc:
        die(str(exc))

    out_p = Path(a.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(md, encoding="utf-8")
    print(f"Wrote case report to {out_p}")


if __name__ == "__main__":
    main()
