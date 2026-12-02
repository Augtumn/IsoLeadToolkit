"""Reusable curve-label layout helpers powered by adjustText."""
from __future__ import annotations

import logging
from typing import Any, Callable

import numpy as np

from core import app_state, state_gateway


#: Clamps for the adjustText knobs the user may set to any junk value.
_ITER_LIM_MIN, _ITER_LIM_MAX = 10, 1000
_TIME_LIM_MIN, _TIME_LIM_MAX = 0.05, 2.0

#: The static-point guide subsamples to this many points before layout.
_STATIC_POINT_CAP = 800
logger = logging.getLogger(__name__)

_SLOPE_EPSILON = 1e-10
_adjust_text_fn = None
_adjust_text_checked = False


def _normalize_position_mode(position_mode: str | None) -> str:
    """Normalize user/session position value to supported internal tokens."""
    value = str(position_mode or 'auto').strip().lower()
    alias_map = {
        'middle': 'center',
        'mid': 'center',
        'centre': 'center',
        'left': 'start',
        'right': 'end',
        'begin': 'start',
        'beginning': 'start',
        'first': 'start',
        'last': 'end',
        '起点': 'start',
        '终点': 'end',
        '居中': 'center',
        '中间': 'center',
        '自动': 'auto',
    }
    value = alias_map.get(value, value)
    if value not in {'auto', 'start', 'center', 'end'}:
        return 'auto'
    return value


def _float_pair(value: Any, fallback: tuple[float, float]) -> tuple[float, float]:
    """Normalize runtime setting to a 2-float tuple."""
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        try:
            return float(value[0]), float(value[1])
        except Exception as err:
            logger.warning("adjust-text pair %r is not two numbers (%s); using %r", value, err, fallback)
            return fallback
    if isinstance(value, (int, float)):
        scalar = float(value)
        return scalar, scalar
    return fallback


def _resolve_adjust_text_settings() -> tuple[tuple[float, float], tuple[float, float], tuple[float, float], int, float]:
    """Resolve adjustText parameters from app_state with safe defaults."""
    force_text = _float_pair(app_state.adjust_text_force_text, (0.8, 1.0))
    force_static = _float_pair(app_state.adjust_text_force_static, (0.4, 0.6))
    expand = _float_pair(app_state.adjust_text_expand, (1.08, 1.20))

    try:
        iter_lim = int(app_state.adjust_text_iter_lim)
    except Exception as err:
        logger.warning("adjust_text_iter_lim is not a usable number (%s); using 120", err)
        iter_lim = 120
    iter_lim = max(_ITER_LIM_MIN, min(_ITER_LIM_MAX, iter_lim))

    try:
        time_lim = float(app_state.adjust_text_time_lim)
    except Exception as err:
        logger.warning("adjust_text_time_lim is not a usable number (%s); using 0.25", err)
        time_lim = 0.25
    time_lim = max(_TIME_LIM_MIN, min(_TIME_LIM_MAX, time_lim))

    return force_text, force_static, expand, iter_lim, time_lim


def _lazy_import_adjust_text() -> Callable[..., Any] | None:
    """Lazy import adjustText.adjust_text."""
    global _adjust_text_fn, _adjust_text_checked
    if _adjust_text_checked:
        return _adjust_text_fn
    _adjust_text_checked = True
    try:
        from adjustText import adjust_text as _adjust_text
        _adjust_text_fn = _adjust_text
        # Keep third-party solver logs from flooding application log files.
        logging.getLogger('adjustText').setLevel(logging.WARNING)
    except Exception as err:
        logger.warning("adjustText is not importable; labels keep their static positions: %s", err)
        _adjust_text_fn = None
    return _adjust_text_fn


def _line_visible_in_axes(ax, x_vals, y_vals) -> bool:
    """Return True when any line sample is inside current axes limits."""
    if x_vals is None or y_vals is None:
        return False
    x_arr = np.asarray(x_vals, dtype=float)
    y_arr = np.asarray(y_vals, dtype=float)
    if x_arr.size == 0 or y_arr.size == 0 or x_arr.size != y_arr.size:
        return False
    valid = np.isfinite(x_arr) & np.isfinite(y_arr)
    if not np.any(valid):
        return False
    x_arr = x_arr[valid]
    y_arr = y_arr[valid]
    xlim = ax.get_xlim()
    ylim = ax.get_ylim()
    visible = (
        (x_arr >= min(xlim)) & (x_arr <= max(xlim))
        & (y_arr >= min(ylim)) & (y_arr <= max(ylim))
    )
    return bool(np.any(visible))


def _slope_angle_deg(ax: Any, x0: float, y0: float, x1: float, y1: float) -> float:
    """Compute text rotation angle from local line segment in display coords."""
    try:
        p0 = ax.transData.transform((x0, y0))
        p1 = ax.transData.transform((x1, y1))
        return float(np.degrees(np.arctan2(p1[1] - p0[1], p1[0] - p0[0])))
    except Exception as err:
        logger.warning("could not map the slope through the display transform (%s); using data space", err)
        dx = x1 - x0
        if abs(dx) < _SLOPE_EPSILON:
            return 0.0
        return float(np.degrees(np.arctan((y1 - y0) / dx)))


def _pick_anchor_on_line(
    ax: Any,
    x_vals: Any,
    y_vals: Any,
    position_mode: str,
) -> tuple[float, float, float] | None:
    """Pick initial anchor and orientation from a visible part of a polyline."""
    x_arr = np.asarray(x_vals, dtype=float)
    y_arr = np.asarray(y_vals, dtype=float)
    valid = np.isfinite(x_arr) & np.isfinite(y_arr)
    x_arr = x_arr[valid]
    y_arr = y_arr[valid]
    if x_arr.size < 2:
        return None

    xlim = ax.get_xlim()
    ylim = ax.get_ylim()
    visible = (
        (x_arr >= min(xlim)) & (x_arr <= max(xlim))
        & (y_arr >= min(ylim)) & (y_arr <= max(ylim))
    )
    vis_idx = np.where(visible)[0]
    if vis_idx.size == 0:
        return None

    mode = _normalize_position_mode(position_mode)

    if mode == 'start':
        # Step a few samples inward so the label doesn't sit right on the
        # viewport boundary where it would be clipped.
        # Allow 0 offset for short visible segments (< 20 points) so the
        # first/last point is never confused with center.
        offset = max(0, len(vis_idx) // 20)
        idx = int(vis_idx[min(offset, len(vis_idx) - 1)])
    elif mode == 'end':
        offset = max(0, len(vis_idx) // 20)
        idx = int(vis_idx[max(0, len(vis_idx) - 1 - offset)])
    else:
        idx = int(vis_idx[len(vis_idx) // 2])

    i0 = max(0, idx - 1)
    i1 = min(len(x_arr) - 1, idx + 1)
    if i0 == i1:
        i1 = min(len(x_arr) - 1, idx + 1)
        i0 = max(0, idx - 1)
    angle = _slope_angle_deg(ax, x_arr[i0], y_arr[i0], x_arr[i1], y_arr[i1])
    return float(x_arr[idx]), float(y_arr[idx]), angle


def position_curve_label(
    ax,
    text_artist,
    *,
    mode=None,
    slope=None,
    intercept=None,
    x_vals=None,
    y_vals=None,
    x_line=None,
    y_line=None,
    age=None,
    age_ma=None,
    label_text=None,
    position_mode='auto',
):
    """Set a visible initial anchor for curve labels; adjustText refines overlap later."""
    if ax is None or text_artist is None:
        return

    line_x = None
    line_y = None
    if mode == 'paleo' or (slope is not None and intercept is not None):
        xlim = ax.get_xlim()
        ylim = ax.get_ylim()
        xlim_min, xlim_max = min(xlim), max(xlim)
        ylim_min, ylim_max = min(ylim), max(ylim)
        # Find x-range where the line passes through the visible y-range.
        if abs(slope) > _SLOPE_EPSILON:
            x_at_ylim_min = (ylim_min - intercept) / slope
            x_at_ylim_max = (ylim_max - intercept) / slope
            x_visible_min = min(x_at_ylim_min, x_at_ylim_max)
            x_visible_max = max(x_at_ylim_min, x_at_ylim_max)
        else:
            x_visible_min, x_visible_max = xlim_min, xlim_max
        # Cover the full xlim range plus the x-interval where the line is
        # visible in y.  This handles both shallow lines (visible segment
        # spans xlim) and steep lines (visible segment lies outside xlim
        # but the line still crosses the viewport rectangle).
        margin = max((x_visible_max - x_visible_min) * 0.3, (xlim_max - xlim_min) * 0.1)
        x_start = min(x_visible_min, xlim_min) - margin
        x_end = max(x_visible_max, xlim_max) + margin
        line_x = np.linspace(x_start, x_end, 200, dtype=float)
        line_y = slope * line_x + intercept
    elif mode == 'curve_left':
        line_x = np.asarray(x_vals if x_vals is not None else [], dtype=float)
        line_y = np.asarray(y_vals if y_vals is not None else [], dtype=float)
    else:
        line_x = np.asarray(x_line if x_line is not None else [], dtype=float)
        line_y = np.asarray(y_line if y_line is not None else [], dtype=float)

    if not _line_visible_in_axes(ax, line_x, line_y):
        text_artist.set_visible(False)
        return

    normalized_mode = _normalize_position_mode(position_mode)
    anchor = _pick_anchor_on_line(ax, line_x, line_y, normalized_mode)
    if anchor is None:
        text_artist.set_visible(False)
        return

    x_anchor, y_anchor, angle = anchor
    text_artist.set_visible(True)
    text_artist.set_position((x_anchor, y_anchor))
    text_artist.set_rotation(angle)
    text_artist.set_rotation_mode('anchor')
    text_artist.set_ha('center')
    text_artist.set_va('center')
    text_artist.set_clip_on(True)
    # Keep mode on artist so adjustText can preserve explicit placement choices.
    text_artist._curve_label_position_mode = normalized_mode

    if label_text is not None:
        text_artist.set_text(label_text)
    elif age_ma is not None:
        text_artist.set_text(f" {age_ma:.0f} Ma")
    elif age is not None:
        text_artist.set_text(f" {age:.0f} Ma")


def _points_of_axes(ax: Any) -> dict[int, tuple[float, float]]:
    """The points drawn on *ax*, so a label avoids the points of the plot it belongs to.

    The single-figure coordinates in the state belong to one figure: with several panels, laying a
    label out against them placed it by another panel's points, and it stayed where it was put when
    this panel was dragged - the reported label that ends up outside the view.
    """
    points: dict[int, tuple[float, float]] = {}
    try:
        for collection in getattr(ax, "collections", []) or []:
            try:
                offsets = collection.get_offsets()
            except Exception as err:
                logger.warning("Could not read a collection's offsets: %s", err)
                continue
            for index in range(len(offsets if offsets is not None else [])):
                try:
                    x, y = float(offsets[index][0]), float(offsets[index][1])
                except (TypeError, ValueError, IndexError):
                    continue
                if np.isfinite(x) and np.isfinite(y):
                    points[index] = (x, y)
    except Exception as err:
        logger.warning("Could not read the points of an axes: %s", err)
    if points:
        return points
    # Nothing drawn on this axes yet: the state's coordinates are better than nothing.
    stored = getattr(app_state, "sample_coordinates", None) or {}
    return dict(stored) if isinstance(stored, dict) else {}


def apply_adjust_text_to_labels(ax: Any, text_artists: list[Any] | None) -> None:
    """Apply adjustText globally for all visible overlay labels."""
    adjust_text = _lazy_import_adjust_text()
    if adjust_text is None or ax is None:
        return

    texts = []
    anchored_texts = []
    for txt in text_artists or []:
        if txt is None:
            continue
        try:
            if not bool(txt.get_visible()):
                continue
        except Exception as err:
            logger.warning("could not read a label's visibility (%s); skipping it", err)
            continue
        mode = _normalize_position_mode(getattr(txt, '_curve_label_position_mode', 'auto'))
        if mode == 'auto':
            texts.append(txt)
        else:
            anchored_texts.append(txt)

    # Explicit start/center/end labels are user-anchored and should not be auto-repositioned.
    if not texts and anchored_texts:
        return

    if len(texts) < 2:
        return

    if bool(app_state.adjust_text_in_progress):
        return

    static_points = []
    sample_coords = _points_of_axes(ax)
    if isinstance(sample_coords, dict):
        # Only include points that are inside the current viewport so
        # adjustText avoids visible data rather than wasting budget on
        # off-screen coordinates.
        xlim = ax.get_xlim()
        ylim = ax.get_ylim()
        xlo, xhi = min(xlim), max(xlim)
        ylo, yhi = min(ylim), max(ylim)
        for (sx, sy) in sample_coords.values():
            try:
                if xlo <= float(sx) <= xhi and ylo <= float(sy) <= yhi:
                    static_points.append((float(sx), float(sy)))
            except (TypeError, ValueError):
                continue

    if len(static_points) > 800:
        idx = np.linspace(0, len(static_points) - 1, 800, dtype=int)
        static_points = [static_points[i] for i in idx]

    x_static = None
    y_static = None
    if static_points:
        arr = np.asarray(static_points, dtype=float)
        if arr.ndim == 2 and arr.shape[1] == 2:
            finite = np.isfinite(arr[:, 0]) & np.isfinite(arr[:, 1])
            arr = arr[finite]
            if arr.size:
                x_static = arr[:, 0]
                y_static = arr[:, 1]

    force_text, force_static, expand, iter_lim, time_lim = _resolve_adjust_text_settings()
    # adjustText warns "faster will be used" when both limits are set and
    # the 0.25 s default time limit always wins, making the iteration-limit
    # control dead. Pass only one: the time limit when the user explicitly
    # changed it, otherwise the iteration limit.
    use_time_limit = time_lim != 0.25

    target_x = []
    target_y = []
    for txt in texts:
        try:
            x0, y0 = txt.get_position()
            target_x.append(float(x0))
            target_y.append(float(y0))
        except Exception as err:
            logger.warning("could not read a label position (%s); skipping the adjustment for these labels", err)
            target_x = []
            target_y = []
            break

    try:
        state_gateway.set_adjust_text_in_progress(True)
        adjust_kwargs: dict[str, Any] = {
            'ax': ax,
            'x': x_static,
            'y': y_static,
            'target_x': target_x or None,
            'target_y': target_y or None,
            'only_move': {'text': 'xy', 'static': 'xy', 'explode': 'xy', 'pull': 'xy'},
            'ensure_inside_axes': True,
            'force_text': force_text,
            'force_static': force_static,
            'force_pull': (0.04, 0.06),
            'expand': expand,
            'expand_axes': False,
            'avoid_self': True,
            'prevent_crossings': True,
            'arrowprops': None,
        }
        if use_time_limit:
            adjust_kwargs['time_lim'] = time_lim
        else:
            adjust_kwargs['iter_lim'] = iter_lim
        adjust_text(texts, **adjust_kwargs)
    except Exception as err:
        logger.warning("apply_adjust_text_to_labels failed: %s", err)
    finally:
        state_gateway.set_adjust_text_in_progress(False)
