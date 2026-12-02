"""Embedding cache utilities."""
from __future__ import annotations

import json
import logging
from collections import OrderedDict
from collections.abc import Hashable, Iterable
from typing import Any

logger = logging.getLogger(__name__)

#: Memoized data signatures keyed by (id(df), data_version, row count).
#: ``build_data_signature`` recomputes per-column means on every call and is
#: called twice per render; this keeps that off the hot path.
_SIGNATURE_CACHE: dict[tuple[int, int, int], tuple[Any, ...]] = {}


def _normalize_params(params: Any) -> str:
    try:
        return json.dumps(params, sort_keys=True, default=str)
    except Exception as exc:
        # Circular references are the one thing default=str cannot handle;
        # the degraded key is honest but worth a trace.
        logger.warning("Cannot serialize cache-key params, using str(): %s", exc)
        return str(params)


def build_data_signature(app_state: Any) -> tuple[Any, ...]:
    df = app_state.df_global
    shape = (len(df), len(df.columns)) if df is not None else (0, 0)
    data_version = int(app_state.data_version or 0)
    cache_key = (id(df), data_version, int(shape[0]))
    cached = _SIGNATURE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    file_path = app_state.file_path or ''
    sheet_name = app_state.sheet_name or ''
    data_cols = tuple(app_state.data_cols)
    group_cols = tuple(app_state.group_cols)
    # Lightweight content probe: column names plus per-column means. This
    # catches same-shape files whose values changed without a version bump.
    content_probe: tuple[Any, ...] = ()
    if df is not None and len(df) > 0:
        try:
            columns = tuple(str(c) for c in df.columns)
            numeric = df.select_dtypes(include='number')
            means = tuple(
                round(float(v), 6) for v in numeric.mean(numeric_only=True)
            ) if numeric.shape[1] else ()
            content_probe = (columns, means)
        except Exception:
            content_probe = ()
    # NOTE: data_version is deliberately NOT part of the signature. It is
    # session-local (reset to 0 on every start), which made the persisted
    # embedding cache unusable across sessions; the content probe already
    # covers in-place data changes.
    signature = (file_path, sheet_name, shape, data_cols, group_cols, content_probe)

    _SIGNATURE_CACHE.clear()  # datasets are not hot-swapped often
    _SIGNATURE_CACHE[cache_key] = signature
    return signature


def build_embedding_cache_key(app_state: Any, algorithm: str, params: Any, subset_key: Hashable) -> tuple[Any, ...]:
    signature = build_data_signature(app_state)
    return (
        'embed',
        str(algorithm),
        _normalize_params(params),
        subset_key,
        signature,
    )


class EmbeddingCache:
    """Simple LRU cache for embeddings."""

    def __init__(self, max_entries: int = 8) -> None:
        self.max_entries = max_entries
        self._store: OrderedDict[Hashable, Any] = OrderedDict()

    def get(self, key: Hashable) -> Any:
        if key not in self._store:
            return None
        value = self._store.pop(key)
        self._store[key] = value
        return value

    def set(self, key: Hashable, value: Any) -> None:
        if key in self._store:
            self._store.pop(key)
        self._store[key] = value
        self._trim()

    def clear(self) -> None:
        self._store.clear()

    def _trim(self) -> None:
        while len(self._store) > self.max_entries:
            self._store.popitem(last=False)

    def __len__(self) -> int:
        return len(self._store)

    def recent(self, count: int) -> list[tuple[Hashable, Any]]:
        """The *count* most recently used (key, value) pairs, oldest first.

        Persistence needs the tail of the LRU order; reading the private store for it
        made the cache's storage an implicit part of the public contract.
        """
        if count <= 0:
            return []
        return list(self._store.items())[-count:]

    def keys(self) -> Iterable[Hashable]:
        return list(self._store.keys())
