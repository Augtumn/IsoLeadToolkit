"""Whether the current render is for a file rather than for the screen.

The in-plot legend belongs to the exported figure. On screen the legend panel is the legend:
it is interactive (tick a group, drag a row), it scrolls, and it costs no plot area - while a
matplotlib legend inside the axes is none of those and eats the space the analysis needs. The
two were driven by one field, so setting a position for a paper also drew it on screen.

Export code marks its render with this scope; everything else is a screen render.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager

_state = threading.local()


def in_export_render() -> bool:
    """True while a render is being prepared for a file."""
    return bool(getattr(_state, "depth", 0))


@contextmanager
def for_export():
    """Mark the enclosed render(s) as export renders."""
    _state.depth = getattr(_state, "depth", 0) + 1
    try:
        yield
    finally:
        _state.depth = max(0, getattr(_state, "depth", 1) - 1)
