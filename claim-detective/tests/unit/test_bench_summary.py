"""Tests verifying bench.py summary leaks no case IDs, paths, or private values (Pack 10.5)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import bench  # noqa: E402


def test_summary_printer_leaks_no_case_id_or_path(tmp_path):
    secret_case_id = "PRIVATE_PERSON_CASE_XYZ_9912"
    secret_path = "/srv/private/photos/my_secret_home_photo.jpg"
    secret_reason = f"failed to open {secret_path}"
    payload = {
        "schema": 1,
        "timestamp": "20261227T000000_000000Z",
        "summary": {
            "overall": {
                "count": 2,
                "succeeded": 1,
                "failed": 1,
                "median_abs_pct_error": 1.25,
                "worst_abs_pct_error": 1.25,
                "coverage": 1.0,
                "verdict_accuracy": 1.0,
                "verdict_checked": 1,
                "false_confident": 0,
                "failures": [
                    {
                        "id": secret_case_id,
                        "method": "depth",
                        "tags": ["private"],
                        "reason": secret_reason,
                        "exit_code": 2,
                    }
                ],
            },
            "by_method": {},
            "by_tag": {},
        },
        "cases": [
            {
                "id": secret_case_id,
                "method": "depth",
                "status": "error",
                "error": secret_reason,
                "truth": 1.82,
            }
        ],
    }

    text = bench.format_totals_summary(payload, label="Private totals")
    assert "Private totals" in text
    assert "| Cases | 2 |" in text
    assert "| False-confident | 0 |" in text
    for forbidden in (secret_case_id, secret_path, secret_reason, "my_secret_home_photo", "1.82", "PRIVATE_PERSON"):
        assert forbidden not in text

    res_file = tmp_path / "private.json"
    res_file.write_text(json.dumps(payload), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "bench.py"), "summary", str(res_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    for forbidden in (secret_case_id, secret_path, secret_reason, "1.82"):
        assert forbidden not in proc.stdout
        assert forbidden not in proc.stderr
