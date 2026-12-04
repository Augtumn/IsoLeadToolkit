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
    share_legend: bool = True,
) -> dict[str, Any]:
    """Draw *modes* side by side: one x scale when they share a quantity, one legend.

    Whether the panels can share an x scale is derived from what each plots, not asked of the
    caller - a shared scale between unrelated axes lines up nothing.
    """
    from visualization.plotting.rendering.embedding_plot import plot_embedding
    from visualization.plotting.rendering.raw.plot2d import plot_2d_data
    from visualization.plotting.rendering.raw.plot3d import plot_3d_data

    def _draw(_axes: Any, mode: str) -> None:
        if mode == "2D":
            plot_2d_data(group_col, list(columns)[:2])
        elif mode == "3D":
            plot_3d_data(group_col, list(columns)[:3])
        else:
            plot_embedding(group_col, mode)

    previous_figure = app_state.fig
    previous_axes = app_state.ax
    panels_before = app_state.plot_panels
    previous_panels = list(panels_before) if panels_before is not None else []

    offset_now = app_state.legend_offset
    spec = ExportSpec(
        layout="double",
        panels=tuple(str(mode) for mode in modes),
        legend=LegendSpec(
            position=app_state.legend_position,
            columns=int(app_state.legend_columns),
            offset=tuple(offset_now) if offset_now else (0.0, 0.0),
            nudge_step=float(app_state.legend_nudge_step),
            frame_on=bool(app_state.legend_frame_on),
            frame_alpha=float(app_state.legend_frame_alpha),
        ),
    )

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
        )
        return {"handles": result["handles"], "labels": result["labels"]}
    finally:
        try:
            state_gateway.set_figure_axes(previous_figure, previous_axes)
        except Exception as err:
            logger.warning("Could not restore the figure mirror: %s", err)
        state_gateway.set_plot_panels(previous_panels)
