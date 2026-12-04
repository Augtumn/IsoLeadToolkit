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


def build_panels(figure: Any, count: int) -> list[Any]:
    """Add *count* side-by-side axes to *figure* and return them in order."""
    if figure is None or count <= 0:
        return []
    return [figure.add_subplot(1, count, index + 1) for index in range(count)]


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
    count = max(1, min(int(columns) if columns else len(labels), 8))
    try:
        from .style import configure_constrained_layout

        configure_constrained_layout(figure)
    except Exception as err:
        logger.warning("Could not restore the constrained layout: %s", err)
    reserved = False
    try:
        engine = figure.get_layout_engine()
        if (
            engine is not None
            and hasattr(engine, "set")
            and not type(engine).__name__.startswith("PlaceHolder")
        ):
            engine.set(rect=(0.0, strip, 1.0, 1.0 - strip))
            reserved = True
    except Exception as err:
        logger.warning("Could not reserve room for the shared legend: %s", err)
    if not reserved:
        try:
            figure.subplots_adjust(bottom=strip + 0.02)
        except Exception as err:
            logger.warning("Could not leave room for the shared legend: %s", err)
    figure.legend(handles, labels, loc="lower center", bbox_to_anchor=(0.5, 0.0),
                  ncol=count, frameon=False)
    return True
