"""Persistence facade tests: atomic I/O, autosave hook, restore, cache."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

import core.persistence as persistence
from core import app_state, state_gateway
from core.cache import EmbeddingCache, build_data_signature
from core.persistence.cache import load_cache, save_cache


def _fake_state() -> SimpleNamespace:
    """Minimal app_state stand-in carrying a data signature."""
    df = pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [4.0, 5.0, 6.0]})
    return SimpleNamespace(
        df_global=df,
        file_path="tests/data/sample.xlsx",
        sheet_name="Sheet1",
        data_cols=["a", "b"],
        group_cols=["Province"],
        data_version=3,
    )


def test_save_all_writes_both_files(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(persistence, "SESSION_FILE", tmp_path / "params.json")
    monkeypatch.setattr(persistence, "UI_STATE_FILE", tmp_path / "ui_state.json")

    state_gateway.set_render_mode("tSNE")
    state_gateway.set_param_presets({"my preset": {"algorithm": "UMAP"}})
    state_gateway.set_hidden_groups({"Group A"})

    assert persistence.save_all(state_gateway) is True

    session = json.loads((tmp_path / "params.json").read_text(encoding="utf-8"))
    assert session["algorithm"] == "tSNE"
    assert session["session_version"] >= 1

    ui = json.loads((tmp_path / "ui_state.json").read_text(encoding="utf-8"))
    assert ui["param_presets"]["my preset"]["algorithm"] == "UMAP"
    # Sets must round-trip through JSON as lists (lossless via normalizers).
    assert ui["hidden_groups"] == ["Group A"]


def test_an_empty_visibility_selection_persists_as_empty(tmp_path: Path, monkeypatch) -> None:
    """Unticking every group must not come back as "all visible" after a restart.

    ``visible_groups: null`` means "no filter: every group is visible", so an empty
    selection has to be written as an empty list rather than normalised away.
    """
    monkeypatch.setattr(persistence, "SESSION_FILE", tmp_path / "params.json")
    monkeypatch.setattr(persistence, "UI_STATE_FILE", tmp_path / "ui_state.json")

    original = getattr(app_state, "visible_groups", None)
    try:
        state_gateway.set_visible_groups([])

        assert persistence.save_all(state_gateway) is True

        ui = json.loads((tmp_path / "ui_state.json").read_text(encoding="utf-8"))
        assert ui["visible_groups"] == []
    finally:
        state_gateway.set_visible_groups(original)


def test_load_ui_state_and_restore_snapshot(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(persistence, "SESSION_FILE", tmp_path / "params.json")
    monkeypatch.setattr(persistence, "UI_STATE_FILE", tmp_path / "ui_state.json")

    state_gateway.set_color_scheme("retro")
    persistence.save_all(state_gateway)

    # Corrupt the file to check isolation.
    (tmp_path / "ui_state.json").write_text("{not json", encoding="utf-8")
    assert persistence.load_ui_state() is None
    corrupt_files = list(tmp_path.glob("ui_state.corrupt-*"))
    assert corrupt_files, "corrupt file must be isolated, not deleted"


def test_restore_snapshot_ignores_non_persisted_keys(caplog) -> None:
    store = app_state.state_store
    original_mode = store.snapshot()["render_mode"]
    original_df = store.snapshot()["df_global"]
    store.restore_snapshot({
        "render_mode": "PCA",
        "algorithm": "PCA",
        "df_global": "smuggled dataframe",
        "not_a_real_field": 42,
    })
    snapshot = store.snapshot()
    assert snapshot["render_mode"] == "PCA"
    assert snapshot["algorithm"] == "PCA"
    assert snapshot["df_global"] is original_df  # runtime fields untouched
    assert "not_a_real_field" not in snapshot
    store.dispatch({"type": "SET_RENDER_MODE", "render_mode": original_mode})


def _wait_for_file(path: Path, timeout: float = 5.0) -> bool:
    """Wait for the asynchronous autosave to create/refresh *path*."""
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return True
        time.sleep(0.02)
    return path.exists()


def _wait_for_idle_autosave(timeout: float = 5.0) -> bool:
    """Wait until no autosave write is in flight (lock released).

    The debounce assertions below must not race the worker thread of the
    previous save: while that lock is held a due save is skipped by design and
    retried on a later dispatch.
    """
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not persistence._async_save_lock.locked():
            return True
        time.sleep(0.01)
    return not persistence._async_save_lock.locked()


def test_autosave_hook_immediate_and_debounced(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(persistence, "SESSION_FILE", tmp_path / "params.json")
    monkeypatch.setattr(persistence, "UI_STATE_FILE", tmp_path / "ui_state.json")

    store = app_state.state_store
    persistence.install_autosave(store, interval=3600.0)
    try:
        # Immediate action flushes right away (the write is async).
        store.dispatch({"type": "SET_PARAM_PRESETS", "presets": {"p1": {}}})
        params_file = tmp_path / "params.json"
        assert _wait_for_file(params_file)
        assert _wait_for_idle_autosave()
        first_mtime = params_file.stat().st_mtime_ns

        # Non-immediate dispatches inside the interval do not rewrite.
        store.dispatch({"type": "SET_COLOR_SCHEME", "scheme": "vibrant"})
        assert params_file.stat().st_mtime_ns == first_mtime

        # The dispatch-count safety net eventually saves.
        for i in range(persistence.DEFAULT_AUTOSAVE_DISPATCHES + 1):
            store.dispatch({"type": "SET_COLOR_SCHEME", "scheme": f"scheme-{i}"})
        import time

        deadline = time.monotonic() + 5.0
        while params_file.stat().st_mtime_ns <= first_mtime and time.monotonic() < deadline:
            time.sleep(0.02)
        assert params_file.stat().st_mtime_ns > first_mtime
    finally:
        store._dispatch_hook = None


def test_autosave_retries_instead_of_dropping_a_skipped_save(
    tmp_path: Path, monkeypatch
) -> None:
    """A save skipped because a write is in flight must not consume the
    dispatch counter: the next dispatch has to flush the pending change.

    Regression: ``save_all_async`` returned early while the lock was held and
    the hook still reset its counters, so a burst of changes could be dropped
    for the rest of the interval.
    """
    monkeypatch.setattr(persistence, "SESSION_FILE", tmp_path / "params.json")
    monkeypatch.setattr(persistence, "UI_STATE_FILE", tmp_path / "ui_state.json")

    store = app_state.state_store
    persistence.install_autosave(store, interval=3600.0)
    params_file = tmp_path / "params.json"
    try:
        # The previous test may still have an async write in flight; its worker holds the
        # lock, so wait for it before simulating a write in progress ourselves. Without this
        # the acquire() below fails on a slower machine (observed on the Windows CI runner).
        assert _wait_for_idle_autosave(), "previous async save did not finish in time"
        assert persistence._async_save_lock.acquire(blocking=False)
        try:
            for i in range(persistence.DEFAULT_AUTOSAVE_DISPATCHES):
                store.dispatch({"type": "SET_COLOR_SCHEME", "scheme": f"busy-{i}"})
            assert not params_file.exists(), "no write may start while the lock is held"
        finally:
            persistence._async_save_lock.release()

        # The counter was kept, so this single dispatch still reaches the
        # threshold and flushes the pending change.
        store.dispatch({"type": "SET_COLOR_SCHEME", "scheme": "after"})
        assert _wait_for_file(params_file)
    finally:
        store._dispatch_hook = None


def test_clean_exit_marker_roundtrip(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(persistence, "EXIT_OK_FILE", tmp_path / "last_exit_ok")
    monkeypatch.setattr(persistence, "SESSION_FILE", tmp_path / "params.json")
    monkeypatch.setattr(persistence, "UI_STATE_FILE", tmp_path / "ui_state.json")

    # No marker and no session files => first run, treated as clean.
    assert persistence.consume_exit_marker() is True
    # No marker but a previous session exists => crash detected.
    (tmp_path / "params.json").write_text("{}", encoding="utf-8")
    assert persistence.consume_exit_marker() is False
    # Marker written on clean exit is consumed exactly once.
    persistence.mark_clean_exit()
    assert persistence.consume_exit_marker() is True
    assert persistence.consume_exit_marker() is False


def test_load_themes_returns_payload(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(persistence, "THEMES_FILE", tmp_path / "user_themes.json")
    assert persistence.load_themes() is None

    (tmp_path / "user_themes.json").write_text(
        json.dumps({"My Theme": {"grid": True}}),
        encoding="utf-8",
    )

    assert persistence.load_themes() == {"My Theme": {"grid": True}}


def test_restore_snapshot_normalizes_set_and_tuple_fields(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(persistence, "SESSION_FILE", tmp_path / "params.json")
    monkeypatch.setattr(persistence, "UI_STATE_FILE", tmp_path / "ui_state.json")

    state_gateway.set_hidden_groups({"A", "B"})
    state_gateway.set_legend_offset((0.1, 0.2))
    persistence.save_all(state_gateway)

    # Simulate a fresh process: wipe snapshot fields to defaults, then restore.
    store = app_state.state_store
    store._snapshot["hidden_groups"] = set()
    store._snapshot["legend_offset"] = (0.0, 0.0)
    store._sync_state()

    payload = persistence.load_ui_state()
    store.restore_snapshot(payload)
    snapshot = store.snapshot()
    assert snapshot["hidden_groups"] == {"A", "B"}
    assert snapshot["legend_offset"] == (0.1, 0.2)


def test_cache_roundtrip_with_signature_validation(tmp_path: Path) -> None:
    cache_file = tmp_path / "embedding_cache.npz"
    state = _fake_state()
    signature = build_data_signature(state)
    key = ("embed", "UMAP", '{"n_neighbors": 10}', 0, signature)

    cache = EmbeddingCache(max_entries=8)
    cache.set(key, np.arange(12.0).reshape(4, 3))

    assert save_cache(cache, cache_file) is True
    fresh = EmbeddingCache(max_entries=8)
    assert load_cache(fresh, state, cache_file) == 1
    assert fresh.get(key) is not None


def test_cache_drops_stale_signature(tmp_path: Path) -> None:
    cache_file = tmp_path / "embedding_cache.npz"
    state = _fake_state()
    current_signature = build_data_signature(state)
    stale_signature = (state.file_path, state.sheet_name, (0, 0), (), (), 0, ())
    assert stale_signature != current_signature

    cache = EmbeddingCache(max_entries=8)
    cache.set(
        ("embed", "UMAP", "{}", "all", current_signature),
        np.zeros((2, 2)),
    )
    cache.set(
        ("embed", "UMAP", "{}", "all", stale_signature),
        np.ones((2, 2)),
    )
    assert save_cache(cache, cache_file) is True

    fresh = EmbeddingCache(max_entries=8)
    assert load_cache(fresh, state, cache_file) == 1
    assert fresh.get(("embed", "UMAP", "{}", "all", stale_signature)) is None


def test_immediate_save_actions_are_real_actions() -> None:
    """Every immediate-save action name must exist as a dispatch action."""
    import re
    from pathlib import Path

    from core.persistence import IMMEDIATE_SAVE_ACTIONS

    repo_root = Path(__file__).resolve().parents[1]
    handlers = (repo_root / "core" / "state" / "_dispatch_handlers.py").read_text(encoding="utf-8")
    gateway = (repo_root / "core" / "state" / "gateway.py").read_text(encoding="utf-8")
    known = set(re.findall(r'action_type == "([A-Z_]+)"', handlers))
    known |= set(re.findall(r'_dispatch\("([A-Z_]+)"', gateway))
    assert IMMEDIATE_SAVE_ACTIONS <= known, sorted(IMMEDIATE_SAVE_ACTIONS - known)


def test_restore_snapshot_rolls_back_on_bad_value(caplog) -> None:
    """A wrong-typed persisted value must not crash or corrupt the snapshot."""
    import logging

    from core import app_state

    store = app_state.state_store
    before = store.snapshot()
    with caplog.at_level(logging.WARNING, logger="core.state.store"):
        ok = store.restore_snapshot({"plot_dpi": "not-a-number"})
    assert ok is False
    # The restore boundary refuses the file at coercion time now, naming the field -
    # the same refusal the sync failure and rollback used to produce, only earlier.
    assert "the restore is refused" in caplog.text
    after = store.snapshot()
    assert after["plot_dpi"] == before["plot_dpi"]
