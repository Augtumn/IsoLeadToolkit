"""Reusable UI widget factories for panels and dialogs."""
from __future__ import annotations

from typing import Any

from PyQt5.QtCore import QTimer, Qt
from PyQt5.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QSizePolicy, QStyle, QToolButton, QWidget,
)
from core import translate


def labeled_checkbox(label_key: str, default: bool, callback,
                     parent=None) -> tuple[QWidget, QCheckBox]:
    """Create a labeled QCheckBox row. Returns (row_widget, checkbox)."""
    row = QWidget(parent)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    check = QCheckBox(translate(label_key))
    check.setProperty('translate_key', label_key)
    check.setChecked(default)
    if callback:
        check.stateChanged.connect(callback)
    layout.addWidget(check)
    return row, check


#: One bar per severity, in the palette the rest of the window already uses. Colors carry
#: the severity; no icons in the first version, so the bar stays translatable and small.

#: A notice long enough to read, short enough to get out of the way.
_NOTICE_TIMEOUT_MS = 6000
_BAR_STYLES: dict[str, tuple[str, str, str]] = {
    #            background      border          text
    "info":    ("#eff6ff", "#93c5fd", "#1e3a8a"),
    "success": ("#ecfdf5", "#6ee7b7", "#065f46"),
    "warning": ("#fef3c7", "#fcd34d", "#92400e"),
    "error":   ("#fee2e2", "#fca5a5", "#991b1b"),
}


class InlineMessageBar(QFrame):
    """A non-blocking notice docked at the top of its host: the KDE KMessageWidget pattern.

    A modal dialog makes the user click away from what they were doing to read a notice
    that usually needs no decision. The bar reads, is closable, and dismisses itself.
    """

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlineMessageBar")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 4, 6)
        self._label = QLabel(self)
        self._label.setWordWrap(True)
        layout.addWidget(self._label, 1)
        self._close = QToolButton(self)
        self._close.setIcon(self.style().standardIcon(QStyle.SP_TitleBarCloseButton))
        self._close.setAutoRaise(True)
        self._close.clicked.connect(self.dismiss)
        layout.addWidget(self._close)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)
        self.hide()

    def open_message(self, text: str, severity: str = "warning",
                     timeout_ms: int = _NOTICE_TIMEOUT_MS) -> None:
        """Show *text* in *severity* colors, dismissing itself after the timeout."""
        background, border, text_color = _BAR_STYLES.get(severity, _BAR_STYLES["warning"])
        self.setStyleSheet(
            f"QFrame#inlineMessageBar {{ background: {background};"
            f" border: 1px solid {border}; border-radius: 4px; }}\n"
            f"QFrame#inlineMessageBar QLabel {{ color: {text_color}; }}\n"
        )
        self._label.setText(text)
        self.show()
        if timeout_ms > 0:
            self._timer.start(timeout_ms)

    def dismiss(self) -> None:
        self._timer.stop()
        self.hide()


def install_message_bar(host: QWidget) -> InlineMessageBar | None:
    """Dock one hidden bar at the top of *host*'s layout, creating it once per host."""
    if host is None or not hasattr(host, "findChild"):
        # Tests drive mixins through stub hosts; a host that cannot hold children
        # cannot host the bar, and the caller falls back to the log.
        return None
    existing = host.findChild(InlineMessageBar)
    if existing is not None:
        return existing
    bar = InlineMessageBar(host)
    layout = host.layout()
    if layout is not None:
        layout.insertWidget(0, bar)
    else:
        # No layout to dock into: the bar stays hidden rather than floating unanchored,
        # and callers fall back to the status bar or the log.
        bar.setParent(None)
        return None
    return bar


def show_inline_message(host: QWidget, text: str, severity: str = "warning",
                        timeout_ms: int = _NOTICE_TIMEOUT_MS) -> bool:
    """Show a non-blocking notice in *host*'s bar. False when the host cannot host one."""
    bar = install_message_bar(host)
    if bar is None:
        return False
    bar.open_message(text, severity, timeout_ms)
    return True
