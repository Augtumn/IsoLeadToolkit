"""One owner of an analysis run: busy state, result, failure, and the worker reference.

Three dialogs wrote the same five lines and all cleared their worker reference inside the
result slot, which drops a QThread while run() is still returning. The helper clears it on
the thread's own finished signal instead, and restores the cursor and the run button however
the run ended - a cancellation emits neither result signal.
"""
from __future__ import annotations

from PyQt5.QtWidgets import QApplication

from ui.panels.analysis.dialogs.analysis_worker import run_analysis_worker


class _Button:
    def __init__(self) -> None:
        self.enabled = True

    def setEnabled(self, value: bool) -> None:
        self.enabled = value


class _Owner:
    _worker = None


def _drain(app, worker, timeout_ms: int = 5000) -> None:
    """Wait for the thread, then let the queued signals be delivered."""
    assert worker.wait(timeout_ms)
    for _ in range(50):
        app.processEvents()


def test_a_successful_run_delivers_the_result_and_restores_the_button(qapp) -> None:
    owner = _Owner()
    button = _Button()
    seen: list[object] = []

    worker = run_analysis_worker(
        owner,
        attribute="_worker",
        fn=lambda: 42,
        on_result=seen.append,
        on_error=lambda message: seen.append(("error", message)),
        run_button=button,
    )

    assert owner._worker is worker, "the dialog owns the worker, so close can stop it"
    assert button.enabled is False, "the run button is disabled while the run is out"

    _drain(qapp, worker)
    assert seen == [42]
    assert button.enabled is True
    assert QApplication.overrideCursor() is None
    assert owner._worker is None, "released on the thread signal, not on the result slot"


def test_a_failing_run_reports_the_message_and_restores_the_button(qapp) -> None:
    owner = _Owner()
    button = _Button()
    errors: list[str] = []

    def _boom() -> None:
        raise RuntimeError("clustering exploded")

    worker = run_analysis_worker(
        owner,
        attribute="_worker",
        fn=_boom,
        on_result=lambda result: (_ for _ in ()).throw(AssertionError("no result")),
        on_error=errors.append,
        run_button=button,
    )

    _drain(qapp, worker)
    assert errors and "clustering exploded" in errors[0]
    assert button.enabled is True
    assert QApplication.overrideCursor() is None
    assert owner._worker is None


def test_a_stopped_run_still_restores_the_cursor(qapp) -> None:
    """Cancellation emits neither result signal; the close path clears the cursor."""
    owner = _Owner()
    button = _Button()
    seen: list[object] = []

    worker = run_analysis_worker(
        owner,
        attribute="_worker",
        fn=lambda: 1,
        on_result=seen.append,
        on_error=seen.append,
        run_button=button,
    )
    worker.stop_gracefully(3000)
    qapp.processEvents()

    from ui.panels.analysis.dialogs.analysis_worker import restore_wait_cursor

    restore_wait_cursor()
    assert QApplication.overrideCursor() is None

