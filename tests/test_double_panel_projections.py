"""A panel whose mode needs another projection is replaced in its cell, never by clearing the figure."""
from __future__ import annotations

import matplotlib
import pytest

matplotlib.use("Agg")

from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from core import app_state, state_gateway  # noqa: E402
from visualization.plotting.core import _ensure_axes  # noqa: E402
from visualization.plotting.multi_panel_figure import build_panels  # noqa: E402

from application.use_cases.export_spec import LegendSpec  # noqa: E402
from ui.panels.export.export_prep import ExportPanelPrepMixin  # noqa: E402

PROFILE = {"figsize": (3.35, 2.41), "dpi": 100, "styles": ["default"], "legend": {"fontsize": 8.0}}


@pytest.fixture(autouse=True)
def restored_state():
    store = app_state.state_store
    original = dict(store._snapshot)
    yield
    store._snapshot.clear()
    store._snapshot.update(original)
    store._sync_state()


class _Host(ExportPanelPrepMixin):
    """The prep mixin without the Qt widgets; the renderers are the real ones."""

    def _is_scienceplots_available(self) -> bool:
        return False

    def _fallback_export_rc(self, profile, **kwargs):
        return {}

    def _attach_preview_label_state(self, figure) -> None:
        return None

    def _normalize_export_legends(self, figure, profile, **kwargs) -> None:
        return None


@pytest.fixture()
def frame():
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(9)
    sites = ["A", "B", "C", "D"]
    return pd.DataFrame(
        {
            "Site": sites * 6,
            "206Pb/204Pb": rng.normal(18.3, 0.4, 24),
            "207Pb/204Pb": rng.normal(15.6, 0.06, 24),
            "208Pb/204Pb": rng.normal(38.5, 0.4, 24),
        }
    )


def _prepare(frame) -> None:
    from matplotlib import pyplot as plt

    state_gateway.set_dataframe_and_source(frame, file_path="x", sheet_name="s")
    state_gateway.set_group_data_columns(
        ["Site"], ["206Pb/204Pb", "207Pb/204Pb", "208Pb/204Pb"]
    )
    state_gateway.set_last_group_col("Site")
    state_gateway.set_visible_groups(None)
    state_gateway.set_render_mode("2D")
    state_gateway.set_legend_position("lower center")
    state_gateway.set_show_marginal_kde(False)
    state_gateway.set_selected_ternary_columns([], confirmed=False)
    mirror = plt.figure(figsize=(6, 4))
    state_gateway.set_figure_axes(mirror, mirror.add_subplot(111))
    return mirror


def _double(panels):
    figure = _Host()._create_export_figure(
        PROFILE, 30, 8, 10, 12, 9, layout="double", panels=panels
    )
    FigureCanvasAgg(figure)
    figure.canvas.draw()
    return figure


def test_a_panel_that_needs_another_projection_keeps_its_cell() -> None:
    """The 3D render used to call figure.clf(), which deleted the panel drawn beside it."""
    figure = Figure(figsize=(6.86, 2.41), dpi=100)
    FigureCanvasAgg(figure)
    first, second = build_panels(figure, 2)
    state_gateway.set_plot_panels(["2D", "3D"])
    state_gateway.set_figure_axes(figure, second)
    cell = second.get_subplotspec().get_position(figure)

    new_axes = _ensure_axes(3, second)

    assert new_axes is not None and getattr(new_axes, "name", "") == "3d"
    assert first in figure.axes, "the other panel survived the swap"
    box = new_axes.get_position()
    assert box.width < 0.5, f"the new axes is a panel, not the whole figure ({box.width:.2f})"
    assert box.x0 >= cell.x0 - 1e-9 and box.x1 <= cell.x1 + 1e-9, "it stayed inside its own cell"
    assert abs((box.x0 + box.x1) / 2 - (cell.x0 + cell.x1) / 2) < 1e-6, "centred in that cell"
    state_gateway.set_plot_panels([])


def test_both_panels_of_a_2d_3d_export_are_drawn(qapp, frame) -> None:
    mirror = _prepare(frame)
    try:
        figure = _double(("2D", "3D"))
        kinds = sorted(getattr(axes, "name", "rectilinear") for axes in figure.axes)
        drawn = [axes for axes in figure.axes if len(axes.collections) > 0]
        letters = sorted(
            text.get_text()
            for axes in figure.axes
            for text in axes.texts
            if text.get_text() in ("a", "b")
        )
        assert kinds == ["3d", "rectilinear"], f"one panel of each projection, got {kinds}"
        assert len(drawn) == 2, "both panels were drawn"
        assert letters == ["a", "b"], "and both are captioned"
        assert figure.legends, "the shared legend still exists"
    finally:
        mirror.clf()


def test_a_ternary_panel_is_given_the_three_columns_it_needs(qapp, frame) -> None:
    """The export fills the ternary columns the way the screen does, and puts them back after."""
    mirror = _prepare(frame)
    try:
        assert list(app_state.selected_ternary_cols) == []
        figure = _double(("2D", "Ternary"))
        kinds = sorted(getattr(axes, "name", "rectilinear") for axes in figure.axes)
        assert kinds == ["rectilinear", "ternary"], f"got {kinds}"
        assert len([axes for axes in figure.axes if len(axes.collections) > 0]) == 2
        assert list(app_state.selected_ternary_cols) == [], (
            "the export restored the screen's ternary selection"
        )
    finally:
        mirror.clf()
