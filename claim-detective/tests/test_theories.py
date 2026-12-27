import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import theories  # noqa: E402


def test_status_change_without_evidence_rejected(tmp_path):
    case_dir = tmp_path / "c1"
    theories.init_board(case_dir)
    with pytest.raises(ValueError, match="linked --run or --observation"):
        theories.update_theory(case_dir, "forced_perspective", "weakened")
    with pytest.raises(ValueError, match="nothing odd"):
        theories.update_theory(case_dir, "cut_or_composite", "ruled_out", observation="I see nothing odd")
    with pytest.raises(ValueError, match="intent"):
        theories.add_custom_theory(case_dir, "bad_intent", "The creator intentionally lied", "p", "c")


def test_valid_update_logged_and_keeps_history(tmp_path):
    case_dir = tmp_path / "c2"
    theories.init_board(case_dir)
    r1 = theories.update_theory(
        case_dir, "forced_perspective", "weakened", observation="photo.jpg:frame0:floor both feet touch line"
    )
    assert r1["live_count"] == 8
    r2 = theories.update_theory(case_dir, "forced_perspective", "ruled_out", run_path="runs/depth.json")
    assert r2["live_count"] == 7
    log_lines = (case_dir / "log.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(log_lines) == 3  # init + 2 updates
