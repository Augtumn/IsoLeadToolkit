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
    draw: Callable[[Any, str], None],
    enter_axes: Callable[[Any], None],
    set_panels: Callable[[Sequence[str]], None] | None = None,
    spec: ExportSpec | None = None,
    columns: Sequence[str] = (),
    share_legend: bool = True,
) -> dict[str, Any]:
    """Draw *modes* side by side; return the panels, the legend entries and the shared range.

    *enter_axes(axes)* points the caller''s mirror at a panel; *set_panels(modes)*, when given,
    tells the render loop that several panels are in play so it reuses a prepared axes instead
    of clearing the figure.
    """
    from .multi_panel_figure import (
        build_panels,
        caption_panel,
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
    for index, (axes, mode) in enumerate(zip(axes_list, modes)):
        enter_axes(axes)
        with for_export(spec if spec is not None else ExportSpec()):
            draw(axes, mode)
        caption_panel(axes, index)

    shared = None
    if len(modes) >= 2 and panels_share_x(
        modes[0], modes[1], columns_a=tuple(columns), columns_b=tuple(columns)
    ):
        shared = share_x_range(axes_list)

    handles, labels = merge_legends(axes_list) if share_legend else ([], [])
    if share_legend and handles:
        legend_spec = getattr(spec, "legend", None)
        place_shared_legend(
            figure, handles, labels, columns=int(getattr(legend_spec, "columns", 0) or 0)
        )
    return {"panels": axes_list, "handles": handles, "labels": labels, "shared_x": shared}
