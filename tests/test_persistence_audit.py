"""The persistence pass: the cache write race, and a field nobody read."""
from __future__ import annotations

import threading

import numpy as np

from core.cache import EmbeddingCache
from core.persistence import cache as cache_mod


def test_the_cache_exposes_its_recent_entries() -> None:
    """Persistence reads the LRU tail through the public API, not the private store."""
    cache = EmbeddingCache(max_entries=8)
    for index in range(5):
        cache.set(("key", index), np.zeros(2))
    recent = cache.recent(2)
    assert [key[1] for key, _value in recent] == [3, 4]
    assert cache.recent(0) == []


def test_a_second_cache_write_is_skipped_while_one_runs(tmp_path) -> None:
    """Both writes target the same .tmp sibling; interleaving them would publish a mixture."""
    cache = EmbeddingCache()
    cache.set(("key", "sig"), np.zeros(3))
    target = tmp_path / "embedding_cache.npz"

    assert cache_mod._cache_write_lock.acquire(blocking=False)
    try:
        assert cache_mod.save_cache(cache, target) is False
        assert not target.exists()
    finally:
        cache_mod._cache_write_lock.release()

    assert cache_mod.save_cache(cache, target) is True
    assert target.exists()


def test_the_dead_visibility_field_is_gone() -> None:
    """hidden_groups had no reader anywhere: a second, inert source of what is hidden."""
    from core.persistence.schema import UI_STATE_FIELDS
    from core.state._dispatch_handlers import _SIMPLE_SETTERS

    assert "SET_HIDDEN_GROUPS" not in _SIMPLE_SETTERS
    assert "hidden_groups" not in UI_STATE_FIELDS

