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

