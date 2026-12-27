import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import witnesses  # noqa: E402


def test_agreeing_witnesses_use_conservative_envelope():
    ws = [
        {"id": "w1", "reference": "door", "frame": "f1", "low": 178, "estimate": 180, "high": 182, "unit": "cm"},
        {"id": "w2", "reference": "brick", "frame": "f2", "low": 179, "estimate": 181, "high": 184, "unit": "cm"},
    ]
    res = witnesses.compare_witnesses(ws, claim=181)
    assert res["status"] == "agree"
    assert res["low"] == 178.0
    assert res["high"] == 184.0
    assert any("conservative envelope" in a.lower() for a in res["assumptions"])


def test_conflicting_witnesses_never_averaged_and_cant_tell():
    ws = [
        {"id": "w1", "reference": "door", "frame": "f1", "low": 170, "estimate": 172, "high": 174, "unit": "cm"},
        {"id": "w2", "reference": "brick", "frame": "f2", "low": 188, "estimate": 190, "high": 192, "unit": "cm"},
    ]
    res = witnesses.compare_witnesses(ws, claim=180)
    assert res["status"] == "conflict"
    assert res["verdict"] == "CANT_TELL"
    assert res["estimate"] is None  # never averaged
    order = [item["check"] for item in res["investigation_order"]]
    assert order == [
        "reference_size",
        "depth_difference",
        "camera_tilt",
        "lens_edge",
        "click_error",
        "hidden_footwear",
        "edited_media",
    ]


def test_defective_witness_dropped_but_kept_visible():
    ws = [
        {"id": "w1", "reference": "door", "frame": "f1", "low": 178, "estimate": 180, "high": 182, "unit": "cm"},
        {
            "id": "w2",
            "reference": "brick",
            "frame": "f2",
            "low": 195,
            "estimate": 197,
            "high": 199,
            "unit": "cm",
            "defect": "wide-angle corner distortion confirmed",
        },
    ]
    res = witnesses.compare_witnesses(ws, claim=180)
    assert res["status"] == "agree"
    assert len(res["dropped"]) == 1
    assert res["dropped"][0]["id"] == "w2"
    assert res["dropped"][0]["defect"]
