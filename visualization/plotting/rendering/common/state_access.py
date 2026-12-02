"""Shared state access helpers for rendering modules."""
from __future__ import annotations

import logging
from typing import Any

from core import app_state

logger = logging.getLogger(__name__)


def _data_state() -> Any:
    return app_state.data


def _df_global() -> Any:
    return getattr(_data_state(), 'df_global', app_state.df_global)


def _data_cols() -> list[str]:
    return getattr(_data_state(), 'data_cols', app_state.data_cols)


def _active_subset_indices() -> Any:
    return getattr(_data_state(), 'active_subset_indices', app_state.active_subset_indices)


def _group_cols() -> list[str]:
    return getattr(_data_state(), 'group_cols', app_state.group_cols)


def _active_subset_positions(frame: Any) -> list[int] | None:
    """Row positions of the active subset, or None when everything is shown.

    The subset is written from the current selection, which carries dataframe index
    *labels*; several renderers then index the frame with ``iloc``, which is
    positional. On a default RangeIndex the two coincide, so the difference never
    showed - on a filtered or reloaded frame the same call plots the wrong rows.

    Labels are resolved first; when some label is not in the index the stored values
    are taken as positions, which is the other convention in use.
    """
    indices = _active_subset_indices()
    if indices is None or frame is None:
        return None
    values = sorted(int(value) for value in indices)
    if not values:
        return []
    try:
        resolved = frame.index.get_indexer(values)
    except Exception as err:
        logger.warning(
            "Could not resolve the subset labels against the frame index (%s); "
            "treating the stored values as row positions",
            err,
        )
        return values
    if (resolved >= 0).all():
        return [int(position) for position in resolved]
    # Not labels: the values are already positions (or a stale mix). Keep the ones
    # that address a row, so a stale label cannot take the render down.
    limit = len(frame)
    return [value for value in values if 0 <= value < limit]
