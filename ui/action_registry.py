"""One place where every user action is declared (the KDE KActionCollection shape).

The menus used to hand-assemble QAction after QAction across the mixins, and a shortcut
existed only where someone had thought to add one - which is why the undo mechanism sat in
the state layer with no way to reach it. A registry flips that: an action declares its
translated text, its handler, its shortcut and when it is enabled, and the menus are
assembled from the declarations. Adding a feature is registering it and naming it in a menu.
"""
from __future__ import annotations

from typing import Any, Callable

from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import QAction, QMenu

from core import translate


class ActionRegistry:
    """Declare actions once; build menus and shortcuts from the declarations."""

    def __init__(self, window: Any) -> None:
        self._window = window
        self._actions: dict[str, QAction] = {}
        self._text_keys: dict[str, str] = {}
        self._enabled_when: dict[str, Callable[[], bool]] = {}

    def register(
        self,
        action_id: str,
        text_key: str,
        handler: Callable,
        shortcut: str | None = None,
        checkable: bool = False,
        enabled_when: Callable[[], bool] | None = None,
        tooltip_key: str | None = None,
    ) -> QAction:
        """Declare an action. Re-registering an id returns the existing QAction."""
        existing = self._actions.get(action_id)
        if existing is not None:
            return existing
        action = QAction(translate(text_key), self._window)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.setCheckable(checkable)
        if tooltip_key:
            action.setToolTip(translate(tooltip_key))
        action.triggered.connect(handler)
        self._actions[action_id] = action
        self._text_keys[action_id] = text_key
        if enabled_when is not None:
            self._enabled_when[action_id] = enabled_when
        return action

    def get(self, action_id: str) -> QAction:
        return self._actions[action_id]

    def build_menu(self, menu: QMenu, entries: list[str]) -> None:
        """Add the named actions to *menu* in order; "-" entries become separators."""
        for entry in entries:
            if entry == "-":
                menu.addSeparator()
                continue
            action = self._actions.get(entry)
            if action is None:
                raise KeyError(f"menu references an unregistered action: {entry}")
            menu.addAction(action)

    def refresh_texts(self) -> None:
        """Re-read every translated text - the language switch calls this."""
        for action_id, action in self._actions.items():
            action.setText(translate(self._text_keys[action_id]))

    def update_enabled(self) -> None:
        """Re-evaluate every enabled_when predicate."""
        for action_id, action in self._actions.items():
            predicate = self._enabled_when.get(action_id)
            if predicate is not None:
                action.setEnabled(predicate())

    def ids(self) -> list[str]:
        return sorted(self._actions)
