import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
FORENSICS = ROOT / "scripts" / "forensics.py"


def run_cli(*args, cwd=None, env=None):
    return subprocess.run(
        [sys.executable, *args],
        capture_output=True,
        text=True,
        cwd=str(cwd) if cwd else None,
        env=env,
    )


def make_jpeg(path, w=640, h=480):
    Image.new("RGB", (w, h), (90, 110, 130)).save(path, format="JPEG")


def exiftool_write(path, *tags):
    target = str(Path(path).resolve())
    r = subprocess.run(
        ["exiftool", "-overwrite_original", *tags, "--", target],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr + r.stdout


def test_full_camera_data_and_wide_angle_warning(tmp_path):
    img = tmp_path / "full.jpg"
    make_jpeg(img, 800, 600)
    exiftool_write(
        img,
        "-Make=ExampleCam",
        "-Model=ModelX",
        "-FocalLength=4.2",
        "-FocalLengthIn35mmFormat=24",
        "-DigitalZoomRatio=1.0",
        "-Orientation#=1",
        "-CreateDate=2025:01:02 10:00:00",
        "-ModifyDate=2025:01:02 10:00:00",
        "-ExifImageWidth=800",
        "-ExifImageHeight=600",
    )

    r = run_cli(str(FORENSICS), str(img), "--json")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["schema"] == 1
    assert data["method"] == "forensics"
    assert data["camera"]["make"] == "ExampleCam"
    assert data["camera"]["model"] == "ModelX"
    assert data["camera"]["focal_length_35mm_mm"] == pytest.approx(24.0)
    assert data["camera"]["actual_dimensions"] == [800, 600]
    assert data["history"]["date_mismatch"] is False
    assert data["history"]["dimension_mismatch"] is False
    assert "Software" in data["missing"]
    assert any("24 mm" in w and "wide-angle" in w.lower() for w in data["warnings"])
    assert "proven" not in r.stdout.lower().replace("never proven", "")
    assert "fake_score" not in data and "real_score" not in data


def test_stripped_metadata_not_treated_as_editing(tmp_path):
    img = tmp_path / "stripped.jpg"
    make_jpeg(img, 400, 300)
    exiftool_write(img, "-all=")

    r = run_cli(str(FORENSICS), str(img), "--json")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert "Make" in data["missing"]
    assert "Model" in data["missing"]
    assert "FocalLength" in data["missing"]
    assert any("not evidence of editing" in a.lower() for a in data["assumptions"])
    assert data["privacy"]["location_present"] is False


def test_edited_software_tag_and_mismatches(tmp_path):
    img = tmp_path / "edited.jpg"
    make_jpeg(img, 640, 480)
    exiftool_write(
        img,
        "-Software=Adobe Photoshop 25.0",
        "-CreateDate=2025:01:02 10:00:00",
        "-ModifyDate=2025:01:05 14:30:00",
        "-ExifImageWidth=1000",
        "-ExifImageHeight=800",
        "-XMP-xmpMM:HistoryAction=saved",
    )

    r = run_cli(str(FORENSICS), str(img), "--json")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert "Adobe Photoshop 25.0" in data["history"]["software"]
    assert data["history"]["date_mismatch"] is True
    assert data["history"]["dimension_mismatch"] is True
    assert data["history"]["xmp_edit_history_present"] is True
    warn_text = " ".join(data["warnings"]).lower()
    assert "not that content was faked" in warn_text
    assert "recorded" in warn_text
    assert "1000x800" in warn_text and "640x480" in warn_text


def test_gps_and_serials_redacted_by_default(tmp_path):
    img = tmp_path / "gps.jpg"
    make_jpeg(img, 640, 480)
    exiftool_write(
        img,
        "-GPSLatitude=37.7749",
        "-GPSLatitudeRef=N",
        "-GPSLongitude=122.4194",
        "-GPSLongitudeRef=W",
        "-SerialNumber=SECRET998877",
        "-LensSerialNumber=LENS445566",
        "-InternalSerialNumber=INT112233",
    )

    # Default JSON output must NEVER leak coordinates or serial numbers.
    r_json = run_cli(str(FORENSICS), str(img), "--json")
    assert r_json.returncode == 0, r_json.stderr
    for secret in ("37.7749", "122.4194", "SECRET998877", "LENS445566", "INT112233"):
        assert secret not in r_json.stdout
    data = json.loads(r_json.stdout)
    assert data["privacy"]["location_present"] is True
    assert data["privacy"]["serial_numbers_present"] is True
    assert "location" not in data["privacy"]

    # Default plain-text output must also NEVER leak coordinates or serial numbers.
    r_txt = run_cli(str(FORENSICS), str(img))
    assert r_txt.returncode == 0, r_txt.stderr
    for secret in ("37.7749", "122.4194", "SECRET998877", "LENS445566", "INT112233"):
        assert secret not in r_txt.stdout
    assert "location data is present" in r_txt.stdout.lower()

    # --show-location reveals GPS coordinates while keeping serial numbers redacted.
    r_loc = run_cli(str(FORENSICS), str(img), "--json", "--show-location")
    assert r_loc.returncode == 0, r_loc.stderr
    loc_data = json.loads(r_loc.stdout)
    assert loc_data["privacy"]["location"]["latitude"] == pytest.approx(37.7749, abs=0.001)
    assert abs(loc_data["privacy"]["location"]["longitude"]) == pytest.approx(122.4194, abs=0.001)
    for serial in ("SECRET998877", "LENS445566", "INT112233"):
        assert serial not in r_loc.stdout


def test_filename_starting_with_hyphen(tmp_path):
    img = tmp_path / "-x.jpg"
    make_jpeg(img, 320, 240)
    exiftool_write(img, "-Make=HyphenCam")

    r = run_cli(str(FORENSICS), "--json", "--", "-x.jpg", cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["camera"]["make"] == "HyphenCam"
    assert data["camera"]["actual_dimensions"] == [320, 240]


def test_missing_exiftool_and_missing_file_exit_2(tmp_path):
    img = tmp_path / "ok.jpg"
    make_jpeg(img, 100, 100)

    env = dict(os.environ)
    env["PATH"] = ""
    r_no_tool = run_cli(str(FORENSICS), str(img), env=env)
    assert r_no_tool.returncode == 2
    assert "install" in r_no_tool.stderr.lower()
    assert "exiftool" in r_no_tool.stderr.lower()

    r_missing = run_cli(str(FORENSICS), str(tmp_path / "nope.jpg"))
    assert r_missing.returncode == 2
