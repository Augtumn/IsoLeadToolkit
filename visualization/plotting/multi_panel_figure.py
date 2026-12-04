"""Figure-side work for a side-by-side panel figure: axes, captions, one legend.

Nothing here reads or writes application state, and nothing here knows what a render mode is.
It takes axes, captions them, merges their legends and places one at the bottom - so the caller
that does own the application''s single-figure mirror can stay in the application layer where
that orchestration belongs.
"""
from __future__ import annotations

import logging
from typing import Any, Iterable, Sequence

logger = logging.getLogger(__name__)

#: Panel captions, in order.
PANEL_LETTERS = ("a", "b", "c", "d")

#: Height of the strip the shared legend occupies, as a figure fraction.
SHARED_LEGEND_STRIP = 0.14


#: Geometry of a two-panel figure: each panel gets exactly the box a single figure gives its axes,
#: and the shared legend lives in the bottom margin the single figure already has (0.469 in of
#: 2.41 - room for it), so the figure''s height does not change.
#:
#: Measured from the single figure: axes x0=0.148 y0=0.195 w=0.840 h=0.788 of a 3.35x2.41 in
#: canvas. Halving the width per panel and doubling the canvas: left 0.074, each axes 0.350 wide,
#: and wspace 0.606 for the gap that panel b''s y label needs.
_PANEL_LEFT = 0.074
_PANEL_RIGHT = 0.986
_PANEL_TOP = 0.995
_PANEL_BOTTOM = 0.255
_PANEL_WSPACE = 0.606


#: Roughly how much horizontal room one legend entry needs, in inches, at 8 pt.
#: Used to decide how many columns fit; being generous is safer than overflowing, because an
#: overflowing legend widens a tight-bbox export into a legend with a plot beside it.
_ENTRY_INCHES = 0.95


def legend_capacity(available_inches: float, font_size: float = 8.0, max_rows: int = 2) -> int:
    """How many entries fit in *available_inches*, as *max_rows* rows of as many columns."""
    if available_inches <= 0:
        return 1
    per_entry = _ENTRY_INCHES * max(0.7, float(font_size) / 8.0)
    columns = max(1, int(available_inches / per_entry))
    return max(1, columns * max(1, max_rows))


def build_panels(figure: Any, count: int) -> list[Any]:
    """Add *count* side-by-side axes to *figure* and return them in order."""
    if figure is None or count <= 0:
        return []
    axes = [figure.add_subplot(1, count, index + 1) for index in range(count)]
    try:
        figure.subplots_adjust(
            left=_PANEL_LEFT,
            right=_PANEL_RIGHT,
            top=_PANEL_TOP,
            bottom=_PANEL_BOTTOM,
            wspace=_PANEL_WSPACE,
        )
    except Exception as err:
        logger.warning("Could not set the panel geometry: %s", err)
    return axes


def caption_panel(axes: Any, index: int) -> None:
    """Letter the panel a, b, c ... in its top-left corner."""
    if axes is None or not (0 <= index < len(PANEL_LETTERS)):
        return
    try:
        axes.set_title("")
        axes.annotate(
            PANEL_LETTERS[index],
            xy=(0.015, 0.985),
            xycoords="axes fraction",
            ha="left",
            va="top",
            fontsize=16,
            fontweight="bold",
        )
    except Exception as err:
        logger.warning("Could not caption panel %s: %s", index, err)


def share_x_range(axes_list: Sequence[Any]) -> tuple[float, float] | None:
    """Give every axes the union of their x ranges; return it, or None when there is no pair."""
    if not axes_list or len(axes_list) < 2:
        return None
    try:
        low = min(axes.get_xlim()[0] for axes in axes_list)
        high = max(axes.get_xlim()[1] for axes in axes_list)
        for axes in axes_list:
            axes.set_xlim(low, high)
        return (low, high)
    except Exception as err:
        logger.warning("Could not share the x range across panels: %s", err)
        return None


def merge_legends(axes_list: Iterable[Any]) -> tuple[list[Any], list[str]]:
    """Collect every panel''s legend entries into one list, by label, and remove the per-panel ones.

    A group drawn in both panels appears once - the legend is shared, not repeated.
    """
    handles: list[Any] = []
    labels: list[str] = []
    seen: set[str] = set()
    for axes in axes_list:
        legend = None
        try:
            legend = axes.get_legend()
        except Exception as err:
            logger.warning("Could not read a panel legend: %s", err)
        if legend is None:
            continue
        try:
            source = getattr(legend, "legend_handles", None)
            if source is None:
                source = getattr(legend, "legendHandles", [])
            entries = list(source)
            texts = [text.get_text() for text in legend.get_texts()]
        except Exception as err:
            logger.warning("Could not read the panel legend entries: %s", err)
            entries, texts = [], []
        for handle, label in zip(entries, texts):
            if label in seen:
                continue
            seen.add(label)
            handles.append(handle)
            labels.append(label)
        legend.remove()
    return handles, labels


def place_shared_legend(
    figure: Any,
    handles: Sequence[Any],
    labels: Sequence[str],
    *,
    columns: int = 0,
    strip: float = SHARED_LEGEND_STRIP,
) -> bool:
    """Put one legend under the panels, in a strip the layout engine reserves for it."""
    if figure is None or not handles:
        return False
    # The shared legend may be as wide as the figure and no wider. Ten entries in two rows of five
    # fit a double-column canvas; beyond that the stripe grows taller than the panels.
    capacity = 10
    if len(labels) > capacity:
        logger.warning(
            "The shared legend has %d entries; showing the first %d. Merge groups into parents or "
            "trim the selection for a figure legend.",
            len(labels),
            capacity,
        )
        handles = list(handles)[:capacity]
        labels = list(labels)[:capacity]
    try:
        width_inches = float(figure.get_size_inches()[0])
    except Exception as err:
        logger.warning("Could not read the figure width for the legend: %s", err)
        width_inches = 6.0
    if columns:
        count = max(1, min(int(columns), len(labels)))
    else:
        count = max(1, min(int(legend_capacity(width_inches, max_rows=1)), len(labels)))
    # A figure built with explicit geometry has no layout engine and must not be given one: the
    # engine reflows the panels and undoes the margins that make each panel a single figure.
    engine = None
    try:
        engine = figure.get_layout_engine()
    except Exception as err:
        logger.warning("Could not inspect the layout engine: %s", err)
    if engine is not None and not type(engine).__name__.startswith("PlaceHolder"):
        try:
            if hasattr(engine, "set"):
                engine.set(rect=(0.0, strip, 1.0, 1.0 - strip))
        except Exception as err:
            logger.warning("Could not reserve room for the shared legend: %s", err)
    figure.legend(
        handles,
        labels,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.005),
        ncol=count,
        frameon=False,
        borderaxespad=0.0,
        handletextpad=0.6,
        columnspacing=1.4,
    )
    return True
