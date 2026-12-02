"""The sync write-back must not hand app_state the object the store keeps.

snapshot() copies the PCA diagnostics and the feature names; the sync write-back did not, so app_state received the
very object the store keeps. An in-place edit through app_state silently changed that record and evaded the
direct-mutation guard, which compares the very object it is being asked about. Same defect class as the result
payloads, found by sweeping every write in sync_state_store_to_app.
"""
from __future__ import annotations

import numpy as np

from core import app_state


def test_the_pca_variance_is_copied_on_sync() -> None:
    store = app_state.state_store
    variance = np.array([0.5, 0.3, 0.2])
    store.dispatch({"type": "SET_PCA_DIAGNOSTICS", "last_pca_variance": variance})
    app_state.last_pca_variance[0] = 99.0
    assert store._snapshot["last_pca_variance"][0] == 0.5


def test_the_pca_components_are_copied_on_sync() -> None:
    store = app_state.state_store
    components = np.array([[1.0, 0.0], [0.0, 1.0]])
    store.dispatch({"type": "SET_PCA_DIAGNOSTICS", "last_pca_components": components})
    app_state.last_pca_components[0, 0] = 99.0
    assert store._snapshot["last_pca_components"][0, 0] == 1.0


def test_the_feature_names_are_copied_on_sync() -> None:
    store = app_state.state_store
    store.dispatch({"type": "SET_PCA_DIAGNOSTICS", "current_feature_names": ["A", "B"]})
    app_state.current_feature_names.append("polluted")
    assert store._snapshot["current_feature_names"] == ["A", "B"]

