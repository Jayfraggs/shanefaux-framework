import json
import math
import random
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
RECTIFY = SCRIPTS / "rectify.py"
CARD = SCRIPTS / "card.py"
BENCH = SCRIPTS / "bench.py"

sys.path.insert(0, str(SCRIPTS))
import rectify  # noqa: E402


def project_rotated_rect(yaw_deg, width=36.0, height=80.0, f=1000.0, cx=600.0, cy=500.0, z_dist=140.0):
    """Project a WxH rectangle centered at world origin (z=0), rotated around Y by yaw_deg."""
    rad = math.radians(yaw_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def proj(u, v):
        # Local plane coords (u in [0, W], v in [0, H]) centered at (0,0,0), y down in camera.
        x0 = u - width / 2.0
        y0 = v - height / 2.0
        xw = ca * x0
        zw = z_dist + sa * x0
        return (cx + f * xw / zw, cy + f * y0 / zw)

    corners = [proj(0.0, 0.0), proj(width, 0.0), proj(width, height), proj(0.0, height)]
    p1_uv = (6.0, 12.0)
    p2_uv = (30.0, 62.0)
    truth = math.hypot(p2_uv[0] - p1_uv[0], p2_uv[1] - p1_uv[1])
    return corners, proj(*p1_uv), proj(*p2_uv), truth


def make_plane_image(path, w=1200, h=1000, corners=None, focal_35mm=None):
    im = Image.new("RGB", (w, h), (48, 56, 68))
    d = ImageDraw.Draw(im)
    if corners:
        d.polygon(corners, fill=(138, 120, 102), outline=(30, 30, 30))
    if focal_35mm is not None:
        exif = Image.Exif()
        exif_ifd = exif.get_ifd(0x8769)
        exif_ifd[41989] = int(focal_35mm)
        im.save(path, format="JPEG", exif=exif.tobytes())
    else:
        im.save(path)


def run_cli(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def fmt_pts(pts):
    return " ".join(f"{x:.4f},{y:.4f}" for x, y in pts)


@pytest.mark.parametrize("yaw_deg", [0, 30, 55])
def test_noise_free_homography_under_0_1_pct(tmp_path, yaw_deg):
    corners, p1, p2, truth = project_rotated_rect(yaw_deg)
    img_path = tmp_path / f"yaw_{yaw_deg}.jpg"
    preview_path = tmp_path / f"flat_{yaw_deg}.png"
    make_plane_image(img_path, corners=corners)

    r = run_cli(
        str(RECTIFY),
        "--image",
        str(img_path),
        "--corners",
        fmt_pts(corners),
        "--width",
        "36",
        "--height",
        "80",
        "--unit",
        "in",
        "--measure",
        fmt_pts([p1, p2]),
        "--err",
        "0",
        "--tol",
        "0",
        "--preview",
        str(preview_path),
        "--json",
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["schema"] == 1
    assert data["method"] == "homography"
    err_pct = abs(data["estimate"] - truth) / truth * 100.0
    assert err_pct < 0.1, f"yaw={yaw_deg}: expected <0.1% error, got {err_pct:.4f}%"
    assert any("ON this plane" in a for a in data["assumptions"])
    assert preview_path.is_file()


@pytest.mark.parametrize("yaw_deg", [0, 30, 55])
def test_noisy_homography_coverage_100_seeds(yaw_deg):
    corners, p1, p2, truth = project_rotated_rect(yaw_deg)
    covered = 0
    for seed in range(1, 101):
        rng = random.Random(1000 + seed)
        j = lambda pt: (rng.gauss(pt[0], 3.0), rng.gauss(pt[1], 3.0))
        c_noisy = [j(c) for c in corners]
        p1_noisy = j(p1)
        p2_noisy = j(p2)
        (lo, _mid, hi), _ = rectify.simulate(
            c_noisy,
            36.0,
            80.0,
            p1_noisy,
            p2_noisy,
            err=3.0,
            tol=0.0,
            n=500,
            seed=seed,
        )
        if lo <= truth <= hi:
            covered += 1
    assert covered >= 90, f"yaw={yaw_deg}: expected >=90/100 coverage, got {covered}/100"


def test_refusals_wrong_order_nonconvex_collinear_tiny_and_degenerate(tmp_path):
    img_path = tmp_path / "plane.jpg"
    make_plane_image(img_path, w=1200, h=1000)
    meas = "500,400 600,600"

    # 1. Wrongly ordered (counter-clockwise instead of TL TR BR BL clockwise)
    ccw = [(400, 200), (400, 800), (800, 800), (800, 200)]
    r_ccw = run_cli(
        str(RECTIFY),
        "--image",
        str(img_path),
        "--corners",
        fmt_pts(ccw),
        "--width",
        "36",
        "--height",
        "80",
        "--measure",
        meas,
    )
    assert r_ccw.returncode == 2
    assert "ordered" in r_ccw.stderr.lower()

    # 2. Non-convex (indented corner)
    concave = [(400, 200), (800, 200), (550, 500), (400, 800)]
    r_nc = run_cli(
        str(RECTIFY),
        "--image",
        str(img_path),
        "--corners",
        fmt_pts(concave),
        "--width",
        "36",
        "--height",
        "80",
        "--measure",
        meas,
    )
    assert r_nc.returncode == 2
    assert "non-convex" in r_nc.stderr.lower() or "self-intersecting" in r_nc.stderr.lower()

    # 3. Self-intersecting bowtie
    bowtie = [(400, 200), (800, 800), (800, 200), (400, 800)]
    r_bt = run_cli(
        str(RECTIFY),
        "--image",
        str(img_path),
        "--corners",
        fmt_pts(bowtie),
        "--width",
        "36",
        "--height",
        "80",
        "--measure",
        meas,
    )
    assert r_bt.returncode == 2

    # 4. Nearly collinear
    collin = [(400, 200), (600, 205), (800, 210), (500, 202)]
    r_col = run_cli(
        str(RECTIFY),
        "--image",
        str(img_path),
        "--corners",
        fmt_pts(collin),
        "--width",
        "36",
        "--height",
        "80",
        "--measure",
        meas,
    )
    assert r_col.returncode == 2
    assert "collinear" in r_col.stderr.lower()

    # 5. Tiny quad (< 1% of 1200x1000 = 12000 px^2; 50x50 = 2500 px^2)
    tiny = [(500, 500), (550, 500), (550, 550), (500, 550)]
    r_tiny = run_cli(
        str(RECTIFY),
        "--image",
        str(img_path),
        "--corners",
        fmt_pts(tiny),
        "--width",
        "36",
        "--height",
        "80",
        "--measure",
        "510,510 540,540",
    )
    assert r_tiny.returncode == 2
    assert "1%" in r_tiny.stderr

    # 6. >5% of Monte Carlo simulations degenerate (huge --err on small valid quad)
    small_ok = [(400, 400), (520, 400), (520, 520), (400, 520)]  # 14400 px^2 (1.2%)
    r_deg = run_cli(
        str(RECTIFY),
        "--image",
        str(img_path),
        "--corners",
        fmt_pts(small_ok),
        "--width",
        "36",
        "--height",
        "36",
        "--measure",
        "420,420 500,500",
        "--err",
        "80",
        "--runs",
        "400",
    )
    assert r_deg.returncode == 2
    assert "degenerate" in r_deg.stderr.lower()


def test_warnings_extrapolation_and_wide_angle(tmp_path):
    corners, _, _, _ = project_rotated_rect(25)
    img_path = tmp_path / "wide.jpg"
    make_plane_image(img_path, corners=corners, focal_35mm=18)

    # Measured point far to the right outside the rectangle.
    far_p1 = corners[1]
    far_p2 = (corners[1][0] + 350.0, corners[1][1] + 50.0)
    r = run_cli(
        str(RECTIFY),
        "--image",
        str(img_path),
        "--corners",
        fmt_pts(corners),
        "--width",
        "36",
        "--height",
        "80",
        "--unit",
        "in",
        "--measure",
        fmt_pts([far_p1, far_p2]),
        "--err",
        "2",
        "--tol",
        "0.01",
        "--json",
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    warn_text = " ".join(data["warnings"]).lower()
    assert "outside" in warn_text and "extrapolation" in warn_text
    assert "wide-angle" in warn_text and "18 mm" in warn_text

    # Explicit --wide-angle flag without EXIF
    img_no_exif = tmp_path / "noexif.jpg"
    make_plane_image(img_no_exif, corners=corners)
    r2 = run_cli(
        str(RECTIFY),
        "--image",
        str(img_no_exif),
        "--corners",
        fmt_pts(corners),
        "--width",
        "36",
        "--height",
        "80",
        "--unit",
        "in",
        "--measure",
        fmt_pts([corners[0], corners[2]]),
        "--wide-angle",
        "--json",
    )
    assert r2.returncode == 0
    assert any("wide-angle" in w.lower() for w in json.loads(r2.stdout)["warnings"])


def test_homography_card_and_bench_integration(tmp_path):
    corners, p1, p2, truth = project_rotated_rect(30)
    images_dir = tmp_path / "images"
    cases_dir = tmp_path / "cases"
    results_dir = tmp_path / "results"
    images_dir.mkdir()
    cases_dir.mkdir()

    img_path = images_dir / "door.jpg"
    make_plane_image(img_path, corners=corners)

    case = {
        "id": "homo-01",
        "method": "homography",
        "image": "images/door.jpg",
        "args": {
            "corners": [list(c) for c in corners],
            "width": 36.0,
            "height": 80.0,
            "measure": [list(p1), list(p2)],
            "err": 0.0,
            "tol": 0.0,
        },
        "truth": round(truth, 4),
        "claim": round(truth, 4),
        "expected_verdict": "TRUE",
        "unit": "in",
        "tags": ["plane-rect"],
    }
    (cases_dir / "homo-01.json").write_text(json.dumps(case), encoding="utf-8")

    r_b = run_cli(
        str(BENCH),
        "run",
        "--tag",
        "plane-rect",
        "--json",
        "--cases-dir",
        str(cases_dir),
        "--results-dir",
        str(results_dir),
    )
    assert r_b.returncode == 0, r_b.stderr
    bdata = json.loads(r_b.stdout)
    assert bdata["summary"]["overall"]["succeeded"] == 1
    assert bdata["summary"]["overall"]["failed"] == 0
    assert bdata["summary"]["by_method"]["homography"]["median_abs_pct_error"] < 0.1

    # Render card with cyan homography quad.
    r_rec = run_cli(
        str(RECTIFY),
        "--image",
        str(img_path),
        "--corners",
        fmt_pts(corners),
        "--width",
        "36",
        "--height",
        "80",
        "--unit",
        "in",
        "--measure",
        fmt_pts([p1, p2]),
        "--claim",
        str(round(truth, 2)),
        "--json",
    )
    assert r_rec.returncode == 0
    res_json = tmp_path / "res.json"
    res_json.write_text(r_rec.stdout, encoding="utf-8")
    out_card = tmp_path / "card.png"
    r_card = run_cli(
        str(CARD),
        "--image",
        str(img_path),
        "--result",
        str(res_json),
        "--out",
        str(out_card),
        "--claim-text",
        "Door diagonal check",
    )
    assert r_card.returncode == 0, r_card.stderr
    assert Image.open(out_card).size == (1080, 1920)
