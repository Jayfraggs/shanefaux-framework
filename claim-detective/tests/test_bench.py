import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
MEASURE = SCRIPTS / "measure.py"
BENCH = SCRIPTS / "bench.py"
MAKE_SYN = SCRIPTS / "make_synthetic.py"

sys.path.insert(0, str(SCRIPTS))
import make_synthetic  # noqa: E402
import measure  # noqa: E402


def run_cli(*args):
    return subprocess.run(
        [sys.executable, *args],
        capture_output=True,
        text=True,
    )


def test_verdict_rule():
    assert measure.verdict(73.9, 75.8, 77.8, None) is None
    assert measure.verdict(73.9, 75.8, 77.8, 79) == "FALSE"
    assert measure.verdict(73.9, 75.8, 77.8, 70) == "FALSE"
    # Width 3.9 <= 7.58 (10% of 75.8) -> TRUE
    assert measure.verdict(73.9, 75.8, 77.8, 76.0) == "TRUE"
    # Exact boundary: width == 0.1 * mid -> TRUE
    assert measure.verdict(95.0, 100.0, 105.0, 105.0) == "TRUE"
    # Wide interval: width 12.0 > 10.0 -> CANT_TELL
    assert measure.verdict(94.0, 100.0, 106.0, 100.0) == "CANT_TELL"
    # Wide interval but claim outside -> still FALSE
    assert measure.verdict(94.0, 100.0, 106.0, 120.0) == "FALSE"


def test_measure_plane_json_and_text_preserved():
    r_text = run_cli(
        str(MEASURE),
        "plane",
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
        "--claim",
        "79",
    )
    assert r_text.returncode == 0
    assert "estimate " in r_text.stdout
    assert "95% range" in r_text.stdout
    assert "claim 79: INCONSISTENT" in r_text.stdout

    r_json = run_cli(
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
        "--claim",
        "79",
    )
    assert r_json.returncode == 0
    data = json.loads(r_json.stdout)
    assert data["schema"] == 1
    assert data["method"] == "plane"
    assert data["unit"] == "in"
    assert data["claim"] == 79.0
    assert data["verdict"] == "FALSE"
    assert data["low"] < data["estimate"] < data["high"]
    assert isinstance(data["assumptions"], list) and data["assumptions"]
    assert isinstance(data["warnings"], list)
    assert data["points"] == {
        "ref_top": [100.0, 50.0],
        "ref_base": [100.0, 850.0],
        "top": [400.0, 90.0],
        "base": [400.0, 848.0],
    }


def test_measure_depth_and_fall_json_and_negative_coords():
    r_fall = run_cli(
        str(MEASURE),
        "fall",
        "--json",
        "--unit",
        "m",
        "--frames",
        "30",
        "--fps",
        "30",
        "--claim",
        "4.9",
    )
    assert r_fall.returncode == 0
    fall_data = json.loads(r_fall.stdout)
    assert fall_data["schema"] == 1
    assert fall_data["method"] == "fall"
    assert fall_data["unit"] == "m"
    assert fall_data["estimate"] == pytest.approx(0.5 * measure.G, rel=1e-6)
    # ±1 frame at 30 frames is 13.3% width (>10%), so verdict must be CANT_TELL.
    assert fall_data["verdict"] == "CANT_TELL"
    assert "real-time footage" in fall_data["assumptions"]

    # At 60 frames / 60 fps, ±1 frame is 6.7% width (<=10%), so verdict is TRUE.
    r_fall60 = run_cli(
        str(MEASURE),
        "fall",
        "--json",
        "--unit",
        "m",
        "--frames",
        "60",
        "--fps",
        "60",
        "--claim",
        "4.9",
    )
    assert r_fall60.returncode == 0
    assert json.loads(r_fall60.stdout)["verdict"] == "TRUE"

    # Negative x coordinate should succeed with --flag=value syntax.
    r_neg = run_cli(
        str(MEASURE),
        "depth",
        "--json",
        "--unit",
        "m",
        "--ref=2.0",
        "--ref-top=-250,150",
        "--ref-base=-250,900",
        "--top=600,300",
        "--base=600,650",
        "--horizon=400",
        "--err=0",
        "--tol=0",
        "--horizon-err=0",
    )
    assert r_neg.returncode == 0
    neg_data = json.loads(r_neg.stdout)
    assert neg_data["verdict"] is None
    assert neg_data["points"]["ref_top"] == [-250.0, 150.0]


@pytest.mark.parametrize(
    "bad_args",
    [
        ["fall", "--frames", "-1", "--fps", "30"],
        ["fall", "--frames", "10", "--fps", "0"],
        ["plane", "--ref", "0", "--ref-top", "0,0", "--ref-base", "0,10", "--top", "5,0", "--base", "5,10"],
        ["plane", "--ref", "10", "--ref-top", "bad", "--ref-base", "0,10", "--top", "5,0", "--base", "5,10"],
        [
            "depth",
            "--ref",
            "2",
            "--ref-top",
            "0,500",
            "--ref-base",
            "0,300",
            "--top",
            "10,450",
            "--base",
            "10,350",
            "--horizon",
            "400",
        ],
    ],
)
def test_measure_bad_input_exits_2(bad_args):
    r = run_cli(str(MEASURE), *bad_args)
    assert r.returncode == 2


def test_noise_free_synthetic_under_0_1_pct(tmp_path):
    cases_dir = tmp_path / "cases"
    results_dir = tmp_path / "results"
    r_gen = run_cli(
        str(MAKE_SYN),
        "--seed",
        "1",
        "--n",
        "20",
        "--noise",
        "0",
        "--no-adversarial",
        "--out-dir",
        str(cases_dir),
    )
    assert r_gen.returncode == 0

    r_bench = run_cli(
        str(BENCH),
        "run",
        "--json",
        "--cases-dir",
        str(cases_dir),
        "--results-dir",
        str(results_dir),
    )
    assert r_bench.returncode == 0
    payload = json.loads(r_bench.stdout)
    overall = payload["summary"]["overall"]
    assert overall["failed"] == 0
    assert overall["worst_abs_pct_error"] < 0.1
    assert overall["median_abs_pct_error"] < 0.1


def test_noisy_synthetic_accuracy_coverage_and_cant_tell(tmp_path):
    cases_dir = tmp_path / "cases"
    results_dir = tmp_path / "results"
    r_gen = run_cli(
        str(MAKE_SYN),
        "--seed",
        "1",
        "--n",
        "40",
        "--noise",
        "3",
        "--out-dir",
        str(cases_dir),
    )
    assert r_gen.returncode == 0

    r_bench = run_cli(
        str(BENCH),
        "run",
        "--json",
        "--cases-dir",
        str(cases_dir),
        "--results-dir",
        str(results_dir),
    )
    assert r_bench.returncode == 0
    payload = json.loads(r_bench.stdout)
    by_tag = payload["summary"]["by_tag"]

    assert payload["summary"]["overall"]["failed"] == 0
    level = by_tag["level"]
    assert level["median_abs_pct_error"] < 3.0
    assert level["coverage"] >= 0.90
    assert by_tag["cant-tell"]["count"] >= 1
    assert by_tag["bad-horizon"]["count"] >= 1
    assert by_tag["bad-horizon"]["median_abs_pct_error"] > level["median_abs_pct_error"]


def test_bench_tag_filter_and_failure_reporting(tmp_path):
    cases_dir = tmp_path / "cases"
    results_dir = tmp_path / "results"
    cases_dir.mkdir()

    good_case = {
        "id": "good-01",
        "method": "plane",
        "args": {
            "ref": 10.0,
            "ref_top": [0, 0],
            "ref_base": [0, 100],
            "top": [50, 0],
            "base": [50, 200],
            "err": 0,
            "tol": 0,
        },
        "truth": 20.0,
        "claim": 20.0,
        "expected_verdict": "TRUE",
        "unit": "m",
        "tags": ["smoke"],
    }
    bad_case = {
        "id": "fail-01",
        "method": "depth",
        "args": {
            "ref": 2.0,
            "ref_top": [0, 500],
            "ref_base": [0, 300],
            "top": [50, 450],
            "base": [50, 350],
            "horizon": 400,
        },
        "truth": 1.0,
        "claim": 1.0,
        "expected_verdict": "TRUE",
        "unit": "m",
        "tags": ["smoke"],
    }
    other_case = {**good_case, "id": "other-01", "tags": ["excluded"]}
    for c in (good_case, bad_case, other_case):
        (cases_dir / f"{c['id']}.json").write_text(json.dumps(c), encoding="utf-8")

    r = run_cli(
        str(BENCH),
        "run",
        "--tag",
        "smoke",
        "--json",
        "--cases-dir",
        str(cases_dir),
        "--results-dir",
        str(results_dir),
    )
    assert r.returncode == 0
    payload = json.loads(r.stdout)
    overall = payload["summary"]["overall"]
    assert overall["count"] == 2
    assert overall["succeeded"] == 1
    assert overall["failed"] == 1
    assert overall["failures"][0]["id"] == "fail-01"


def test_compare_exits_1_on_broken_formula(tmp_path):
    cases_dir = tmp_path / "cases"
    results_dir = tmp_path / "results"
    r_gen = run_cli(
        str(MAKE_SYN),
        "--seed",
        "1",
        "--n",
        "12",
        "--noise",
        "3",
        "--no-adversarial",
        "--out-dir",
        str(cases_dir),
    )
    assert r_gen.returncode == 0

    r_ok = run_cli(
        str(BENCH),
        "run",
        "--json",
        "--cases-dir",
        str(cases_dir),
        "--results-dir",
        str(results_dir),
        "--measure",
        str(MEASURE),
    )
    assert r_ok.returncode == 0
    old_file = json.loads(r_ok.stdout)["saved_to"]

    # Create a deliberately broken measure script that multiplies depth result by 1.25.
    broken = tmp_path / "broken_measure.py"
    broken.write_text(
        MEASURE.read_text(encoding="utf-8").replace(
            "return camera * (b[1] - t[1]) / (b[1] - horizon)",
            "return 1.25 * camera * (b[1] - t[1]) / (b[1] - horizon)",
        ),
        encoding="utf-8",
    )

    r_bad = run_cli(
        str(BENCH),
        "run",
        "--json",
        "--cases-dir",
        str(cases_dir),
        "--results-dir",
        str(results_dir),
        "--measure",
        str(broken),
    )
    assert r_bad.returncode == 0
    new_file = json.loads(r_bad.stdout)["saved_to"]

    r_cmp = run_cli(str(BENCH), "compare", old_file, new_file)
    assert r_cmp.returncode == 1
    assert "REGRESSION:" in r_cmp.stdout

    # Comparing identical runs should exit 0.
    r_same = run_cli(str(BENCH), "compare", old_file, old_file)
    assert r_same.returncode == 0
    assert "OK: no regression" in r_same.stdout


def test_project_formula_matches_spec():
    # At Z=2, Y=1.5 (camera height) -> y == horizon (400), X=0 -> x == cx (500)
    assert make_synthetic.project(0.0, 1.5, 2.0) == [500.0, 400.0]
    # At Z=5, Y=0, X=1 -> x=700, y=700
    assert make_synthetic.project(1.0, 0.0, 5.0) == [700.0, 700.0]
