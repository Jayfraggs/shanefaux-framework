import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
BLIND_CHECK = ROOT / "scripts" / "investigate" / "blind_check.py"
BLIND = ROOT / "scripts" / "investigate" / "blind.py"
CARD = ROOT / "scripts" / "card.py"
MEASURE = ROOT / "scripts" / "measure.py"


def run_cli(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def test_leak_checker_catches_heights_numbers_and_biased_words():
    for leaky in ("is he 6'7", "target is 200 cm tall", "measure the really tall guy", "check if fake"):
        r = run_cli(str(BLIND_CHECK), "check-task", "--text", leaky, "--json")
        assert r.returncode == 2, f"expected leak for {leaky!r}"
        data = json.loads(r.stdout)
        assert data["clean"] is False
        assert len(data["leaks"]) >= 1

    neutral = "measure the standing figure against the door"
    r_ok = run_cli(str(BLIND_CHECK), "check-task", "--text", neutral, "--json")
    assert r_ok.returncode == 0, r_ok.stderr
    assert json.loads(r_ok.stdout)["clean"] is True


def test_mask_caption_preserves_original(tmp_path):
    src = tmp_path / "orig.png"
    dst = tmp_path / "masked.png"
    im = Image.new("RGB", (200, 200), (220, 220, 220))
    im.save(src)

    r = run_cli(str(BLIND_CHECK), "mask-caption", "--image", str(src), "--box", "10,150,190,190", "--out", str(dst))
    assert r.returncode == 0, r.stderr
    # Original untouched, masked copy blacked out inside box.
    assert Image.open(src).getpixel((100, 170)) == (220, 220, 220)
    assert Image.open(dst).getpixel((100, 170)) == (0, 0, 0)


def test_blind_vs_not_blind_status_and_card_badge(tmp_path):
    img = tmp_path / "photo.jpg"
    Image.new("RGB", (600, 900), (60, 70, 80)).save(img)
    pts = tmp_path / "pts.json"
    pts.write_text(
        json.dumps(
            {
                "points": {
                    "ref_top": {"xy": [100, 50], "source": "confirmed"},
                    "ref_base": {"xy": [100, 850], "source": "confirmed"},
                    "top": {"xy": [400, 90], "source": "confirmed"},
                    "base": {"xy": [400, 848], "source": "confirmed"},
                }
            }
        ),
        encoding="utf-8",
    )
    run_f = tmp_path / "run.json"
    rm = run_cli(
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
        "400,90",
        "--base",
        "400,848",
    )
    run_f.write_text(rm.stdout, encoding="utf-8")

    # Separate clean sessions -> blind
    c_blind = tmp_path / "cases" / "blind"
    run_cli(str(BLIND), "seal", "--case-dir", str(c_blind), "--claim", "79", "--unit", "in")
    run_cli(str(BLIND), "lock", "--case-dir", str(c_blind), "--points", str(pts), "--method", "plane", "--ref", "80")
    r_b = run_cli(
        str(BLIND),
        "reveal",
        "--case-dir",
        str(c_blind),
        "--run",
        str(run_f),
        "--intake-session",
        "sess-intake",
        "--measurer-session",
        "sess-measurer",
        "--task",
        "measure the standing figure against the door",
        "--json",
    )
    assert r_b.returncode == 0, r_b.stderr
    db = json.loads(r_b.stdout)
    assert db["blind_status"] == "blind"

    # Same session -> not_blind
    c_same = tmp_path / "cases" / "same"
    run_cli(str(BLIND), "seal", "--case-dir", str(c_same), "--claim", "79", "--unit", "in")
    run_cli(str(BLIND), "lock", "--case-dir", str(c_same), "--points", str(pts), "--method", "plane", "--ref", "80")
    r_s = run_cli(
        str(BLIND),
        "reveal",
        "--case-dir",
        str(c_same),
        "--run",
        str(run_f),
        "--intake-session",
        "sess-1",
        "--measurer-session",
        "sess-1",
        "--task",
        "measure the standing figure against the door",
        "--json",
    )
    assert r_s.returncode == 0, r_s.stderr
    ds = json.loads(r_s.stdout)
    assert ds["blind_status"] == "not_blind"

    # Render card for both blind and not_blind results
    card_blind = tmp_path / "card_blind.png"
    card_not = tmp_path / "card_not_blind.png"
    assert run_cli(str(CARD), "--image", str(img), "--result", db["saved_to"], "--out", str(card_blind)).returncode == 0
    assert run_cli(str(CARD), "--image", str(img), "--result", ds["saved_to"], "--out", str(card_not)).returncode == 0
    assert Image.open(card_blind).size == (1080, 1920)
    assert Image.open(card_not).size == (1080, 1920)
    # The two cards must differ in pixels (BLIND vs NOT BLIND badge).
    assert list(Image.open(card_blind).getdata()) != list(Image.open(card_not).getdata())
