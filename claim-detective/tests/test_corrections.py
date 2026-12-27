import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import budget, checklist  # noqa: E402

CORRECTIONS = ROOT / "references" / "corrections.json"


def test_every_corrections_row_is_valid_budget_term():
    data = json.loads(CORRECTIONS.read_text(encoding="utf-8"))
    assert data["source"] == "assumption"
    for key, row in data["terms"].items():
        spec = {
            "observed": {"low": 180, "mid": 180, "high": 180, "unit": "cm"},
            "terms": [
                {
                    "id": key,
                    "op": row["op"],
                    "low": row["low"],
                    "high": row["high"],
                    "evidence": "seen",
                    "source": row["source"],
                }
            ],
        }
        res = budget.run_budget(spec, n=400, seed=1)
        assert res["low"] <= res["estimate"] <= res["high"]


def test_hidden_feet_forces_cant_tell_and_names_fix():
    cl = {
        "feet_visible": "not_visible",
        "floor_contact_visible": "not_visible",
        "footwear": "not_visible",
        "verticals_converging": "seen",
    }
    out = checklist.build_terms_from_checklist(cl, CORRECTIONS)
    assert out["force_cant_tell"] is True
    assert any("full-body photo" in w.lower() for w in out["warnings"])
    assert any("plane or rectify" in w.lower() for w in out["warnings"])

    res = budget.run_budget(
        {
            "observed": {"low": 180, "mid": 181, "high": 182, "unit": "cm"},
            "claim": 210,
            "terms": out["terms"],
            "force_cant_tell": out["force_cant_tell"],
            "warnings": out["warnings"],
        }
    )
    assert res["verdict"] == "CANT_TELL"


def test_unknown_footwear_wider_than_known():
    known = checklist.build_terms_from_checklist(
        {
            "feet_visible": "seen",
            "floor_contact_visible": "seen",
            "footwear": "flat_shoes",
            "hair": "none",
            "knees_straight": "seen",
            "weight_both_feet": "seen",
            "head_level": "seen",
        },
        CORRECTIONS,
    )
    unknown = checklist.build_terms_from_checklist(
        {
            "feet_visible": "seen",
            "floor_contact_visible": "seen",
            "footwear": "not_visible",
            "hair": "none",
            "knees_straight": "seen",
            "weight_both_feet": "seen",
            "head_level": "seen",
        },
        CORRECTIONS,
    )
    r_k = budget.run_budget({"observed": {"low": 180, "mid": 180, "high": 180, "unit": "cm"}, "terms": known["terms"]})
    r_u = budget.run_budget(
        {"observed": {"low": 180, "mid": 180, "high": 180, "unit": "cm"}, "terms": unknown["terms"]}
    )
    assert (r_u["high"] - r_u["low"]) > (r_k["high"] - r_k["low"])
