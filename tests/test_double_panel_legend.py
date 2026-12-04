"""The shared legend of a two-panel export: all groups, measured columns, its own band.

Reported from a save: a twenty-group double panel carried six legend entries in six columns across
the whole figure width, because the per-axes six-entry cap ran before the panels were merged, and
because the column count was guessed from an entry width that did not match the real labels. The
fix has two halves, and both are asserted here: the entries are collected without the axes cap, and
the place is measured instead of estimated - the canvas grows by the band the legend needs, so the
rows never come out of the panels.
"""
from __future__ import annotations

import logging

import matplotlib
import pandas as pd
import pytest

matplotlib.use("Agg")

from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

from application.use_cases.export_spec import ExportSpec  # noqa: E402
from core import app_state, state_gateway  # noqa: E402
from ui.panels.export.export_prep import ExportPanelPrepMixin  # noqa: E402
from visualization.plotting.multi_panel_figure import (  # noqa: E402
    build_panels,
    place_shared_legend,
)
from visualization.plotting.rendering.common.legend import (  # noqa: E402
    _inline_entry_capacity,
)


@pytest.fixture(autouse=True)
def restored_state():
    """Leave the application's persisted state as it was found.

    These tests set a legend position and a render mode to run a real export, and a later test
    asserts the defaults those fields start from.
    """
    store = app_state.state_store
    original = dict(store._snapshot)
    yield
    store._snapshot.clear()
    store._snapshot.update(original)
    store._sync_state()


def _figure(width: float = 8.03, height: float = 2.41) -> Figure:
    figure = Figure(figsize=(width, height), dpi=100)
    FigureCanvasAgg(figure)
    return figure


def _entries(count: int) -> tuple[list[Line2D], list[str]]:
    handles = [
        Line2D([0], [0], marker="o", linestyle="None", markerfacecolor="#3366aa")
        for _ in range(count)
    ]
    # Long labels, like the site names the report came from: the width is what decides the columns.
    labels = [f"Fenshuiling: M{100 + index}" for index in range(count)]
    return handles, labels


def _axes_inches(figure: Figure, axes) -> tuple[float, float, float, float]:
    width, height = figure.get_size_inches()
    position = axes.get_position()
    return (
        position.x0 * width,
        position.y0 * height,
        position.width * width,
        position.height * height,
    )


def test_the_axes_cap_does_not_reach_a_composed_figure() -> None:
    """A single axes keeps six entries; a double panel collects them for its own figure legend."""
    assert _inline_entry_capacity(ExportSpec()) == 6
    assert _inline_entry_capacity(ExportSpec(layout="double")) > 20


def test_every_group_reaches_the_shared_legend() -> None:
    figure = _figure()
    build_panels(figure, 2)
    handles, labels = _entries(23)

    assert place_shared_legend(figure, handles, labels, style={"fontsize": 8.0})

    assert len(figure.legends) == 1, "one legend for the whole figure"
    assert len(figure.legends[0].get_texts()) == 23, "no group was dropped"


def test_the_legend_is_laid_out_in_rows_narrower_than_the_canvas() -> None:
    figure = _figure()
    build_panels(figure, 2)
    handles, labels = _entries(23)

    place_shared_legend(figure, handles, labels, style={"fontsize": 8.0})
    legend = figure.legends[0]
    figure.draw_without_rendering()
    width_inches = legend.get_window_extent(figure.canvas.get_renderer()).width / figure.dpi

    assert legend._ncols < 23, "twenty-three entries are not one row"
    assert width_inches <= float(figure.get_size_inches()[0]), (
        f"the legend is {width_inches:.2f} in wide on a {figure.get_size_inches()[0]:.2f} in canvas"
    )


def test_the_legend_band_grows_the_canvas_and_leaves_the_panels_alone() -> None:
    """The rows cost the figure height, not the panels: that is what a side-by-side figure is."""
    figure = _figure()
    axes = build_panels(figure, 2)
    before = [_axes_inches(figure, axes_now) for axes_now in axes]
    handles, labels = _entries(23)

    place_shared_legend(figure, handles, labels, style={"fontsize": 8.0})

    after = [_axes_inches(figure, axes_now) for axes_now in axes]
    assert figure.get_size_inches()[1] > 2.41, "the canvas made room for the legend"
    for index, (start, end) in enumerate(zip(before, after)):
        assert end[2] == pytest.approx(start[2], abs=1e-6), f"panel {index} kept its width"
        assert end[3] == pytest.approx(start[3], abs=1e-6), f"panel {index} kept its height"
        assert end[1] > start[1], f"panel {index} was lifted over the legend band"


def test_a_list_beyond_the_row_budget_is_cut_and_reported(caplog) -> None:
    figure = _figure(width=3.35)
    build_panels(figure, 2)
    handles, labels = _entries(40)

    with caplog.at_level(logging.WARNING, logger="visualization.plotting.multi_panel_figure"):
        assert place_shared_legend(figure, handles, labels, style={"fontsize": 8.0})

    shown = len(figure.legends[0].get_texts())
    assert shown < 40, "a narrow canvas cannot hold forty entries in a usable number of rows"
    assert shown > 6, "and it does not fall back to the six-entry cap either"
    assert "not drawn" in caplog.text, "the truncation is reported, not silent"


class _RenderHost(ExportPanelPrepMixin):
    """The prep mixin with the screen render stubbed out; the composer is the real one."""

    def _is_scienceplots_available(self) -> bool:
        return False

    def _fallback_export_rc(self, profile, **kwargs):
        return {}

    def _render_current_mode_sync(self, point_size=None) -> bool:
        return True

    def _attach_preview_label_state(self, figure) -> None:
        return None

    def _normalize_export_legends(self, figure, profile, **kwargs) -> None:
        return None


@pytest.fixture()
def two_group_frame() -> pd.DataFrame:
    import numpy as np

    rng = np.random.default_rng(7)
    return pd.DataFrame(
        {
            "Site": ["A"] * 15 + ["B"] * 15,
            "206Pb/204Pb": np.concatenate([rng.normal(18.2, 0.3, 15), rng.normal(18.8, 0.4, 15)]),
            "207Pb/204Pb": np.concatenate([rng.normal(15.60, 0.05, 15), rng.normal(15.66, 0.06, 15)]),
        }
    )


def test_the_export_carries_the_marginal_kde_of_each_panel(qapp, two_group_frame) -> None:
    """The strips are part of the figure when the plot shows them - for every panel, inside the file.

    Two defects met here. The strips were recorded per *figure*, so the second panel's clear removed
    the first panel's strips and left that panel shrunk with nothing above it. And they were drawn
    against a geometry that left no room on the right, so the last panel's strip went off the canvas.
    """
    state_gateway.set_dataframe_and_source(two_group_frame, file_path="x", sheet_name="s")
    state_gateway.set_group_data_columns(
        ["Site"], ["206Pb/204Pb", "207Pb/204Pb"]
    )
    state_gateway.set_last_group_col("Site")
    state_gateway.set_visible_groups(None)
    state_gateway.set_render_mode("2D")
    state_gateway.set_show_marginal_kde(True)
    state_gateway.set_legend_position("lower center")

    profile = {"figsize": (3.35, 2.41), "dpi": 100, "styles": ["default"], "legend": {}}
    original = (app_state.fig, app_state.ax)
    try:
        figure = _RenderHost()._create_export_figure(
            profile, 20, 8, 10, 12, 9, layout="double", panels=("2D", "2D")
        )
    finally:
        state_gateway.set_figure_axes(*original)

    from matplotlib.backends.backend_agg import FigureCanvasAgg

    FigureCanvasAgg(figure)
    figure.canvas.draw()  # the divider places its axes when the figure is drawn

    panels = [axes for axes in figure.axes if axes.get_xlabel()]
    strips = [axes for axes in figure.axes if not axes.get_xlabel()]
    assert len(panels) == 2, f"two plot panels, got {len(panels)}"
    assert len(strips) == 4, f"a top and a right strip per panel, got {len(strips)}"

    sizes = [(round(box.width, 4), round(box.height, 4)) for box in (axes.get_position() for axes in panels)]
    assert sizes[0] == sizes[1], (
        f"both panels are shrunk by the same strips - neither was left behind, got {sizes}"
    )

    width = float(figure.get_size_inches()[0])
    for axes in figure.axes:
        right = (axes.get_position().x0 + axes.get_position().width) * width
        assert right <= width + 0.01, f"an axes ends at {right:.2f} in of {width:.2f} in"
    assert app_state.show_marginal_kde is True, "the screen keeps its marginal KDE after the export"


def test_the_dialog_legend_columns_reach_a_double_panel(qapp) -> None:
    """The preview's own legend controls describe the file, including its column count.

    The double-panel path used to rebuild the legend spec from the application state, so the
    dialog's position, columns and font size moved a legend the exported figure never had.
    """
    import numpy as np

    from application.use_cases.export_spec import LegendSpec

    rng = np.random.default_rng(11)
    groups = [f"Site {index}" for index in range(6)]
    frame = pd.DataFrame(
        {
            "Site": groups * 6,
            "206Pb/204Pb": rng.normal(18.2, 0.4, 36),
            "207Pb/204Pb": rng.normal(15.60, 0.06, 36),
        }
    )
    state_gateway.set_dataframe_and_source(frame, file_path="x", sheet_name="s")
    state_gateway.set_group_data_columns(["Site"], ["206Pb/204Pb", "207Pb/204Pb"])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_visible_groups(None)
    state_gateway.set_render_mode("2D")
    state_gateway.set_legend_position("lower center")
    state_gateway.set_legend_columns(0)

    profile = {"figsize": (3.35, 2.41), "dpi": 100, "styles": ["default"], "legend": {}}
    original = (app_state.fig, app_state.ax)
    try:
        figure = _RenderHost()._create_export_figure(
            profile,
            20,
            8,
            10,
            12,
            9,
            legend_spec=LegendSpec(position="lower center", columns=3),
            layout="double",
            panels=("2D", "2D"),
        )
    finally:
        state_gateway.set_figure_axes(*original)

    assert figure.legends, "the figure carries the shared legend"
    assert figure.legends[0]._ncols == 3, "the dialog's column count is the figure's column count"


def test_the_shared_legend_survives_an_in_plot_legend_that_is_off(qapp, two_group_frame) -> None:
    """「图内图例: 不绘制」is about the inside of the axes, not about the figure.

    Reported from a screenshot: with that setting the two-panel preview carried no legend at all -
    the entries were merged from the panels' own legends, and a panel that draws none contributed
    nothing. The entries are recorded before that decision, so they can still be shared.
    """
    state_gateway.set_dataframe_and_source(two_group_frame, file_path="x", sheet_name="s")
    state_gateway.set_group_data_columns(["Site"], ["206Pb/204Pb", "207Pb/204Pb"])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_visible_groups(None)
    state_gateway.set_render_mode("2D")
    state_gateway.set_legend_position(None)  # 图内图例 = 不绘制

    profile = {"figsize": (3.35, 2.41), "dpi": 100, "styles": ["default"], "legend": {}}
    original = (app_state.fig, app_state.ax)
    try:
        figure = _RenderHost()._create_export_figure(
            profile, 20, 8, 10, 12, 9, layout="double", panels=("2D", "2D")
        )
    finally:
        state_gateway.set_figure_axes(*original)

    assert figure.legends, "a two-panel figure always carries its shared legend"
    labels = [text.get_text() for text in figure.legends[0].get_texts()]
    assert labels == ["A", "B"], f"the groups are named in the shared legend, got {labels}"


def test_the_panels_are_not_separated_by_an_empty_column(qapp, two_group_frame) -> None:
    """The gap is panel b's own labels plus a gutter, not a guessed fraction of the panel.

    Reported from a file: a red box between the two projections held nothing - the gap was 1.70 in
    on a 2.81 in panel, a fraction of the width chosen as "enough room for the label", which on a
    paper figure reads as an empty column and pushes the panels apart.
    """
    state_gateway.set_dataframe_and_source(two_group_frame, file_path="x", sheet_name="s")
    state_gateway.set_group_data_columns(["Site"], ["206Pb/204Pb", "207Pb/204Pb"])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_visible_groups(None)
    state_gateway.set_render_mode("2D")
    state_gateway.set_legend_position("lower center")

    profile = {"figsize": (3.35, 2.41), "dpi": 100, "styles": ["default"], "legend": {}}
    original = (app_state.fig, app_state.ax)
    try:
        figure = _RenderHost()._create_export_figure(
            profile, 20, 8, 10, 12, 9, layout="double", panels=("2D", "2D")
        )
    finally:
        state_gateway.set_figure_axes(*original)

    width = float(figure.get_size_inches()[0])
    drawing = [axes for axes in figure.axes if len(axes.collections) > 0]
    first, second = drawing[0].get_position(), drawing[1].get_position()
    gap_inches = (second.x0 - (first.x0 + first.width)) * width
    panel_inches = first.width * width

    assert 0.25 <= gap_inches <= 0.80, f"the gap is {gap_inches:.2f} in between the frames"
    assert panel_inches == pytest.approx(2.81, abs=0.05), "and the panels kept their size"
