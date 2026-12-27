import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import report  # noqa: E402


def test_video_script_word_budget_numbers_and_fragile(tmp_path):
    case_dir = tmp_path / "c1"
    (case_dir / "runs").mkdir(parents=True)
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
                "assumptions": [],
                "warnings": [],
            }
        ),
        encoding="utf-8",
    )
    (case_dir / "flips.json").write_text(
        json.dumps(
            {
                "robustness": "FRAGILE",
                "robustness_reason": "shoes flip verdict",
                "single_flips": [],
            }
        ),
        encoding="utf-8",
    )

    for secs in (60, 90, 180):
        md, wc, target = report.build_video_script(case_dir, seconds=secs)
        assert abs(wc - target) / target <= 0.10
        assert "| Spoken Line | On-Screen Visual |" in md
        assert "75.8" in md and "79" in md
        assert "FRAGILE" in md
