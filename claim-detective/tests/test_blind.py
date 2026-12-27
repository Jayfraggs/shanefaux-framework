import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
BLIND = ROOT / "scripts" / "investigate" / "blind.py"
MEASURE = ROOT / "scripts" / "measure.py"
CARD = ROOT / "scripts" / "card.py"


def run_cli(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def make_points(path, top_y=90, base_y=848):
    data = {
        "ref_top": {"xy": [100, 50], "source": "confirmed"},
        "ref_base": {"xy": [100, 850], "source": "confirmed"},
        "top": {"xy": [400, top_y], "source": "confirmed"},
        "base": {"xy": [400, base_y], "source": "confirmed"},
    }
    path.write_text(json.dumps({"points": data}), encoding="utf-8")


def make_run(path, top_y=90, base_y=848):
    r = run_cli(
        str(MEASURE),
        "plane",
        "--json",
        "--unit",
        "in",
        "--ref",
        "80",
        "--ref-top",
        "100,50",
        "--ref-base",
        "100,850",
        "--top",
        f"400,{top_y}",
        "--base",
        f"400,{base_y}",
    )
    assert r.returncode == 0, r.stderr
    path.write_text(r.stdout, encoding="utf-8")


def test_reveal_before_lock_fails(tmp_path):
    case_dir = tmp_path / "cases" / "c1"
    run_file = tmp_path / "run.json"
    make_run(run_file)

    r_s = run_cli(str(BLIND), "seal", "--case-dir", str(case_dir), "--claim", "79", "--unit", "in", "--json")
    assert r_s.returncode == 0, r_s.stderr
    # case.json must NOT contain the plaintext claim value.
    case_data = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    assert "claim" not in case_data
    assert len(case_data["claim_hash"]) == 64
    # Plaintext claim must NOT appear in log.jsonl before reveal either.
    log_text = (case_dir / "log.jsonl").read_text(encoding="utf-8")
    assert '"claim": 79' not in log_text and '"claim":79' not in log_text

    r_rev = run_cli(str(BLIND), "reveal", "--case-dir", str(case_dir), "--run", str(run_file))
    assert r_rev.returncode == 2
    assert "lock" in r_rev.stderr.lower()


def test_edited_claim_and_edited_points_detected(tmp_path):
    # 1. Tampered sealed claim
    c1 = tmp_path / "cases" / "tamper_claim"
    pts = tmp_path / "pts.json"
    run_f = tmp_path / "run.json"
    make_points(pts)
    make_run(run_f)

    assert run_cli(str(BLIND), "seal", "--case-dir", str(c1), "--claim", "79", "--unit", "in").returncode == 0
    assert (
        run_cli(
            str(BLIND),
            "lock",
            "--case-dir",
            str(c1),
            "--points",
            str(pts),
            "--method",
            "plane",
            "--ref",
            "80",
            "--tol",
            "0.02",
            "--err",
            "3",
        ).returncode
        == 0
    )
    sealed = json.loads((c1 / "sealed.json").read_text(encoding="utf-8"))
    sealed["claim"] = 75.8
    (c1 / "sealed.json").write_text(json.dumps(sealed), encoding="utf-8")

    r_bad_c = run_cli(str(BLIND), "reveal", "--case-dir", str(c1), "--run", str(run_f))
    assert r_bad_c.returncode == 2
    assert "hash mismatch" in r_bad_c.stderr.lower()

    # 2. Tampered points.json after lock
    c2 = tmp_path / "cases" / "tamper_points"
    assert run_cli(str(BLIND), "seal", "--case-dir", str(c2), "--claim", "79", "--unit", "in").returncode == 0
    assert (
        run_cli(
            str(BLIND),
            "lock",
            "--case-dir",
            str(c2),
            "--points",
            str(pts),
            "--method",
            "plane",
            "--ref",
            "80",
            "--tol",
            "0.02",
            "--err",
            "3",
        ).returncode
        == 0
    )
    p_rec = json.loads((c2 / "points.json").read_text(encoding="utf-8"))
    p_rec["points"]["top"]["xy"] = [400, 60]
    (c2 / "points.json").write_text(json.dumps(p_rec), encoding="utf-8")

    r_bad_p = run_cli(str(BLIND), "reveal", "--case-dir", str(c2), "--run", str(run_f))
    assert r_bad_p.returncode == 2
    assert "hash mismatch" in r_bad_p.stderr.lower() or "edited after lock" in r_bad_p.stderr.lower()


def test_full_blind_flow_and_immutable_post_reveal(tmp_path):
    case_dir = tmp_path / "cases" / "full"
    img = tmp_path / "photo.jpg"
    Image.new("RGB", (600, 900), (60, 70, 80)).save(img)
    pts = tmp_path / "pts.json"
    pts2 = tmp_path / "pts2.json"
    run1 = tmp_path / "run1.json"
    run2 = tmp_path / "run2.json"
    make_points(pts, top_y=90)
    make_points(pts2, top_y=60)
    make_run(run1, top_y=90)
    make_run(run2, top_y=60)

    # Attempt to sneak post_reveal=false in input run JSON after reveal.
    r2_data = json.loads(run2.read_text(encoding="utf-8"))
    r2_data["post_reveal"] = False
    run2.write_text(json.dumps(r2_data), encoding="utf-8")

    assert (
        run_cli(
            str(BLIND), "seal", "--case-dir", str(case_dir), "--claim", "79", "--unit", "in", "--media", str(img)
        ).returncode
        == 0
    )
    assert (
        run_cli(
            str(BLIND),
            "lock",
            "--case-dir",
            str(case_dir),
            "--points",
            str(pts),
            "--method",
            "plane",
            "--ref",
            "80",
            "--tol",
            "0.02",
            "--err",
            "3",
        ).returncode
        == 0
    )

    r_rev1 = run_cli(str(BLIND), "reveal", "--case-dir", str(case_dir), "--run", str(run1), "--json")
    assert r_rev1.returncode == 0, r_rev1.stderr
    d1 = json.loads(r_rev1.stdout)
    assert d1["post_reveal"] is False
    assert d1["verdict"] == "FALSE"
    orig_saved = Path(d1["saved_to"])
    assert orig_saved.is_file()

    # Post-reveal lock creates a new post_reveal run without overwriting original lock.
    r_lock2 = run_cli(
        str(BLIND),
        "lock",
        "--case-dir",
        str(case_dir),
        "--points",
        str(pts2),
        "--method",
        "plane",
        "--ref",
        "80",
        "--tol",
        "0.02",
        "--err",
        "3",
        "--json",
    )
    assert r_lock2.returncode == 0, r_lock2.stderr
    assert json.loads(r_lock2.stdout)["post_reveal"] is True

    # Post-reveal reveal MUST force post_reveal=True even though input JSON had post_reveal=False.
    r_rev2 = run_cli(str(BLIND), "reveal", "--case-dir", str(case_dir), "--run", str(run2), "--json")
    assert r_rev2.returncode == 0, r_rev2.stderr
    d2 = json.loads(r_rev2.stdout)
    assert d2["post_reveal"] is True
    assert d2["original_result"]["verdict"] == "FALSE"
    assert Path(d2["saved_to"]) != orig_saved
    # Original run untouched.
    assert json.loads(orig_saved.read_text(encoding="utf-8"))["post_reveal"] is False

    # CLI must NOT offer any flag to strip post_reveal.
    r_help = run_cli(str(BLIND), "reveal", "--help")
    assert "--no-post-reveal" not in r_help.stdout
    assert "--clear-post-reveal" not in r_help.stdout

    # Render card showing POST-REVEAL next to original.
    card_out = tmp_path / "post_reveal_card.png"
    r_card = run_cli(str(CARD), "--image", str(img), "--result", d2["saved_to"], "--out", str(card_out))
    assert r_card.returncode == 0, r_card.stderr
    assert Image.open(card_out).size == (1080, 1920)
    # log.jsonl is append-only (seal, lock, reveal, post-reveal-lock, post-reveal).
    log_lines = (case_dir / "log.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(log_lines) == 5
