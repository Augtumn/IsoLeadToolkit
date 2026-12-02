"""Undo history for the state layer.

The KDE principle: a destructive action is taken back, not lamented. The store records (action, before, after)
triples for the snapshot-diffable actions - the selection set and the single-field setters - and undo applies the
before values through the state layer so the derived fields recompute; redo reapplies the after values. Actions
with side effects beyond one field (render mode, the data frame, the embedding result) stay out of the history.
"""
from __future__ import annotations

import pytest

from core import app_state, state_gateway
from core.state._dispatch_handlers import UNDOABLE_TYPES


@pytest.fixture()
def clean_selection():
    app_state.state_store.dispatch({"type": "SET_SELECTED_INDICES", "indices": []})
    yield
    app_state.state_store.dispatch({"type": "SET_SELECTED_INDICES", "indices": []})


def test_a_selection_add_is_taken_back_and_redone(clean_selection) -> None:
    state_gateway.add_selected_indices([7])
    assert 7 in app_state.selected_indices
    assert state_gateway.undo() is True
    assert 7 not in app_state.selected_indices
    assert state_gateway.redo() is True
    assert 7 in app_state.selected_indices


def test_a_cleared_selection_comes_back_whole(clean_selection) -> None:
    state_gateway.add_selected_indices([3, 4])
    state_gateway.clear_selection()
    assert app_state.selected_indices == set()
    assert state_gateway.undo() is True
    assert app_state.selected_indices == {3, 4}


def test_a_style_change_is_taken_back() -> None:
    original = bool(app_state.plot_style_grid)
    state_gateway.set_plot_style_grid(not original)
    assert app_state.plot_style_grid is not original
    assert state_gateway.undo() is True
    assert app_state.plot_style_grid is original


def test_derived_ages_recompute_on_undo() -> None:
    """The ages follow the controls they come from, never a restored stale copy."""
    store = app_state.state_store
    original_min = store.snapshot()["paleoisochron_min_age"]
    original_ages = store.snapshot()["paleoisochron_ages"]
    state_gateway.set_paleoisochron_min_age(original_min + 500)
    changed = store.snapshot()["paleoisochron_ages"]
    assert changed != original_ages
    assert state_gateway.undo() is True
    assert store.snapshot()["paleoisochron_ages"] == original_ages


def test_cross_writing_actions_stay_out_of_the_history() -> None:
    """Render mode restarts an async computation; an undo must not restart one either."""
    store = app_state.state_store
    before_count = len(store._undo_stack)
    state_gateway.set_render_mode("2D") if app_state.render_mode != "2D" else state_gateway.set_render_mode("UMAP")
    assert len(store._undo_stack) == before_count


def test_nothing_to_undo_reports_false() -> None:
    store = app_state.state_store
    store._undo_stack.clear()
    store._redo_stack.clear()
    assert state_gateway.undo() is False
    assert state_gateway.redo() is False


def test_the_undoable_set_excludes_the_runtime_objects() -> None:
    """The eleven matplotlib-carrying fields cannot be snapshotted, so they are not undoable.

    The raw table may still carry setters for them - the render pipeline legitimately writes
    those fields - but the history set filters them out through the same exclusion list the
    direct-mutation guard uses, and both read it from fields.py as the one source of truth.
    """
    from core.state.store import _DIFF_WARN_EXCLUDED

    from core.state._dispatch_handlers import UNDOABLE_TYPES, _SIMPLE_SETTERS

    undoable_fields = set()
    for action in UNDOABLE_TYPES:
        entry = _SIMPLE_SETTERS.get(action)
        if entry is not None:
            undoable_fields.add(entry[0])
    undoable_fields |= {"selected_indices", "selection_tool", "selection_mode"}
    assert not (undoable_fields & _DIFF_WARN_EXCLUDED)
    # And the known label-data setters are visibly out:
    for action in ("SET_OVERLAY_ARTISTS", "SET_MARGINAL_AXES",
                   "SET_PALEOISOCHRON_LABEL_DATA", "SET_OVERLAY_CURVE_LABEL_DATA"):
        assert action not in UNDOABLE_TYPES
