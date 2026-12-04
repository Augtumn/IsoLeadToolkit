"""The legend reaches every panel, and two projections can be exported as one figure.'

Reported from a screenshot: the panel windows showed no legend although the export did. Two
causes - the in-plot legend was placed on the state's mirrored axes rather than the panel being
rendered, and the placement gate read legend_position (unset) while legend_display_mode said
"inline", so the two settings cancelled and nothing was drawn at all.'
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg as FigureCanvas

from core import app_state, state_gateway
from visualization.plotting.panel_export import render_double_panel


@pytest.fixture(autouse=True)
def restored_state():
    from core import app_state as state

    store = state.state_store
    original = dict(store._snapshot)
    yield
    store._snapshot.clear()
    store._snapshot.update(original)
    store._sync_state()


def _frame() -> pd.DataFrame:
    rng = np.random.default_rng(5)
    return pd.DataFrame(
        {
            "Site": ["A"] * 12 + ["B"] * 12,
            "206Pb/204Pb": np.concatenate([rng.normal(18.2, 0.3, 12), rng.normal(18.8, 0.4, 12)]),
            "207Pb/204Pb": np.concatenate([rng.normal(15.60, 0.05, 12), rng.normal(15.66, 0.06, 12)]),
            "208Pb/204Pb": np.concatenate([rng.normal(38.4, 0.2, 12), rng.normal(38.8, 0.3, 12)]),
        }
    )


def _prepare(mode: str = "PB_EVOL_76") -> None:
    frame = _frame()
    state_gateway.set_dataframe_and_source(frame, file_path="x", sheet_name="s")
    state_gateway.set_group_data_columns(
        ["Site"], ["206Pb/204Pb", "207Pb/204Pb", "208Pb/204Pb"]
    )
    state_gateway.set_last_group_col("Site")
    state_gateway.set_visible_groups(None)
    state_gateway.set_render_mode(mode)


def test_the_legend_panel_switches_the_in_plot_legend_on(qapp) -> None:
    """The position is the panel's decision: unset means no in-plot legend, and it is not
    overridden - a legend the panel could not switch off is what the owner reported."""
    _prepare()
    assert app_state.legend_position is None, "the panel starts with no in-plot legend"

    figure = Figure(figsize=(5, 4), dpi=100, constrained_layout=True)
    FigureCanvas(figure)
    from visualization.plotting.core import _add_axes

    state_gateway.set_figure_axes(figure, _add_axes(figure, "2D", 111))
    from visualization.plotting.rendering.raw.plot2d import plot_2d_data

    plot_2d_data("Site", ["206Pb/204Pb", "207Pb/204Pb"])
    assert app_state.ax.get_legend() is None, "unset position draws nothing"

    # What the legend panel does when its inside-position button is pressed.
    state_gateway.set_legend_position("upper left")
    plot_2d_data("Site", ["206Pb/204Pb", "207Pb/204Pb"])

    figure = Figure(figsize=(5, 4), dpi=100, constrained_layout=True)
    FigureCanvas(figure)
    from visualization.plotting.core import _add_axes

    state_gateway.set_figure_axes(figure, _add_axes(figure, "2D", 111))
    from visualization.plotting.rendering.raw.plot2d import plot_2d_data

    plot_2d_data("Site", ["206Pb/204Pb", "207Pb/204Pb"])

    legend = app_state.ax.get_legend()
    assert legend is not None, "the display mode says inline, so a legend is drawn"
    assert len(legend.get_texts()) >= 2


def test_two_panels_each_get_their_own_legend(qapp) -> None:
    """The legend belongs to the panel being rendered, not to the state's mirror."""
    _prepare()
    # What the legend panel does when its inside-position button is pressed.
    state_gateway.set_render_mode("2D")
    state_gateway.set_legend_position("upper left")
    from visualization.plotting.core import _add_axes
    from visualization.plotting.rendering.raw.plot2d import plot_2d_data

    seen: list[int] = []
    for _ in (1, 2):
        figure = Figure(figsize=(4, 3), dpi=100, constrained_layout=True)
        FigureCanvas(figure)
        state_gateway.set_figure_axes(figure, _add_axes(figure, "2D", 111))
        plot_2d_data("Site", ["206Pb/204Pb", "207Pb/204Pb"])
        legend = app_state.ax.get_legend()
        seen.append(len(legend.get_texts()) if legend is not None else 0)

    assert all(count >= 2 for count in seen), f"each panel drew its entry list: {seen}"


def test_a_double_panel_shares_one_x_range_and_one_legend(qapp) -> None:
    _prepare()
    state_gateway.set_legend_position("upper left")
    figure = Figure(figsize=(11, 4.8), dpi=100, constrained_layout=True)
    FigureCanvas(figure)

    info = render_double_panel(
        figure, ["PB_EVOL_76", "PB_EVOL_86"], group_col="Site"
    )

    assert len(figure.legends) == 1, "one legend for the whole figure"
    assert info["labels"], "the legend carries the group entries"
    main = [axis for axis in figure.axes if len(axis.collections) > 0]
    assert len(main) >= 2, "both projections were drawn"
    limits = {tuple(round(float(v), 3) for v in axis.get_xlim()) for axis in main[:2]}
    assert len(limits) == 1, f"the two panels share the x scale, got {limits}"

