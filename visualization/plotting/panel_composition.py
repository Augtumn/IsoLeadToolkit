"""Compose a side-by-side figure without touching the application''s state itself.

The orchestration that draws several modes into one figure used to hold and restore the
application''s single-figure mirror, which is why it read like a rendering module doing
application work. It cannot live in the application layer either: this project keeps
application inside visualization (application must not import visualization), so the layering
push the work here and the *effects* are injected as callables by the caller that owns them.

So this module decides the order of draws, which panels share an x scale and how one legend is
merged, and knows nothing about where the axes mirror lives.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Sequence

from application.use_cases.export_spec import ExportSpec, panels_share_x

logger = logging.getLogger(__name__)


def compose_panels(
    figure: Any,
    modes: Sequence[str],
    *,
    draw: Callable[[Any, str], Any],
    enter_axes: Callable[[Any], None],
    set_panels: Callable[[Sequence[str]], None] | None = None,
    spec: ExportSpec | None = None,
    columns: Sequence[str] = (),
    share_legend: bool = True,
    legend_style: dict | None = None,
    fallback_legend: Callable[[], tuple[Sequence[Any], Sequence[str]]] | None = None,
    legend_marker_size: float | None = None,
) -> dict[str, Any]:
    """Draw *modes* side by side; return the panels, the legend entries and the shared range.

    *enter_axes(axes)* points the caller''s mirror at a panel; *set_panels(modes)*, when given,
    tells the render loop that several panels are in play so it reuses a prepared axes instead
    of clearing the figure.

    *legend_style* is the preset''s legend block: the shared legend is a figure legend, so the
    preset''s spacing has to reach it here - it never passes through the per-axes normaliser.

    *fallback_legend* supplies the entries when the panels carry no legend of their own: the
    in-plot legend can be switched off ("do not draw"), and a two-panel figure must keep its shared
    one - that switch is about the inside of the axes, not about the figure.
    """
    from .multi_panel_figure import (
        build_panels,
        caption_panel,
        link_x_axes,
        merge_legends,
        place_shared_legend,
        share_x_range,
    )
    from .rendering.export_scope import for_export

    modes = [str(mode) for mode in modes if mode]
    if figure is None or not modes:
        return {"panels": [], "handles": [], "labels": [], "shared_x": None}

    if set_panels is not None:
        set_panels(modes)

    axes_list = build_panels(figure, len(modes))
    for index, (axes, mode) in enumerate(zip(list(axes_list), modes)):
        enter_axes(axes)
        with for_export(spec if spec is not None else ExportSpec()):
            used = draw(axes, mode)
        # A render that needs another projection replaces its panel's axes in place; the caption,
        # the shared x range and the legend have to follow the axes that was actually drawn into.
        if used is not None and used is not axes:
            axes_list[index] = used
        caption_panel(axes_list[index], index)

    shared = None
    if len(modes) >= 2 and panels_share_x(
        modes[0], modes[1], columns_a=tuple(columns), columns_b=tuple(columns)
    ):
        shared = share_x_range(axes_list)
        # The same x range is only the starting point: the preview's toolbar moves one axes at a
        # time, and without a link the second panel kept the range it was composed with.
        link_x_axes(axes_list)

    handles, labels = merge_legends(axes_list) if share_legend else ([], [])
    if share_legend and fallback_legend is not None:
        # The render recorded the entries it gave the legend panel, before deciding whether to draw
        # them inside the axes. That list is the screen's legend and it is the same whatever the
        # in-plot position says, so the file's legend no longer changes content when that control
        # moves - and it survives "not drawn", where the panels contribute nothing to merge.
        try:
            recorded_handles, recorded_labels = (list(part or ()) for part in fallback_legend())
        except Exception as err:
            logger.warning("Could not read the recorded legend entries: %s", err)
            recorded_handles, recorded_labels = [], []
        if recorded_handles and len(recorded_handles) == len(recorded_labels) and (
            len(recorded_handles) >= len(handles)
        ):
            handles, labels = recorded_handles, recorded_labels
    if share_legend and handles:
        legend_spec = getattr(spec, "legend", None)
        place_shared_legend(
            figure,
            handles,
            labels,
            columns=int(getattr(legend_spec, "columns", 0) or 0),
            style=legend_style,
            marker_size=legend_marker_size,
        )
    return {"panels": axes_list, "handles": handles, "labels": labels, "shared_x": shared}
