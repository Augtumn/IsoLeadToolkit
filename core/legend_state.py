"""Legend display state."""
from __future__ import annotations

from typing import Any, Callable


DEFAULT_LEGEND_FRAME_ALPHA = 0.95


#: The docked legend sides. Only these two render the legend panel outside the plot.
OUTSIDE_LEGEND_LOCATIONS = frozenset({"outside_left", "outside_right"})

#: A sensible in-plot position the legend panel offers first. It is only ever applied when the
#: panel sets it: ``legend_position = None`` means "no in-plot legend" and is not overridden,
#: or the user could not switch the legend off from the panel.
DEFAULT_INLINE_LEGEND_POSITION = "upper left"


def is_outside_legend_location(location: Any) -> bool:
    """True for a docked legend side (``outside_left`` / ``outside_right``)."""
    return str(location or "").strip().lower() in OUTSIDE_LEGEND_LOCATIONS


def wants_docked_legend(location: Any) -> bool:
    """Whether the legend panel is shown docked beside the plot."""
    return is_outside_legend_location(location)


def inline_legend_location(position: Any) -> str | None:
    """The in-plot legend location, or None when no inline legend is wanted.

    ``legend_position`` may hold an ``outside_*`` value (themes do that to express
    "no inline legend"), so those are rejected here rather than at every call site.
    """
    if not position:
        return None
    # matplotlib's loc names are lowercase; a position persisted by an older build may be
    # 'Upper left', and passing that through raised every time the legend was drawn.
    text = str(position).strip().lower()
    if text.startswith("outside_"):
        return None
    return text


def wants_inline_legend(position: Any) -> bool:
    """Whether a legend is drawn inside the axes."""
    return inline_legend_location(position) is not None


class LegendState:
    """Groups all legend position, style, and panel state fields."""

    def __init__(self) -> None:
        # In-plot legend position
        # 'upper left', etc.; None means no explicit position, and inline display mode
        # then uses DEFAULT_INLINE_LEGEND_POSITION.
        self.legend_position: str | None = None
        self.legend_columns = 0  # 0 means auto
        self.legend_offset: tuple[float, float] = (0.0, 0.0)  # Nudge in axes fraction
        self.legend_nudge_step = 0.02

        # Outside legend panel
        self.legend_location = 'outside_left'  # 'outside_left' | 'outside_right'
        self.legend_display_mode = 'inline'  # 'inline' | 'window'

        # Legend frame styling
        self.legend_frame_on = True
        self.legend_frame_alpha = DEFAULT_LEGEND_FRAME_ALPHA
        self.legend_frame_facecolor = '#ffffff'
        self.legend_frame_edgecolor = '#cbd5f5'

        # Legend entry to artist mapping
        self.legend_to_scatter: dict[Any, Any] = {}

        # Runtime callback (not persisted)
        self.legend_update_callback: Callable[[], None] | None = None
        self.legend_last_title: Any | None = None
        self.legend_last_handles: Any | None = None
        self.legend_last_labels: Any | None = None
