"""The selected-point isochron use case, tested directly.

An import-graph reachability sweep over every source module against the test suite found exactly one module no test
had ever imported: application.use_cases.selected_isochron. It is live - the event handlers instantiate it through the
lazy use-case table - but nothing asserted its contract. These tests pin the guards and the payload shape through its
injectable seams, which is what the signature was asking for.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from application.use_cases.selected_isochron import SelectedIsochronUseCase


X = "206Pb/204Pb"
Y = "207Pb/204Pb"
SLOPE = 0.001
INTERCEPT = 0.2


def _frame(x_values, y_values):
    return pd.DataFrame({X: x_values, Y: y_values})


def _errors(sx=0.01, sy=0.01, rxy=0.0):
    def resolve(df_selected, count):
        return (np.full(count, sx), np.full(count, sy), np.full(count, rxy))

    return resolve


def _york():
    def fit(x, sx, y, sy, rxy):
        return {"a": INTERCEPT, "b": SLOPE, "sa": 0.01, "sb": 1e-5, "mswd": 1.2, "p_value": 0.3}

    return fit


def _age():
    return lambda slope, slope_err, params: (1400.0, 10.0)


def _run(df, indices, mode="PB_EVOL_76"):
    return SelectedIsochronUseCase().execute(
        df=df,
        selected_indices=indices,
        render_mode=mode,
        resolve_errors=_errors(),
        york_regression=_york(),
        calculate_age=_age(),
        get_engine_parameters=lambda: {},
    )


@pytest.mark.parametrize("indices", [(), [0]])
def test_too_few_selected_points_gives_none(indices) -> None:
    assert _run(_frame([1.0, 2.0], [0.2, 0.201]), indices) is None


def test_a_mode_outside_pb_evol_76_gives_none() -> None:
    assert _run(_frame([1.0, 2.0], [0.2, 0.201]), [0, 1], mode="2D") is None


@pytest.mark.parametrize("df", [None, _frame([1.0, 2.0], [0.2, 0.201]).drop(columns=[Y])])
def test_an_unusable_frame_gives_none(df) -> None:
    assert _run(df, [0, 1]) is None


def test_the_payload_carries_the_fit_and_the_derived_view() -> None:
    payload = _run(_frame([1.0, 2.0, 3.0], [SLOPE * v + INTERCEPT for v in (1.0, 2.0, 3.0)]), [0, 1, 2])
    assert payload is not None
    assert payload["slope"] == SLOPE
    assert payload["intercept"] == INTERCEPT
    assert payload["age"] == 1400.0
    assert payload["age_err"] == 10.0
    assert payload["r_squared"] == pytest.approx(1.0)
    assert payload["n_points"] == 3
    assert payload["mode"] == "ISOCHRON1"
    assert payload["x_range"] == pytest.approx([0.8, 3.2])
    assert payload["y_range"][0] == pytest.approx(SLOPE * 0.8 + INTERCEPT)
    assert payload["y_range"][1] == pytest.approx(SLOPE * 3.2 + INTERCEPT)


def test_unusable_rows_are_filtered_before_the_fit() -> None:
    frame = _frame([1.0, float("nan"), 3.0, 4.0], [0.201, 0.202, 0.203, 0.204])
    errors = (np.array([0.01, 0.01, 0.0, 0.01]), np.full(4, 0.01), np.zeros(4))

    def resolve(df_selected, count):
        return errors

    payload = SelectedIsochronUseCase().execute(
        df=frame,
        selected_indices=[0, 1, 2, 3],
        render_mode="PB_EVOL_76",
        resolve_errors=resolve,
        york_regression=_york(),
        calculate_age=_age(),
        get_engine_parameters=lambda: {},
    )
    assert payload is not None
    assert payload["n_points"] == 2


def test_all_invalid_errors_give_none() -> None:
    frame = _frame([1.0, 2.0], [0.2, 0.201])
    payload = SelectedIsochronUseCase().execute(
        df=frame,
        selected_indices=[0, 1],
        render_mode="PB_EVOL_76",
        resolve_errors=lambda df_selected, count: (np.zeros(count), np.full(count, 0.01), np.zeros(count)),
        york_regression=_york(),
        calculate_age=_age(),
        get_engine_parameters=lambda: {},
    )
    assert payload is None

