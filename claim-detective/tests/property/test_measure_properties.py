"""Hypothesis property tests for measure.py geometry and uncertainty (Pack 10.2)."""

from __future__ import annotations

import math
import sys
from argparse import Namespace
from pathlib import Path

from hypothesis import given, settings, strategies as st

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import measure

settings.register_profile("ci", max_examples=50, derandomize=True, deadline=None)
settings.load_profile("ci")


@st.composite
def valid_depth_geometry(draw):
    horizon = draw(st.floats(min_value=100.0, max_value=600.0, allow_nan=False, allow_infinity=False))
    ref = draw(st.floats(min_value=0.5, max_value=5.0, allow_nan=False, allow_infinity=False))
    rx = draw(st.floats(min_value=50.0, max_value=450.0, allow_nan=False, allow_infinity=False))
    tx = draw(st.floats(min_value=550.0, max_value=950.0, allow_nan=False, allow_infinity=False))
    rb_y = horizon + draw(st.floats(min_value=80.0, max_value=400.0, allow_nan=False, allow_infinity=False))
    rt_y = rb_y - draw(st.floats(min_value=60.0, max_value=300.0, allow_nan=False, allow_infinity=False))
    b_y = horizon + draw(st.floats(min_value=80.0, max_value=400.0, allow_nan=False, allow_infinity=False))
    t_y = b_y - draw(st.floats(min_value=60.0, max_value=300.0, allow_nan=False, allow_infinity=False))
    return dict(ref=ref, rt=(rx, rt_y), rb=(rx, rb_y), t=(tx, t_y), b=(tx, b_y), horizon=horizon)


@given(g=valid_depth_geometry(), scale=st.floats(min_value=0.25, max_value=4.0, allow_nan=False, allow_infinity=False))
def test_depth_scale_invariance(g, scale):
    h0 = measure.depth(**g)
    h1 = measure.depth(
        ref=g["ref"],
        rt=(g["rt"][0] * scale, g["rt"][1] * scale),
        rb=(g["rb"][0] * scale, g["rb"][1] * scale),
        t=(g["t"][0] * scale, g["t"][1] * scale),
        b=(g["b"][0] * scale, g["b"][1] * scale),
        horizon=g["horizon"] * scale,
    )
    assert math.isclose(h0, h1, rel_tol=1e-9, abs_tol=1e-9)


@given(
    g=valid_depth_geometry(),
    dx=st.floats(min_value=-500.0, max_value=500.0, allow_nan=False, allow_infinity=False),
    dy=st.floats(min_value=-500.0, max_value=500.0, allow_nan=False, allow_infinity=False),
)
def test_depth_translation_invariance(g, dx, dy):
    h0 = measure.depth(**g)
    h1 = measure.depth(
        ref=g["ref"],
        rt=(g["rt"][0] + dx, g["rt"][1] + dy),
        rb=(g["rb"][0] + dx, g["rb"][1] + dy),
        t=(g["t"][0] + dx, g["t"][1] + dy),
        b=(g["b"][0] + dx, g["b"][1] + dy),
        horizon=g["horizon"] + dy,
    )
    assert math.isclose(h0, h1, rel_tol=1e-9, abs_tol=1e-9)


@given(g=valid_depth_geometry())
def test_depth_linear_in_reference(g):
    h0 = measure.depth(**g)
    doubled = dict(g)
    doubled["ref"] = g["ref"] * 2.0
    h1 = measure.depth(**doubled)
    assert math.isclose(h1, 2.0 * h0, rel_tol=1e-9, abs_tol=1e-9)


@given(
    g=valid_depth_geometry(),
    err_small=st.floats(min_value=0.2, max_value=2.0, allow_nan=False, allow_infinity=False),
    err_delta=st.floats(min_value=0.5, max_value=3.0, allow_nan=False, allow_infinity=False),
    tol=st.floats(min_value=0.0, max_value=0.03, allow_nan=False, allow_infinity=False),
)
def test_larger_err_does_not_narrow_range(g, err_small, err_delta, tol):
    a_small = Namespace(
        cmd="depth",
        ref=g["ref"],
        ref_top=g["rt"],
        ref_base=g["rb"],
        top=g["t"],
        base=g["b"],
        horizon=g["horizon"],
        horizon_err=2.0,
        err=err_small,
        tol=tol,
    )
    a_large = Namespace(**{**vars(a_small), "err": err_small + err_delta})
    lo_s, mid_s, hi_s = measure.simulate(measure.depth, a_small, n=400)
    lo_l, mid_l, hi_l = measure.simulate(measure.depth, a_large, n=400)
    assert lo_s <= mid_s <= hi_s
    assert lo_l <= mid_l <= hi_l
    width_s = hi_s - lo_s
    width_l = hi_l - lo_l
    assert width_l >= width_s * 0.99 - 1e-9


@given(
    g=valid_depth_geometry(),
    tol_small=st.floats(min_value=0.0, max_value=0.03, allow_nan=False, allow_infinity=False),
    tol_delta=st.floats(min_value=0.01, max_value=0.05, allow_nan=False, allow_infinity=False),
)
def test_larger_tol_does_not_narrow_range(g, tol_small, tol_delta):
    a_small = Namespace(
        cmd="depth",
        ref=g["ref"],
        ref_top=g["rt"],
        ref_base=g["rb"],
        top=g["t"],
        base=g["b"],
        horizon=g["horizon"],
        horizon_err=2.0,
        err=1.0,
        tol=tol_small,
    )
    a_large = Namespace(**{**vars(a_small), "tol": tol_small + tol_delta})
    lo_s, mid_s, hi_s = measure.simulate(measure.depth, a_small, n=400)
    lo_l, mid_l, hi_l = measure.simulate(measure.depth, a_large, n=400)
    assert lo_s <= mid_s <= hi_s
    assert lo_l <= mid_l <= hi_l
    assert (hi_l - lo_l) >= (hi_s - lo_s) * 0.99 - 1e-9
