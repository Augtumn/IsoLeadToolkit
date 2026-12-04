"""A concurrent save must not lose the temp file, and a read-only target must recover.'

The owner's log showed PermissionError on params.json.tmp every thirty seconds: the temp name
was fixed, so the autosave thread and an explicit save opened the same path and Windows
refused the second one. Two smaller cases follow from the same code: a stale or read-only
target, and a failed write leaving litter behind.'
"""
from __future__ import annotations

import json
import os
import threading

import pytest

from core.persistence.atomic import atomic_write_json


def test_two_threads_can_write_the_same_target(tmp_path) -> None:
    """The temp name is per writer, so neither loses it to the other."""
    target = tmp_path / "params.json"
    errors: list[Exception] = []

    def _write(value: int) -> None:
        try:
            for _ in range(20):
                atomic_write_json(target, {"value": value})
        except Exception as err:  # noqa: BLE001 - captured for the assertion
            errors.append(err)

    threads = [threading.Thread(target=_write, args=(index,)) for index in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)

    assert errors == [], f"no writer failed, got {errors}"
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert set(payload) == {"value"}, "the file is one complete payload, not a mixture"


def test_no_temp_file_is_left_behind(tmp_path) -> None:
    target = tmp_path / "params.json"
    atomic_write_json(target, {"a": 1})

    leftovers = [name for name in os.listdir(tmp_path) if ".tmp" in name]
    assert leftovers == [], f"the temp file is renamed away, got {leftovers}"


@pytest.mark.skipif(os.name != "nt", reason="the read-only attribute is a Windows one")
def test_a_read_only_target_is_written_anyway(tmp_path) -> None:
    target = tmp_path / "params.json"
    atomic_write_json(target, {"a": 1})
    os.chmod(target, 0o444)
    try:
        atomic_write_json(target, {"a": 2})
        assert json.loads(target.read_text(encoding="utf-8")) == {"a": 2}
    finally:
        os.chmod(target, 0o666)



def test_every_retry_uses_a_new_temp_name(monkeypatch, tmp_path) -> None:
    """A fixed name per thread made all five retries fail identically - the second report."""
    from core.persistence import atomic

    names: list[str] = []
    real_open = open

    def _open(candidate, mode="r", *args, **kwargs):
        names.append(str(candidate))
        if ".tmp" in str(candidate):
            raise PermissionError(13, "denied", str(candidate))
        return real_open(candidate, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", _open)
    atomic._unwritable_reported.clear()
    atomic._probe_results.clear()
    atomic._fallback_choice.clear()
    target = tmp_path / "params.json"

    atomic.atomic_write_json(target, {"a": 1})

    attempted = [name for name in names if ".tmp" in name]
    assert len(attempted) == atomic._WRITE_ATTEMPTS
    assert len(set(attempted)) == len(attempted), f"each attempt is a fresh name: {attempted}"
    assert target.exists() is False, "the state directory refused it"


def test_an_unwritable_directory_keeps_the_payload_elsewhere(monkeypatch, tmp_path, caplog) -> None:
    """Losing the session silently is worse than writing it somewhere and saying so."""
    from core.persistence import atomic

    real_open = open

    def _open(candidate, mode="r", *args, **kwargs):
        if ".tmp" in str(candidate):
            raise PermissionError(13, "denied", str(candidate))
        return real_open(candidate, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", _open)
    # The chain of candidate folders, reduced to the one this test allows.
    monkeypatch.setattr(
        atomic, "_fallback_candidates", lambda path: [tmp_path / "fallback.json"]
    )
    monkeypatch.setattr(atomic, "_writable", lambda target: True)
    atomic._unwritable_reported.clear()
    atomic._probe_results.clear()
    atomic._fallback_choice.clear()

    atomic.atomic_write_json(tmp_path / "params.json", {"a": 2})

    assert json.loads((tmp_path / "fallback.json").read_text(encoding="utf-8")) == {"a": 2}
    assert "refuses writes" in caplog.text

    # The directory is not probed a second time: that is what made the log unreadable.
    caplog.clear()
    atomic.atomic_write_json(tmp_path / "params.json", {"a": 3})
    assert "Not a writable destination" not in caplog.text
    assert "refuses writes" not in caplog.text
