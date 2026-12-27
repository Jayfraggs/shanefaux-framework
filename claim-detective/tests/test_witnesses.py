import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import witnesses  # noqa: E402


def test_same_door_not_independent_and_single_witness_cap():
    ws = [
        {
            "id": "w1",
            "reference": "door",
            "method": "plane",
            "frame": "f1",
            "horizon": 360,
            "points": {"ref_top": [10, 20]},
        },
        {
            "id": "w2",
            "reference": "door",
            "method": "depth",
            "frame": "f2",
            "horizon": 365,
            "points": {"ref_top": [12, 22]},
        },
    ]
    res = witnesses.plan_witnesses(ws)
    assert res["pairs"][0]["independent"] is False
    assert "reference" in res["pairs"][0]["shared"]
    assert res["independent_count"] == 1
    assert res["single_witness"] is True
    assert res["robustness_cap"] == "FRAGILE"
    assert any("no second reference" in w.lower() for w in res["warnings"])


def test_three_independent_witnesses():
    ws = [
        {"id": "w1", "reference": "door", "method": "plane", "frame": "f1", "horizon": None},
        {"id": "w2", "reference": "brick", "method": "depth", "frame": "f2", "horizon": 360},
        {"id": "w3", "reference": "plate", "method": "homography", "frame": "f3", "horizon": None},
    ]
    res = witnesses.plan_witnesses(ws)
    assert res["independent_count"] == 3
    assert res["single_witness"] is False
    assert res["robustness_cap"] == "ROBUST"
    assert all(p["independent"] for p in res["pairs"])
