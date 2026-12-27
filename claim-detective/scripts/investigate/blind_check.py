#!/usr/bin/env python3
"""Blind-measuring leak checker, caption masker, and role-separation evaluator (Pack 8.6b)."""

import argparse
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

NUMBER_PATTERNS = [
    ("height-imperial", re.compile(r"(?<!\w)\d+\s*['\u2019]\s*(?:\d+\s*[\"”\u201d]?)?")),
    (
        "number-with-unit",
        re.compile(
            r"(?<!\w)\d+(?:\.\d+)?\s*(?:cm|mm|m|in|inch|inches|ft|foot|feet|kg|lb|lbs|mph|km/h|m/s|deg|°|%)\b",
            re.IGNORECASE,
        ),
    ),
    ("number", re.compile(r"(?<!\w)\d+(?:\.\d+)?(?!\w)")),
]

BIASED_WORDS = [
    "tall",
    "short",
    "huge",
    "tiny",
    "giant",
    "massive",
    "enormous",
    "fake",
    "hoax",
    "real",
    "lie",
    "lying",
    "busted",
    "debunk",
    "debunked",
    "impossible",
    "extraordinary",
    "crazy",
    "insane",
    "unbelievable",
    "exaggerated",
    "overstated",
    "understated",
    "claim",
    "claimed",
    "supposedly",
    "allegedly",
]

BIASED_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in BIASED_WORDS) + r")\b", re.IGNORECASE)


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def check_task_leaks(text):
    """Return list of {kind, match} leaks found in a neutral measurer task string."""
    leaks = []
    seen_spans = []

    def overlaps(span):
        return any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans)

    for kind, pat in NUMBER_PATTERNS:
        for m in pat.finditer(text):
            if not overlaps(m.span()):
                leaks.append({"kind": kind, "match": m.group(0).strip()})
                seen_spans.append(m.span())

    for m in BIASED_RE.finditer(text):
        if not overlaps(m.span()):
            leaks.append({"kind": "biased-word", "match": m.group(0)})
            seen_spans.append(m.span())

    return leaks


def evaluate_blind_status(intake_session=None, measurer_session=None, task_text=None, caption_visible=False):
    """Return ('blind' | 'not_blind', reasons[]). Only distinct clean roles qualify as blind."""
    reasons = []
    i_id = (intake_session or "").strip()
    m_id = (measurer_session or "").strip()
    if not i_id or not m_id:
        reasons.append("intake and measurer session IDs not both provided")
    elif i_id == m_id:
        reasons.append("same session performed intake and measurement")
    if caption_visible:
        reasons.append("claim caption is visible on unmasked media")
    if task_text is None or not str(task_text).strip():
        reasons.append("neutral task text not recorded")
    else:
        leaks = check_task_leaks(str(task_text))
        if leaks:
            matches = ", ".join(repr(x["match"]) for x in leaks)
            reasons.append(f"neutral task leaked claim info: {matches}")
    return ("blind" if not reasons else "not_blind"), reasons


def mask_caption_region(src_path, box, out_path):
    """Mask a caption box (x1,y1,x2,y2) on a copy of the image; never mutates original."""
    src = Path(src_path)
    out = Path(out_path)
    if not src.is_file():
        raise FileNotFoundError(f"Image not found: {src}")
    if src.resolve() == out.resolve():
        raise ValueError("output path must be a copy, not the original image")
    x1, y1, x2, y2 = box
    if x2 <= x1 or y2 <= y1:
        raise ValueError("box must satisfy x2 > x1 and y2 > y1")
    im = Image.open(src).convert("RGB")
    draw = ImageDraw.Draw(im)
    draw.rectangle((x1, y1, x2, y2), fill=(0, 0, 0))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    return out


def parse_box(s):
    parts = s.split(",")
    if len(parts) != 4:
        raise argparse.ArgumentTypeError(f"expected x1,y1,x2,y2, got {s!r}")
    try:
        return tuple(float(v) for v in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid box {s!r}") from exc


def cmd_check_task(a):
    text = Path(a.file).read_text(encoding="utf-8") if a.file else (a.text or "")
    if not text.strip():
        die("Provide --text or --file with a non-empty task description")
    leaks = check_task_leaks(text)
    clean = len(leaks) == 0
    res = {
        "schema": 1,
        "method": "blind-task-check",
        "clean": clean,
        "leaks": leaks,
        "blind_status": "blind" if clean else "not_blind",
        "assumptions": ["regex check catches numbers and common biased words, not subtle indirect hints"],
        "warnings": [] if clean else [f"found {len(leaks)} potential claim leak(s) in task"],
    }
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        if clean:
            print("OK: no obvious numbers or biased words detected")
        else:
            print("LEAK FOUND: " + ", ".join(f"{x['kind']}={x['match']!r}" for x in leaks))
    if not clean:
        raise SystemExit(2)


def cmd_mask(a):
    try:
        out = mask_caption_region(a.image, a.box, a.out)
    except (FileNotFoundError, ValueError) as exc:
        die(str(exc))
    res = {
        "schema": 1,
        "method": "blind-mask-caption",
        "image": str(a.image),
        "out": str(out),
        "box": list(a.box),
    }
    print(json.dumps(res) if a.json else f"Masked copy saved to {out}")


def cmd_status(a):
    status, reasons = evaluate_blind_status(
        intake_session=a.intake_session,
        measurer_session=a.measurer_session,
        task_text=a.task,
        caption_visible=a.caption_visible,
    )
    res = {
        "schema": 1,
        "method": "blind-status",
        "blind_status": status,
        "reasons": reasons,
    }
    print(json.dumps(res, indent=2) if a.json else f"{status}" + (f": {'; '.join(reasons)}" if reasons else ""))


def main():
    p = argparse.ArgumentParser(description="Blind-agent leak checks and caption masking.")
    s = p.add_subparsers(dest="cmd", required=True)

    pc = s.add_parser("check-task", help="Check a neutral task string for numbers or biased words.")
    pc.add_argument("--text")
    pc.add_argument("--file")
    pc.add_argument("--json", action="store_true")

    pm = s.add_parser("mask-caption", help="Mask a caption rectangle on a copy of the media.")
    pm.add_argument("--image", required=True)
    pm.add_argument("--box", type=parse_box, required=True)
    pm.add_argument("--out", required=True)
    pm.add_argument("--json", action="store_true")

    ps = s.add_parser("status", help="Evaluate whether a run qualifies as blind or not_blind.")
    ps.add_argument("--intake-session")
    ps.add_argument("--measurer-session")
    ps.add_argument("--task")
    ps.add_argument("--caption-visible", action="store_true")
    ps.add_argument("--json", action="store_true")

    a = p.parse_args()
    if a.cmd == "check-task":
        cmd_check_task(a)
    elif a.cmd == "mask-caption":
        cmd_mask(a)
    else:
        cmd_status(a)


if __name__ == "__main__":
    main()
