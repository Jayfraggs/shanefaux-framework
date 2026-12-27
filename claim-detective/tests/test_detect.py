import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
DETECT = SCRIPTS / "detect.py"
SETUP_MODELS = SCRIPTS / "setup_models.py"
MEASURE = SCRIPTS / "measure.py"
RECTIFY = SCRIPTS / "rectify.py"

sys.path.insert(0, str(SCRIPTS))
import detect  # noqa: E402
import measure  # noqa: E402
import setup_models  # noqa: E402


def run_cli(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def make_photo(path, w=400, h=400):
    im = Image.new("RGB", (w, h), (60, 70, 82))
    d = ImageDraw.Draw(im)
    d.rectangle((140, 80, 220, 320), fill=(180, 160, 140))
    im.save(path)


def test_clean_mask_point_extraction_within_1px(tmp_path):
    img_path = tmp_path / "clean.png"
    prev_path = tmp_path / "clean_prev.png"
    make_photo(img_path)

    mask = np.zeros((400, 400), dtype=np.uint8)
    mask[80:321, 140:221] = 1  # top=y80, base=y320, center x=180

    res = detect.run_segment(
        img_path,
        pos_points=[(180, 200)],
        neg_points=[],
        box=None,
        predict_fn=lambda im, p, n, b: [{"mask": mask, "score": 0.95}],
        model_name="fake-sam",
        device="cpu",
        preview_path=prev_path,
    )
    assert res["confirmation_required"] is True
    assert res["verdict"] == "CANT_TELL"
    assert res["points"]["top"]["source"] == "auto"
    assert res["points"]["base"]["source"] == "auto"
    assert abs(res["points"]["top"]["xy"][0] - 180.0) <= 1.0
    assert abs(res["points"]["top"]["xy"][1] - 80.0) <= 1.0
    assert abs(res["points"]["base"]["xy"][0] - 180.0) <= 1.0
    assert abs(res["points"]["base"]["xy"][1] - 320.0) <= 1.0
    assert res["suggested_err_px"] >= 3.0
    assert "unconfirmed points" in res["warnings"]
    assert any("floor contact" in w.lower() for w in res["warnings"])
    assert prev_path.is_file()


def test_two_candidates_disagreement_and_spread(tmp_path):
    img_path = tmp_path / "two.png"
    make_photo(img_path)

    m1 = np.zeros((400, 400), dtype=np.uint8)
    m1[80:321, 150:211] = 1  # height 240
    m2 = np.zeros((400, 400), dtype=np.uint8)
    m2[100:321, 150:211] = 1  # height 220 (top shifted 20 px -> >3% disagree)

    res = detect.run_segment(
        img_path,
        [(180, 200)],
        [],
        None,
        lambda im, p, n, b: [{"mask": m1, "score": 0.9}, {"mask": m2, "score": 0.85}],
        "fake-sam",
        "cpu",
    )
    assert len(res["candidates"]) == 2
    assert res["candidate_spread_px"] == pytest.approx(20.0, abs=1.0)
    assert res["suggested_err_px"] == pytest.approx(20.0, abs=1.0)
    assert any("disagree on height" in w.lower() for w in res["warnings"])


def test_edge_touching_empty_and_speckled_masks(tmp_path):
    img_path = tmp_path / "cases.png"
    make_photo(img_path)

    # Edge-touching (touches top row 0)
    m_edge = np.zeros((400, 400), dtype=np.uint8)
    m_edge[0:200, 150:210] = 1
    res_edge = detect.run_segment(
        img_path,
        [(180, 100)],
        [],
        None,
        lambda im, p, n, b: [{"mask": m_edge, "score": 0.9}],
        "fake-sam",
        "cpu",
    )
    assert any("frame edge" in w.lower() for w in res_edge["warnings"])

    # Empty mask -> raises ValueError
    m_empty = np.zeros((400, 400), dtype=np.uint8)
    with pytest.raises(ValueError, match="empty"):
        detect.run_segment(
            img_path,
            [(180, 100)],
            [],
            None,
            lambda im, p, n, b: [{"mask": m_empty, "score": 0.5}],
            "fake-sam",
            "cpu",
        )

    # Speckled mask: detached specks at top (y=10) and bottom (y=390) must be ignored.
    m_speck = np.zeros((400, 400), dtype=np.uint8)
    m_speck[100:251, 150:211] = 1
    m_speck[10:15, 10:15] = 1
    m_speck[385:395, 385:395] = 1
    res_sp = detect.run_segment(
        img_path,
        [(180, 175)],
        [],
        None,
        lambda im, p, n, b: [{"mask": m_speck, "score": 0.9}],
        "fake-sam",
        "cpu",
    )
    assert abs(res_sp["points"]["top"]["xy"][1] - 100.0) <= 1.0
    assert abs(res_sp["points"]["base"]["xy"][1] - 250.0) <= 1.0

    # Short height (<50 px) warning
    m_tiny = np.zeros((400, 400), dtype=np.uint8)
    m_tiny[180:210, 170:190] = 1
    res_tiny = detect.run_segment(
        img_path,
        [(180, 195)],
        [],
        None,
        lambda im, p, n, b: [{"mask": m_tiny, "score": 0.9}],
        "fake-sam",
        "cpu",
    )
    assert any("under 50 px" in w.lower() for w in res_tiny["warnings"])


def test_unconfirmed_points_force_cant_tell_every_method(tmp_path):
    # Direct verdict() check
    assert measure.verdict(73.9, 75.8, 77.8, 79.0, point_sources={"top": "auto"}) == "CANT_TELL"
    assert measure.verdict(73.9, 75.8, 77.8, 75.8, point_sources={"base": "auto"}) == "CANT_TELL"
    assert measure.verdict(73.9, 75.8, 77.8, 79.0, point_sources={"top": "confirmed", "base": "moved"}) == "FALSE"

    # Build an unconfirmed proposal JSON
    prop_path = tmp_path / "prop.json"
    img_path = tmp_path / "photo.jpg"
    make_photo(img_path, 800, 800)
    prop = {
        "schema": 1,
        "image": str(img_path),
        "points": {
            "top": {"xy": [400, 90], "source": "auto"},
            "base": {"xy": [400, 848], "source": "auto"},
        },
        "warnings": ["unconfirmed points"],
    }
    prop_path.write_text(json.dumps(prop), encoding="utf-8")

    # 1. plane
    r_p = run_cli(
        str(MEASURE),
        "plane",
        "--json",
        "--unit",
        "in",
        "--ref",
        "80",
        "--ref-top",
        "100,50",
        "--ref-base",
        "100,850",
        "--top",
        "400,90",
        "--base",
        "400,848",
        "--claim",
        "120",
        "--points-json",
        str(prop_path),
    )
    assert r_p.returncode == 0, r_p.stderr
    dp = json.loads(r_p.stdout)
    assert dp["verdict"] == "CANT_TELL"
    assert "unconfirmed points" in dp["warnings"]

    # 2. depth
    r_d = run_cli(
        str(MEASURE),
        "depth",
        "--json",
        "--unit",
        "in",
        "--ref",
        "80",
        "--ref-top",
        "200,120",
        "--ref-base",
        "200,680",
        "--top",
        "600,176",
        "--base",
        "600,680",
        "--horizon",
        "360",
        "--claim",
        "200",
        "--point-sources",
        "top=auto,base=confirmed",
    )
    assert r_d.returncode == 0, r_d.stderr
    dd = json.loads(r_d.stdout)
    assert dd["verdict"] == "CANT_TELL"
    assert "unconfirmed points" in dd["warnings"]

    # 3. fall
    r_f = run_cli(
        str(MEASURE),
        "fall",
        "--json",
        "--unit",
        "m",
        "--frames",
        "60",
        "--fps",
        "60",
        "--claim",
        "99",
        "--point-sources",
        "release=auto",
    )
    assert r_f.returncode == 0, r_f.stderr
    df = json.loads(r_f.stdout)
    assert df["verdict"] == "CANT_TELL"
    assert "unconfirmed points" in df["warnings"]

    # 4. homography (rectify.py)
    r_h = run_cli(
        str(RECTIFY),
        "--image",
        str(img_path),
        "--corners",
        "100,100 700,100 700,700 100,700",
        "--width",
        "50",
        "--height",
        "50",
        "--unit",
        "in",
        "--measure",
        "200,200 600,200",
        "--claim",
        "500",
        "--points-json",
        str(prop_path),
        "--json",
    )
    assert r_h.returncode == 0, r_h.stderr
    dh = json.loads(r_h.stdout)
    assert dh["verdict"] == "CANT_TELL"
    assert "unconfirmed points" in dh["warnings"]

    # Confirming (with one moved point) removes the gate and yields real FALSE verdict.
    conf_path = tmp_path / "confirmed.json"
    conf_prev = tmp_path / "confirmed_zoom.png"
    r_c = run_cli(
        str(DETECT),
        "confirm",
        str(prop_path),
        "--set",
        "base=400,840",
        "--out",
        str(conf_path),
        "--preview",
        str(conf_prev),
        "--json",
    )
    assert r_c.returncode == 0, r_c.stderr
    cdata = json.loads(r_c.stdout)
    assert cdata["points"]["top"]["source"] == "confirmed"
    assert cdata["points"]["base"]["source"] == "moved"
    assert conf_prev.is_file()

    r_p2 = run_cli(
        str(MEASURE),
        "plane",
        "--json",
        "--unit",
        "in",
        "--ref",
        "80",
        "--ref-top",
        "100,50",
        "--ref-base",
        "100,850",
        "--top",
        "400,90",
        "--base",
        "400,840",
        "--claim",
        "120",
        "--points-json",
        str(conf_path),
    )
    assert r_p2.returncode == 0
    assert json.loads(r_p2.stdout)["verdict"] == "FALSE"


def test_depth_check_metric_relative_and_missing_focal(tmp_path):
    img_path = tmp_path / "scene.png"
    prev_path = tmp_path / "depth_prev.png"
    make_photo(img_path, 400, 400)

    dmap = np.full((400, 400), 1.5, dtype=np.float64)
    dmap[:, 200:] = 2.4
    # Single outlier spike right at (100, 200) must be ignored by patch median.
    dmap[200, 100] = 999.0

    # Metric with focal=600 -> 600*1.5/300 = 3.0 m, 600*2.4/300 = 4.8 m (>10% diff!)
    res_m = detect.run_depth_check(
        img_path,
        [(100, 200), (300, 200)],
        mode="metric",
        focal_px=600.0,
        predict_fn=lambda im: dmap,
        model_name="fake-da3",
        device="cpu",
        preview_path=prev_path,
    )
    assert res_m["distances_m"][0] == pytest.approx(3.0, abs=1e-6)
    assert res_m["distances_m"][1] == pytest.approx(4.8, abs=1e-6)
    assert any("plane" in w.lower() and "10%" in w for w in res_m["warnings"])
    assert prev_path.is_file()

    # Metric without focal length -> metres withheld, relative fallback!
    res_nofoc = detect.run_depth_check(
        img_path,
        [(100, 200), (300, 200)],
        mode="metric",
        focal_px=None,
        predict_fn=lambda im: dmap,
        model_name="fake-da3",
        device="cpu",
    )
    assert res_nofoc["mode"] == "relative-fallback"
    assert res_nofoc["distances_m"] is None
    assert any("focal" in w.lower() for w in res_nofoc["warnings"])

    # Relative mode -> no metres, ratio-safety caveat present.
    res_rel = detect.run_depth_check(
        img_path,
        [(100, 200), (300, 200)],
        mode="relative",
        focal_px=None,
        predict_fn=lambda im: dmap,
        model_name="fake-dav2",
        device="cpu",
    )
    assert res_rel["distances_m"] is None
    assert any("disparity" in a.lower() for a in res_rel["assumptions"])


def test_missing_weights_and_core_without_ai(tmp_path):
    img_path = tmp_path / "p.png"
    make_photo(img_path, 200, 200)

    r_miss = run_cli(
        str(DETECT),
        "segment",
        "--image",
        str(img_path),
        "--point",
        "100,100",
        "--out",
        str(tmp_path / "out.json"),
        "--models-dir",
        str(tmp_path / "empty_models"),
    )
    assert r_miss.returncode == 2
    assert "setup_models.py" in r_miss.stderr

    # setup_models dry-run & license check (no network).
    r_dry = run_cli(str(SETUP_MODELS), "--dry-run", "--models", "sam2.1-small,dav2-small")
    assert r_dry.returncode == 0
    assert "Apache-2.0" in r_dry.stdout

    r_bad = run_cli(str(SETUP_MODELS), "--models", "da3-large")
    assert r_bad.returncode == 2
    assert "unknown" in r_bad.stderr.lower() or "disallowed" in r_bad.stderr.lower()

    # Core measure.py must not import torch or transformers.
    assert "torch" not in sys.modules
    assert "transformers" not in sys.modules
    assert all(info["license"] == "Apache-2.0" for info in setup_models.MODEL_CATALOG.values())


@pytest.mark.slow
def test_real_weights_smoke():
    if not (ROOT / "models" / "sam2.1-small").is_dir():
        pytest.skip("SAM 2.1 weights not downloaded; run scripts/setup_models.py first")
    assert (ROOT / "models.lock").is_file()
