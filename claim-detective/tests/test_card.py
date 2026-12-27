import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
CARD = SCRIPTS / "card.py"
MEASURE = SCRIPTS / "measure.py"

sys.path.insert(0, str(SCRIPTS))
import card  # noqa: E402


def make_photo(path, w, h, exif_gps=False):
    im = Image.new("RGB", (w, h), (52, 65, 82))
    d = ImageDraw.Draw(im)
    # Simple floor / wall cues so overlays stand out.
    d.rectangle((0, int(h * 0.45), w, h), fill=(86, 78, 68))
    # Reference door on left
    d.rectangle(
        (int(w * 0.12), int(h * 0.15), int(w * 0.28), int(h * 0.85)), fill=(120, 96, 78), outline=(30, 30, 30), width=2
    )
    # Target silhouette on right
    d.rectangle(
        (int(w * 0.62), int(h * 0.22), int(w * 0.72), int(h * 0.85)),
        fill=(140, 145, 160),
        outline=(30, 30, 30),
        width=2,
    )
    if exif_gps and path.suffix.lower() in (".jpg", ".jpeg"):
        exif = Image.Exif()
        exif[271] = "TestCamera"  # Make
        exif[274] = 6  # Orientation = rotate 90 CW (must NOT be applied)
        exif[305] = "ClaimDetectiveTest"  # Software
        im.save(path, format="JPEG", exif=exif.tobytes())
    else:
        im.save(path)


def base_result(method="depth", w=800, h=600, horizon=None, verdict="FALSE"):
    res = {
        "schema": 1,
        "method": method,
        "estimate": 75.8,
        "low": 73.9,
        "high": 77.8,
        "unit": "in",
        "claim": 79,
        "verdict": verdict,
        "ref": 80,
        "assumptions": ["level camera", "flat ground", "reference size within tolerance"],
        "warnings": [],
        "points": {
            "ref_top": [int(w * 0.2), int(h * 0.15)],
            "ref_base": [int(w * 0.2), int(h * 0.85)],
            "top": [int(w * 0.67), int(h * 0.22)],
            "base": [int(w * 0.67), int(h * 0.85)],
        },
    }
    if horizon is not None:
        res["horizon"] = horizon
    return res


def run_cli(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def test_fit_transform_and_map_point_within_1px():
    for src_w, src_h in ((600, 1200), (1600, 900), (200, 200)):
        tf = card.fit_transform(src_w, src_h, 48, 220, 984, 1000)
        # Check aspect ratio preserved within 1 px.
        expected_aspect = src_w / src_h
        actual_aspect = tf["draw_w"] / tf["draw_h"]
        assert abs(tf["draw_w"] - tf["draw_h"] * expected_aspect) <= 1.0
        assert actual_aspect == pytest.approx(expected_aspect, abs=0.02)

        # Corners stay inside the letterbox area and match offset/draw dims within 1 px.
        tl = card.map_point((0, 0), tf)
        br = card.map_point((src_w, src_h), tf)
        assert abs(tl[0] - tf["offset_x"]) <= 1.0
        assert abs(tl[1] - tf["offset_y"]) <= 1.0
        assert abs(br[0] - (tf["offset_x"] + tf["draw_w"])) <= 1.0
        assert abs(br[1] - (tf["offset_y"] + tf["draw_h"])) <= 1.0
        assert tl[0] >= 48 - 1e-6 and br[0] <= 48 + 984 + 1.0
        assert tl[1] >= 220 - 1e-6 and br[1] <= 220 + 1000 + 1.0


@pytest.mark.parametrize("w,h", [(600, 1000), (1200, 700), (200, 200)])
def test_card_portrait_landscape_square_and_pixel_mapping(tmp_path, w, h):
    img_path = tmp_path / f"photo_{w}x{h}.jpg"
    res_path = tmp_path / "result.json"
    out_path = tmp_path / f"card_{w}x{h}.png"
    make_photo(img_path, w, h)
    # Paint a bright magenta pixel at exact ref_top so we verify crosshair leaves it uncovered.
    res = base_result("depth", w=w, h=h, horizon=int(h * 0.45), verdict="TRUE")
    res_path.write_text(json.dumps(res), encoding="utf-8")

    r = run_cli(
        str(CARD),
        "--image",
        str(img_path),
        "--result",
        str(res_path),
        "--out",
        str(out_path),
        "--claim-text",
        "Door vs person",
        "--json",
    )
    assert r.returncode == 0, r.stderr
    meta = json.loads(r.stdout)
    assert meta["size"] == [1080, 1920]
    assert out_path.is_file()

    out_img = Image.open(out_path)
    assert out_img.size == (1080, 1920)

    # Verify ref_top cyan crosshair pixels appear around the mapped point (within 1 px).
    px_x, px_y = card.map_point(res["points"]["ref_top"], meta["transform"])
    ix, iy = int(round(px_x)), int(round(px_y))
    # Crosshair right arm sits between inner (~4px) and outer (~14px) from center.
    found_cyan = False
    for dx in range(4, 18):
        if 0 <= ix + dx < 1080 and 0 <= iy < 1920:
            r_c, g_c, b_c = out_img.getpixel((ix + dx, iy))
            if b_c > 200 and g_c > 180 and r_c < 80:
                found_cyan = True
                break
    assert found_cyan, f"expected cyan crosshair near ({ix}, {iy})"


def test_card_missing_horizon_graceful(tmp_path):
    img_path = tmp_path / "photo.jpg"
    res_path = tmp_path / "result.json"
    out_path = tmp_path / "card.png"
    make_photo(img_path, 800, 600)
    res = base_result("depth", w=800, h=600, horizon=None, verdict="CANT_TELL")
    res_path.write_text(json.dumps(res), encoding="utf-8")

    r = run_cli(str(CARD), "--image", str(img_path), "--result", str(res_path), "--out", str(out_path), "--json")
    assert r.returncode == 0, r.stderr
    meta = json.loads(r.stdout)
    assert any("horizon" in w.lower() for w in meta["warnings"])
    assert Image.open(out_path).size == (1080, 1920)


def test_card_long_claim_and_no_exif(tmp_path):
    img_path = tmp_path / "with_exif.jpg"
    res_path = tmp_path / "result.json"
    out_path = tmp_path / "card.png"
    make_photo(img_path, 900, 600, exif_gps=True)
    # Confirm input actually has EXIF metadata.
    assert len(Image.open(img_path).getexif()) > 0

    long_claim = "He says he is easily 6 foot 7 inches tall standing right next to a standard interior doorway! " * 4
    assert len(long_claim) >= 300

    res = base_result("plane", w=900, h=600, verdict="FALSE")
    res_path.write_text(json.dumps(res), encoding="utf-8")

    r = run_cli(
        str(CARD),
        "--image",
        str(img_path),
        "--result",
        str(res_path),
        "--out",
        str(out_path),
        "--claim-text",
        long_claim,
        "--size",
        "1080x1920",
    )
    assert r.returncode == 0, r.stderr
    out_img = Image.open(out_path)
    assert out_img.size == (1080, 1920)
    assert len(out_img.getexif()) == 0
    assert "exif" not in out_img.info


def test_measure_to_card_end_to_end_and_bad_input(tmp_path):
    img_path = tmp_path / "photo.jpg"
    res_path = tmp_path / "result.json"
    out_path = tmp_path / "card.png"
    make_photo(img_path, 1000, 800)

    r_m = run_cli(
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
        "670,176",
        "--base",
        "670,680",
        "--horizon",
        "360",
        "--claim",
        "79",
    )
    assert r_m.returncode == 0
    res_data = json.loads(r_m.stdout)
    assert res_data["horizon"] == 360.0
    assert res_data["ref"] == 80.0
    res_path.write_text(r_m.stdout, encoding="utf-8")

    r_c = run_cli(str(CARD), "--image", str(img_path), "--result", str(res_path), "--out", str(out_path))
    assert r_c.returncode == 0
    assert out_path.is_file()

    # Bad input exits 2.
    r_bad = run_cli(
        str(CARD), "--image", str(tmp_path / "missing.jpg"), "--result", str(res_path), "--out", str(out_path)
    )
    assert r_bad.returncode == 2
