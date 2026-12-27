import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
PHYSICS = SCRIPTS / "physics.py"
BENCH = SCRIPTS / "bench.py"

sys.path.insert(0, str(SCRIPTS))
import physics  # noqa: E402


def run_cli(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def test_bare_numbers_and_invalid_inputs_exit_2():
    for bad in [
        ["projectile", "--speed", "20", "--angle", "45+-0 deg", "--height", "0+-0 m"],
        ["projectile", "--speed", "20+-0 m/s", "--angle", "120+-0 deg", "--height", "0+-0 m"],
        [
            "collision",
            "--m1",
            "-2+-0 kg",
            "--u1",
            "3+-0 m/s",
            "--m2",
            "1+-0 kg",
            "--u2",
            "0+-0 m/s",
            "--e",
            "1+-0 dimensionless",
        ],
        ["buoyancy", "--mass", "-1+-0 kg", "--volume", "0.01+-0 m^3"],
        ["units", "check", "1 m + 2 s", "--expect", "m"],
        ["units", "100 km/h", "--to", "kg"],
    ]:
        r = run_cli(str(PHYSICS), *bad)
        assert r.returncode == 2, f"expected exit 2 for {bad}, got {r.returncode}: {r.stdout} {r.stderr}"


def test_projectile_closed_form_drag_and_terminal_velocity():
    # 20 m/s, 45 deg, h=0 -> range 40.79 m, time 2.884 s, apex 10.20 m
    for mode, expected in (("range", 40.7886), ("time", 2.8842), ("apex", 10.1972)):
        r = run_cli(
            str(PHYSICS),
            "projectile",
            "--speed",
            "20+-0 m/s",
            "--angle",
            "45+-0 deg",
            "--height",
            "0+-0 m",
            "--solve",
            mode,
            "--json",
        )
        assert r.returncode == 0, r.stderr
        data = json.loads(r.stdout)
        assert data["estimate"] == pytest.approx(expected, rel=1e-3)
        assert "inputs" in data and "equations" in data and data["assumptions"]

    # Drag with Cd=0 matches closed form within 0.1% and step convergence < 0.1%.
    r_cd0 = run_cli(
        str(PHYSICS),
        "projectile",
        "--speed",
        "20+-0 m/s",
        "--angle",
        "45+-0 deg",
        "--height",
        "0+-0 m",
        "--drag",
        "--mass",
        "0.5+-0 kg",
        "--diameter",
        "0.1+-0 m",
        "--cd",
        "0+-0 dimensionless",
        "--solve",
        "range",
        "--json",
    )
    assert r_cd0.returncode == 0, r_cd0.stderr
    d0 = json.loads(r_cd0.stdout)
    assert abs(d0["estimate"] - 40.7886) / 40.7886 < 0.001
    assert d0["convergence"]["rel_diff"] < 0.001

    # Step convergence with non-zero drag.
    conv = physics.proj_rk4_converged(30.0, math.radians(40.0), 0.0, 0.145, 0.074, 0.35, 0.0)
    assert conv["rel_diff"] < 0.001
    assert conv["range"] < physics.proj_closed_form(30.0, math.radians(40.0), 0.0)["range"]

    # Long vertical drop directly through physics.proj_rk4_once approaches terminal velocity sqrt(2mg/(rho*A*Cd)).
    m, d, cd = 0.2, 0.1, 0.5
    vt = physics.terminal_velocity(m, d, cd)
    drop = physics.proj_rk4_once(0.0, 0.0, 1000.0, m, d, cd, 0.0, dt=0.02)
    assert abs(abs(drop["final_vy"]) - vt) / vt < 0.005

    # Inverse angle solve: two angles when reachable, unreachable when beyond max range.
    r_ang = run_cli(
        str(PHYSICS),
        "projectile",
        "--speed",
        "20+-0 m/s",
        "--angle",
        "45+-0 deg",
        "--height",
        "0+-0 m",
        "--solve",
        "angle",
        "--target",
        "30+-0 m",
        "--json",
    )
    assert r_ang.returncode == 0
    ad = json.loads(r_ang.stdout)
    assert ad["reachable"] is True and len(ad["angles_deg"]) == 2
    assert ad["angles_deg"][0] + ad["angles_deg"][1] == pytest.approx(90.0, abs=0.2)

    r_un = run_cli(
        str(PHYSICS),
        "projectile",
        "--speed",
        "20+-0 m/s",
        "--angle",
        "45+-0 deg",
        "--height",
        "0+-0 m",
        "--solve",
        "angle",
        "--target",
        "100+-0 m",
        "--json",
    )
    assert r_un.returncode == 0
    assert json.loads(r_un.stdout)["reachable"] is False


def test_collision_elastic_inelastic_flagged_and_duration():
    # e=1 -> v1=1, v2=4
    r1 = run_cli(
        str(PHYSICS),
        "collision",
        "--m1",
        "2+-0 kg",
        "--u1",
        "3+-0 m/s",
        "--m2",
        "1+-0 kg",
        "--u2",
        "0+-0 m/s",
        "--e",
        "1+-0 dimensionless",
        "--json",
    )
    assert r1.returncode == 0, r1.stderr
    d1 = json.loads(r1.stdout)
    assert d1["v1_mps"][1] == pytest.approx(1.0, abs=1e-6)
    assert d1["v2_mps"][1] == pytest.approx(4.0, abs=1e-6)
    assert d1["ke_loss_j"][1] == pytest.approx(0.0, abs=1e-6)

    # e=0 -> v1=2, v2=2, 3 J lost
    r0 = run_cli(
        str(PHYSICS),
        "collision",
        "--m1",
        "2+-0 kg",
        "--u1",
        "3+-0 m/s",
        "--m2",
        "1+-0 kg",
        "--u2",
        "0+-0 m/s",
        "--e",
        "0+-0 dimensionless",
        "--duration",
        "0.1+-0 s",
        "--json",
    )
    assert r0.returncode == 0, r0.stderr
    d0 = json.loads(r0.stdout)
    assert d0["v1_mps"][1] == pytest.approx(2.0, abs=1e-6)
    assert d0["v2_mps"][1] == pytest.approx(2.0, abs=1e-6)
    assert d0["ke_loss_j"][1] == pytest.approx(3.0, abs=1e-6)
    assert d0["average_force_n"][1] == pytest.approx(20.0, abs=1e-6)
    assert "average" in d0["force_note"].lower() and "not peak" in d0["force_note"].lower()

    # Audit v1=1, v2=5 must flag e > 1 and KE gain with all causes.
    rf = run_cli(
        str(PHYSICS),
        "collision",
        "--m1",
        "2+-0 kg",
        "--u1",
        "3+-0 m/s",
        "--m2",
        "1+-0 kg",
        "--u2",
        "0+-0 m/s",
        "--v1",
        "1+-0 m/s",
        "--v2",
        "5+-0 m/s",
        "--json",
    )
    assert rf.returncode == 0, rf.stderr
    df = json.loads(rf.stdout)
    assert df["energy_gain_flagged"] is True
    assert df["implied_e"][1] > 1.0
    warn = " ".join(df["warnings"]).lower()
    for word in ("explosive", "spring", "motor", "external push", "bad measurement"):
        assert word in warn

    # 2D collision along default normal (1,0) matches 1D.
    r2d = run_cli(
        str(PHYSICS),
        "collision",
        "--2d",
        "--m1",
        "2+-0 kg",
        "--u1",
        "3+-0,1+-0 m/s",
        "--m2",
        "1+-0 kg",
        "--u2",
        "0+-0,0+-0 m/s",
        "--e",
        "1+-0 dimensionless",
        "--normal",
        "1,0",
        "--json",
    )
    assert r2d.returncode == 0, r2d.stderr
    d2d = json.loads(r2d.stdout)
    assert d2d["v1"]["x"][1] == pytest.approx(1.0, abs=1e-6)
    assert d2d["v1"]["y"][1] == pytest.approx(1.0, abs=1e-6)
    assert d2d["v2"]["x"][1] == pytest.approx(4.0, abs=1e-6)
    assert d2d["v2"]["y"][1] == pytest.approx(0.0, abs=1e-6)


def test_buoyancy_water_and_helium():
    # 6 kg, 0.01 m^3 in water -> floats, 60% submerged, 98.07 N when fully under.
    rw = run_cli(
        str(PHYSICS),
        "buoyancy",
        "--mass",
        "6+-0 kg",
        "--volume",
        "0.01+-0 m^3",
        "--fluid",
        "water",
        "--json",
    )
    assert rw.returncode == 0, rw.stderr
    dw = json.loads(rw.stdout)
    assert dw["floats"] is True
    assert dw["estimate"] == pytest.approx(0.60, abs=1e-6)
    assert dw["buoyant_force_full_n"][1] == pytest.approx(98.0665, abs=0.01)
    assert any("surface tension" in a.lower() for a in dw["assumptions"])

    # Helium lifting 70 kg with no envelope -> ~66.3 m^3
    rh = run_cli(
        str(PHYSICS),
        "buoyancy",
        "--lift",
        "70+-0 kg",
        "--gas",
        "helium",
        "--json",
    )
    assert rh.returncode == 0, rh.stderr
    dh = json.loads(rh.stdout)
    assert dh["estimate"] == pytest.approx(66.2879, abs=0.1)


def test_units_and_check_and_reproducibility():
    r1 = run_cli(str(PHYSICS), "units", "100 km/h", "--to", "m/s", "--json")
    assert r1.returncode == 0, r1.stderr
    assert json.loads(r1.stdout)["estimate"] == pytest.approx(27.7778, abs=1e-3)

    r2 = run_cli(str(PHYSICS), "units", "check", "0.5*(2 kg)*(3 m/s)**2", "--expect", "J", "--json")
    assert r2.returncode == 0, r2.stderr
    assert json.loads(r2.stdout)["estimate"] == pytest.approx(9.0, abs=1e-6)

    rc = run_cli(str(PHYSICS), "check", "--quantity", "g", "--value", "15+-0.5 m/s^2", "--json")
    assert rc.returncode == 0, rc.stderr
    dc = json.loads(rc.stdout)
    assert dc["extraordinary"] is True
    assert "bipm.org" in dc["reference"]["source"]
    assert any("extraordinary" in w.lower() for w in dc["warnings"])

    # Determinism: same seed produces identical JSON output.
    args = [
        str(PHYSICS),
        "projectile",
        "--speed",
        "20+-1 m/s",
        "--angle",
        "45+-2 deg",
        "--height",
        "1+-0.1 m",
        "--seed",
        "42",
        "--json",
    ]
    a1 = run_cli(*args).stdout
    a2 = run_cli(*args).stdout
    assert a1 == a2


def test_physics_bench_cases_run():
    r = run_cli(str(BENCH), "run", "--tag", "physics", "--json")
    assert r.returncode == 0, r.stderr
    payload = json.loads(r.stdout)
    ov = payload["summary"]["overall"]
    assert ov["count"] == 5
    assert ov["succeeded"] == 5
    assert ov["failed"] == 0
    assert ov["false_confident"] == 0
    assert ov["median_abs_pct_error"] < 0.2
