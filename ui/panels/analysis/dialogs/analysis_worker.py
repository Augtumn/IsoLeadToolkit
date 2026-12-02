"""Generic background analysis worker (QThread) for heavy dialog computations.

Keeps the GUI responsive while plugins train models or run clustering:
the computation runs on a worker thread and the result (or the failure
message) is delivered back on the main thread via queued signals.

Usage::

    worker = AnalysisWorker(fn, *args, **kwargs)
    worker.finished_signal.connect(on_result)   # main thread
    worker.failed.connect(on_failed)            # main thread
    worker.start()

Owners must cancel+wait in their closeEvent so a running thread is never
destroyed while running.
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from PyQt5.QtCore import pyqtSignal

from visualization.embedding_worker import CancellableWorker

logger = logging.getLogger(__name__)


class AnalysisWorker(CancellableWorker):
    """Run *fn(*args, **kwargs)* on a worker thread.

    The fn-based shape keeps its two-signal surface - every analysis dialog connects
    exactly these - and inherits the cancellation primitive and the stop rule.
    """

    finished_signal = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(
        self,
        fn: Callable[..., Any],
        *args: Any,
        parent: Any = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(0, parent)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            if self._cancel_requested:
                return
            result = self._fn(*self._args, **self._kwargs)
            if not self._cancel_requested:
                self.finished_signal.emit(result)
        except Exception as exc:
            logger.exception("Analysis worker failed: %s", exc)
            if not self._cancel_requested:
                self.failed.emit(str(exc))


def stop_analysis_worker(worker: Any, wait_ms: int = 5000) -> None:
    """Cancel, wait for, and dispose of an analysis worker (dialog close).

    When the worker does not stop within *wait_ms* it is left alive instead
    of being destroyed mid-run — destroying a running QThread crashes with
    "QThread: Destroyed while thread is still running".
    """
    if worker is None:
        return
    try:
        # One implementation of the discipline lives on the worker base; every owner
        # (dialogs, the embedding orchestrator) shares it instead of re-typing it.
        worker.stop_gracefully(wait_ms)
    except Exception as exc:
        logger.warning("Failed to stop analysis worker: %s", exc)


def restore_wait_cursor() -> None:
    """Put the cursor back after a run, whatever way the dialog ended.

    A dialog sets the wait cursor when it starts a worker and clears it when the result arrives. Closing the dialog
    during a run stops the worker, so that result never arrives, and the whole application kept showing the busy
    cursor - which looks exactly like a freeze. Draining the stack covers a run started while another override was
    already on, and doing nothing when the stack is empty is what makes it safe to call on every close.
    """
    from PyQt5.QtWidgets import QApplication

    while QApplication.overrideCursor() is not None:
        QApplication.restoreOverrideCursor()
