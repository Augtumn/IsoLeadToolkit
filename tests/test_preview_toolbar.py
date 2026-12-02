"""The preview dialog has a pure seam, and the panel inventory knows its gaps.

The per-panel inventory found the export preview dialog the one behavior module with real logic and no test reference.
ItsQt-heavy refresh stays uncovered for now - recorded, not hidden. This file covers what is testable without a
window: the subplot tool is hidden from the preview toolbar because the layout engine ignores it.
"""
from __future__ import annotations

import pytest

from PyQt5.QtWidgets import QAction, QToolBar

from ui.panels.export.preview_dialog import _hide_inert_subplot_action


def test_the_configure_subplots_action_is_hidden_and_disabled(qapp) -> None:
    toolbar = QToolBar()
    inert = QAction("Configure Sub&plots", toolbar)
    live = QAction("Save", toolbar)
    toolbar.addAction(live)
    toolbar.addAction(inert)

    _hide_inert_subplot_action(toolbar)

    assert inert.isVisible() is False
    assert inert.isEnabled() is False
    assert live.isVisible() is True


def test_a_toolbar_without_actions_is_tolerated(qapp) -> None:
    """The guard may run before the toolbar has been populated."""
    class _Stub:
        def actions(self):
            raise RuntimeError("not ready")

    _hide_inert_subplot_action(_Stub())  # returns silently

