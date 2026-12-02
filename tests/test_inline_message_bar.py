"""The inline message bar: notices that do not steal the user away.

The KDE KMessageWidget pattern for a Widgets application: about two hundred modal
QMessageBox calls had made the modal the default error channel, and a notice that needs no
decision does not deserve one. The bar docks at the top of its host window, reads, is
closable, and dismisses itself. Code below the ui layer reaches it through the notify
callback the main window wires, and falls back to the log when headless.
"""
from __future__ import annotations

from PyQt5.QtWidgets import QVBoxLayout, QWidget

from core import app_state
from ui.widgets import InlineMessageBar, install_message_bar, show_inline_message


class _Host(QWidget):
    def __init__(self) -> None:
        super().__init__()
        QVBoxLayout(self)


def test_the_bar_opens_with_text(qapp) -> None:
    bar = InlineMessageBar()
    bar.open_message("boom", "error")
    assert not bar.isHidden()
    assert bar._label.text() == "boom"


def test_the_timeout_dismisses_the_bar(qapp) -> None:
    bar = InlineMessageBar()
    bar.open_message("boom", "warning", timeout_ms=10)
    bar._timer.timeout.emit()
    assert bar.isHidden()


def test_a_second_message_replaces_the_text(qapp) -> None:
    bar = InlineMessageBar()
    bar.open_message("first")
    bar.open_message("second", "info")
    assert bar._label.text() == "second"


def test_install_reuses_one_bar_per_host(qapp) -> None:
    host = _Host()
    first = install_message_bar(host)
    second = install_message_bar(host)
    assert first is second
    assert len(host.findChildren(InlineMessageBar)) == 1


def test_show_reports_a_hostless_failure(qapp) -> None:
    assert show_inline_message(None, "boom") is False


def test_the_embedding_failure_reaches_the_notify_callback(qapp, caplog) -> None:
    """The old modal is gone: the window bar carries the failure, headless sessions log it."""
    import logging

    from visualization.events import _on_embedding_task_failed

    captured = {}
    app_state.notify_callback = lambda text, severity="warning", timeout_ms=6000: (
        captured.setdefault("message", (text, severity))
    )
    try:
        _on_embedding_task_failed(int(app_state.embedding_task_token), "boom")
        assert "boom" in captured["message"][0]
        assert captured["message"][1] == "error"
    finally:
        app_state.notify_callback = None

    with caplog.at_level(logging.WARNING, logger="visualization.events"):
        _on_embedding_task_failed(int(app_state.embedding_task_token), "headless boom")
    assert any("headless boom" in record.message for record in caplog.records)
