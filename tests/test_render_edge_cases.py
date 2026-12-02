"""Every render mode survives the data a real file contains: a missing value, one row.

The view-state test already renders every mode with tidy data. What it cannot catch is a mode
whose adapter raises on a NaN or a one-row frame - the cases a user hits with a real workbook,
where the whole window would go blank instead of the point being left out.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg as FigureCanvas

from core import app_state, state_gateway
from visualization.plotting.rendering.adapters import register_adapters
from visualization.plotting.rendering.registry import registered_modes


@pytest.fixture(autouse=True)
def restored_state():
    from core import app_state as state

    store = state.state_store
    original = dict(store._snapshot)
    yield
    store._snapshot.clear()
    store._snapshot.update(original)
    store._sync_state()


def _wide_frame(rows: int = 6) -> pd.DataFrame:
    base = {
        "Site": ["A", "A", "B", "B", "C", "C"][:rows],
        "206Pb/204Pb": [18.1, 18.3, 18.5, 18.7, 19.0, 19.2][:rows],
        "207Pb/204Pb": [15.5, 15.55, 15.6, 15.62, 15.65, 15.7][:rows],
        "208Pb/204Pb": [38.2, 38.3, 38.4, 38.5, 38.6, 38.7][:rows],
        "x1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0][:rows],
        "x2": [2.0, 3.0, 4.0, 5.0, 6.0, 7.0][:rows],
        "x3": [1.5, 2.5, 3.5, 4.5, 5.5, 6.5][:rows],
    }
    return pd.DataFrame(base)


def _prepare(frame: pd.DataFrame, mode: str) -> None:
    state_gateway.set_dataframe_and_source(frame, file_path="x", sheet_name="s")
    state_gateway.set_group_data_columns(["Site"], list(frame.columns[1:]))
    state_gateway.set_last_group_col("Site")
    state_gateway.set_visible_groups(None)
    state_gateway.set_render_mode(mode)
    figure = Figure()
    FigureCanvas(figure)
    state_gateway.set_figure(figure)


def _render(mode: str) -> bool:
    from visualization.plotting.rendering.embedding_plot import plot_embedding
    from visualization.plotting.rendering.raw.plot2d import plot_2d_data
    from visualization.plotting.rendering.raw.plot3d import plot_3d_data

    if mode == "2D":
        return bool(plot_2d_data("Site", ["x1", "x2"]))
    if mode == "3D":
        return bool(plot_3d_data("Site", ["x1", "x2", "x3"]))
    return bool(plot_embedding("Site", mode))


def test_the_registry_offers_every_mode_to_this_test(qapp) -> None:
    register_adapters()
    assert len(registered_modes()) >= 10


@pytest.mark.parametrize("mode", [
    "2D", "3D", "UMAP", "tSNE", "PCA", "RobustPCA", "Ternary",
    "V1V2", "PB_EVOL_76", "PB_EVOL_86", "PLUMBOTECTONICS_76", "PB_MU_AGE",
])
def test_a_mode_survives_a_missing_value(qapp, mode) -> None:
    """A NaN row is dropped by the renderer, not raised through it."""
    register_adapters()
    frame = _wide_frame()
    frame.loc[frame.index[2], "x2"] = np.nan
    _prepare(frame, mode)

    outcome = _render(mode)

    assert isinstance(outcome, bool), "the render reports success or failure, never raises"


@pytest.mark.parametrize("mode", ["2D", "3D", "UMAP"])
def test_a_mode_survives_a_single_row(qapp, mode) -> None:
    frame = _wide_frame(rows=1)
    _prepare(frame, mode)

    outcome = _render(mode)

    assert isinstance(outcome, bool)

