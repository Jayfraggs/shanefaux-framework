import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "scripts" / "investigate" / "report.py"
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import report  # noqa: E402


def build_fixture_case(case_dir):
    (case_dir / "runs").mkdir(parents=True, exist_ok=True)
    (case_dir / "case.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "id": "demo-01",
                "claim_hash": "a" * 64,
                "media": [{"path": "photo.jpg", "sha256": "b" * 64}],
            }
        ),
        encoding="utf-8",
    )
    (case_dir / "runs" / "r1.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "method": "plane",
                "estimate": 75.8,
                "low": 73.9,
                "high": 77.8,
                "unit": "in",
                "claim": 79,
                "verdict": "FALSE",
                "blind_status": "blind",
                "assumptions": ["same distance"],
                "warnings": [],
            }
        ),
        encoding="utf-8",
    )
    (case_dir / "forensics.json").write_text(
        json.dumps(
            {
                "privacy": {"location_present": True, "serial_numbers_present": True},
                "warnings": ["GPSLatitude=37.7749, GPSLongitude=-122.4194 SerialNumber=SECRET999"],
            }
        ),
        encoding="utf-8",
    )


def test_case_report_sections_order_and_privacy(tmp_path):
    case_dir = tmp_path / "demo-01"
    build_fixture_case(case_dir)
    md = report.build_case_report(case_dir)

    expected_headings = [
        "## 1. Claim",
        "## 2. Verdict",
        "## 3. Estimate",
        "## 4. Evidence",
        "## 5. Error Budget Waterfall",
        "## 6. Biggest Suspect and Flip Value",
        "## 7. Theory Board",
        "## 8. Witnesses",
        "## 9. Physics Clues",
        "## 10. What Would Change the Verdict",
        "## 11. How to Check It Yourself",
    ]
    positions = [md.index(h) for h in expected_headings]
    assert positions == sorted(positions)
    assert "not done" in md
    assert "[run:r1]" in md
    assert "37.7749" not in md and "-122.4194" not in md
    assert "SECRET999" not in md and "GPSLatitude" not in md


def test_number_absent_from_runs_fails_build(tmp_path):
    case_dir = tmp_path / "demo-02"
    build_fixture_case(case_dir)
    with pytest.raises(ValueError, match="absent from case runs"):
        report.build_case_report(case_dir, assert_numbers=[999.99])

    out_md = tmp_path / "case.md"
    r = subprocess.run(
        [sys.executable, str(REPORT), str(case_dir), "--out", str(out_md), "--assert-number", "999.99"],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 2
