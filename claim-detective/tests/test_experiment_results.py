import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import experiment  # noqa: E402


def test_preliminary_under_3_trials(tmp_path):
    case_dir = tmp_path / "c1"
    res = experiment.record_experiment_results(
        case_dir,
        {
            "trials": [1.9, 2.0],
            "theory_a": "real_as_claimed",
            "theory_b": "staged_prop",
            "prediction_a": {"low": 1.0, "high": 1.2},
            "prediction_b": {"low": 1.8, "high": 2.2},
        },
    )
    assert res["preliminary"] is True
    assert res["board_updates"] == []
    assert "possible, not that it happened that way" in res["caveat"].lower()


def test_outliers_kept_and_match_never_rules_out_real_as_claimed(tmp_path):
    case_dir = tmp_path / "c2"
    res = experiment.record_experiment_results(
        case_dir,
        {
            "trials": [1.9, 2.0, 2.05, 2.1, 9.5],  # 9.5 is outlier, must stay!
            "theory_a": "real_as_claimed",
            "theory_b": "staged_prop",
            "prediction_a": {"low": 1.0, "high": 1.2},
            "prediction_b": {"low": 1.8, "high": 2.2},
        },
    )
    assert res["preliminary"] is False
    assert 9.5 in res["trials"]
    assert 9.5 in res["outliers_retained"]

    # Wait: because outlier 9.5 extends t_max beyond 2.2, test a clean match too:
    c3 = tmp_path / "c3"
    res3 = experiment.record_experiment_results(
        c3,
        {
            "trials": [1.9, 2.0, 2.05],
            "theory_a": "real_as_claimed",
            "theory_b": "staged_prop",
            "prediction_a": {"low": 1.0, "high": 1.2},
            "prediction_b": {"low": 1.8, "high": 2.2},
        },
    )
    assert res3["matches_theory_b"] is True and res3["matches_theory_a"] is False
    board = json.loads((c3 / "theories.json").read_text(encoding="utf-8"))
    t_real = next(t for t in board["theories"] if t["id"] == "real_as_claimed")
    # MUST NOT be ruled_out by recreation match alone!
    assert t_real["status"] != "ruled_out"
    assert t_real["status"] == "weakened"
