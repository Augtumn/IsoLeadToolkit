"""The active subset resolves to row positions before anything indexes a frame.

The subset is written from the current selection, which carries dataframe index labels, and
five renderers then indexed the frame with iloc, which is positional. On a default RangeIndex
both readings agree, so nothing showed; on a filtered or reloaded frame the same call either
raised IndexError or plotted rows nobody asked for.
"""
from __future__ import annotations

import pandas as pd
import pytest

from core import state_gateway
from visualization.plotting.rendering.common.state_access import _active_subset_positions


@pytest.fixture(autouse=True)
def restored_state():
    """The subset is shared state; put the snapshot back afterwards."""
    from core import app_state

    store = app_state.state_store
    original = dict(store._snapshot)
    yield
    store._snapshot.clear()
    store._snapshot.update(original)
    store._sync_state()


def _frame(index: list[int]) -> pd.DataFrame:
    return pd.DataFrame({"Site": ["A"] * len(index)}, index=index)


def test_labels_are_resolved_to_positions() -> None:
    """Labels 12 and 13 are positions 2 and 3 in a frame indexed 10..15."""
    frame = _frame([10, 11, 12, 13, 14, 15])
    state_gateway.set_active_subset_indices([12, 13])

    assert _active_subset_positions(frame) == [2, 3]
    # The old call indexed with the labels themselves, which is out of bounds here.
    with pytest.raises(IndexError):
        frame.iloc[[12, 13]]


def test_a_positional_subset_still_works_on_a_filtered_index() -> None:
    """When the stored values are not labels, they are taken as positions."""
    frame = _frame([2, 5, 7])
    state_gateway.set_active_subset_indices([0, 1])

    assert _active_subset_positions(frame) == [0, 1]


def test_a_stale_label_cannot_take_the_render_down() -> None:
    frame = _frame([10, 11, 12])
    state_gateway.set_active_subset_indices([12, 99])

    positions = _active_subset_positions(frame)
    assert positions == [], "neither a label nor a position in this frame"


def test_no_subset_means_every_row() -> None:
    frame = _frame([10, 11])
    state_gateway.set_active_subset_indices(None)

    assert _active_subset_positions(frame) is None

