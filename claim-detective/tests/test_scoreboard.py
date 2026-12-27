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
