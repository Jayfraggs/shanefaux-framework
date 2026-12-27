import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
BUDGET = ROOT / "scripts" / "investigate" / "budget.py"
CARD = ROOT / "scripts" / "card.py"

sys.path.insert(0, str(ROOT / "scripts"))
from investigate import budget  # noqa: E402


def run_cli(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def test_exact_185_minus_footwear_and_hair():
    spec = {
        "observed": {"low": 185, "mid": 185, "high": 185, "unit": "cm"},
        "quantity": "barefoot_height",
        "claim": 180.5,
        "terms": [
            {
                "id": "footwear",
                "op": "subtract",
                "low": 2,
                "high": 4,
                "basis": "sneakers",
                "evidence": "seen",
                "source": "assumption",
            },
            {
                "id": "hair",
                "op": "subtract",
                "low": 0,
                "high": 3,
                "basis": "hair volume",
                "evidence": "seen",
                "source": "assumption",
            },
        ],
    }
    res = budget.run_budget(spec, n=4000, seed=1)
    assert res["estimate"] == pytest.approx(180.5, abs=0.1)
    assert 178.0 <= res["low"] <= res["high"] <= 183.0
    assert len(res["waterfall"]) == 2
    assert res["as_seen"]["mid"] == 185.0
    assert res["corrected"]["mid"] == res["estimate"]


def test_no_terms_reproducibility_and_grouped_draw():
    spec = {
        "observed": {"low": 180, "mid": 182, "high": 184, "unit": "cm"},
        "quantity": "barefoot_height",
        "terms": [],
    }
    r1 = budget.run_budget(spec, seed=7)
    r2 = budget.run_budget(spec, seed=7)
    assert r1 == r2
    assert r1["estimate"] == pytest.approx(182.0, abs=0.2)

    # Grouped terms share one random draw.
    g_spec = {
        "observed": {"low": 100, "mid": 100, "high": 100, "unit": "cm"},
        "terms": [
            {"id": "a", "group": "cam", "op": "add", "low": 0, "high": 10, "evidence": "seen", "source": "assumption"},
            {
                "id": "b",
                "group": "cam",
                "op": "subtract",
                "low": 0,
                "high": 10,
                "evidence": "seen",
                "source": "assumption",
            },
        ],
    }
    gr = budget.run_budget(g_spec, seed=1)
    # Identical draw cancels out exactly!
    assert gr["low"] == pytest.approx(100.0, abs=1e-6)
    assert gr["high"] == pytest.approx(100.0, abs=1e-6)


def test_double_counted_term_raises_and_card_renders(tmp_path):
    bad = {
        "observed": {"low": 183, "mid": 185, "high": 187, "unit": "cm"},
        "includes": ["footwear"],
        "terms": [
            {"id": "footwear", "op": "subtract", "low": 2, "high": 4, "evidence": "seen", "source": "assumption"},
        ],
    }
    with pytest.raises(ValueError, match="double-counted"):
        budget.run_budget(bad)

    spec_p = tmp_path / "spec.json"
    out_p = tmp_path / "res.json"
    spec_p.write_text(
        json.dumps(
            {
                "observed": {"low": 183, "mid": 185, "high": 187, "unit": "cm"},
                "quantity": "barefoot_height",
                "claim": 185,
                "terms": [
                    {
                        "id": "footwear",
                        "op": "subtract",
                        "low": 2,
                        "high": 4,
                        "evidence": "seen",
                        "source": "assumption",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    r = run_cli(str(BUDGET), str(spec_p), "--out", str(out_p), "--json")
    assert r.returncode == 0, r.stderr

    img = tmp_path / "p.jpg"
    Image.new("RGB", (600, 800), (50, 60, 70)).save(img)
    c_out = tmp_path / "card.png"
    rc = run_cli(str(CARD), "--image", str(img), "--result", str(out_p), "--out", str(c_out))
    assert rc.returncode == 0, rc.stderr
    assert Image.open(c_out).size == (1080, 1920)
