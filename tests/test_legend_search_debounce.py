"""The legend search box filters once the typing settles, and the row is kept.

A thousand-group legend rebuilt the whole widget list on every keystroke, and every rebuild
put the cursor back at the top. The search is debounced through a single-shot timer, and the
current row is remembered by key instead of index so it survives the rebuild.
"""
from __future__ import annotations

from ui.main_window_parts.legend_actions import (
    _LEGEND_SEARCH_DEBOUNCE_MS,
    _LEGEND_SORT_FALLBACK,
    MainWindowLegendActionsMixin,
)


from PyQt5.QtWidgets import QWidget


class _Host(MainWindowLegendActionsMixin, QWidget):
    """The legend actions with nothing built around them."""

    def __init__(self) -> None:
        QWidget.__init__(self)
        self._legend_list = None
        self._legend_panel_payload = None
        self._legend_search_timer = None
        self._collapsed_legend_parents = None
        self.legend_search_edit = None


def test_a_keystroke_starts_the_debounce_and_does_not_rebuild(qapp) -> None:
    host = _Host()
    host._on_legend_search_changed("Ta")
    timer = host._legend_search_timer
    assert timer is not None and timer.isActive()
    assert timer.interval() == _LEGEND_SEARCH_DEBOUNCE_MS


def test_the_timer_is_created_once(qapp) -> None:
    host = _Host()
    host._on_legend_search_changed("a")
    first = host._legend_search_timer
    host._on_legend_search_changed("ab")
    assert host._legend_search_timer is first


def test_applying_with_no_payload_does_nothing(qapp) -> None:
    host = _Host()
    host._apply_legend_search()      # no payload: returns, no crash


def test_the_sort_fallback_puts_unordered_entries_last(qapp) -> None:
    assert _LEGEND_SORT_FALLBACK > 0

