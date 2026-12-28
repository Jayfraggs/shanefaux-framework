#!/usr/bin/env python3
"""stdio MCP server wrapping claim-detective core tools (Pack 14a).

Uses mcp 2.x (`MCPServer`), stdio transport only, zero shell strings, and strict
root-jailed file handling (no traversal, no symlink escape, no overwrite).
"""

from __future__ import annotations

import argparse
import logging
import math
import random
import sys
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "claim-detective" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import card as card_mod  # noqa: E402
import measure as measure_mod  # noqa: E402
import physics as physics_mod  # noqa: E402

# Log strictly to stderr; never log image bytes or GPS/location data.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s claim-detective-mcp: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("claim-detective-mcp")


def _safe_path(root: Path, raw_path: str, *, must_exist: bool = False, must_not_exist: bool = False) -> Path:
    """Resolve raw_path strictly within root; reject traversal, absolute escapes, and symlinks outside root."""
    if not raw_path or "\x00" in raw_path:
        raise ValueError("Invalid path: provide a non-empty relative path inside --root.")
    candidate = Path(raw_path)
    if candidate.is_absolute():
        raise ValueError(
            f"Absolute paths are not allowed ({raw_path!r}). Pass a path relative to the server --root directory."
        )
    if ".." in candidate.parts:
        raise ValueError(f"Path traversal ('..') is not allowed ({raw_path!r}). Pass a clean relative path.")

    real_root = root.resolve()
    resolved = (real_root / candidate).resolve()
    try:
        resolved.relative_to(real_root)
    except ValueError as exc:
        raise ValueError(f"Path escapes allowed --root directory ({raw_path!r}).") from exc

    if must_exist and not resolved.is_file():
        raise ValueError(f"Input file not found inside --root: {raw_path!r}. Check the filename and try again.")
    if must_not_exist and resolved.exists():
        raise ValueError(
            f"Output file already exists ({raw_path!r}). Overwriting is disabled; choose a new output filename."
        )
    return resolved


def _short_summary(res: dict[str, Any]) -> str:
    est = res.get("estimate")
    lo = res.get("low")
    hi = res.get("high")
    unit = res.get("unit", "")
    verd = res.get("verdict")
    v_str = verd if verd is not None else "ESTIMATE"
    if est is None or lo is None or hi is None:
        return f"{res.get('method')}: verdict={v_str}"
    return f"{res.get('method')}: {est:.3g} {unit} (95% range {lo:.3g}–{hi:.3g} {unit}), verdict={v_str}"


def create_server(root_dir: Path | str | None = None) -> MCPServer:
    """Construct and configure an MCPServer instance jailed to root_dir."""
    root = Path(root_dir if root_dir is not None else Path.cwd()).resolve()
    mcp = MCPServer("claim-detective")

    read_only_ann = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
    write_new_ann = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)

    @mcp.tool(annotations=write_new_ann)
    def detective_grid(image_path: str, output_path: str, step: int = 100) -> dict[str, Any]:
        """Draw a labeled pixel coordinate grid over an unrotated image inside --root.

        Example: image_path='photo.png', output_path='grid.png', step=100
        Never overwrites an existing output_path.
        """
        if step <= 0:
            raise ValueError("step must be a positive integer (e.g. 100).")
        src = _safe_path(root, image_path, must_exist=True)
        dst = _safe_path(root, output_path, must_not_exist=True)
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            measure_mod.grid(str(src), str(dst), int(step))
        except SystemExit as exc:
            raise ValueError(f"Could not render grid from {image_path!r}. Verify it is a valid image file.") from exc
        logger.info("Rendered grid step=%d", step)
        return {
            "schema": 1,
            "method": "grid",
            "estimate": None,
            "low": None,
            "high": None,
            "unit": "px",
            "claim": None,
            "verdict": None,
            "assumptions": ["unrotated raw pixel coordinates"],
            "warnings": [],
            "output_path": str(output_path),
            "step": int(step),
            "summary": f"grid: wrote {output_path} (step={step} px)",
        }

    @mcp.tool(annotations=read_only_ann)
    def detective_measure_plane(
        ref: float,
        ref_top: list[float],
        ref_base: list[float],
        top: list[float],
        base: list[float],
        err: float = 3.0,
        tol: float = 0.02,
        claim: float | None = None,
        unit: str = "unit",
        point_sources: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Measure target length when target and reference are at the same camera distance.

        Example: ref=80, ref_top=[100,100], ref_base=[100,500], top=[300,140], base=[300,500], unit='in'
        Note: any point source marked 'auto' forces verdict to CANT_TELL.
        """
        if ref <= 0 or err < 0 or tol < 0:
            raise ValueError("Invalid parameters: ref must be > 0, and err and tol must be >= 0.")
        if any(len(p) != 2 for p in (ref_top, ref_base, top, base)):
            raise ValueError("Each point (ref_top, ref_base, top, base) must be a 2-element [x, y] list in pixels.")
        ns = argparse.Namespace(
            cmd="plane",
            ref=float(ref),
            ref_top=(float(ref_top[0]), float(ref_top[1])),
            ref_base=(float(ref_base[0]), float(ref_base[1])),
            top=(float(top[0]), float(top[1])),
            base=(float(base[0]), float(base[1])),
            err=float(err),
            tol=float(tol),
        )
        try:
            (lo, mid, hi), intervals = measure_mod.simulate_with_intervals(measure_mod.plane, ns)
        except SystemExit as exc:
            raise ValueError("Unstable plane geometry: check that ref_top and ref_base are distinct points.") from exc
        res = measure_mod.build_result(
            "plane",
            lo,
            mid,
            hi,
            unit,
            claim,
            assumptions=["same distance", "reference size within tolerance"],
            points={
                "ref_top": [float(ref_top[0]), float(ref_top[1])],
                "ref_base": [float(ref_base[0]), float(ref_base[1])],
                "top": [float(top[0]), float(top[1])],
                "base": [float(base[0]), float(base[1])],
            },
            extra={"ref": float(ref), "intervals": intervals},
            point_sources=point_sources,
        )
        res["summary"] = _short_summary(res)
        logger.info("Computed plane estimate verdict=%s", res["verdict"])
        return res

    @mcp.tool(annotations=read_only_ann)
    def detective_measure_depth(
        ref: float,
        ref_top: list[float],
        ref_base: list[float],
        top: list[float],
        base: list[float],
        horizon: float,
        horizon_err: float = 10.0,
        err: float = 3.0,
        tol: float = 0.02,
        claim: float | None = None,
        unit: str = "m",
        point_sources: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Single-view height for level camera and flat ground with objects at different distances.

        Example: ref=2.0, ref_top=[233,233], ref_base=[233,900], top=[680,340], base=[680,700], horizon=400, unit='m'
        Note: any point source marked 'auto' forces verdict to CANT_TELL.
        """
        if ref <= 0 or err < 0 or tol < 0 or horizon_err < 0:
            raise ValueError("Invalid parameters: ref must be > 0, and err, tol, horizon_err must be >= 0.")
        if any(len(p) != 2 for p in (ref_top, ref_base, top, base)):
            raise ValueError("Each point (ref_top, ref_base, top, base) must be a 2-element [x, y] list in pixels.")
        ns = argparse.Namespace(
            cmd="depth",
            ref=float(ref),
            ref_top=(float(ref_top[0]), float(ref_top[1])),
            ref_base=(float(ref_base[0]), float(ref_base[1])),
            top=(float(top[0]), float(top[1])),
            base=(float(base[0]), float(base[1])),
            horizon=float(horizon),
            horizon_err=float(horizon_err),
            err=float(err),
            tol=float(tol),
        )
        try:
            (lo, mid, hi), intervals = measure_mod.simulate_with_intervals(measure_mod.depth, ns)
        except SystemExit as exc:
            raise ValueError(
                "Unstable depth geometry: ensure both base y values are below horizon and below their top y values."
            ) from exc
        res = measure_mod.build_result(
            "depth",
            lo,
            mid,
            hi,
            unit,
            claim,
            assumptions=["level camera", "flat ground", "accurate horizon line", "reference size within tolerance"],
            points={
                "ref_top": [float(ref_top[0]), float(ref_top[1])],
                "ref_base": [float(ref_base[0]), float(ref_base[1])],
                "top": [float(top[0]), float(top[1])],
                "base": [float(base[0]), float(base[1])],
            },
            extra={"ref": float(ref), "horizon": float(horizon), "intervals": intervals},
            point_sources=point_sources,
        )
        res["summary"] = _short_summary(res)
        logger.info("Computed depth estimate verdict=%s", res["verdict"])
        return res

    @mcp.tool(annotations=read_only_ann)
    def detective_measure_fall(
        frames: float,
        fps: float,
        claim: float | None = None,
        unit: str = "m",
        point_sources: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Estimate drop height in metres from free-fall frame count (ignoring air drag).

        Example: frames=36, fps=30, claim=7.0, unit='m'
        """
        if fps <= 0 or frames < 0:
            raise ValueError("Invalid parameters: fps must be > 0 and frames must be >= 0.")

        def h_fn(n: float) -> float:
            return 0.5 * measure_mod.G * (max(n, 0.0) / float(fps)) ** 2

        lo, mid, hi = h_fn(frames - 1.0), h_fn(frames), h_fn(frames + 1.0)
        res = measure_mod.build_result(
            "fall",
            lo,
            mid,
            hi,
            unit,
            claim,
            assumptions=["real-time footage", "starts at rest", "no air drag"],
            point_sources=point_sources,
        )
        res["summary"] = _short_summary(res)
        logger.info("Computed fall estimate verdict=%s", res["verdict"])
        return res

    @mcp.tool(annotations=read_only_ann)
    def detective_physics(
        speed: str,
        angle: str,
        height: str = "0+-0 m",
        solve: str = "range",
        claim: float | None = None,
        seed: int = 1,
        runs: int = 4000,
    ) -> dict[str, Any]:
        """Run closed-form projectile physics calculation with explicit uncertainty and units.

        Example: speed='20+-0.5 m/s', angle='45+-1 deg', height='0+-0 m', solve='range'
        """
        if solve not in ("range", "time", "apex"):
            raise ValueError(f"Unsupported solve target {solve!r}; use 'range', 'time', or 'apex'.")
        if runs <= 0:
            raise ValueError("runs must be a positive integer.")
        q_speed = physics_mod.parse_unc_qty(speed, expected_dim="m/s", name="speed")
        q_angle = physics_mod.parse_unc_qty(angle, expected_dim="rad", name="angle")
        q_height = physics_mod.parse_unc_qty(height, expected_dim="m", name="height")

        rng = random.Random(int(seed))
        samples = []
        for _ in range(int(runs)):
            sv = max(0.0, physics_mod.sample_uniform(rng, q_speed))
            av = physics_mod.sample_uniform(rng, q_angle)
            hv = max(0.0, physics_mod.sample_uniform(rng, q_height))
            val = physics_mod.proj_closed_form(sv, av, hv)[solve]
            if math.isfinite(val):
                samples.append(val)
        if not samples:
            raise ValueError("No valid projectile samples produced; check input ranges.")
        lo, mid, hi = physics_mod.percentiles(samples)
        unit = "s" if solve == "time" else "m"
        res = physics_mod.make_result(
            method="projectile",
            lo=lo,
            mid=mid,
            hi=hi,
            unit=unit,
            claim=claim,
            assumptions=["flat ground", "uniform gravity g=9.80665 m/s^2", "no air drag", "no spin"],
            warnings=[],
            inputs={"speed": speed, "angle": angle, "height": height, "solve": solve},
            equations=["closed-form kinematics"],
        )
        res["summary"] = _short_summary(res)
        logger.info("Computed physics projectile (%s) verdict=%s", solve, res["verdict"])
        return res

    @mcp.tool(annotations=write_new_ann)
    def detective_card(
        image_path: str,
        result: dict[str, Any],
        output_path: str,
        claim_text: str | None = None,
    ) -> dict[str, Any]:
        """Render a metadata-stripped PNG evidence card inside --root.

        Example: image_path='photo.png', result={...}, output_path='card.png', claim_text='Is he 6 ft?'
        Never overwrites an existing output_path.
        """
        src = _safe_path(root, image_path, must_exist=True)
        dst = _safe_path(root, output_path, must_not_exist=True)
        dst.parent.mkdir(parents=True, exist_ok=True)
        card_warnings: list[str] = []
        try:
            im, _tf, card_warnings = card_mod.render_card(str(src), result, claim_text=claim_text)
            im.save(dst, format="PNG")
        except Exception as exc:
            raise ValueError(f"Failed to render evidence card: {exc}") from exc
        logger.info("Rendered evidence card verdict=%s", result.get("verdict"))
        return {
            "schema": 1,
            "method": "card",
            "estimate": result.get("estimate"),
            "low": result.get("low"),
            "high": result.get("high"),
            "unit": str(result.get("unit", "")),
            "claim": result.get("claim"),
            "verdict": result.get("verdict"),
            "assumptions": list(result.get("assumptions", [])),
            "warnings": [*list(result.get("warnings", [])), *list(card_warnings)],
            "output_path": str(output_path),
            "summary": f"card: wrote {output_path}",
        }

    return mcp


def main() -> None:
    p = argparse.ArgumentParser(description="Run the claim-detective stdio MCP server (mcp 2.x).")
    p.add_argument("--root", default=".", help="Allowed root directory for reading/writing files.")
    a = p.parse_args()
    server = create_server(a.root)
    logger.info("Starting stdio MCP server jailed to root directory")
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
