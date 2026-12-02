"""A result payload handed out must not alias the record held by the store.

sync_state_store_to_app and snapshot() used to hand the selected-isochron data and the ML result objects out as the
very object the store keeps: an in-place edit through app_state silently changed that record and evaded the
direct-mutation guard, which compares the very object it is being asked about. The store copies the top container
now, as it already did for the other synced containers.
"""
from __future__ import annotations

from core import app_state


def test_the_projection_copies_the_payload() -> None:
    store = app_state.state_store
    store.dispatch({"type": "SET_SELECTED_ISOCHRON_DATA", "data": {"mode": "x"}})
    projected = store.snapshot()["selected_isochron_data"]
    projected["mode"] = "mutated"
    assert store._snapshot["selected_isochron_data"]["mode"] == "x"


def test_app_state_cannot_mutate_the_store_through_the_payload() -> None:
    store = app_state.state_store
    store.dispatch({"type": "SET_SELECTED_ISOCHRON_DATA", "data": {"mode": "x"}})
    app_state.overlay.selected_isochron_data["mode"] = "mutated"
    assert store._snapshot["selected_isochron_data"]["mode"] == "x"


def test_the_ml_result_is_copied_on_sync() -> None:
    store = app_state.state_store
    store.dispatch({"type": "SET_ML_LAST_RESULT", "result": {"score": 1}})
    app_state.ml_last_result["score"] = 99
    assert store._snapshot["ml_last_result"] == {"score": 1}


def test_a_none_payload_stays_none() -> None:
    store = app_state.state_store
    store.dispatch({"type": "SET_SELECTED_ISOCHRON_DATA", "data": None})
    assert store.snapshot()["selected_isochron_data"] is None


def test_a_non_container_payload_passes_through() -> None:
    store = app_state.state_store
    store.dispatch({"type": "SET_ML_LAST_MODEL_META", "meta": "v2"})
    assert store.snapshot()["ml_last_model_meta"] == "v2"

