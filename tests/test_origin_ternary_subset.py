"""The Origin ternary export takes the subset's own embedding rows.

It clipped the full embedding to the subset's length instead, pairing the subset's group
labels with the first rows of the whole dataset - so a subsetted ternary export carried points
belonging to other samples. The plot was right; the file handed to Origin was not.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from core import state_gateway
from visualization.plotting.origin_export_data import _extract_ternary_data


@pytest.fixture(autouse=True)
def restored_state():
    from core import app_state

    store = app_state.state_store
    original = dict(store._snapshot)
    yield
    store._snapshot.clear()
    store._snapshot.update(original)
    store._sync_state()


def _axes_stub():
    """The extractor only checks that it was given something."""
    return object()


def test_a_subset_exports_its_own_rows() -> None:
    """Rows 2 and 3 carry t=l=1; the first two rows carry zeros."""
    frame = pd.DataFrame({"Site": ["A", "A", "B", "B", "C", "C"]}, index=[10, 11, 12, 13, 14, 15])
    embedding = np.array(
        [
            [0.0, 0.0, 9.0],
            [0.0, 0.0, 9.0],
            [1.0, 1.0, 8.0],
            [1.0, 1.0, 8.0],
            [2.0, 2.0, 6.0],
            [2.0, 2.0, 6.0],
        ]
    )
    state_gateway.set_dataframe_and_source(frame, file_path="x.xlsx", sheet_name="s")
    state_gateway.set_last_embedding(embedding, "TERNARY")
    state_gateway.set_last_group_col("Site")
    state_gateway.set_active_subset_indices([12, 13])

    groups = _extract_ternary_data(_axes_stub())

    assert [group["label"] for group in groups] == ["B"]
    normalised = groups[0]["t"]
    assert all(abs(value - 0.1) < 1e-9 for value in normalised), (
        "the subset rows are t=l=1 (1/10 after normalising), not the frame's first rows"
    )


def test_without_a_subset_every_row_is_exported() -> None:
    frame = pd.DataFrame({"Site": ["A", "B"]}, index=[10, 11])
    embedding = np.array([[1.0, 1.0, 8.0], [2.0, 2.0, 6.0]])
    state_gateway.set_dataframe_and_source(frame, file_path="x.xlsx", sheet_name="s")
    state_gateway.set_last_embedding(embedding, "TERNARY")
    state_gateway.set_last_group_col("Site")
    state_gateway.set_active_subset_indices(None)

    groups = _extract_ternary_data(_axes_stub())

    assert sorted(group["label"] for group in groups) == ["A", "B"]

