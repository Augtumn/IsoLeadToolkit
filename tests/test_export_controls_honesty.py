"""The export dialog's controls do what their labels say, in the layout they are shown in.

Reported from the dialog: "not drawn" still produced a legend on a two-panel figure, the nudge
arrows moved nothing, the legend marker size did nothing and the title size had nothing to act on.
Each of those was a control wired to a different thing than the render reads: the legend position
came from the spec and then from the application, the nudge wrote the application's offset, and the
marker size only reached legends drawn inside an axes.
"""
from __future__ import annotations

import matplotlib
import pytest

matplotlib.use("Agg")

from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402

from application.use_cases.export_spec import LegendSpec  # noqa: E402
from core import app_state, state_gateway  # noqa: E402
from ui.panels.export.export_prep import ExportPanelPrepMixin  # noqa: E402

PROFILE = {"figsize": (3.35, 2.41), "dpi": 100, "styles": ["default"], "legend": {"fontsize": 8.0}}


class _Host(ExportPanelPrepMixin):
    """The prep mixin without the Qt widgets: the render and the legend normaliser are the real ones."""

    def _is_scienceplots_available(self) -> bool:
        return False

    def _fallback_export_rc(self, profile, **kwargs):
        return {}

    def _attach_preview_label_state(self, figure) -> None:
        return None

    def _normalize_export_legends(self, figure, profile, **kwargs) -> None:
        return None


@pytest.fixture(autouse=True)
def restored_state():
    store = app_state.state_store
    original = dict(store._snapshot)
    yield
    store._snapshot.clear()
    store._snapshot.update(original)
    store._sync_state()


@pytest.fixture(autouse=True)
def mirror(qapp):
    """A screen figure to restore into: the export swaps the mirror and puts it back."""
    from matplotlib import pyplot as plt

    figure = plt.figure(figsize=(6, 4))
    state_gateway.set_figure_axes(figure, figure.add_subplot(111))
    yield figure
    plt.close(figure)


@pytest.fixture()
def frame():
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(3)
    sites = ["A", "B", "C"]
    return pd.DataFrame(
        {
            "Site": sites * 8,
            "206Pb/204Pb": rng.normal(18.3, 0.4, 24),
            "207Pb/204Pb": rng.normal(15.6, 0.06, 24),
            "208Pb/204Pb": rng.normal(38.5, 0.4, 24),
        }
    )


def _prepare(frame, mode: str = "2D") -> None:
    state_gateway.set_dataframe_and_source(frame, file_path="x", sheet_name="s")
    state_gateway.set_group_data_columns(["Site"], ["206Pb/204Pb", "207Pb/204Pb", "208Pb/204Pb"])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_visible_groups(None)
    state_gateway.set_render_mode(mode)
    state_gateway.set_show_marginal_kde(False)


def _build(legend_spec=None, *, layout: str = "single", marker=None, panels=("2D", "2D")):
    original = (app_state.fig, app_state.ax)
    try:
        figure = _Host()._create_export_figure(
            PROFILE, 20, 8, 10, 12, 9,
            legend_marker_size=marker,
            legend_spec=legend_spec,
            layout=layout,
            panels=panels,
        )
    finally:
        state_gateway.set_figure_axes(*original)
    FigureCanvasAgg(figure)
    figure.canvas.draw()
    return figure


def _in_axes_legend_x0(figure) -> float:
    legend = next((axes.get_legend() for axes in figure.axes if axes.get_legend() is not None), None)
    assert legend is not None, "the figure has no legend in its axes"
    box = legend.get_window_extent(figure.canvas.get_renderer()).transformed(
        figure.transFigure.inverted()
    )
    return round(float(box.x0), 3)


def _handle_sizes(legend) -> list[float]:
    sizes = []
    for handle in legend.legend_handles:
        if hasattr(handle, "get_sizes"):
            sizes.append(round(float(handle.get_sizes()[0]), 1))
        elif hasattr(handle, "get_markersize"):
            sizes.append(round(float(handle.get_markersize()), 1))
    return sizes[:3]


def test_the_nudge_belongs_to_the_export_not_to_the_screen(qapp, frame) -> None:
    """The arrows edit the export's own offset; the screen's offset must not move the file."""
    _prepare(frame)
    state_gateway.set_legend_position("upper left")
    state_gateway.set_legend_offset((0.0, 0.0))

    plain = _in_axes_legend_x0(_build(LegendSpec(position="upper left", offset=(0.0, 0.0))))
    nudged = _in_axes_legend_x0(_build(LegendSpec(position="upper left", offset=(0.3, 0.0))))

    assert nudged > plain, "the export's own offset moves its legend"

    # A nudge left behind on the application must not reach a file whose spec says otherwise.
    state_gateway.set_legend_offset((0.3, 0.0))
    unchanged = _in_axes_legend_x0(_build(LegendSpec(position="upper left", offset=(0.0, 0.0))))
    assert unchanged == plain, "the screen's offset leaked into the exported figure"


def test_the_shared_legend_follows_the_marker_size_control(qapp, frame) -> None:
    _prepare(frame)
    state_gateway.set_legend_position("lower center")

    small = _build(LegendSpec(position="lower center"), layout="double", marker=20)
    large = _build(LegendSpec(position="lower center"), layout="double", marker=60)

    small_sizes = _handle_sizes(small.legends[0])
    large_sizes = _handle_sizes(large.legends[0])
    assert small_sizes and large_sizes
    assert small_sizes[0] < large_sizes[0], (
        f"the control changed nothing: {small_sizes} vs {large_sizes}"
    )


def test_the_shared_legend_lists_the_same_groups_whatever_the_in_plot_position(qapp, frame) -> None:
    """Switching the in-plot legend off must not change what the figure's legend says."""
    _prepare(frame)
    state_gateway.set_legend_position("lower center")

    drawn = _build(LegendSpec(position="lower center"), layout="double")
    hidden = _build(LegendSpec(position=None), layout="double")

    assert drawn.legends and hidden.legends, "a two-panel figure carries a legend either way"
    drawn_labels = [text.get_text() for text in drawn.legends[0].get_texts()]
    hidden_labels = [text.get_text() for text in hidden.legends[0].get_texts()]
    assert drawn_labels == hidden_labels, "the entries depend on the in-plot switch"
    assert sorted(drawn_labels)[:3] == ["A", "B", "C"], f"the groups are named, got {drawn_labels}"
