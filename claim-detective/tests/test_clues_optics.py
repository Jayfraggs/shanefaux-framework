import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import clues  # noqa: E402


def test_consistent_shadows_and_reflections():
    # Sun vanishing point at (900, 100)
    vp = (900.0, 100.0)
    pairs = []
    for base in ((100, 400), (300, 450), (500, 500), (700, 420)):
        dx, dy = vp[0] - base[0], vp[1] - base[1]
        n = math.hypot(dx, dy)
        tip = (base[0] + dx / n * 120, base[1] + dy / n * 120)
        pairs.append((base, tip))
    res = clues.check_ray_convergence(pairs, kind="shadows", err_px=2.0)
    assert res["status"] == "consistent"
    assert res["verdict_text"] == "consistent"

    # Two pairs only -> not testable
    res2 = clues.check_ray_convergence(pairs[:2], kind="reflections")
    assert res2["status"] == "not testable"


def test_one_moved_shadow_flagged():
    vp = (900.0, 100.0)
    pairs = []
    for base in ((100, 400), (300, 450), (500, 500), (700, 420)):
        dx, dy = vp[0] - base[0], vp[1] - base[1]
        n = math.hypot(dx, dy)
        tip = (base[0] + dx / n * 120, base[1] + dy / n * 120)
        pairs.append((base, tip))
    # Rotate pair 3 (index 2) sharply wrong!
    b3 = pairs[2][0]
    pairs[2] = (b3, (b3[0] - 100.0, b3[1] - 40.0))
    res = clues.check_ray_convergence(pairs, kind="shadows", err_px=2.0)
    assert res["status"] == "inconsistent"
    assert res["verdict_text"] == "inconsistent: check pair 3"


def test_parallel_rays_handled():
    # Vertical parallel rays (vanishing point at infinity)
    pairs = [
        ((100, 200), (100, 350)),
        ((250, 220), (250, 370)),
        ((400, 210), (400, 360)),
        ((550, 230), (550, 380)),
    ]
    res = clues.check_ray_convergence(pairs, kind="shadows", err_px=2.0)
    assert res["status"] == "consistent"
    assert res["parallel_rays"] is True
