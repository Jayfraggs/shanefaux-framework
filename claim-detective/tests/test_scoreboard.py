"""Tests for confidence scoreboard metrics (Pack 11a)."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import scoreboard  # noqa: E402


def _make_case(
    cid,
    *,
    truth=100.0,
    est=100.0,
    lo=95.0,
    hi=105.0,
    verdict="TRUE",
    expected="TRUE",
    domain="real",
    split="holdout",
    method="depth",
    tags=None,
    status="ok",
    error=None,
    exit_code=0,
):
    return {
        "id": cid,
        "method": method,
        "domain": domain,
        "split": split,
        "tags": tags or ([domain] + [method]),
        "truth": truth,
        "estimate": est,
        "low": lo,
        "high": hi,
        "verdict": verdict,
        "expected_verdict": expected,
        "status": status,
        "error": error,
        "exit_code": exit_code,
    }


def test_wilson_interval_47_of_50():
    lo, hi = scoreboard.wilson_interval_95(47, 50)
    assert lo is not None and hi is not None
    assert math.isclose(lo, 0.838, abs_tol=0.01)
    assert math.isclose(hi, 0.979, abs_tol=0.01)


def test_real_and_synthetic_never_pooled_and_dedupe_counts_once(tmp_path):
    r1 = tmp_path / "r1.json"
    r2 = tmp_path / "r2.json"
    r1.write_text(
        json.dumps(
            {
                "timestamp": "20261227T010000Z",
                "cases": [
                    _make_case("real-1", domain="real", est=102.0, truth=100.0, lo=95.0, hi=105.0),
                    _make_case(
                        "real-2",
                        domain="real",
                        est=120.0,
                        truth=100.0,
                        lo=110.0,
                        hi=130.0,
                        verdict="FALSE",
                        expected="TRUE",
                    ),
                    _make_case("real-tune", domain="real", split="tune", est=100.0, truth=100.0),
                    _make_case("syn-1", domain="synthetic", est=100.0, truth=100.0),
                    _make_case("ref-1", domain="real", status="error", error="Unstable geometry", exit_code=2),
                    _make_case("crash-1", domain="real", status="error", error="ZeroDivisionError", exit_code=1),
                ],
            }
        ),
        encoding="utf-8",
    )
    # Duplicate real-1 with newer timestamp must replace, not increase n.
    r2.write_text(
        json.dumps(
            {
                "timestamp": "20261227T020000Z",
                "cases": [
                    _make_case("real-1", domain="real", est=101.0, truth=100.0, lo=95.0, hi=105.0),
                ],
            }
        ),
        encoding="utf-8",
    )

    out_json = tmp_path / "score.json"
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "scoreboard.py"), "compute", str(r1), str(r2), "--out", str(out_json), "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    score = json.loads(proc.stdout)
    assert score["total_unique_cases"] == 6

    real_holdout = score["real"]["holdout"]
    assert real_holdout["n"] == 2
    assert real_holdout["covered"] == 1
    assert real_holdout["false_confident"] == 1
    assert real_holdout["too_few_cases"] is True
    assert real_holdout["message"] == "too few cases"
    assert real_holdout["refusals"] == 1
    assert real_holdout["crashes"] == 1
    assert real_holdout["signed_bias"] == 10.5

    syn_holdout = score["synthetic"]["holdout"]
    assert syn_holdout["n"] == 1
    assert syn_holdout["covered"] == 1
    assert score["real"]["tune"]["n"] == 1


def test_small_n_cli_prints_too_few_cases_without_percent_headline(tmp_path):
    r = tmp_path / "r.json"
    r.write_text(
        json.dumps({"timestamp": "20261227T010000Z", "cases": [_make_case(f"c{i}") for i in range(5)]}),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "scoreboard.py"), "compute", str(r), "--out", str(tmp_path / "s.json")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "too few cases" in proc.stdout
    assert "%" not in proc.stdout


def test_report_headline_chart_history_and_private_redaction(tmp_path):
    secret_id = "SECRET_PRIVATE_CASE_7741"
    cases = [
        _make_case(
            f"{secret_id}_{i}",
            domain="real",
            split="holdout",
            truth=100.0,
            est=100.0 if i < 20 else 115.0,
            lo=95.0 if i < 20 else 108.0,
            hi=105.0 if i < 20 else 122.0,
            verdict="TRUE" if i < 20 else "FALSE",
            expected="TRUE",
        )
        for i in range(25)
    ]
    res_file = tmp_path / "private_bench.json"
    res_file.write_text(json.dumps({"timestamp": "20261227T030000Z", "cases": cases}), encoding="utf-8")

    score_path = tmp_path / "score.json"
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "scoreboard.py"),
            "compute",
            str(res_file),
            "--private",
            "--out",
            str(score_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    score_text = score_path.read_text(encoding="utf-8")
    assert secret_id not in score_text

    hist_path = tmp_path / "history.jsonl"
    out_md = tmp_path / "SCOREBOARD.md"
    chart_png = tmp_path / "calibration.png"

    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "scoreboard.py"),
            "report",
            str(score_path),
            "--out",
            str(out_md),
            "--chart",
            str(chart_png),
            "--history",
            str(hist_path),
            "--commit",
            "abc1234",
            "--date",
            "2026-12-27T00:00:00Z",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    md = out_md.read_text(encoding="utf-8")
    assert "Truth inside the 95% range in 20 of 25 held-out real cases" in md
    assert "below 90%" in md
    assert secret_id not in md
    assert chart_png.is_file() and chart_png.stat().st_size > 100

    # Change case set hash and verify warning is emitted.
    score2 = json.loads(score_text)
    score2["case_set_hash"] = "differenthash999"
    score2_path = tmp_path / "score2.json"
    score2_path.write_text(json.dumps(score2), encoding="utf-8")
    out_md2 = tmp_path / "SCOREBOARD2.md"
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "scoreboard.py"),
            "report",
            str(score2_path),
            "--out",
            str(out_md2),
            "--history",
            str(hist_path),
            "--commit",
            "def5678",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    md2 = out_md2.read_text(encoding="utf-8")
    assert "case set changed" in md2.lower()
    assert len(hist_path.read_text(encoding="utf-8").splitlines()) == 2


def test_measure_json_emits_50_80_95_intervals():
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "measure.py"),
            "plane",
            "--ref",
            "80",
            "--ref-top",
            "100,100",
            "--ref-base",
            "100,500",
            "--top",
            "300,140",
            "--base",
            "300,500",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    ivs = data["intervals"]
    assert set(ivs.keys()) == {"50", "80", "95"}
    w50 = ivs["50"][1] - ivs["50"][0]
    w80 = ivs["80"][1] - ivs["80"][0]
    w95 = ivs["95"][1] - ivs["95"][0]
    assert w50 <= w80 <= w95


def test_wilson_edge_cases_and_missing_file_exit_2(tmp_path):
    assert scoreboard.wilson_interval_95(0, 0) == (None, None)
    lo0, hi0 = scoreboard.wilson_interval_95(0, 20)
    assert lo0 == 0.0 and 0.0 < hi0 < 0.25
    lo1, hi1 = scoreboard.wilson_interval_95(20, 20)
    assert 0.75 < lo1 < 1.0 and hi1 == 1.0

    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "scoreboard.py"),
            "compute",
            str(tmp_path / "does_not_exist.json"),
            "--out",
            str(tmp_path / "out.json"),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2
    assert "not found" in proc.stderr.lower()


def test_report_fallback_to_synthetic_calibration_unchanged_hash_and_high_coverage(tmp_path):
    # Only synthetic holdout cases with 100% coverage (>= 90% -> no review suggestion)
    cases = [
        _make_case(f"syn-{i}", domain="synthetic", split="holdout", truth=100.0, est=100.0, lo=95.0, hi=105.0)
        for i in range(20)
    ]
    res_file = tmp_path / "syn.json"
    res_file.write_text(json.dumps({"timestamp": "20261227T040000Z", "cases": cases}), encoding="utf-8")
    score_path = tmp_path / "score.json"
    subprocess.run(
        [sys.executable, str(SCRIPTS / "scoreboard.py"), "compute", str(res_file), "--out", str(score_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    hist_path = tmp_path / "history.jsonl"
    md1 = tmp_path / "s1.md"
    md2 = tmp_path / "s2.md"
    for out_md in (md1, md2):
        subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "scoreboard.py"),
                "report",
                str(score_path),
                "--out",
                str(out_md),
                "--history",
                str(hist_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    text1 = md1.read_text(encoding="utf-8")
    text2 = md2.read_text(encoding="utf-8")
    assert "0 of 0 held-out real cases" in text1
    assert "below 90%" not in text1
    assert "| 95% | 20 | 20 | 100.0% |" in text1
    assert "case set changed" not in text2.lower()


def test_private_mode_omits_failure_ids_and_reasons(tmp_path):
    secret_cid = "PRIVATE_CRASH_ID_9090"
    secret_reason = "failed reading /private/home/photo_9090.jpg"
    res_file = tmp_path / "priv.json"
    res_file.write_text(
        json.dumps(
            {
                "timestamp": "20261227T040000Z",
                "cases": [
                    _make_case(secret_cid, domain="real", status="error", error=secret_reason, exit_code=2),
                ],
            }
        ),
        encoding="utf-8",
    )
    score_path = tmp_path / "score.json"
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "scoreboard.py"),
            "compute",
            str(res_file),
            "--private",
            "--out",
            str(score_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    raw = score_path.read_text(encoding="utf-8")
    assert secret_cid not in raw
    assert secret_reason not in raw
    data = json.loads(raw)
    assert data["real"]["holdout"]["refusals"] == 1
    assert data["real"]["holdout"]["failures"] == []
