"""Whether two panels can share an x scale, and one legend for the pair.'

Sharing was a checkbox before. A shared scale only means something when both panels plot the
same quantity on x, so it is derived: 206-207 and 206-208 share 206Pb/204Pb and do; UMAP and
tSNE do not, and neither does a pair whose x axis is chosen per plot.'
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg as FigureCanvas

from application.use_cases.export_spec import axis_identity, panels_share_x


def test_the_two_lead_evolution_panels_share_206_over_204() -> None:
    """The owner's reference figure: 207/204 and 208/204 against the same 206/204."""
    assert axis_identity("PB_EVOL_76") == "206Pb/204Pb"
    assert axis_identity("PB_EVOL_86") == "206Pb/204Pb"
    assert panels_share_x("PB_EVOL_76", "PB_EVOL_86") is True


def test_age_panels_share_and_embeddings_do_not() -> None:
    assert panels_share_x("PB_MU_AGE", "PB_KAPPA_AGE") is True
    assert panels_share_x("UMAP", "tSNE") is False, "different spaces line up nothing"
    assert panels_share_x("PCA", "UMAP") is False


def test_a_ternary_panel_never_shares() -> None:
    assert axis_identity("Ternary") is None
    assert panels_share_x("Ternary", "PB_EVOL_76") is False


def test_two_d_plots_share_only_when_their_first_column_matches() -> None:
    assert axis_identity("2D", data_columns=("x1", "x2")) == "x1"
    assert panels_share_x("2D", "2D", columns_a=("x1", "x2"), columns_b=("x1", "y")) is True
    assert panels_share_x("2D", "2D", columns_a=("x1", "x2"), columns_b=("x9", "y")) is False


def test_a_double_panel_shares_one_range_and_one_legend(qapp) -> None:
    """Two panels, one x range, one legend, and no global state left behind."""
    from core import app_state, state_gateway
    from visualization.plotting.core import _add_axes
    from ui.panels.export.double_panel import render_double_panel

    store = state_gateway and app_state.state_store
    original = dict(store._snapshot)
    try:
        frame = pd.DataFrame(
            {
                "Site": ["A"] * 8 + ["B"] * 8,
                "206Pb/204Pb": np.concatenate([np.linspace(18.0, 18.4, 8), np.linspace(18.5, 18.9, 8)]),
                "207Pb/204Pb": np.concatenate([np.linspace(15.55, 15.65, 8), np.linspace(15.6, 15.7, 8)]),
                "208Pb/204Pb": np.concatenate([np.linspace(38.2, 38.6, 8), np.linspace(38.4, 38.8, 8)]),
            }
        )
        state_gateway.set_dataframe_and_source(frame, file_path="x", sheet_name="s")
        state_gateway.set_group_data_columns(
            ["Site"], ["206Pb/204Pb", "207Pb/204Pb", "208Pb/204Pb"]
        )
        state_gateway.set_last_group_col("Site")
        state_gateway.set_visible_groups(None)
        state_gateway.set_legend_position("lower center")

        figure = Figure(figsize=(11, 4.8), dpi=100, constrained_layout=True)
        FigureCanvas(figure)
        info = render_double_panel(figure, ["PB_EVOL_76", "PB_EVOL_86"], group_col="Site")

        assert len(figure.legends) == 1, "one legend for the pair"
        assert info["labels"], "the legend carries the group entries"
        drawn = [axis for axis in figure.axes if len(axis.collections) > 0]
        assert len(drawn) >= 2
        limits = {tuple(round(float(v), 3) for v in axis.get_xlim()) for axis in drawn[:2]}
        assert len(limits) == 1, f"same x scale, got {limits}"
    finally:
        store._snapshot.clear()
        store._snapshot.update(original)
        store._sync_state()

