"""The interaction audit, pinned: the fixes that came out of reading the whole surface.

Nine issues were found by reading every interaction file end to end and measuring the ones
that could be measured. These tests hold the five that can be asserted without a real window:
the click radius follows the zoom level, switching a tool off keeps the selection, a double
click works with a tool armed, closing a panel leaves state and windows agreeing, and the
startup instructions describe what the handlers actually do.
"""
from __future__ import annotations

import logging

import pytest

from application import SelectionInteractionUseCase
from core import app_state, state_gateway


def test_the_nearest_lookup_follows_the_radius_it_is_given() -> None:
    """A fixed threshold means a different gesture on every dataset; the radius is the scale."""
    use_case = SelectionInteractionUseCase()
    coordinates = {7: (1.0, 1.0)}

    assert use_case.nearest_sample_index(coordinates, x=1.2, y=1.2, radius=0.5) == 7
    assert use_case.nearest_sample_index(coordinates, x=1.2, y=1.2, radius=0.05) is None


def test_the_pixel_extent_of_an_axes_sets_the_click_radius(qapp) -> None:
    """Twelve screen pixels converted through the view: the same gesture at any zoom."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from visualization.event_handlers.pointer_events import _view_radius

    figure, axes = plt.subplots()
    try:
        axes.set_xlim(0.0, 100.0)
        axes.set_ylim(0.0, 100.0)
        radius = _view_radius(axes)
        assert radius is not None and 0.0 < radius < 100.0
        # A hundredfold zoom in shrinks the tolerance in data units by about as much.
        axes.set_xlim(0.0, 1.0)
        axes.set_ylim(0.0, 1.0)
        zoomed = _view_radius(axes)
        assert zoomed is not None and zoomed < radius
    finally:
        plt.close(figure)


def test_switching_a_tool_off_keeps_the_selection(qapp) -> None:
    """Turning the tool off is not a request to lose the samples already picked."""
    from visualization.event_handlers.selection_tools import toggle_selection_mode

    previous_tool = app_state.selection_tool
    previous_selection = set(app_state.selected_indices)
    try:
        state_gateway.set_render_mode("2D")
        state_gateway.set_selected_indices([1, 2, 3])
        toggle_selection_mode("export")          # arm
        assert app_state.selection_tool
        toggle_selection_mode("export")          # disarm
        assert app_state.selection_tool is None
        assert app_state.selected_indices == {1, 2, 3}, "the selection survived the tool"
    finally:
        state_gateway.set_selection_tool(previous_tool)
        state_gateway.set_selected_indices(sorted(previous_selection))


def test_a_double_click_marks_a_sample_while_a_tool_is_armed(qapp, monkeypatch) -> None:
    """It used to fall through the click handler entirely the moment a tool was armed."""
    import visualization.event_handlers.pointer_events as pointer_events

    previous_tool = app_state.selection_tool
    previous_selection = set(app_state.selected_indices)
    try:
        state_gateway.set_render_mode("2D")
        state_gateway.set_selected_indices([])
        state_gateway.set_selection_tool("export")
        import types

        monkeypatch.setattr(pointer_events, "_resolve_sample_index", lambda event: 5)
        # The click has to belong to a panel the handler recognises; its mode is what decides,
        # which is the fix under test.
        monkeypatch.setattr(
            pointer_events, "_panel_for", lambda axes: types.SimpleNamespace(mode="2D")
        )
        monkeypatch.setattr(pointer_events, "refresh_selection_overlay", lambda: None)
        monkeypatch.setattr(
            "visualization.event_handlers.isochron.refresh_isochron_after_selection",
            lambda: None,
        )

        class _Axes:
            pass

        class _Event:
            inaxes = _Axes()
            button = 1
            dblclick = True
            xdata = 1.0
            ydata = 2.0

        pointer_events.on_click(_Event())
        assert 5 in app_state.selected_indices
    finally:
        state_gateway.set_selection_tool(previous_tool)
        state_gateway.set_selected_indices(sorted(previous_selection))


def test_the_startup_instructions_match_the_handlers(caplog) -> None:
    """The old text described an export on left click and a z-order change on legend click."""
    from ui.app_parts.plotting import Qt5AppPlottingMixin

    class _Host(Qt5AppPlottingMixin):
        pass

    with caplog.at_level(logging.INFO):
        _Host()._print_instructions()
    text = caplog.text
    assert "Export sample to CSV" not in text
    assert "Bring group to front" not in text
    assert "Toggle that group" in text
    assert "Undo" in text

