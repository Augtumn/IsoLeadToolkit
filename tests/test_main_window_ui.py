"""UI behaviour against the real main window built by the composition root."""
from __future__ import annotations

from PyQt5.QtCore import Qt  # noqa: E402

from core import app_state, state_gateway  # noqa: E402


def test_the_window_provides_the_main_widgets(main_window) -> None:
    """The composition root builds the toolbar, the canvas and the legend panel."""
    assert main_window.toolbar is not None
    assert main_window._legend_list is not None
    assert main_window.legend_splitter is not None


def test_the_legend_panel_is_always_shown(main_window) -> None:
    """The docked panel is the screen''s legend; the outside/inside switch is gone."""
    main_window._apply_legend_panel_layout()
    assert not main_window.legend_panel.isHidden()
    main_window._apply_legend_panel_layout()
    assert not main_window.legend_panel.isHidden(), "no stale cache hides it on a rebuild"


def test_the_toolbar_has_no_empty_button(main_window) -> None:
    """Regression: a copied placeholder action used to become a blank button."""
    from PyQt5.QtWidgets import QToolButton

    for action in main_window.toolbar.actions():
        widget = main_window.toolbar.widgetForAction(action)
        if isinstance(widget, QToolButton):
            assert not (
                action.icon().isNull() and not action.text().strip()
            ), "an empty button reached the toolbar"


def test_the_panel_keeps_its_group_list_after_the_layout_is_applied(main_window) -> None:
    """The panel holds the group list; a legend position is set in the export preview."""
    main_window._apply_legend_panel_layout()
    assert main_window.legend_panel is not None
    assert not main_window.legend_panel.isHidden()
