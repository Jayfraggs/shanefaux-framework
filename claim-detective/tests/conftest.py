"""Shared pytest configuration for claim-detective tests."""

import os
import shutil
import pytest


def _is_ci() -> bool:
    return os.environ.get("CI", "").strip().lower() in ("1", "true", "yes")


def _require_tool(marker_name: str, binaries: tuple[str, ...]) -> None:
    missing = [b for b in binaries if shutil.which(b) is None]
    if not missing:
        return
    msg = f"Missing required tool(s) for '{marker_name}' test: {', '.join(missing)}"
    if _is_ci():
        pytest.fail(msg)
    pytest.skip(msg)


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("ffmpeg") is not None:
        _require_tool("ffmpeg", ("ffmpeg", "ffprobe"))
    if item.get_closest_marker("exiftool") is not None:
        _require_tool("exiftool", ("exiftool",))
