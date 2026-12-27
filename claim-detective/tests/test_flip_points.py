import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CARD = ROOT / "scripts" / "card.py"
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import suspects  # noqa: E402


def test_linear_model_flip_value_within_0_01():
    # Exact observed=180, shoes subtract 0..4, claim=177.5.
    # Base verdict at median shoes=2 -> 178.0 == 178.0 (wait: make range cover 177.5? Set observed 179..181)
    spec = {
        "observed": {"low": 179.0, "mid": 180.0, "high": 181.0, "unit": "cm"},
        "claim": 175.0,
        "terms": [
            {"id": "shoes", "op": "subtract", "low": 0.0, "high": 4.0, "evidence": "seen", "source": "assumption"},
        ],
    }
    res = suspects.find_flip_points(spec, n=2000, seed=1)
    # Claim 175 is inside [179 - s, 181 - s] iff s >= 4.0! Exact flip = 4.0.
    sf = res["single_flips"][0]
    assert sf["flip_value"] is not None
    assert abs(sf["flip_value"] - 4.0) <= 0.01
    assert res["robustness"] == "FRAGILE"
    assert res["robustness_reason"]


def test_pair_only_flip_detected_and_card_label(tmp_path):
    # Single terms 0..2 cannot move observed [179..181] to hit claim=175.5 alone:
    #   max single subtract (2, other at median 1) -> [176..178], misses 175.5
    #   both at high (2, 2) -> [175..177], hits 175.5!
    spec = {
        "observed": {"low": 179.0, "mid": 180.0, "high": 181.0, "unit": "cm"},
        "claim": 175.5,
        "terms": [
            {"id": "shoes", "op": "subtract", "low": 0.0, "high": 2.0, "evidence": "seen", "source": "assumption"},
            {"id": "hair", "op": "subtract", "low": 0.0, "high": 2.0, "evidence": "seen", "source": "assumption"},
        ],
    }
    res = suspects.find_flip_points(spec, n=1000, seed=1)
    assert len(res["pair_flips"]) >= 1
    assert res["robustness"] == "FRAGILE"
    assert res["robustness_reason"]

    # Card renders ROBUST / FRAGILE badge cleanly.
    img = tmp_path / "p.jpg"
    Image.new("RGB", (600, 800), (40, 50, 60)).save(img)
    r_f = tmp_path / "fragile.json"
    r_r = tmp_path / "robust.json"
    base = {
        "schema": 1,
        "method": "plane",
        "estimate": 178.0,
        "low": 176.0,
        "high": 180.0,
        "unit": "cm",
        "claim": 175.5,
        "verdict": "FALSE",
        "assumptions": ["same distance"],
        "warnings": [],
    }
    r_f.write_text(json.dumps({**base, "robustness": "FRAGILE"}), encoding="utf-8")
    r_r.write_text(json.dumps({**base, "robustness": "ROBUST"}), encoding="utf-8")
    cf, cr = tmp_path / "cf.png", tmp_path / "cr.png"
    assert (
        subprocess.run(
            [sys.executable, str(CARD), "--image", str(img), "--result", str(r_f), "--out", str(cf)]
        ).returncode
        == 0
    )
    assert (
        subprocess.run(
            [sys.executable, str(CARD), "--image", str(img), "--result", str(r_r), "--out", str(cr)]
        ).returncode
        == 0
    )
    assert Image.open(cf).tobytes() != Image.open(cr).tobytes()
