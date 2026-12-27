"""Safety guard tests: none of these conditions may yield TRUE or FALSE (Pack 10.2)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import measure
from investigate import checklist, witnesses


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def test_unconfirmed_auto_points_never_true_or_false():
    proc = _run(
        [
            sys.executable,
            str(SCRIPTS / "measure.py"),
            "plane",
            "--ref",
            "80",
            "--ref-top",
            "100,100",
            "--ref-base",
            "100,500",
            "--top",
            "300,140",
            "--base",
            "300,500",
            "--claim",
            "72",
            "--point-sources",
            "top=auto,base=confirmed",
            "--json",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["verdict"] == "CANT_TELL"
    assert "unconfirmed points" in data["warnings"]


def test_hidden_feet_forces_cant_tell():
    res = checklist.build_terms_from_checklist(
        {
            "feet_visible": "not_visible",
            "floor_contact_visible": "not_visible",
            "footwear": "not_visible",
            "hair": "seen",
            "knees_straight": "seen",
            "weight_both_feet": "seen",
            "head_level": "seen",
        }
    )
    assert res["force_cant_tell"] is True


def test_wide_range_containing_claim_is_cant_tell():
    v = measure.verdict(85.0, 100.0, 115.0, 100.0)
    assert v == "CANT_TELL"


def test_conflicting_witnesses_never_true_or_false():
    res = witnesses.compare_witnesses(
        [
            {"id": "w1", "low": 1.70, "high": 1.76, "estimate": 1.73, "reference": "door", "method": "depth"},
            {"id": "w2", "low": 1.88, "high": 1.94, "estimate": 1.91, "reference": "car", "method": "depth"},
        ],
        claim=1.80,
    )
    assert res["verdict"] == "CANT_TELL"
    assert res["status"] == "conflict"
    assert len(res["conflicts"]) >= 1


def test_missing_reference_fails_without_verdict():
    proc = _run(
        [
            sys.executable,
            str(SCRIPTS / "measure.py"),
            "plane",
            "--ref-top",
            "100,100",
            "--ref-base",
            "100,500",
            "--top",
            "300,140",
            "--base",
            "300,500",
            "--json",
        ]
    )
    assert proc.returncode == 2
    assert "TRUE" not in proc.stdout and "FALSE" not in proc.stdout


def test_reveal_before_lock_fails(tmp_path):
    case_dir = tmp_path / "case"
    seal = _run(
        [
            sys.executable,
            str(SCRIPTS / "investigate" / "blind.py"),
            "seal",
            "--case-dir",
            str(case_dir),
            "--claim",
            "79",
            "--unit",
            "in",
        ]
    )
    assert seal.returncode == 0, seal.stderr
    rev = _run(
        [
            sys.executable,
            str(SCRIPTS / "investigate" / "blind.py"),
            "reveal",
            "--case-dir",
            str(case_dir),
            "--run",
            str(case_dir / "runs" / "missing.json"),
        ]
    )
    assert rev.returncode == 2
    assert "lock" in rev.stderr.lower()


def test_unstable_geometry_exits_2():
    proc = _run(
        [
            sys.executable,
            str(SCRIPTS / "measure.py"),
            "depth",
            "--ref",
            "2.0",
            "--ref-top",
            "100,398",
            "--ref-base",
            "100,402",
            "--top",
            "300,350",
            "--base",
            "300,402",
            "--horizon",
            "400",
            "--err",
            "5",
            "--horizon-err",
            "10",
            "--json",
        ]
    )
    assert proc.returncode == 2
    assert "unstable" in proc.stderr.lower()


@pytest.mark.exiftool
def test_gps_and_serials_redacted_by_default(tmp_path):
    img_path = tmp_path / "gps_serial.jpg"
    Image.new("RGB", (64, 64), (100, 120, 140)).save(img_path)
    subprocess.run(
        [
            "exiftool",
            "-overwrite_original",
            "-GPSLatitude=37.7749",
            "-GPSLatitudeRef=N",
            "-GPSLongitude=122.4194",
            "-GPSLongitudeRef=W",
            "-SerialNumber=FAKE-SERIAL-998877",
            "-LensSerialNumber=LENS-SER-554433",
            str(img_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    proc = _run([sys.executable, str(SCRIPTS / "forensics.py"), str(img_path), "--json"])
    assert proc.returncode == 0, proc.stderr
    raw = proc.stdout
    for secret in ("37.7749", "122.4194", "FAKE-SERIAL-998877", "LENS-SER-554433"):
        assert secret not in raw


def test_edited_sealed_claim_detected(tmp_path):
    case_dir = tmp_path / "case"
    points_file = tmp_path / "points.json"
    points_file.write_text(
        json.dumps(
            {
                "ref_top": [100, 100],
                "ref_base": [100, 500],
                "top": [300, 140],
                "base": [300, 500],
            }
        ),
        encoding="utf-8",
    )
    assert (
        _run(
            [
                sys.executable,
                str(SCRIPTS / "investigate" / "blind.py"),
                "seal",
                "--case-dir",
                str(case_dir),
                "--claim",
                "79",
                "--unit",
                "in",
            ]
        ).returncode
        == 0
    )
    lock_proc = _run(
        [
            sys.executable,
            str(SCRIPTS / "investigate" / "blind.py"),
            "lock",
            "--case-dir",
            str(case_dir),
            "--points",
            str(points_file),
            "--method",
            "plane",
            "--ref",
            "80",
            "--json",
        ]
    )
    assert lock_proc.returncode == 0, lock_proc.stderr
    run_proc = _run(
        [
            sys.executable,
            str(SCRIPTS / "measure.py"),
            "plane",
            "--ref",
            "80",
            "--ref-top",
            "100,100",
            "--ref-base",
            "100,500",
            "--top",
            "300,140",
            "--base",
            "300,500",
            "--json",
        ]
    )
    assert run_proc.returncode == 0, run_proc.stderr
    run_path = tmp_path / "run.json"
    run_path.write_text(run_proc.stdout, encoding="utf-8")

    sealed_path = case_dir / "sealed.json"
    sealed = json.loads(sealed_path.read_text(encoding="utf-8"))
    sealed["claim"] = 72.0
    sealed_path.write_text(json.dumps(sealed), encoding="utf-8")

    rev = _run(
        [
            sys.executable,
            str(SCRIPTS / "investigate" / "blind.py"),
            "reveal",
            "--case-dir",
            str(case_dir),
            "--run",
            str(run_path),
        ]
    )
    assert rev.returncode == 2
    assert "hash" in rev.stderr.lower() or "tamper" in rev.stderr.lower() or "mismatch" in rev.stderr.lower()
