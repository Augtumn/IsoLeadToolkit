"""A hand-edited session file cannot put raw junk into the snapshot.

The restore boundary now coerces every registry field through its own restore or normalize
coercer. Two outcomes, both intentional: a null that the field's coercer tolerates lands as
the canonical default (plot_panel_legends used to let the raw None through and surface it
later, far from its cause); a null or junk the coercer refuses rejects the file outright,
which is the same observable outcome the sync failure and rollback used to produce, only
earlier and with the cause named.
"""
from __future__ import annotations

import pytest

from core import app_state


@pytest.mark.parametrize("field", ["group_cols", "data_cols", "selected_2d_cols"])
def test_a_null_the_coercer_refuses_rejects_the_file(field: str) -> None:
    store = app_state.state_store
    before = store.snapshot()[field]
    assert store.restore_snapshot({field: None}) is False
    assert store.snapshot()[field] == before
    assert getattr(app_state, field) == before


def test_a_null_the_coercer_tolerates_lands_on_the_canonical_default() -> None:
    """plot_panel_legends accepted a raw None before the boundary coercion existed."""
    store = app_state.state_store
    assert store.restore_snapshot({"plot_panel_legends": None}) is True
    assert store.snapshot()["plot_panel_legends"] == {}
    assert getattr(app_state, "plot_panel_legends") == {}


def test_an_unfixable_value_refuses_the_file() -> None:
    store = app_state.state_store
    before = store.snapshot()["plot_marker_size"]
    assert store.restore_snapshot({"plot_marker_size": "not a number"}) is False
    assert store.snapshot()["plot_marker_size"] == before
