"""Protocol, parity, security, and 10-task evaluation tests for mcp_server (Pack 14b)."""

from __future__ import annotations

import asyncio
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

mcp = pytest.importorskip("mcp")
from mcp import Client  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = REPO_ROOT / "claim-detective" / "scripts"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mcp_server.server import create_server  # noqa: E402


@pytest.fixture(autouse=True)
def _allow_unix_socket_for_asyncio():
    import pytest_socket

    pytest_socket.enable_socket()
    pytest_socket.disable_socket(allow_unix_socket=True)
    try:
        yield
    finally:
        pytest_socket.enable_socket()
        pytest_socket.disable_socket()


def _call(coro):
    return asyncio.run(coro)


def _extract_dict(res) -> dict:
    if getattr(res, "structured_content", None) is not None:
        sc = res.structured_content
        if isinstance(sc, dict):
            return sc
    for item in res.content:
        if getattr(item, "text", None):
            return json.loads(item.text)
    raise AssertionError(f"Could not extract JSON dict from tool result: {res}")


def test_list_tools_annotations_and_happy_paths(tmp_path):
    img = tmp_path / "photo.png"
    Image.new("RGB", (600, 600), (30, 35, 45)).save(img)
    server = create_server(tmp_path)

    async def run():
        async with Client(server) as client:
            tools_res = await client.list_tools()
            by_name = {t.name: t for t in tools_res.tools}
            expected = {
                "detective_grid",
                "detective_measure_plane",
                "detective_measure_depth",
                "detective_measure_fall",
                "detective_physics",
                "detective_card",
            }
            assert set(by_name.keys()) == expected
            for name in ("detective_grid", "detective_card"):
                ann = by_name[name].annotations
                assert ann.read_only_hint is False
                assert ann.destructive_hint is False
                assert ann.open_world_hint is False
            for name in (
                "detective_measure_plane",
                "detective_measure_depth",
                "detective_measure_fall",
                "detective_physics",
            ):
                ann = by_name[name].annotations
                assert ann.read_only_hint is True
                assert ann.destructive_hint is False
                assert ann.open_world_hint is False

            # Happy paths
            g = _extract_dict(
                await client.call_tool(
                    "detective_grid", {"image_path": "photo.png", "output_path": "grid.png", "step": 100}
                )
            )
            assert g["method"] == "grid"
            assert (tmp_path / "grid.png").is_file()

            pl = _extract_dict(
                await client.call_tool(
                    "detective_measure_plane",
                    {
                        "ref": 80.0,
                        "ref_top": [100, 100],
                        "ref_base": [100, 500],
                        "top": [300, 140],
                        "base": [300, 500],
                        "claim": 72.0,
                        "unit": "in",
                    },
                )
            )
            assert pl["verdict"] == "TRUE"

            dp = _extract_dict(
                await client.call_tool(
                    "detective_measure_depth",
                    {
                        "ref": 2.0,
                        "ref_top": [233, 233],
                        "ref_base": [233, 900],
                        "top": [680, 340],
                        "base": [680, 700],
                        "horizon": 400.0,
                        "claim": 1.8,
                        "unit": "m",
                    },
                )
            )
            assert dp["method"] == "depth"
            assert dp["low"] <= dp["estimate"] <= dp["high"]

            fl = _extract_dict(
                await client.call_tool("detective_measure_fall", {"frames": 36, "fps": 30, "claim": 7.06, "unit": "m"})
            )
            assert round(fl["estimate"], 2) == 7.06

            ph = _extract_dict(
                await client.call_tool(
                    "detective_physics",
                    {"speed": "20+-0.5 m/s", "angle": "45+-1 deg", "height": "0+-0 m", "solve": "range"},
                )
            )
            assert ph["method"] == "projectile"
            assert ph["low"] <= ph["estimate"] <= ph["high"]

            cd = _extract_dict(
                await client.call_tool(
                    "detective_card",
                    {"image_path": "photo.png", "result": dp, "output_path": "card.png", "claim_text": "Is it 1.8 m?"},
                )
            )
            assert cd["method"] == "card"
            assert (tmp_path / "card.png").is_file()

    _call(run())


def test_mcp_matches_cli_results_for_same_seed_and_inputs(tmp_path):
    server = create_server(tmp_path)
    cli_plane = json.loads(
        subprocess.check_output(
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
                "--err",
                "3",
                "--tol",
                "0.02",
                "--claim",
                "72",
                "--unit",
                "in",
                "--json",
            ],
            text=True,
        )
    )
    cli_phys = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                str(SCRIPTS / "physics.py"),
                "projectile",
                "--speed",
                "20+-0.5 m/s",
                "--angle",
                "45+-1 deg",
                "--height",
                "0+-0 m",
                "--solve",
                "range",
                "--seed",
                "1",
                "--runs",
                "4000",
                "--json",
            ],
            text=True,
        )
    )

    async def run():
        async with Client(server) as client:
            mp = _extract_dict(
                await client.call_tool(
                    "detective_measure_plane",
                    {
                        "ref": 80.0,
                        "ref_top": [100, 100],
                        "ref_base": [100, 500],
                        "top": [300, 140],
                        "base": [300, 500],
                        "err": 3.0,
                        "tol": 0.02,
                        "claim": 72.0,
                        "unit": "in",
                    },
                )
            )
            mph = _extract_dict(
                await client.call_tool(
                    "detective_physics",
                    {
                        "speed": "20+-0.5 m/s",
                        "angle": "45+-1 deg",
                        "height": "0+-0 m",
                        "solve": "range",
                        "seed": 1,
                        "runs": 4000,
                    },
                )
            )
            return mp, mph

    mp, mph = _call(run())
    assert math.isclose(mp["estimate"], cli_plane["estimate"], rel_tol=1e-9, abs_tol=1e-9)
    assert math.isclose(mp["low"], cli_plane["low"], rel_tol=1e-9, abs_tol=1e-9)
    assert math.isclose(mp["high"], cli_plane["high"], rel_tol=1e-9, abs_tol=1e-9)
    assert mp["verdict"] == cli_plane["verdict"]
    assert math.isclose(mph["estimate"], cli_phys["estimate"], rel_tol=1e-9, abs_tol=1e-9)


def test_path_attacks_and_error_paths(tmp_path):
    jail = tmp_path / "jail"
    jail.mkdir()
    outside = tmp_path / "outside.png"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(outside)
    good = jail / "ok.png"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(good)
    existing = jail / "exists.png"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(existing)
    link = jail / "escape.png"
    link.symlink_to(outside)

    server = create_server(jail)

    async def run():
        async with Client(server) as client:
            for bad_args in (
                # .. traversal
                {"image_path": "../outside.png", "output_path": "g1.png"},
                # absolute path
                {"image_path": str(outside), "output_path": "g2.png"},
                # symlink escape
                {"image_path": "escape.png", "output_path": "g3.png"},
                # overwrite attempt
                {"image_path": "ok.png", "output_path": "exists.png"},
            ):
                r = await client.call_tool("detective_grid", bad_args)
                assert r.is_error is True, f"expected error for {bad_args}"

            # Bad math / validation errors
            assert (
                await client.call_tool(
                    "detective_measure_plane",
                    {"ref": -5, "ref_top": [0, 0], "ref_base": [0, 100], "top": [10, 0], "base": [10, 100]},
                )
            ).is_error is True
            assert (
                await client.call_tool(
                    "detective_measure_depth",
                    {
                        "ref": 2,
                        "ref_top": [0, 200],
                        "ref_base": [0, 300],
                        "top": [10, 200],
                        "base": [10, 500],
                        "horizon": 400,
                    },
                )
            ).is_error is True
            assert (await client.call_tool("detective_measure_fall", {"frames": -1, "fps": 30})).is_error is True
            assert (
                await client.call_tool("detective_physics", {"speed": "20 m/s", "angle": "45 deg", "solve": "invalid"})
            ).is_error is True

    _call(run())


def test_ten_synthetic_evaluation_tasks_including_three_cant_tell(tmp_path):
    """10 checkable evaluation tasks through the real MCP client (3 must be CANT_TELL)."""
    server = create_server(tmp_path)
    tasks = [
        # 1. plane TRUE
        (
            "detective_measure_plane",
            dict(
                ref=80,
                ref_top=[100, 100],
                ref_base=[100, 500],
                top=[300, 140],
                base=[300, 500],
                err=1.0,
                tol=0.01,
                claim=72.0,
                unit="in",
            ),
            "TRUE",
        ),
        # 2. plane FALSE (claim too high)
        (
            "detective_measure_plane",
            dict(
                ref=80,
                ref_top=[100, 100],
                ref_base=[100, 500],
                top=[300, 140],
                base=[300, 500],
                err=1.0,
                tol=0.01,
                claim=82.0,
                unit="in",
            ),
            "FALSE",
        ),
        # 3. plane FALSE (claim too low)
        (
            "detective_measure_plane",
            dict(
                ref=80,
                ref_top=[100, 100],
                ref_base=[100, 500],
                top=[300, 140],
                base=[300, 500],
                err=1.0,
                tol=0.01,
                claim=60.0,
                unit="in",
            ),
            "FALSE",
        ),
        # 4. depth TRUE
        (
            "detective_measure_depth",
            dict(
                ref=2.0,
                ref_top=[233, 233],
                ref_base=[233, 900],
                top=[680, 340],
                base=[680, 700],
                horizon=400.0,
                horizon_err=2.0,
                err=1.0,
                tol=0.01,
                claim=1.8,
                unit="m",
            ),
            "TRUE",
        ),
        # 5. depth FALSE
        (
            "detective_measure_depth",
            dict(
                ref=2.0,
                ref_top=[233, 233],
                ref_base=[233, 900],
                top=[680, 340],
                base=[680, 700],
                horizon=400.0,
                horizon_err=2.0,
                err=1.0,
                tol=0.01,
                claim=2.6,
                unit="m",
            ),
            "FALSE",
        ),
        # 6. fall TRUE (60 frames at 60 fps -> 4.90 m)
        ("detective_measure_fall", dict(frames=60, fps=60, claim=4.90, unit="m"), "TRUE"),
        # 7. fall FALSE (36 frames at 30 fps -> ~7.06 m vs claimed 12 m)
        ("detective_measure_fall", dict(frames=36, fps=30, claim=12.0, unit="m"), "FALSE"),
        # 8. CANT_TELL #1: unconfirmed auto point
        (
            "detective_measure_plane",
            dict(
                ref=80,
                ref_top=[100, 100],
                ref_base=[100, 500],
                top=[300, 140],
                base=[300, 500],
                err=1.0,
                tol=0.01,
                claim=72.0,
                unit="in",
                point_sources={"top": "auto"},
            ),
            "CANT_TELL",
        ),
        # 9. CANT_TELL #2: wide uncertainty range containing claim
        (
            "detective_measure_plane",
            dict(
                ref=80,
                ref_top=[100, 100],
                ref_base=[100, 500],
                top=[300, 140],
                base=[300, 500],
                err=3.0,
                tol=0.10,
                claim=72.0,
                unit="in",
            ),
            "CANT_TELL",
        ),
        # 10. CANT_TELL #3: fall with only 30 frames at 30 fps (wide ±1 frame range >10%)
        ("detective_measure_fall", dict(frames=30, fps=30, claim=4.90, unit="m"), "CANT_TELL"),
    ]

    async def run():
        async with Client(server) as client:
            for idx, (tool_name, args, expected_verdict) in enumerate(tasks, start=1):
                res = _extract_dict(await client.call_tool(tool_name, args))
                assert res["verdict"] == expected_verdict, (
                    f"eval task #{idx} ({tool_name}): got {res['verdict']} != {expected_verdict}"
                )

    _call(run())


def test_mcp_auto_points_force_cant_tell_and_card_refuses_overwrite(tmp_path):
    img = tmp_path / "photo.png"
    existing = tmp_path / "card_exists.png"
    Image.new("RGB", (400, 400), (20, 25, 35)).save(img)
    Image.new("RGB", (400, 400), (20, 25, 35)).save(existing)
    server = create_server(tmp_path)

    async def run():
        async with Client(server) as client:
            dp = _extract_dict(
                await client.call_tool(
                    "detective_measure_depth",
                    {
                        "ref": 2.0,
                        "ref_top": [233, 233],
                        "ref_base": [233, 900],
                        "top": [680, 340],
                        "base": [680, 700],
                        "horizon": 400.0,
                        "horizon_err": 2.0,
                        "err": 1.0,
                        "tol": 0.01,
                        "claim": 1.8,
                        "unit": "m",
                        "point_sources": {"base": "auto"},
                    },
                )
            )
            assert dp["verdict"] == "CANT_TELL"
            assert "unconfirmed points" in dp["warnings"]

            fl = _extract_dict(
                await client.call_tool(
                    "detective_measure_fall",
                    {"frames": 60, "fps": 60, "claim": 4.90, "unit": "m", "point_sources": {"drop": "auto"}},
                )
            )
            assert fl["verdict"] == "CANT_TELL"
            assert "unconfirmed points" in fl["warnings"]

            card_err = await client.call_tool(
                "detective_card",
                {"image_path": "photo.png", "result": dp, "output_path": "card_exists.png"},
            )
            assert card_err.is_error is True

    _call(run())
