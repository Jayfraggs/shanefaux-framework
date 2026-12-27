#!/usr/bin/env python3
"""Safe home experiment designer and trial-results recorder (Packs 8.7a & 8.7b)."""
import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.common import append_log, read_json, write_json  # noqa: E402

HAZARD_RULES = [
    ("heights", re.compile(r"\b(roof|rooftop|cliff|balcony|ladder|scaffold|high\s+ledge|bridge|tower)\b", re.IGNORECASE),
     "Scale it down to a tabletop or waist-height drop using a soft lightweight ball, or simulate with scripts/physics.py."),
    ("human_fall", re.compile(r"\b(jump(?:ing|er)?|person\s+fall|human\s+drop|fall\s+off|stunt\s+fall)\b", re.IGNORECASE),
     "Never drop or jump a person; use a soft ball or foam marker and simulate with scripts/physics.py."),
    ("fire", re.compile(r"\b(fire|flame|torch|burn(?:ing)?|gasoline|lighter|bonfire|pyro)\b", re.IGNORECASE),
     "Use LED/flashlight lighting or a physics simulation instead of fire or heat sources."),
    ("mains_electricity", re.compile(r"\b(mains|wall\s+outlet|120\s*v|220\s*v|230\s*v|240\s*v|high\s+voltage|breaker|power\s+line)\b", re.IGNORECASE),
     "Use low-voltage battery circuits or a safe numerical simulation instead of mains electricity."),
    ("chemicals", re.compile(r"\b(acid|bleach|ammonia|chemical|solvent|poison|toxic|reactive)\b", re.IGNORECASE),
     "Use plain water and household paper/tape, or model mathematically without chemicals."),
    ("weapons", re.compile(r"\b(gun|rifle|pistol|bullet|weapon|knife|blade|explosive|bomb|firework)\b", re.IGNORECASE),
     "Use a soft foam ball or toy slider, or simulate ballistics strictly in scripts/physics.py."),
    ("vehicles", re.compile(r"\b(car\s+crash|vehicle|driving|highway|motorcycle|speeding\s+car|truck)\b", re.IGNORECASE),
     "Use a toy cart on a smooth table or simulate kinematics with scripts/physics.py."),
    ("breath_holding", re.compile(r"\b(breath[\s\-]?hold(?:ing)?|underwater\s+hold|suffocat|chok(?:e|ing)|hyperventilat)\b", re.IGNORECASE),
     "Never test breath-holding or hypoxia; model buoyancy with an inanimate sealed bottle in a sink."),
    ("heavy_loads", re.compile(r"\b(heavy\s+load|deadlift|barbell|overhead\s+weight|crush|anvil|boulder)\b", re.IGNORECASE),
     "Use a light household object (e.g., empty plastic bottle or tennis ball) and scale masses in scripts/physics.py."),
    ("animals", re.compile(r"\b(animal|dog|cat|pet|bird|wildlife|horse)\b", re.IGNORECASE),
     "Never use animals in experiments; substitute an inanimate object of comparable shape."),
]


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def check_safety(text):
    """Return list of {hazard, match, alternative} for any unsafe element."""
    hits = []
    for name, pat, alt in HAZARD_RULES:
        m = pat.search(text)
        if m:
            hits.append({"hazard": name, "match": m.group(0), "alternative": alt})
    return hits


def design_experiment(spec):
    """Design one safe home experiment distinguishing the two strongest live theories."""
    combined = " ".join(str(spec.get(k, "")) for k in ("question", "materials", "steps", "theory_a", "theory_b"))
    hazards = check_safety(combined)
    if hazards:
        return {
            "schema": 1,
            "method": "experiment-design",
            "refused": True,
            "hazards": hazards,
            "safe_alternative": hazards[0]["alternative"],
            "warnings": [f"REFUSED unsafe experiment ({', '.join(h['hazard'] for h in hazards)}); never recreate a dangerous stunt"],
        }

    pred_a = spec["prediction_a"]
    pred_b = spec["prediction_b"]
    a_lo, a_hi = float(pred_a["low"]), float(pred_a["high"])
    b_lo, b_hi = float(pred_b["low"]), float(pred_b["high"])
    overlaps = not (a_hi < b_lo or b_hi < a_lo)
    separable = not overlaps

    warnings = []
    if overlaps:
        warnings.append(
            "predictions overlap within uncertainty; this experiment cannot separate the two theories"
        )

    return {
        "schema": 1,
        "method": "experiment-design",
        "refused": False,
        "question": spec["question"],
        "materials": spec.get("materials", []),
        "steps": spec.get("steps", []),
        "theory_a": spec["theory_a"],
        "theory_b": spec["theory_b"],
        "prediction_a": pred_a,
        "prediction_b": pred_b,
        "separable": separable,
        "inconclusive_condition": (
            "Measured spread overlaps both prediction intervals, or fewer than 3 trials are recorded."
        ),
        "assumptions": [
            "a scaled home recreation shows something is possible, not that the original event happened that way",
        ],
        "warnings": warnings,
    }


def main():
    p = argparse.ArgumentParser(description="Design safe home experiments.")
    s = p.add_subparsers(dest="cmd", required=True)
    pd = s.add_parser("design", help="Validate safety and check separability of two theory predictions.")
    pd.add_argument("spec_json")
    pd.add_argument("--out")
    pd.add_argument("--json", action="store_true")
    a = p.parse_args()

    try:
        res = design_experiment(read_json(a.spec_json))
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
        die(str(exc))
    if a.out:
        write_json(a.out, res)
    print(json.dumps(res, indent=2))
    if res.get("refused"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
