"""A failed dispatch must genuinely roll back a selection change.

dispatch() promises one action = one transaction: its rollback keeps a shallow copy of the snapshot. The selection
branches used to mutate the selected_indices set in place, so the copy held the very same object and a failure after
the mutation could not be undone - the store reported a rollback while the added indices stayed. Rebinding a fresh set
is what makes the promise hold.
"""
from __future__ import annotations

import pytest

from core import app_state


def arm_breaking_sync(monkeypatch):
    """Make the next sync raise once, as a real failure in the write-back would."""
    store = app_state.state_store
    original = store._sync_state
    state = {"called": False}

    def broken():
        if not state["called"]:
            state["called"] = True
            raise RuntimeError("boom")
        return original()

    monkeypatch.setattr(store, "_sync_state", broken)
    return store


def test_a_failed_add_rolls_back_the_indices(monkeypatch) -> None:
    store = app_state.state_store
    before = set(store.snapshot()["selected_indices"])
    arm_breaking_sync(monkeypatch)
    with pytest.raises(RuntimeError):
        store.dispatch({"type": "ADD_SELECTED_INDICES", "indices": [999999]})
    assert store._snapshot["selected_indices"] == before
    assert 999999 not in store._snapshot["selected_indices"]


def test_a_failed_remove_rolls_back_the_indices(monkeypatch) -> None:
    store = app_state.state_store
    store.dispatch({"type": "SET_SELECTED_INDICES", "indices": [7]})
    arm_breaking_sync(monkeypatch)
    with pytest.raises(RuntimeError):
        store.dispatch({"type": "REMOVE_SELECTED_INDICES", "indices": [7]})
    assert 7 in store._snapshot["selected_indices"]


def test_a_failed_clear_rolls_back_the_indices(monkeypatch) -> None:
    store = app_state.state_store
    store.dispatch({"type": "SET_SELECTED_INDICES", "indices": [7]})
    arm_breaking_sync(monkeypatch)
    with pytest.raises(RuntimeError):
        store.dispatch({"type": "CLEAR_SELECTION"})
    assert 7 in store._snapshot["selected_indices"]
    # SET_SELECTED_INDICES does not touch the mode; the rolled-back CLEAR must not either.
    assert store._snapshot["selection_mode"] is False

