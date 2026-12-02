"""The hover path does its full work once per pixel, view and mode.

Motion events arrive at mouse-report rate, and a hover that ends in two draw_idle calls made every one of them
count. The throttle keys on canvas, rounded pixel, the view limits and the render mode: moving within one pixel
skips, but a zoom under a still cursor or a mode switch changes the key so the hover reflects the new content.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402

from visualization.event_handlers import pointer_events  # noqa: E402
from visualization.event_handlers.pointer_events import _hover_throttle_key  # noqa: E402


class _Event:
    """Display coordinates in x/y, as matplotlib motion events carry them."""

    def __init__(self, canvas, inaxes, x, y):
        self.canvas = canvas
        self.inaxes = inaxes
        self.x = x
        self.y = y
        self.xdata = 0.5
        self.ydata = 0.5


def test_the_same_pixel_and_view_is_throttled() -> None:
    figure, axes = plt.subplots()
    try:
        first = _hover_throttle_key(_Event(figure.canvas, axes, 100.4, 50.4))
        second = _hover_throttle_key(_Event(figure.canvas, axes, 100.45, 50.45))
        assert first is not None and first == second
    finally:
        plt.close(figure)


def test_a_view_change_invalidates_the_key() -> None:
    """A zoom through the wheel changes the data under an unmoved cursor."""
    figure, axes = plt.subplots()
    try:
        before = _hover_throttle_key(_Event(figure.canvas, axes, 0.5, 0.5))
        axes.set_xlim(0.0, 0.5)
        after = _hover_throttle_key(_Event(figure.canvas, axes, 0.5, 0.5))
        assert before != after
    finally:
        plt.close(figure)


def test_a_mode_change_invalidates_the_key() -> None:
    from core import state_gateway

    figure, axes = plt.subplots()
    try:
        state_gateway.set_render_mode("2D")
        before = _hover_throttle_key(_Event(figure.canvas, axes, 0.5, 0.5))
        state_gateway.set_render_mode("UMAP")
        after = _hover_throttle_key(_Event(figure.canvas, axes, 0.5, 0.5))
        assert before != after
    finally:
        state_gateway.set_render_mode("2D")
        plt.close(figure)


def test_an_event_outside_the_axes_is_never_throttled() -> None:
    figure, axes = plt.subplots()
    try:
        assert _hover_throttle_key(_Event(figure.canvas, None, 0.5, 0.5)) is None
        assert _hover_throttle_key(_Event(figure.canvas, axes, None, None)) is None
    finally:
        plt.close(figure)

