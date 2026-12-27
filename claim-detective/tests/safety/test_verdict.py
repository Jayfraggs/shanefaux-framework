"""Exact verdict decision table and boundary tests (Pack 10.2)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import measure


@pytest.mark.parametrize(
    ("low", "mid", "high", "claim", "point_sources", "expected"),
    [
        # No claim -> None (unless unconfirmed auto points force CANT_TELL)
        (95.0, 100.0, 105.0, None, None, None),
        (95.0, 100.0, 105.0, None, {"top": "auto"}, "CANT_TELL"),
        # Exact width boundary: (high - low) == 0.1 * mid -> TRUE when claim inside
        (95.0, 100.0, 105.0, 100.0, None, "TRUE"),
        (95.0, 100.0, 105.0, 95.0, None, "TRUE"),
        (95.0, 100.0, 105.0, 105.0, None, "TRUE"),
        # Just over width boundary: (high - low) > 0.1 * mid -> CANT_TELL when claim inside
        (95.0, 100.0, 105.0001, 100.0, None, "CANT_TELL"),
        (94.9999, 100.0, 105.0, 95.0, None, "CANT_TELL"),
        # Outside [low, high] -> FALSE even if range is wide (provided points confirmed)
        (95.0, 100.0, 105.0, 94.9999, None, "FALSE"),
        (95.0, 100.0, 105.0, 105.0001, None, "FALSE"),
        (80.0, 100.0, 120.0, 120.01, None, "FALSE"),
        (80.0, 100.0, 120.0, 79.99, None, "FALSE"),
        # Wide range containing claim -> CANT_TELL
        (80.0, 100.0, 120.0, 100.0, None, "CANT_TELL"),
        # Any unconfirmed auto point overrides TRUE and FALSE -> CANT_TELL
        (95.0, 100.0, 105.0, 100.0, {"top": "auto", "base": "confirmed"}, "CANT_TELL"),
        (95.0, 100.0, 105.0, 50.0, {"ref_top": "AUTO"}, "CANT_TELL"),
        # Confirmed/user point sources behave normally
        (95.0, 100.0, 105.0, 100.0, {"top": "confirmed", "base": "user"}, "TRUE"),
        (95.0, 100.0, 105.0, 110.0, {"top": "confirmed", "base": "user"}, "FALSE"),
    ],
)
def test_verdict_table_and_boundaries(low, mid, high, claim, point_sources, expected):
    assert measure.verdict(low, mid, high, claim, point_sources=point_sources) == expected
