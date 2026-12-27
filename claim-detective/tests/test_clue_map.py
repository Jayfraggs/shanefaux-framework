import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from investigate import clues  # noqa: E402

CLUE_MAP = ROOT / "references" / "clue_map.json"
THEORIES = ROOT / "references" / "theories.json"


def test_every_clue_map_entry_references_valid_theories():
    cmap = json.loads(CLUE_MAP.read_text(encoding="utf-8"))["mappings"]
    valid_ids = {t["id"] for t in json.loads(THEORIES.read_text(encoding="utf-8"))["theories"]}
    for method, outcomes in cmap.items():
        for status, rule in outcomes.items():
            for tid in rule.get("supports", []) + rule.get("weakens", []):
                assert tid in valid_ids, f"{method}.{status} references unknown theory {tid!r}"


def test_conflicting_clues_disputed_and_two_clues_rule_out(tmp_path):
    case_dir = tmp_path / "c1"
    # Conflicting clues for playback_speed_changed: fall inconsistent (supports) vs pendulum consistent (weakens)
    out = clues.apply_clues_to_board(
        case_dir,
        [
            {"method": "clue-fall", "status": "inconsistent"},
            {"method": "clue-pendulum", "status": "consistent"},
            {"method": "clue-shadows", "status": "not testable"},
        ],
        CLUE_MAP,
    )
    assert "playback_speed_changed" in out["disputed"]
    assert "clue-shadows" in out["skipped_not_testable"]

    board = json.loads((case_dir / "theories.json").read_text(encoding="utf-8"))
    t_ps = next(t for t in board["theories"] if t["id"] == "playback_speed_changed")
    assert t_ps["disputed"] is True
    assert t_ps["status"] != "ruled_out"

    # Two independent clues (fall consistent + projectile consistent) rule out hidden_support.
    c2 = tmp_path / "c2"
    clues.apply_clues_to_board(
        c2,
        [
            {"method": "clue-fall", "status": "consistent"},
            {"method": "clue-projectile", "status": "consistent"},
        ],
        CLUE_MAP,
    )
    b2 = json.loads((c2 / "theories.json").read_text(encoding="utf-8"))
    t_hs = next(t for t in b2["theories"] if t["id"] == "hidden_support")
    assert t_hs["status"] == "ruled_out"
