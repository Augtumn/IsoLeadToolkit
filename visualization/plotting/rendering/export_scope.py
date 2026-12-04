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


def current_export_spec() -> Any:
    """The spec of the export being rendered, or None for a screen render."""
    return getattr(_state, "spec", None)


@contextmanager
def for_export(spec: Any = None):
    """Mark the enclosed render(s) as export renders, carrying *spec*.

    The spec is what the renderer reads instead of the application state: one export's parameters
    must not become the application's. Passing none keeps the older call sites working while the
    preview is migrated.
    """
    previous = getattr(_state, "spec", None)
    _state.depth = getattr(_state, "depth", 0) + 1
    if spec is not None:
        _state.spec = spec
    try:
        yield
    finally:
        _state.depth = max(0, getattr(_state, "depth", 1) - 1)
        _state.spec = previous if spec is not None else getattr(_state, "spec", None)
