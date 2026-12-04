"""Core embedding helpers and shared utilities."""
from __future__ import annotations

import logging
import itertools
from typing import Any

import numpy as np
import matplotlib.pyplot as plt

from core import CONFIG, app_state, state_gateway
from core.cache import build_embedding_cache_key
from .data import _lazy_import_ml, _get_analysis_data
from .rendering.common.state_access import (
    _active_subset_indices,
    _active_subset_positions,
    _data_cols,
    _df_global,
)

logger = logging.getLogger(__name__)

Axes3D = None
mpltern = None


def _build_subset_key() -> str | int:
    subset_indices = _active_subset_indices()
    if subset_indices is None:
        return 'full'
    return hash(tuple(sorted(list(subset_indices))))


def _lazy_import_mplot3d() -> None:
    global Axes3D
    if Axes3D is None:
        from mpl_toolkits.mplot3d import Axes3D as _Axes3D  # noqa: F401
        Axes3D = _Axes3D

def _lazy_import_mpltern() -> None:
    global mpltern
    if mpltern is None:
        import mpltern as _mpltern
        mpltern = _mpltern

def _replace_panel_axes(projection: str | None) -> Any | None:
    """Swap the current panel's axes for one with *projection*, in the same cell of the figure.

    A composed figure gives every panel a cell; a render that needs another projection has to keep
    the cell and lose only the axes. Returns the new axes, or None when the figure cannot be
    treated that way (nothing to replace, or matplotlib refused the projection).
    """
    current = app_state.ax
    figure = app_state.fig
    if current is None or figure is None:
        return None
    if projection == '3d':
        _lazy_import_mplot3d()
    elif projection == 'ternary':
        _lazy_import_mpltern()
    subplot_spec = None
    try:
        subplot_spec = current.get_subplotspec()
    except Exception as err:
        logger.warning("Could not read the panel's grid cell: %s", err)
    box = None
    try:
        box = current.get_position()
    except Exception as err:
        logger.warning("Could not read the panel's box: %s", err)
    try:
        current.remove()
    except Exception as err:
        logger.warning("Could not remove the panel's axes: %s", err)
        return None
    try:
        if subplot_spec is not None:
            new_axes = figure.add_subplot(subplot_spec, projection=projection) if projection else figure.add_subplot(subplot_spec)
        else:
            new_axes = figure.add_axes(box, projection=projection) if projection else figure.add_axes(box)
    except Exception as err:
        logger.warning("Could not give the panel a %s axes: %s", projection or '2D', err)
        return None
    state_gateway.set_axis(new_axes)
    state_gateway.set_legend_ax(None)
    return new_axes


def _ensure_axes(dimensions: int | str = 2, axes: Any = None) -> Any | None:
    """Ensure the figure has the correct axes dimensionality.

    *axes*, when given, is the axes the caller has already prepared - a panel of a composite
    export, for instance. It is adopted as the render target when its projection fits, and the
    figure is never cleared: clearing is what makes a single-axes figure correct and what wipes
    a side-by-side one.
    """
    if app_state.fig is None:
        return None

    if axes is not None:
        wanted_name = '3d' if dimensions == 3 else ('ternary' if dimensions == 'ternary' else None)
        given_name = getattr(axes, 'name', '')
        fits = (
            given_name == wanted_name
            if wanted_name is not None
            else given_name not in ('3d', 'ternary')
        )
        if fits:
            state_gateway.set_axis(axes)
            return axes

    current_name = getattr(app_state.ax, 'name', '') if app_state.ax is not None else ''

    # When the window shows several panels, the render loop has already given each one its
    # axes with the right projection. Clearing the figure here would wipe the other panels, so
    # an axes that already fits is reused as it is.
    if len(app_state.plot_panels) > 1 and app_state.ax is not None:
        wanted = '3d' if dimensions == 3 else ('ternary' if dimensions == 'ternary' else None)
        if wanted is None:
            if current_name not in ('3d', 'ternary'):
                return app_state.ax
        elif current_name == wanted:
            return app_state.ax
        # Neither faded: this panel needs another projection than the axes it was given. Replace
        # that one axes in its own grid cell - clearing the figure here deleted the other panel,
        # which is how a 2D + 3D export came out as one full-width 3D plot.
        replaced = _replace_panel_axes(wanted)
        if replaced is not None:
            return replaced

    if dimensions == 3:
        _lazy_import_mplot3d()
        if app_state.ax is None or current_name != '3d':
            try:
                app_state.fig.clf()
            except Exception as err:
                logger.warning("_ensure_axes failed: %s", err)
            state_gateway.set_axis(app_state.fig.add_subplot(111, projection='3d'))
    elif dimensions == 'ternary':
        _lazy_import_mpltern()
        if app_state.ax is None or current_name != 'ternary':
            try:
                app_state.fig.clf()
            except Exception as err:
                logger.warning("_ensure_axes failed: %s", err)
            state_gateway.set_axis(app_state.fig.add_subplot(111, projection='ternary'))
    else:
        if app_state.ax is None or current_name in ('3d', 'ternary'):
            try:
                app_state.fig.clf()
            except Exception as err:
                logger.warning("_ensure_axes failed: %s", err)
            state_gateway.set_axis(app_state.fig.add_subplot(111))
    state_gateway.set_legend_ax(None)

    return app_state.ax


def _add_axes(fig: Any, mode: str, position: Any) -> Any:
    """One axes at *position*, with the projection *mode* needs."""
    from .panels import projection_for

    projection = projection_for(mode)
    if projection == '3d':
        _lazy_import_mplot3d()
        return fig.add_subplot(position, projection='3d')
    if projection == 'ternary':
        _lazy_import_mpltern()
        return fig.add_subplot(position, projection='ternary')
    return fig.add_subplot(position)


def get_umap_embedding(params: dict) -> np.ndarray | None:
    """Get or compute UMAP embedding with caching."""
    try:
        from .rendering.embedding.compute_algorithms import compute_umap_embedding

        subset_key = _build_subset_key()

        key = build_embedding_cache_key(app_state, 'umap', params, subset_key)
        cached = app_state.embedding_cache.get(key)
        if cached is not None:
            return cached

        X, _ = _get_analysis_data()
        if X is None or X.shape[0] == 0:
            logger.error("No data available for UMAP computation")
            return None

        embedding = compute_umap_embedding(X, params)
        if embedding is None:
            logger.error("UMAP computation failed")
            return None

        app_state.embedding_cache.set(key, embedding)
        state_gateway.set_last_embedding(embedding, 'UMAP')
        return embedding

    except Exception as e:
        logger.exception("UMAP computation failed: %s", e)
        return None

def get_tsne_embedding(params: dict) -> np.ndarray | None:
    """Get or compute t-SNE embedding with caching."""
    try:
        from .rendering.embedding.compute_algorithms import compute_tsne_embedding

        subset_key = _build_subset_key()

        key = build_embedding_cache_key(app_state, 'tsne', params, subset_key)
        cached = app_state.embedding_cache.get(key)
        if cached is not None:
            return cached

        X, _ = _get_analysis_data()
        if X is None or X.shape[0] == 0:
            logger.error("No data available for t-SNE computation")
            return None

        embedding = compute_tsne_embedding(X, params)
        if embedding is None:
            logger.error("t-SNE computation failed")
            return None

        app_state.embedding_cache.set(key, embedding)
        state_gateway.set_last_embedding(embedding, 'tSNE')
        return embedding

    except Exception as e:
        logger.exception("t-SNE computation failed: %s", e)
        return None

def get_pca_embedding(params: dict) -> np.ndarray | None:
    """Get or compute PCA embedding with caching."""
    try:
        from .rendering.embedding.compute_algorithms import compute_pca_embedding

        subset_key = _build_subset_key()

        key = build_embedding_cache_key(app_state, 'pca', params, subset_key)
        cached = app_state.embedding_cache.get(key)
        if cached is not None:
            return cached

        X, _ = _get_analysis_data()
        if X is None or X.shape[0] == 0:
            logger.error("No data available for PCA computation")
            return None

        result = compute_pca_embedding(X, params)
        if result is None:
            logger.error("PCA computation failed")
            return None

        embedding = result["embedding"]
        diagnostics: dict[str, Any] = {
            "last_pca_components": result.get("components"),
            "current_feature_names": _data_cols(),
        }
        variance = result.get("variance")
        if variance is not None:
            diagnostics["last_pca_variance"] = variance
        state_gateway.set_pca_diagnostics(**diagnostics)

        app_state.embedding_cache.set(key, embedding)
        state_gateway.set_last_embedding(embedding, 'PCA')
        return embedding

    except Exception as e:
        logger.exception("PCA computation failed: %s", e)
        return None

def get_robust_pca_embedding(params: dict) -> np.ndarray | None:
    """Get or compute Robust PCA (via MinCovDet) embedding with caching."""
    try:
        from .rendering.embedding.compute_algorithms import compute_robust_pca_embedding

        subset_key = _build_subset_key()

        key = build_embedding_cache_key(app_state, 'robust_pca', params, subset_key)
        cached = app_state.embedding_cache.get(key)
        if cached is not None:
            return cached

        X, _ = _get_analysis_data()
        if X is None or X.shape[0] == 0:
            logger.error("No data available for Robust PCA computation")
            return None

        result = compute_robust_pca_embedding(X, params)
        if result is None:
            logger.error("Robust PCA computation failed")
            return None

        embedding = result["embedding"]
        diagnostics: dict[str, Any] = {
            "last_pca_components": result.get("components"),
            "current_feature_names": _data_cols(),
        }
        variance = result.get("variance")
        if variance is not None:
            diagnostics["last_pca_variance"] = variance
        state_gateway.set_pca_diagnostics(**diagnostics)

        app_state.embedding_cache.set(key, embedding)
        state_gateway.set_last_embedding(embedding, 'RobustPCA')
        return embedding

    except Exception as e:
        logger.exception("Robust PCA computation failed: %s", e)
        return None

def _build_group_palette(unique_cats: list[Any]) -> dict[Any, str]:
    """Build or reuse a stable group -> color mapping."""
    palette = dict(app_state.current_palette)

    prop_cycle = plt.rcParams.get('axes.prop_cycle', None)
    cycle_colors = []
    if prop_cycle is not None:
        try:
            cycle_colors = prop_cycle.by_key().get('color', [])
        except Exception:
            cycle_colors = []

    color_cycle = itertools.cycle(cycle_colors if cycle_colors else ['#333333'])
    changed = False

    for cat in unique_cats:
        if cat not in palette or not palette.get(cat):
            palette[cat] = next(color_cycle)
            changed = True

    # Keep StateStore snapshot and runtime palette in sync.
    if changed or not isinstance(app_state.current_palette, dict):
        state_gateway.set_current_palette(palette)

    return {cat: palette.get(cat, '#333333') for cat in unique_cats}

def _get_subset_dataframe() -> tuple[Any | None, list[int] | None]:
    """Return the active subset of the dataframe and its indices."""
    df_global = _df_global()

    if df_global is None:
        return None, None

    positions = _active_subset_positions(df_global)
    if positions is not None:
        if not positions:
            return None, None
        return df_global.iloc[positions].copy(), positions

    return df_global.copy(), list(range(len(df_global)))

def _get_pb_columns(columns: list[str]) -> tuple[str | None, str | None, str | None]:
    """Find Pb isotope ratio columns with a best-effort heuristic."""
    col_206 = "206Pb/204Pb" if "206Pb/204Pb" in columns else None
    col_207 = "207Pb/204Pb" if "207Pb/204Pb" in columns else None
    col_208 = "208Pb/204Pb" if "208Pb/204Pb" in columns else None

    if col_206 and col_207 and col_208:
        return col_206, col_207, col_208

    for col in columns:
        low = str(col).lower()
        if col_206 is None and "206" in low and "204" in low:
            col_206 = col
        if col_207 is None and "207" in low and "204" in low:
            col_207 = col
        if col_208 is None and "208" in low and "204" in low:
            col_208 = col

    return col_206, col_207, col_208

