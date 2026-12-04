"""A publication-style double panel: two projections, one x scale, one shared legend.

The single-figure canvas and the panel windows each render one plot. A side-by-side figure -
207Pb/204Pb and 208Pb/204Pb against the same 206Pb/204Pb, with the group legend once at the
bottom - is what a paper needs, and it cannot be assembled from two saved images.

Each mode is rendered into its own axes by pointing the application's single-figure mirror at
that axes, which is the same mechanism the panel windows use; the mirror is restored afterwards
so the on-screen window is left exactly as it was.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

logger = logging.getLogger(__name__)

#: Height of the strip the shared legend occupies, as a figure fraction.
_SHARED_LEGEND_STRIP = 0.14

#: Panel captions, in order.
_PANEL_LETTERS = ("a", "b", "c", "d")


def _draw_mode(axes: Any, mode: str, group_col: str, columns: Sequence[str]) -> None:
    """Render *mode* into *axes* by way of the application's figure mirror."""
    from visualization.plotting.rendering.embedding_plot import plot_embedding
    from visualization.plotting.rendering.raw.plot2d import plot_2d_data
    from visualization.plotting.rendering.raw.plot3d import plot_3d_data

    if mode == "2D":
        plot_2d_data(group_col, list(columns)[:2])
    elif mode == "3D":
        plot_3d_data(group_col, list(columns)[:3])
    else:
        plot_embedding(group_col, mode)


def render_double_panel(
    figure: Any,
    modes: Sequence[str],
    *,
    group_col: str,
    columns: Sequence[str] = (),
    share_x: bool = True,
    shared_legend: bool = True,
) -> dict[str, Any]:
    """Draw *modes* side by side in *figure*; return the shared legend handles and labels.

    The per-axes legends are suppressed in favour of one figure-level legend, and every axes
    keeps the same x range when *share_x* is set - two projections of the same ratio share the
    axis, which is what makes them readable side by side.
    """
    from core import app_state, state_gateway

    if figure is None or not modes:
        return {"handles": [], "labels": []}

    previous_figure = app_state.fig
    previous_axes = app_state.ax
    previous_position = app_state.legend_position
    panels_before = app_state.plot_panels
    previous_panels = list(panels_before) if panels_before is not None else []

    handles: list[Any] = []
    labels: list[str] = []
    axes_list: list[Any] = []

    try:
        # The render loop reuses a prepared axes only while the state says the window holds
        # several panels; without this the pipeline clears the figure and adds its own subplot,
        # which is what made the second panel land on top of the first.
        state_gateway.set_plot_panels([str(mode) for mode in modes])
        for index, mode in enumerate(modes):
            axes = figure.add_subplot(1, len(modes), index + 1)
            axes_list.append(axes)
            # The renderers draw into the mirrored axes, which is how a panel window renders
            # into its own figure; the mirror is pointed at this axes for the duration.
            state_gateway.set_figure_axes(figure, axes)
            from application.use_cases.export_spec import ExportSpec, LegendSpec

            offset_now = app_state.legend_offset
            from .rendering.export_scope import for_export

            with for_export(
                ExportSpec(
                    legend=LegendSpec(
                        position=app_state.legend_position,
                        columns=int(app_state.legend_columns),
                        offset=tuple(offset_now) if offset_now else (0.0, 0.0),
                        nudge_step=float(app_state.legend_nudge_step),
                        frame_on=bool(app_state.legend_frame_on),
                        frame_alpha=float(app_state.legend_frame_alpha),
                    ),
                )
            ):
                _draw_mode(axes, str(mode), group_col, columns)
            legend = axes.get_legend()
            if legend is not None:
                if not handles:
                    try:
                        # matplotlib renamed this to legend_handles; older builds only
                        # have legendHandles.
                        source = getattr(legend, "legend_handles", None)
                        if source is None:
                            source = getattr(legend, "legendHandles", [])
                        handles = list(source)
                        labels = [text.get_text() for text in legend.get_texts()]
                    except Exception as err:
                        logger.warning("Could not read the panel legend entries: %s", err)
                legend.remove()
            try:
                axes.set_title("")
                if index < len(_PANEL_LETTERS):
                    axes.annotate(
                        _PANEL_LETTERS[index],
                        xy=(0.015, 0.985),
                        xycoords="axes fraction",
                        ha="left",
                        va="top",
                        fontsize=16,
                        fontweight="bold",
                    )
            except Exception as err:
                logger.warning("Could not caption panel %s: %s", index, err)

        if share_x and len(axes_list) > 1:
            low = min(axes.get_xlim()[0] for axes in axes_list)
            high = max(axes.get_xlim()[1] for axes in axes_list)
            for axes in axes_list:
                axes.set_xlim(low, high)

        if shared_legend and handles:
            # The bottom strip is reserved through the layout engine: subplots_adjust is
            # ignored on a constrained figure (matplotlib warns), and "outside" placement was
            # computed before the strip existed, so the legend overlapped the x axis labels.
            # One row, up to a readable width: five columns wrapped a six-entry legend.
            columns = max(1, min(len(labels), 8))
            # A render can leave the figure on a placeholder layout engine (the marginal-KDE
            # path swaps the engine out), so the constraint is re-applied before the strip is
            # reserved - otherwise the legend overlaps the x axis labels.
            try:
                from visualization.plotting.style import configure_constrained_layout

                configure_constrained_layout(figure)
            except Exception as err:
                logger.warning("Could not restore the constrained layout: %s", err)
            reserved = False
            try:
                engine = figure.get_layout_engine()
                if engine is not None and hasattr(engine, "set") and not type(engine).__name__.startswith("PlaceHolder"):
                    engine.set(rect=(0.0, _SHARED_LEGEND_STRIP, 1.0, 1.0 - _SHARED_LEGEND_STRIP))
                    reserved = True
            except Exception as err:
                logger.warning("Could not reserve room for the shared legend: %s", err)
            if not reserved:
                try:
                    figure.subplots_adjust(bottom=_SHARED_LEGEND_STRIP + 0.02)
                except Exception as err:
                    logger.warning("Could not leave room for the shared legend: %s", err)
            figure.legend(
                handles,
                labels,
                loc="lower center",
                bbox_to_anchor=(0.5, 0.0),
                ncol=columns,
                frameon=False,
            )
        return {"handles": handles, "labels": labels}
    finally:
        # The on-screen window is not part of this export: put the mirror back.
        try:
            state_gateway.set_figure_axes(previous_figure, previous_axes)
        except Exception as err:
            logger.warning("Could not restore the figure mirror after the export: %s", err)
        if previous_position is not None:
            state_gateway.set_legend_position(previous_position)
        state_gateway.set_plot_panels(previous_panels)
