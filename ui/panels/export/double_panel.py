"""A side-by-side export figure, assembled with the application''s mirror.

This is the only place that both reads the application''s state and drives the renderers, which
is why it lives in the UI layer: the composition itself is in ``panel_composition`` and knows
nothing about the mirror, and the drawing is the same renderers the screen uses.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from application.use_cases.export_spec import ExportSpec, LegendSpec
from core import app_state, state_gateway
from visualization.plotting.panel_composition import compose_panels

logger = logging.getLogger(__name__)


def render_double_panel(
    figure: Any,
    modes: Sequence[str],
    *,
    group_col: str,
    columns: Sequence[str] = (),
    mode_columns: dict[str, Sequence[str]] | None = None,
    share_legend: bool = True,
    legend_style: dict | None = None,
    legend_spec: LegendSpec | None = None,
    legend_marker_size: float | None = None,
) -> dict[str, Any]:
    """Draw *modes* side by side: one x scale when they share a quantity, one legend.

    Whether the panels can share an x scale is derived from what each plots, not asked of the
    caller - a shared scale between unrelated axes lines up nothing.

    *mode_columns* is per panel, because 2D and 3D do not plot the same number of columns: one
    list for both modes drew 2D from 3D's selection, and an empty one drew nothing at all.

    *legend_style* is the preset's legend block, forwarded so the figure legend is typeset like
    the rest of the file.

    *legend_spec* is the export's own legend description - the dialog's position and column count.
    Without it the spec was rebuilt from the application state, so the preview's legend controls
    moved a legend the figure did not have.
    """
    from visualization.plotting.rendering.embedding_plot import plot_embedding
    from visualization.plotting.rendering.raw.plot2d import plot_2d_data
    from visualization.plotting.rendering.raw.plot3d import plot_3d_data

    per_mode = {str(key): list(value) for key, value in (mode_columns or {}).items()}

    def _columns_for(mode: str, count: int) -> list[str]:
        chosen = per_mode.get(mode) or list(columns)
        return [str(column) for column in chosen][:count]

    def _draw(_axes: Any, mode: str) -> Any:
        if mode == "2D":
            plot_2d_data(group_col, _columns_for("2D", 2))
        elif mode == "3D":
            plot_3d_data(group_col, _columns_for("3D", 3))
        else:
            plot_embedding(group_col, mode)
        # The render may have replaced the panel's axes (another projection needs another axes);
        # returning the mirror tells the composer which axes it ended up with.
        return app_state.ax

    previous_figure = app_state.fig
    previous_axes = app_state.ax
    panels_before = app_state.plot_panels
    previous_panels = list(panels_before) if panels_before is not None else []

    offset_now = app_state.legend_offset
    spec = ExportSpec(
        layout="double",
        panels=tuple(str(mode) for mode in modes),
        legend=legend_spec
        if legend_spec is not None
        else LegendSpec(
            position=app_state.legend_position,
            columns=int(app_state.legend_columns),
            offset=tuple(offset_now) if offset_now else (0.0, 0.0),
            nudge_step=float(app_state.legend_nudge_step),
            frame_on=bool(app_state.legend_frame_on),
            frame_alpha=float(app_state.legend_frame_alpha),
        ),
    )

    def _snapshot_entries() -> tuple[list[Any], list[str]]:
        """The entries the render already collected for the legend panel.

        ``_place_inline_legend`` records them before it decides whether to draw inside the axes,
        so they exist even when the in-plot legend is switched off - which is exactly the case
        where a two-panel figure still has to carry its shared legend.
        """
        handles = list(app_state.legend_last_handles or ())
        labels = [str(label) for label in (app_state.legend_last_labels or ())]
        if len(handles) != len(labels):
            return [], []
        return handles, labels

    try:
        result = compose_panels(
            figure,
            modes,
            draw=_draw,
            enter_axes=lambda axes: state_gateway.set_figure_axes(figure, axes),
            set_panels=state_gateway.set_plot_panels,
            spec=spec,
            columns=columns,
            share_legend=share_legend,
            legend_style=legend_style,
            fallback_legend=_snapshot_entries,
            legend_marker_size=legend_marker_size,
        )
        return {"handles": result["handles"], "labels": result["labels"]}
    finally:
        try:
            state_gateway.set_figure_axes(previous_figure, previous_axes)
        except Exception as err:
            logger.warning("Could not restore the figure mirror: %s", err)
        state_gateway.set_plot_panels(previous_panels)
