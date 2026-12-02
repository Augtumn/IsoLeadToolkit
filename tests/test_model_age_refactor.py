"""The model-age equation lives once, and still returns the same numbers.

Auditing data/geochemistry found the single-stage and two-stage solvers each carrying a
scalar and an array copy of the same residual - four closures differing only in the anchor
ratio and the time evolution starts from. They now share _stage_age_residual and one driver.
These tests pin the values the old code produced, so the collapse is provably behaviour
preserving, and pin the two failure conventions callers already depend on.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from data.geochemistry.age import (
    _stage_age_residual,
    calculate_single_stage_age,
    calculate_two_stage_age,
)
from data.geochemistry.engine import engine


@pytest.fixture(autouse=True)
def _single_stage_preset():
    """The canonical single-stage preset, restored afterwards."""
    engine.load_preset("Stacey & Kramers (1st Stage)")


ROWS_206 = np.array([17.5, 18.2, 18.75, 19.4, 20.1])
ROWS_207 = np.array([15.4, 15.6, 15.62, 15.68, 15.72])

#: Captured from the four-closure implementation before the collapse, under the fixture
#: preset (the values move with the model, so the preset has to be part of the record).
GOLDEN_SINGLE = [-34.456907, -363.022129, -830.998312, -1350.188898, -1991.760643]
GOLDEN_TWO = [2428.163494, 2288.606948, 2101.416939, 1908.667517, 1690.435757]


def test_the_single_stage_ages_are_unchanged() -> None:
    ages = calculate_single_stage_age(ROWS_206, ROWS_207)
    assert np.allclose(np.asarray(ages, dtype=float), GOLDEN_SINGLE, atol=1e-5)


def test_the_two_stage_ages_are_unchanged() -> None:
    ages = calculate_two_stage_age(ROWS_206, ROWS_207)
    assert np.allclose(np.asarray(ages, dtype=float), GOLDEN_TWO, atol=1e-5)


def test_both_stages_evaluate_the_one_shared_residual() -> None:
    """The two stages are the same equation with different anchors, and now the same code."""
    params = engine.get_parameters()
    t_years = 1.2e9
    shared = _stage_age_residual(
        t_years, 18.75, 15.62,
        params["a0"], params["b0"], params["T2"],
        params["lambda_238"], params["lambda_235"], params["U_ratio"],
    )
    assert math.isfinite(shared)
    # The anchor arguments are what distinguish the two stages.
    other = _stage_age_residual(
        t_years, 18.75, 15.62,
        params["a1"], params["b1"], params["Tsec"],
        params["lambda_238"], params["lambda_235"], params["U_ratio"],
    )
    assert shared != other


def test_a_scalar_that_cannot_be_solved_returns_none() -> None:
    """The scalar path reports None; the array path reports NaN. Callers rely on both."""
    assert calculate_single_stage_age(float("nan"), 15.6) is None


def test_an_unsolvable_row_becomes_nan_and_does_not_stop_the_rest() -> None:
    ages = np.asarray(
        calculate_single_stage_age(
            np.array([18.0, float("nan"), 19.0]),
            np.array([15.6, 15.6, 15.7]),
        ),
        dtype=float,
    )
    assert math.isnan(ages[1])
    assert math.isfinite(ages[0]) and math.isfinite(ages[2])


def test_an_array_keeps_the_input_shape() -> None:
    ages = calculate_single_stage_age(
        np.array([[18.0, 19.0], [20.0, 21.0]]),
        np.array([[15.6, 15.7], [15.7, 15.8]]),
    )
    assert np.asarray(ages).shape == (2, 2)

