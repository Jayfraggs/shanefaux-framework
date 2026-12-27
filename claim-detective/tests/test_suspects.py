import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import suspects  # noqa: E402


def test_dominant_term_ranks_first_and_zero_width_is_zero():
    spec = {
        "observed": {"low": 180, "mid": 180, "high": 180, "unit": "cm"},
        "terms": [
            {"id": "tiny", "op": "subtract", "low": 0, "high": 0.5, "evidence": "seen", "source": "assumption"},
            {"id": "shoes", "op": "subtract", "low": 1, "high": 9, "evidence": "seen", "source": "assumption"},
            {"id": "zero", "op": "add", "low": 2, "high": 2, "evidence": "seen", "source": "assumption"},
        ],
    }
    res = suspects.rank_suspects(spec, n=2000, seed=1)
    assert res["ranked"][0]["id"] == "shoes"
    assert res["ranked"][0]["swing"] == pytest.approx(8.0, abs=1e-6)
    zero_row = next(r for r in res["ranked"] if r["id"] == "zero")
    assert zero_row["swing"] == pytest.approx(0.0, abs=1e-6)
    assert len(res["top_3"]) == 3
    assert "8.0 cm" in res["top_3"][0]
    assert any("need not sum to 100%" in a for a in res["assumptions"])
