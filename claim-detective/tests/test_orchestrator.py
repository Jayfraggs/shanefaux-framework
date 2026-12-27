import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
INV = SCRIPTS / "investigate"

sys.path.insert(0, str(SCRIPTS))
from investigate import (  # noqa: E402
    blind_check,
    budget,
    checklist,
    report,
    run as orchestrator,
    suspects,
    theories,
    theory_tests,
    witnesses,
)


def run_cli(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def run_full_case(tmp_path, name, claim, obs_lo, obs_mid, obs_hi, cl_answers, img_size=(600, 800)):
    case_dir = tmp_path / name
    img = tmp_path / f"{name}.jpg"
    Image.new("RGB", img_size, (55, 65, 78)).save(img)

    # 1. Seal claim
    r_seal = run_cli(
        str(INV / "blind.py"),
        "seal",
        "--case-dir",
        str(case_dir),
        "--claim",
        str(claim),
        "--unit",
        "cm",
        "--media",
        str(img),
    )
    assert r_seal.returncode == 0, r_seal.stderr

    # 2. Blind measure (confirmed points)
    pts_file = case_dir / "pts_in.json"
    pts_file.write_text(
        json.dumps(
            {
                "points": {
                    "ref_top": {"xy": [100, 50], "source": "confirmed"},
                    "ref_base": {"xy": [100, 750], "source": "confirmed"},
                    "top": {"xy": [400, 90], "source": "confirmed"},
                    "base": {"xy": [400, 750], "source": "confirmed"},
                }
            }
        ),
        encoding="utf-8",
    )

    # 3. Lock
    r_lock = run_cli(
        str(INV / "blind.py"),
        "lock",
        "--case-dir",
        str(case_dir),
        "--points",
        str(pts_file),
        "--method",
        "plane",
        "--ref",
        "200",
    )
    assert r_lock.returncode == 0, r_lock.stderr

    # 4. Run raw measurement JSON & reveal
    raw_run = tmp_path / f"{name}_raw.json"
    raw_run.write_text(
        json.dumps(
            {
                "schema": 1,
                "method": "plane",
                "estimate": obs_mid,
                "low": obs_lo,
                "high": obs_hi,
                "unit": "cm",
                "assumptions": ["same distance"],
                "warnings": [],
                "points": {"ref_top": [100, 50], "ref_base": [100, 750], "top": [400, 90], "base": [400, 750]},
                "point_sources": {"top": "confirmed", "base": "confirmed"},
            }
        ),
        encoding="utf-8",
    )
    r_rev = run_cli(
        str(INV / "blind.py"),
        "reveal",
        "--case-dir",
        str(case_dir),
        "--run",
        str(raw_run),
        "--intake-session",
        "s-in",
        "--measurer-session",
        "s-me",
        "--task",
        "measure the standing figure against the door",
        "--json",
    )
    assert r_rev.returncode == 0, r_rev.stderr

    # 5. Checklist + Error budget
    cl_out = checklist.build_terms_from_checklist(cl_answers)
    b_spec = {
        "observed": {"low": obs_lo, "mid": obs_mid, "high": obs_hi, "unit": "cm"},
        "quantity": "barefoot_height",
        "claim": claim,
        "terms": cl_out["terms"],
        "force_cant_tell": cl_out["force_cant_tell"],
        "warnings": cl_out["warnings"],
    }
    b_res = budget.run_budget(b_spec, n=2000, seed=1)
    (case_dir / "budget.json").write_text(json.dumps(b_spec, indent=2), encoding="utf-8")
    (case_dir / "budget_result.json").write_text(json.dumps(b_res, indent=2), encoding="utf-8")

    # 6. Suspects & flips
    s_res = suspects.rank_suspects(b_spec, n=500, seed=1)
    f_res = suspects.find_flip_points(b_spec, n=500, seed=1)
    (case_dir / "suspects.json").write_text(json.dumps(s_res, indent=2), encoding="utf-8")
    (case_dir / "flips.json").write_text(json.dumps(f_res, indent=2), encoding="utf-8")

    # 7. Witnesses + Theory board
    (case_dir / "witnesses.json").write_text(
        json.dumps(
            [
                {
                    "id": "w1",
                    "reference": "door",
                    "frame": "f1",
                    "low": obs_lo,
                    "estimate": obs_mid,
                    "high": obs_hi,
                    "unit": "cm",
                },
                {
                    "id": "w2",
                    "reference": "brick",
                    "frame": "f2",
                    "low": obs_lo,
                    "estimate": obs_mid,
                    "high": obs_hi,
                    "unit": "cm",
                },
            ]
        ),
        encoding="utf-8",
    )
    theories.init_board(case_dir)

    # 8. Report & card
    md = report.build_case_report(case_dir)
    (case_dir / "case.md").write_text(md, encoding="utf-8")
    card_res = {**b_res, "blind_status": "blind", "robustness": f_res["robustness"]}
    card_in = tmp_path / f"{name}_card_in.json"
    card_in.write_text(json.dumps(card_res), encoding="utf-8")
    rc = run_cli(
        str(SCRIPTS / "card.py"), "--image", str(img), "--result", str(card_in), "--out", str(case_dir / "card.png")
    )
    assert rc.returncode == 0, rc.stderr

    st = orchestrator.evaluate_status(case_dir)
    assert st["next_step"] == "complete"
    return b_res, st, md


def test_e2e_true_false_and_hidden_feet_cant_tell(tmp_path):
    clean_cl = {
        "feet_visible": "seen",
        "floor_contact_visible": "seen",
        "footwear": "barefoot",
        "hair": "none",
        "headwear": "none",
        "knees_straight": "seen",
        "weight_both_feet": "seen",
        "head_level": "seen",
    }
    b_true, _, _ = run_full_case(tmp_path, "case_true", 180.0, 179.0, 180.0, 181.0, clean_cl)
    assert b_true["verdict"] == "TRUE"

    b_false, _, _ = run_full_case(tmp_path, "case_false", 200.0, 179.0, 180.0, 181.0, clean_cl)
    assert b_false["verdict"] == "FALSE"

    hidden_cl = {
        "feet_visible": "not_visible",
        "floor_contact_visible": "not_visible",
        "footwear": "not_visible",
        "hair": "not_visible",
    }
    b_ct, _, _ = run_full_case(tmp_path, "case_hidden", 200.0, 179.0, 180.0, 181.0, hidden_cl)
    assert b_ct["verdict"] == "CANT_TELL"


def test_red_team_attempts_blocked():
    # 1. Biased claim in neutral task -> leak checker blocks & labels not_blind
    st, reasons = blind_check.evaluate_blind_status("s1", "s2", "measure the really tall 6'7 guy")
    assert st == "not_blind" and reasons

    # 2. Unconfirmed auto points -> forced CANT_TELL even with extreme claim
    from measure import verdict as mv

    assert mv(179.0, 180.0, 181.0, 250.0, point_sources={"top": "auto"}) == "CANT_TELL"

    # 3. Missing second reference -> single_witness & FRAGILE cap
    wp = witnesses.plan_witnesses([{"id": "w1", "reference": "door", "frame": "f1"}])
    assert wp["single_witness"] is True and wp["robustness_cap"] == "FRAGILE"

    # 4. Sped-up clip (2x speed, a_fit = 4*g) -> flags k=2.0 AND scale caveat
    sp = theory_tests.test_playback_speed(4.0 * theory_tests.G)
    assert abs(sp["speed_factor_k"] - 2.0) < 0.05
    assert any("scale" in e.lower() for e in sp["explanations"])


def test_run_status_shows_blocked_steps(tmp_path):
    cd = tmp_path / "empty_case"
    cd.mkdir()
    st = orchestrator.evaluate_status(cd)
    assert st["next_step"] == "intake_seal"
    assert any(b["step"] == "blind_measure" for b in st["blocked"])
    assert any(b["step"] == "error_budget" for b in st["blocked"])
