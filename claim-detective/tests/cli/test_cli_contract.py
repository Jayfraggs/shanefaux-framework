"""CLI contract tests: schema validation, --help, exit codes, odd filenames, core-only (Pack 10.3)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = ROOT / "scripts"
SCHEMA_PATH = ROOT / "schema" / "result.schema.json"

sys.path.insert(0, str(ROOT / "tests"))
from fixtures.make import make_pinhole_scene, make_test_clip, make_test_image  # noqa: E402

SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

HELP_COMMANDS = [
    ["measure.py", "--help"],
    ["measure.py", "grid", "--help"],
    ["measure.py", "plane", "--help"],
    ["measure.py", "depth", "--help"],
    ["measure.py", "fall", "--help"],
    ["rectify.py", "--help"],
    ["forensics.py", "--help"],
    ["card.py", "--help"],
    ["video.py", "--help"],
    ["video.py", "info", "--help"],
    ["video.py", "sharp", "--help"],
    ["video.py", "extract", "--help"],
    ["video.py", "track", "--help"],
    ["video.py", "motion", "--help"],
    ["physics.py", "--help"],
    ["physics.py", "projectile", "--help"],
    ["physics.py", "collision", "--help"],
    ["physics.py", "buoyancy", "--help"],
    ["physics.py", "units", "--help"],
    ["physics.py", "check", "--help"],
    ["detect.py", "--help"],
    ["detect.py", "segment", "--help"],
    ["detect.py", "depth", "--help"],
    ["detect.py", "confirm", "--help"],
    ["setup_models.py", "--help"],
    ["bench.py", "--help"],
    ["bench.py", "run", "--help"],
    ["bench.py", "compare", "--help"],
    ["make_synthetic.py", "--help"],
    ["investigate/blind.py", "--help"],
    ["investigate/blind.py", "seal", "--help"],
    ["investigate/blind.py", "lock", "--help"],
    ["investigate/blind.py", "reveal", "--help"],
    ["investigate/blind_check.py", "--help"],
    ["investigate/blind_check.py", "check-task", "--help"],
    ["investigate/blind_check.py", "mask-caption", "--help"],
    ["investigate/blind_check.py", "status", "--help"],
    ["investigate/budget.py", "--help"],
    ["investigate/checklist.py", "--help"],
    ["investigate/suspects.py", "--help"],
    ["investigate/suspects.py", "rank", "--help"],
    ["investigate/suspects.py", "flip", "--help"],
    ["investigate/witnesses.py", "--help"],
    ["investigate/witnesses.py", "plan", "--help"],
    ["investigate/witnesses.py", "compare", "--help"],
    ["investigate/theories.py", "--help"],
    ["investigate/theories.py", "init", "--help"],
    ["investigate/theories.py", "update", "--help"],
    ["investigate/theories.py", "show", "--help"],
    ["investigate/theory_tests.py", "--help"],
    ["investigate/theory_tests.py", "forced-perspective", "--help"],
    ["investigate/theory_tests.py", "playback-speed", "--help"],
    ["investigate/theory_tests.py", "hidden-support", "--help"],
    ["investigate/theory_tests.py", "cut-composite", "--help"],
    ["investigate/clues.py", "--help"],
    ["investigate/clues.py", "shadows", "--help"],
    ["investigate/clues.py", "reflections", "--help"],
    ["investigate/clues.py", "pendulum", "--help"],
    ["investigate/clues.py", "apply", "--help"],
    ["investigate/experiment.py", "--help"],
    ["investigate/experiment.py", "design", "--help"],
    ["investigate/experiment.py", "add", "--help"],
    ["investigate/report.py", "--help"],
    ["investigate/report.py", "build", "--help"],
    ["investigate/report.py", "script", "--help"],
    ["investigate/run.py", "--help"],
    ["investigate/run.py", "status", "--help"],
]


def _run(*args, cwd=None):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / args[0]), *args[1:]],
        capture_output=True,
        text=True,
        cwd=cwd,
    )


@pytest.mark.parametrize("argv", HELP_COMMANDS)
def test_subcommand_help_exits_zero(argv):
    proc = _run(*argv)
    assert proc.returncode == 0, f"{argv}: {proc.stderr}"
    assert "usage:" in proc.stdout.lower()


@pytest.mark.parametrize(
    ("argv", "check_result_schema"),
    [
        (
            [
                "measure.py",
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
                "--claim",
                "72",
                "--unit",
                "in",
                "--json",
            ],
            True,
        ),
        (
            [
                "measure.py",
                "depth",
                "--ref",
                "2.0",
                "--ref-top",
                "233,233",
                "--ref-base",
                "233,900",
                "--top",
                "680,340",
                "--base",
                "680,700",
                "--horizon",
                "400",
                "--claim",
                "1.8",
                "--unit",
                "m",
                "--json",
            ],
            True,
        ),
        (["measure.py", "fall", "--frames", "36", "--fps", "30", "--claim", "7", "--unit", "m", "--json"], True),
        (
            [
                "physics.py",
                "projectile",
                "--speed",
                "20+-0.5 m/s",
                "--angle",
                "45+-1 deg",
                "--height",
                "0+-0 m",
                "--solve",
                "range",
                "--json",
            ],
            True,
        ),
        (
            [
                "physics.py",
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
            ],
            True,
        ),
        (
            ["physics.py", "buoyancy", "--mass", "6+-0 kg", "--volume", "0.01+-0 m^3", "--fluid", "water", "--json"],
            True,
        ),
        (["physics.py", "units", "100 km/h", "--to", "m/s", "--json"], False),
        (["physics.py", "check", "--quantity", "g", "--value", "9.81+-0.1 m/s^2", "--json"], False),
        (["investigate/clues.py", "pendulum", "--length", "1.0", "--period", "2.006", "--json"], False),
    ],
)
def test_good_subcommands_pure_json(argv, check_result_schema):
    proc = _run(*argv)
    assert proc.returncode == 0, f"{argv} stderr={proc.stderr}"
    data = json.loads(proc.stdout)
    assert isinstance(data, dict)
    if check_result_schema:
        jsonschema.validate(instance=data, schema=SCHEMA)


def test_setup_models_dry_run_exits_zero():
    proc = _run("setup_models.py", "--dry-run")
    assert proc.returncode == 0, proc.stderr
    assert "Dry run: no files downloaded." in proc.stdout


@pytest.mark.parametrize(
    "argv",
    [
        [
            "measure.py",
            "plane",
            "--ref",
            "-1",
            "--ref-top",
            "0,0",
            "--ref-base",
            "0,100",
            "--top",
            "10,0",
            "--base",
            "10,100",
        ],
        [
            "measure.py",
            "depth",
            "--ref",
            "2",
            "--ref-top",
            "0,200",
            "--ref-base",
            "0,300",
            "--top",
            "10,200",
            "--base",
            "10,500",
            "--horizon",
            "400",
        ],
        ["measure.py", "fall", "--frames", "-5", "--fps", "30"],
        ["measure.py", "grid", "nonexistent_file.png", "out.png"],
        [
            "rectify.py",
            "--image",
            "missing.png",
            "--corners",
            "0,0 10,0 10,10 0,10",
            "--width",
            "1",
            "--height",
            "1",
            "--measure",
            "1,1 5,5",
        ],
        ["forensics.py", "nonexistent_file.jpg"],
        ["card.py", "--image", "missing.png", "--result", "missing.json", "--out", "out.png"],
        ["video.py", "info", "missing.mp4"],
        ["video.py", "motion", "missing.csv", "--scale-ref-px", "100", "--scale-ref-len", "1.0"],
        ["physics.py", "projectile", "--speed", "20", "--angle", "45 deg", "--height", "0 m", "--solve", "range"],
        ["physics.py", "units", "100 bananas", "--to", "m/s"],
        ["bench.py", "compare", "missing_old.json", "missing_new.json"],
        ["make_synthetic.py", "--n", "-3"],
        ["investigate/blind.py", "lock", "--case-dir", "missing_dir", "--points", "missing.json", "--method", "plane"],
        ["investigate/run.py", "status", "missing_dir"],
        ["investigate/clues.py", "apply", "missing_dir", "missing_clues.json"],
    ],
)
def test_bad_inputs_exit_2_no_traceback(argv):
    proc = _run(*argv)
    assert proc.returncode == 2, f"{argv}: expected rc=2 got {proc.returncode}, stderr={proc.stderr!r}"
    assert "Traceback" not in proc.stderr
    assert "Traceback" not in proc.stdout
    assert proc.stderr.strip() != ""


@pytest.mark.ffmpeg
def test_video_and_rectify_good_json_and_schema(tmp_path):
    clip = make_test_clip(tmp_path / "fall.mp4", frames=15, fps=30, mode="fall")
    info = _run("video.py", "info", str(clip), "--json")
    assert info.returncode == 0, info.stderr
    assert json.loads(info.stdout)["resolution"] == [320, 240]

    csv_path = tmp_path / "track.csv"
    lines = ["frame,timestamp,x,y,fb_err,cam_dx,cam_dy"]
    for i in range(15):
        t = i / 30.0
        y = 30.0 + 0.5 * 980.665 * t * t
        lines.append(f"{i},{t:.6f},160.0,{y:.4f},0.1,0.0,0.0")
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    mot = _run(
        "video.py",
        "motion",
        str(csv_path),
        "--scale-ref-px",
        "100",
        "--scale-ref-len",
        "1.0",
        "--fit",
        "fall",
        "--json",
    )
    assert mot.returncode == 0, mot.stderr
    jsonschema.validate(instance=json.loads(mot.stdout), schema=SCHEMA)

    img = make_test_image(tmp_path / "flat.png")
    rect = _run(
        "rectify.py",
        "--image",
        str(img),
        "--corners",
        "100,100 500,100 500,500 100,500",
        "--width",
        "2",
        "--height",
        "2",
        "--unit",
        "m",
        "--measure",
        "150,200 350,200",
        "--claim",
        "1.0",
        "--json",
    )
    assert rect.returncode == 0, rect.stderr
    jsonschema.validate(instance=json.loads(rect.stdout), schema=SCHEMA)


@pytest.mark.exiftool
@pytest.mark.parametrize("name", ["space name.png", "café_日本語.png", "-leading-dash.png"])
def test_odd_filenames_handled_safely(tmp_path, name):
    scene = make_pinhole_scene()
    img = make_test_image(tmp_path / name, scene=scene)
    grid_out = tmp_path / f"grid_{name}"

    g = _run("measure.py", "grid", str(img), str(grid_out))
    assert g.returncode == 0, g.stderr
    assert grid_out.exists()

    # Pass via absolute path so a leading '-' basename is never parsed as a flag.
    f = _run("forensics.py", str(img), "--json")
    assert f.returncode == 0, f.stderr
    json.loads(f.stdout)

    m = _run(
        "measure.py",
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
        "--unit",
        "in",
        "--json",
    )
    assert m.returncode == 0, m.stderr
    res_path = tmp_path / "res.json"
    res_path.write_text(m.stdout, encoding="utf-8")
    card_out = tmp_path / f"card_{name}"
    c = _run("card.py", "--image", str(img), "--result", str(res_path), "--out", str(card_out))
    assert c.returncode == 0, c.stderr
    assert card_out.exists()


def test_core_commands_work_without_ai_packages():
    blocker = (
        "import sys\n"
        "BLOCKED = {'torch', 'torchvision', 'transformers', 'sam2', 'depth_anything_3', 'huggingface_hub'}\n"
        "class Blocker:\n"
        "    def find_spec(self, fullname, path, target=None):\n"
        "        if fullname.split('.')[0] in BLOCKED:\n"
        "            raise ImportError(f'Blocked AI package {fullname}')\n"
        "        return None\n"
        "sys.meta_path.insert(0, Blocker())\n"
        "import runpy\n"
        f"sys.argv = [{str(SCRIPTS / 'measure.py')!r}, 'fall', '--frames', '36', '--fps', '30', '--json']\n"
        f"runpy.run_path({str(SCRIPTS / 'measure.py')!r}, run_name='__main__')\n"
    )
    proc = subprocess.run([sys.executable, "-c", blocker], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    jsonschema.validate(instance=json.loads(proc.stdout), schema=SCHEMA)
