import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import theory_tests  # noqa: E402


def write_clip(path, frames, fps=30.0):
    h, w = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for fr in frames:
        writer.write(fr)
    writer.release()


def test_playback_speed_2x_and_doubled_scale_both_reported():
    # 2x speed -> a_fit = 4 * g = 39.2266 -> k = 2.0
    res = theory_tests.test_playback_speed(4.0 * theory_tests.G, scale_factor=2.0)
    assert abs(res["speed_factor_k"] - 2.0) / 2.0 < 0.03
    joined = " ".join(res["explanations"]).lower()
    assert "playback speed" in joined
    assert "scale" in joined


def test_forced_perspective_ratio():
    res = theory_tests.test_forced_perspective(apparent_height=100.0, claimed_height=200.0)
    assert res["distance_ratio_needed"] == pytest.approx(2.0, abs=1e-6)


def test_hidden_support_flags_non_ballistic_frame():
    ts = [i / 30.0 for i in range(12)]
    ys = [0.5 * theory_tests.G * (t ** 2) for t in ts]
    ok = theory_tests.test_hidden_support(ts, ys, uncertainty_m=0.02)
    assert ok["status"] == "consistent"
    ys_bad = list(ys)
    ys_bad[6] += 0.25  # supported/jerked frame
    bad = theory_tests.test_hidden_support(ts, ys_bad, uncertainty_m=0.02)
    assert bad["status"] == "inconsistent"
    assert any(f["index"] == 6 for f in bad["flagged_frames"])


def test_spliced_clip_flagged_and_clean_clip_not(tmp_path):
    clean_frames = []
    for i in range(12):
        img = np.full((120, 160, 3), 120, dtype=np.uint8)
        cv2.circle(img, (20 + i * 10, 60), 10, (20, 20, 20), -1)
        clean_frames.append(img)
    clean_path = tmp_path / "clean.mp4"
    write_clip(clean_path, clean_frames)
    r_clean = theory_tests.test_cut_or_composite(clean_path)
    assert r_clean["flagged"] is False
    assert r_clean["suggested_status"] == "weakened"

    spliced_frames = list(clean_frames)
    # Hard scene cut at frame 6
    for i in range(6, 12):
        img = np.full((120, 160, 3), 240, dtype=np.uint8)
        cv2.rectangle(img, (30 + i * 5, 20), (80 + i * 5, 90), (20, 120, 220), -1)
        spliced_frames[i] = img
    splice_path = tmp_path / "spliced.mp4"
    write_clip(splice_path, spliced_frames)
    r_splice = theory_tests.test_cut_or_composite(splice_path)
    assert r_splice["flagged"] is True
    assert r_splice["suggested_status"] == "supported"
    assert len(r_splice["spikes"]) >= 1
