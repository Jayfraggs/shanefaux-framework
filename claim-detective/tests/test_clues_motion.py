import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import clues  # noqa: E402


def test_fall_projectile_pendulum_collision_and_skewed():
    ts = [i / 30.0 for i in range(20)]
    y_fall = [0.5 * clues.G * (t**2) for t in ts]
    assert clues.check_fall_clue(ts, y_fall)["status"] == "consistent"
    assert clues.check_fall_clue(ts, [0.5 * 20.0 * t**2 for t in ts])["status"] == "inconsistent"
    assert clues.check_fall_clue(ts, y_fall, perspective_skewed=True)["status"] == "not testable"

    x_proj = [5.0 * t for t in ts]
    y_proj = [10.0 * t - 0.5 * clues.G * (t**2) for t in ts]
    assert clues.check_projectile_clue(ts, x_proj, y_proj)["status"] == "consistent"
    assert clues.check_projectile_clue(ts, x_proj, y_proj, perspective_skewed=True)["status"] == "not testable"

    # 1 m pendulum gives ~2.006 s
    rp = clues.check_pendulum_clue(1.0, 2.006, swing_angle_deg=10.0)
    assert rp["status"] == "consistent"
    assert rp["predicted_period_s"] == pytest.approx(2.006, abs=0.005)
    assert clues.check_pendulum_clue(1.0, 2.006, swing_angle_deg=45.0)["status"] == "not testable"

    # Collision momentum check
    assert clues.check_collision_clue((1.8, 2.2), (0.9, 1.1), 3.0, 0.0, 1.0, 4.0)["status"] == "consistent"
    assert clues.check_collision_clue((2.0, 2.0), (1.0, 1.0), 3.0, 0.0, 3.0, 4.0)["status"] == "inconsistent"
    assert (
        clues.check_collision_clue((2.0, 2.0), (1.0, 1.0), 3.0, 0.0, 1.0, 4.0, facing_camera=False)["status"]
        == "not testable"
    )
