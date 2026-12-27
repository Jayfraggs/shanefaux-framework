#!/usr/bin/env python3
"""Diagnostic tests for rival explanations (Pack 8.3b)."""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

G = 9.80665
SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from investigate.common import write_json  # noqa: E402


def die(msg, code=2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def test_forced_perspective(apparent_height, claimed_height):
    """Distance ratio needed to make claimed_height appear as apparent_height."""
    if apparent_height <= 0 or claimed_height <= 0:
        raise ValueError("heights must be positive")
    # Apparent size ~ 1/distance => d_claimed / d_apparent = claimed / apparent.
    ratio = float(claimed_height) / float(apparent_height)
    return {
        "schema": 1,
        "method": "theory-forced-perspective",
        "apparent_height": float(apparent_height),
        "claimed_height": float(claimed_height),
        "distance_ratio_needed": ratio,
        "explanation": (
            f"To look {apparent_height:g} instead of {claimed_height:g}, the target would need to be "
            f"{ratio:.2f}x the reference's distance from the camera (check floor contact lines)."
        ),
        "question": "Does the scene geometry (floor tiles, contact shadows, overlap) allow that distance ratio?",
        "assumptions": ["apparent size scales inversely with camera distance (small angle / pinhole)"],
        "warnings": [],
    }


def test_playback_speed(a_fit, scale_factor=1.0):
    """Compute k = sqrt(a_fit / g) and always report both speed and scale explanations."""
    if a_fit <= 0:
        raise ValueError("fitted acceleration must be positive")
    k = math.sqrt(float(a_fit) / G)
    direction = "sped up" if k > 1.03 else "slowed down" if k < 0.97 else "consistent with real time"
    return {
        "schema": 1,
        "method": "theory-playback-speed",
        "a_fit": float(a_fit),
        "gravity_ref": G,
        "speed_factor_k": k,
        "direction": direction,
        "equivalent_scale_error_factor": float(a_fit) / G,
        "provided_scale_factor": float(scale_factor),
        "explanations": [
            f"playback speed changed by k={k:.3f}x ({direction})",
            f"length reference scale off by factor {a_fit / G:.3f}x (a_fit scales linearly with length scale)",
        ],
        "recommendation": "Cross-check with a second independent clock (e.g. pendulum) or second physical scale before calling it.",
        "assumptions": ["free fall with negligible drag", "vertical axis roughly square to camera"],
        "warnings": [] if abs(k - 1.0) <= 0.05 else [f"fitted a={a_fit:.2f} m/s^2 gives k={k:.3f} ({direction}); check scale too"],
    }


def test_hidden_support(timestamps, y_m, uncertainty_m=0.02):
    """Check whether airborne y(t) (y downward positive) follows constant gravity g."""
    t = np.asarray(timestamps, dtype=np.float64)
    y = np.asarray(y_m, dtype=np.float64)
    if len(t) < 4 or len(t) != len(y):
        raise ValueError("need at least 4 matching (t, y) samples")
    t_rel = t - t[0]
    # Fit y(t) = y0 + v0*t + 0.5*g*t^2 by fixing acceleration to G!
    target = y - 0.5 * G * (t_rel ** 2)
    X = np.column_stack([np.ones_like(t_rel), t_rel])
    beta, _, _, _ = np.linalg.lstsq(X, target, rcond=None)
    y_pred = beta[0] + beta[1] * t_rel + 0.5 * G * (t_rel ** 2)
    resids = y - y_pred
    flagged_frames = [
        {"index": int(i), "t": float(t[i]), "residual_m": float(resids[i])}
        for i in range(len(t))
        if abs(float(resids[i])) > uncertainty_m
    ]
    return {
        "schema": 1,
        "method": "theory-hidden-support",
        "samples": len(t),
        "uncertainty_m": float(uncertainty_m),
        "max_residual_m": float(np.max(np.abs(resids))),
        "flagged_frames": flagged_frames,
        "status": "inconsistent" if flagged_frames else "consistent",
        "assumptions": [f"y increases downward, free fall g={G} m/s^2, negligible air drag"],
        "warnings": [f"{len(flagged_frames)} frame(s) deviate from gravity by > {uncertainty_m} m"] if flagged_frames else [],
    }


def test_cut_or_composite(clip_path, spike_factor=6.0):
    """Detect frame-difference spikes, background jumps, and duplicates (caps at weakened/supported)."""
    cap = cv2.VideoCapture(str(clip_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Cannot open clip: {clip_path}")

    diffs = []
    dups = []
    prev = None
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if prev is not None and prev.shape == gray.shape:
            absd = cv2.absdiff(gray, prev)
            diffs.append(float(np.mean(absd)))
            if int(np.count_nonzero(absd > 12)) < 5:
                dups.append(idx)
        prev = gray
        idx += 1
    cap.release()

    if len(diffs) < 2:
        raise ValueError("clip too short to analyze frame differences")

    arr = np.asarray(diffs, dtype=np.float64)
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    # Robust spike threshold: handles clean clips with nearly constant small motion diff.
    thresh = max(15.0, med + spike_factor * max(mad, 0.5))
    spikes = [
        {"frame": int(i + 1), "mean_diff": float(d)}
        for i, d in enumerate(diffs)
        if d > thresh
    ]
    flagged = bool(spikes or dups)
    return {
        "schema": 1,
        "method": "theory-cut-or-composite",
        "frames": idx,
        "median_diff": med,
        "spike_threshold": thresh,
        "spikes": spikes,
        "duplicate_frames": dups,
        "flagged": flagged,
        # Compression causes all of these -> max status is weakened or supported, never ruled_out.
        "suggested_status": "supported" if flagged else "weakened",
        "assumptions": [
            "compression artifacts can cause spikes, jumps, and duplicate frames",
            "result can only be 'weakened' or 'supported', never 'ruled_out' alone",
        ],
        "warnings": [f"detected {len(spikes)} spike(s) and {len(dups)} duplicate frame(s)"] if flagged else [],
    }


def main():
    p = argparse.ArgumentParser(description="Run rival-explanation diagnostic tests.")
    s = p.add_subparsers(dest="cmd", required=True)

    pf = s.add_parser("forced-perspective")
    pf.add_argument("--apparent", type=float, required=True)
    pf.add_argument("--claimed", type=float, required=True)
    pf.add_argument("--json", action="store_true")

    ps = s.add_parser("playback-speed")
    ps.add_argument("--a-fit", type=float, required=True)
    ps.add_argument("--scale-factor", type=float, default=1.0)
    ps.add_argument("--json", action="store_true")

    ph = s.add_parser("hidden-support")
    ph.add_argument("--track", required=True)
    ph.add_argument("--scale-ref-px", type=float, required=True)
    ph.add_argument("--scale-ref-len", type=float, required=True)
    ph.add_argument("--uncertainty-m", type=float, default=0.02)
    ph.add_argument("--json", action="store_true")

    pc = s.add_parser("cut-composite")
    pc.add_argument("clip")
    pc.add_argument("--json", action="store_true")

    a = p.parse_args()
    try:
        if a.cmd == "forced-perspective":
            res = test_forced_perspective(a.apparent, a.claimed)
        elif a.cmd == "playback-speed":
            res = test_playback_speed(a.a_fit, a.scale_factor)
        elif a.cmd == "hidden-support":
            t_l, y_l = [], []
            scale = a.scale_ref_len / a.scale_ref_px
            with open(a.track, "r", newline="", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    if row.get("status", "ok") == "ok":
                        t_l.append(float(row["timestamp"]))
                        y_l.append(float(row["y"]) * scale)
            res = test_hidden_support(t_l, y_l, a.uncertainty_m)
        else:
            res = test_cut_or_composite(a.clip)
    except (OSError, ValueError) as exc:
        die(str(exc))

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
