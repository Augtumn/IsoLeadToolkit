"""The cancellable worker base: one discipline, one template, both workers.

Before the base, the cancel primitive, the token plumbing and the never-destroy-a-running-thread rule existed in
three hand-copied forms (the embedding worker, the analysis worker, and the orchestrator's retired sweep). The base
carries the five-signal token surface and the template method; the fn-based analysis worker keeps its own
two-signal surface and inherits the discipline.
"""
from __future__ import annotations

import pytest

from visualization.embedding_worker import CancellableWorker


class _Probe(CancellableWorker):
    """A job whose events and result are scripted per test."""

    def __init__(self, events=(), result=None) -> None:
        super().__init__(task_token=7)
        self._events = list(events)
        self._result = result
        self.seen: list[tuple] = []

    def _execute(self):
        for signal, args in self._events:
            getattr(self, signal).emit(*args)
        return self._result

    def _failure_reason(self) -> str:
        return "scripted failure"


def _record(probe) -> None:
    probe.started_signal.connect(lambda t: probe.seen.append(("started", t)))
    probe.finished_signal.connect(lambda t, payload: probe.seen.append(("finished", t, payload)))
    probe.failed.connect(lambda t, msg: probe.seen.append(("failed", t, msg)))
    probe.cancelled.connect(lambda t: probe.seen.append(("cancelled", t)))
    probe.progress.connect(lambda t, p, s: probe.seen.append(("progress", p, s)))


def test_a_result_runs_the_full_template(qapp) -> None:
    probe = _Probe(events=[("progress", (7, 10, "stage"))], result={"embedding": [1]})
    _record(probe)
    probe.run()
    kinds = [entry[0] for entry in probe.seen]
    assert kinds == ["started", "progress", "progress", "finished"]
    assert probe.seen[-1] == ("finished", 7, {"embedding": [1]})


def test_a_raising_job_reports_failure(qapp) -> None:
    probe = _Probe([])
    probe._execute = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    _record(probe)
    probe.run()
    assert probe.seen[-1] == ("failed", 7, "boom")


def test_a_none_result_reports_the_failure_reason(qapp) -> None:
    probe = _Probe([])
    probe._execute = lambda: None
    _record(probe)
    probe.run()
    assert probe.seen[-1] == ("failed", 7, "scripted failure")


def test_cancellation_before_the_run_reports_cancelled(qapp) -> None:
    probe = _Probe([("progress", (10, "stage"))])
    probe.request_cancel()
    _record(probe)
    probe.run()
    assert [entry[0] for entry in probe.seen] == ["started", "cancelled"]


def test_the_analysis_worker_keeps_its_two_signal_surface(qapp) -> None:
    """Its dialogs connect exactly finished_signal and failed; they must not change."""
    from ui.panels.analysis.dialogs.analysis_worker import AnalysisWorker

    worker = AnalysisWorker(lambda: {"ok": True})
    seen = []
    worker.finished_signal.connect(lambda payload: seen.append(payload))
    worker.run()
    assert seen == [{"ok": True}]


def test_stop_gracefully_leaves_a_stuck_job_alive(qapp) -> None:
    """A job that will not stop is never destroyed mid-run - that aborts Qt."""
    from unittest.mock import patch

    probe = _Probe([])
    probe._execute = lambda: None
    with patch.object(probe, "wait", return_value=False), patch.object(probe, "isRunning", return_value=True), patch.object(probe, "deleteLater") as deleteLater:
        assert probe.stop_gracefully(10) is False
        deleteLater.assert_not_called()

