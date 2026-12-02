"""The neighborhood search reads the subset as labels, and takes the rows they point at.

A subset carries dataframe index labels. The dialog used them as positions into the
embedding, so a frame with a non-default index raised IndexError the moment a subset was
selected - and when a label happened to be in range it silently took the wrong rows, which
is worse: the reported neighbours belonged to other samples.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import pytest

from core import state_gateway
from ui.panels.analysis.dialogs.neighborhood_dialog import NeighborhoodSearchDialog


@pytest.fixture(autouse=True)
def restored_state():
    """Put the shared store back afterwards: this file replaces the whole dataframe.

    restore_snapshot is not enough here - df_global and last_embedding are exactly the fields
    the persistence schema excludes, so they survive a snapshot restore and leak into the next
    test, where a six-row frame makes every projection fail.
    """
    from core import app_state

    store = app_state.state_store
    original = dict(store._snapshot)
    yield
    store._snapshot.clear()
    store._snapshot.update(original)
    store._sync_state()


def _frame() -> pd.DataFrame:
    """Six rows whose index labels are 10..15, so labels and positions differ."""
    return pd.DataFrame(
        {
            "Site": ["A", "A", "B", "B", "C", "C"],
            "Pb206_204": [18.0, 18.1, 18.2, 18.3, 18.4, 18.5],
        },
        index=[10, 11, 12, 13, 14, 15],
    )


def _embedding() -> np.ndarray:
    return np.array(
        [[0.0, 0.0], [0.1, 0.0], [5.0, 5.0], [5.1, 5.0], [9.0, 9.0], [9.1, 9.0]]
    )


def test_a_subset_of_labels_takes_the_rows_they_point_at(qapp) -> None:
    """Labels 12 and 13 are positions 2 and 3 - the old code indexed 12 and raised."""
    state_gateway.set_dataframe_and_source(_frame(), file_path="x.xlsx", sheet_name="s")
    state_gateway.set_last_embedding(_embedding(), "UMAP")
    state_gateway.set_last_group_col("Site")
    state_gateway.set_active_subset_indices([12, 13])

    dialog = NeighborhoodSearchDialog(None)
    embedding, groups, column = dialog._get_embedding_and_groups()

    assert column == "Site"
    assert groups.tolist() == ["B", "B"], "the rows the labels point at"
    assert np.allclose(embedding, [[5.0, 5.0], [5.1, 5.0]])
    assert dialog._orig_indices.tolist() == [2, 3], "positions, for the write-back"


def test_a_label_that_is_not_in_the_frame_is_skipped(qapp) -> None:
    """A stale subset label must not take the whole search down."""
    state_gateway.set_dataframe_and_source(_frame(), file_path="x.xlsx", sheet_name="s")
    state_gateway.set_last_embedding(_embedding(), "UMAP")
    state_gateway.set_last_group_col("Site")
    state_gateway.set_active_subset_indices([12, 999])

    dialog = NeighborhoodSearchDialog(None)
    embedding, groups, _column = dialog._get_embedding_and_groups()

    assert len(embedding) == 1
    assert groups.tolist() == ["B"]


def test_without_a_subset_the_positions_are_the_default_ones(qapp) -> None:
    state_gateway.set_dataframe_and_source(_frame(), file_path="x.xlsx", sheet_name="s")
    state_gateway.set_last_embedding(_embedding(), "UMAP")
    state_gateway.set_last_group_col("Site")
    state_gateway.set_active_subset_indices([])

    dialog = NeighborhoodSearchDialog(None)
    embedding, groups, _column = dialog._get_embedding_and_groups()

    assert len(embedding) == 6 and len(groups) == 6
    assert dialog._orig_indices.tolist() == [0, 1, 2, 3, 4, 5]

