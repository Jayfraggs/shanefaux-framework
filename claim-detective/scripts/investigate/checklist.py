#!/usr/bin/env python3
"""Build error-budget terms from the visibility checklist (Pack 8.1b)."""

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CORRECTIONS = SCRIPTS_DIR.parent / "references" / "corrections.json"
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.common import read_json, write_json  # noqa: E402


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def build_terms_from_checklist(checklist, corrections_path=DEFAULT_CORRECTIONS):
    """Map seen/not_visible checklist answers into budget terms, warnings, and force_cant_tell."""
    table = read_json(corrections_path)["terms"]
    terms = []
    warnings = []
    force_cant_tell = False

    def add_term(key, evidence, basis):
        row = table[key]
        terms.append(
            {
                "id": key,
                "op": row["op"],
                "low": float(row["low"]),
                "high": float(row["high"]),
                "basis": basis,
                "evidence": evidence,
                "source": row.get("source", "assumption"),
            }
        )

    # Feet and floor contact
    feet_vis = checklist.get("feet_visible", "not_visible")
    floor_vis = checklist.get("floor_contact_visible", "not_visible")
    if feet_vis != "seen" or floor_vis != "seen":
        force_cant_tell = True
        warnings.append(
            "hidden feet or floor contact: height verdict forced to CANT_TELL "
            "(need a full-body photo showing shoes and ground contact)"
        )

    # Footwear (never becomes zero when not visible)
    fw = str(checklist.get("footwear", "not_visible")).strip().lower()
    if fw == "barefoot":
        pass
    elif fw in ("flat_shoes", "sneakers"):
        add_term("flat_shoes", "seen", "flat shoes/sneakers visible")
    elif fw == "boots":
        add_term("boots", "seen", "boots visible")
    elif fw in ("heels", "platforms", "heels_platforms"):
        add_term("heels_platforms", "inferred", "heels/platforms visible; ask and measure against the shoe")
        warnings.append("heels/platforms visible: measure shoe height directly")
    else:
        add_term("footwear_unknown", "unknown", "footwear not visible; widened to cover barefoot through boots")
        warnings.append("footwear not visible: range widened (never assumed zero)")

    # Hair and headwear
    hair = str(checklist.get("hair", "not_visible")).strip().lower()
    if hair != "none":
        add_term("hair", "seen" if hair == "seen" else "unknown", f"hair above skull ({hair})")
    headwear = str(checklist.get("headwear", "none")).strip().lower()
    if headwear == "seen":
        add_term("headwear", "seen", "hat or helmet visible")
    elif headwear == "not_visible":
        add_term("headwear", "unknown", "headwear not visible; widened range")

    # Posture
    knees = str(checklist.get("knees_straight", "not_visible")).strip().lower()
    weight = str(checklist.get("weight_both_feet", "not_visible")).strip().lower()
    head = str(checklist.get("head_level", "not_visible")).strip().lower()
    if knees == "no" or weight == "no":
        add_term("bent_leg_leaning", "seen", "bent knee or weight shifted off both feet")
        force_cant_tell = True
        warnings.append("one leg bent or leaning: measure directly or keep CANT_TELL")
    elif knees != "seen" or weight != "seen" or head != "seen":
        add_term("slouch", "unknown", "posture/head level not fully visible; widened slouch allowance")

    # Loose clothing hiding joints/feet
    loose = str(checklist.get("loose_clothing", "no")).strip().lower()
    if loose == "seen":
        warnings.append("loose clothing hides joints or feet; confirm measurement endpoints")

    # Camera cues
    cam_pos = str(checklist.get("camera_position", "level")).strip().lower()
    if cam_pos in ("above", "below", "not_visible"):
        warnings.append(f"camera position is {cam_pos}; check perspective impact")
    tilt = str(checklist.get("verticals_converging", "no")).strip().lower()
    if tilt in ("seen", "yes", "not_visible"):
        warnings.append("camera tilt detected or unknown: breaks level-camera depth method; prefer plane or rectify")
    edge = str(checklist.get("near_frame_edge", "no")).strip().lower()
    if edge in ("seen", "yes", "not_visible"):
        warnings.append("subject near frame edge or unknown: lens distortion may bend lines")

    # Optional time of day
    if checklist.get("include_time_of_day", False):
        add_term("time_of_day", "inferred", "time-of-day diurnal variation (not recorded)")

    return {
        "schema": 1,
        "terms": terms,
        "warnings": warnings,
        "force_cant_tell": force_cant_tell,
        "source": "assumption",
    }


def main():
    p = argparse.ArgumentParser(description="Build error-budget terms from a visibility checklist JSON.")
    p.add_argument("checklist")
    p.add_argument("--corrections", default=str(DEFAULT_CORRECTIONS))
    p.add_argument("--out")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()

    cp = Path(a.checklist)
    if not cp.is_file():
        die(f"Checklist file not found: {cp}")
    res = build_terms_from_checklist(read_json(cp), a.corrections)
    if a.out:
        write_json(a.out, res)
    print(
        json.dumps(res, indent=2)
        if a.json
        else f"{len(res['terms'])} term(s), force_cant_tell={res['force_cant_tell']}"
    )


if __name__ == "__main__":
    main()
