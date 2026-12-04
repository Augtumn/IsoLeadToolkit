"""KDE helpers for plotting."""
import logging
import weakref
from typing import Any

import numpy as np

import visualization.plotting.kde_common as kde_common
from scipy.stats import gaussian_kde

from core import app_state, state_gateway
from visualization.line_styles import ensure_line_style
from .style import configure_constrained_layout

logger = logging.getLogger(__name__)

# constrained_layout cannot coexist with axes_grid1 divider axes; it is disabled while marginal KDE axes
# are attached and restored on clear. Both facts belong to a figure, not to the module: two panels are two
# figures, and one flag plus one list meant the second panel to draw removed the first panel's axes and
# re-enabled its layout, so only one panel could ever show a marginal KDE.
_constrained_layout_disabled: "weakref.WeakSet" = weakref.WeakSet()
_marginal_axes_for_figure: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
#: The divider axes of each *axes*, which is not the same thing as the figure's: a composed figure
#: holds two panels, and recording only the figure meant the second panel's clear removed the first
#: panel's strips - so the first panel stayed shrunk with nothing above it.
_marginal_axes_for_axes: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()

# Default maximum number of points per group for KDE sampling
_KDE_MAX_POINTS_DEFAULT = 5000
_KDE_BW_ADJUST_DEFAULT = 1.0
_KDE_BANDWIDTH_DEFAULT = 0.0
_KDE_MAX_POINTS_FLOOR, _KDE_MAX_POINTS_CEILING = 200, 50000
_KDE_CUT_MAX = 5.0
_KDE_CUT_DEFAULT = 1.0
_KDE_MIN_STD = 1e-12
_KDE_BW_ADJUST_MIN = 0.05
_KDE_BW_ADJUST_MAX = 5.0
_KDE_BW_MIN = 0.01
_KDE_KERNEL_DEFAULT = "gaussian"
_KDE_AUTO_BW_METHOD_DEFAULT = "scott"
_KDE_ALLOWED_KERNELS = (
    "gaussian",
    "tophat",
    "epanechnikov",
    "exponential",
    "linear",
    "cosine",
)
_KDE_ALLOWED_AUTO_BW_METHODS = ("scott", "silverman")

KernelDensity = None
_kernel_density_import_checked = False

sns = None
_seaborn_import_checked = False


def lazy_import_seaborn():
    """Lazy import seaborn for KDE overlay rendering.

    Exposed on the ``kde_utils`` module so callers (rendering/kde.py,
    rendering/raw/plot2d.py) can do ``kde_utils.lazy_import_seaborn()`` and
    then use ``kde_utils.sns``. Without this the KDE overlays fail
    silently with an AttributeError swallowed by their try/except blocks.
    """
    global sns, _seaborn_import_checked
    if sns is None and not _seaborn_import_checked:
        _seaborn_import_checked = True
        try:
            import seaborn as _sns
            sns = _sns
        except Exception as exc:
            logger.warning("Failed to import seaborn for KDE overlays: %s", exc)
    return sns


def _lazy_import_kernel_density():
    """Lazy import sklearn KernelDensity for optional non-Gaussian kernels."""
    global KernelDensity, _kernel_density_import_checked
    if KernelDensity is None and not _kernel_density_import_checked:
        _kernel_density_import_checked = True
        try:
            from sklearn.neighbors import KernelDensity as _KernelDensity

            KernelDensity = _KernelDensity
        except Exception as exc:
            logger.warning("Failed to import sklearn KernelDensity: %s", exc)
    return KernelDensity


def _resolve_kernel_name(value: Any) -> str:
    kernel = str(value or _KDE_KERNEL_DEFAULT).strip().lower()
    return kernel if kernel in _KDE_ALLOWED_KERNELS else _KDE_KERNEL_DEFAULT


def _resolve_auto_bandwidth_method(value: Any) -> str:
    """Bandwidth rule name; the vocabulary lives in kde_common."""
    return kde_common.resolve_rule(value)


def _resolve_marginal_bandwidth_method() -> str:
    """The bandwidth rule for the marginal curves.

    Follows the main KDE, so choosing a rule there (Scott, Silverman or LSCV) smooths the
    marginals the same way instead of leaving the two parameter families to drift apart. An
    explicit marginal setting still takes precedence, and the marginal keeps its own
    bw_adjust / absolute bandwidth because the curves are a different size on screen.
    """
    main_rule = _resolve_bw_method(app_state.kde_bw_method)
    explicit = str(app_state.marginal_kde_auto_bandwidth_method or "").strip().lower()
    if explicit in ("", "auto", "default"):
        return main_rule
    # A value equal to the fallback is style state left over from before this option existed,
    # not a choice: if the joint density uses something else deliberately, follow it.
    if explicit == str(_KDE_AUTO_BW_METHOD_DEFAULT).strip().lower():
        return main_rule
    return _resolve_auto_bandwidth_method(explicit)


def _resolve_kernel_bandwidth(
    data: np.ndarray,
    *,
    bw_adjust: float,
    bandwidth: float,
    auto_bandwidth_method: str,
) -> float:
    """Bandwidth for a 1-D curve: kde_common owns the arithmetic."""
    return kde_common.bandwidth_for(
        auto_bandwidth_method,
        data,
        bw_adjust=bw_adjust,
        absolute=bandwidth,
        dim=1,
    )


def _to_float_array(values) -> np.ndarray:
    """Finite float array for KDE calculation."""
    return kde_common.finite_float_array(values)


def _resolve_bw_method(value: Any) -> str:
    """The shared bandwidth rule: 'scott', 'silverman' or 'lscv'.

    'lscv' selects the bandwidth by least-squares cross-validation (see kde_bandwidth); it is
    resolved to a number before seaborn is called, which only accepts the two rules of thumb
    or a scalar factor.
    """
    name = str(value or "scott").strip().lower()
    return name if name in ("scott", "silverman", "lscv") else "scott"


def kde_compute_kwargs() -> dict[str, Any]:
    """2D KDE computation options, read from app state."""
    # The callable form matters here: seaborn builds one KDE per hue group and scipy calls the
    # method with that group's data, so LSCV is solved per group rather than once for all.
    bw_method: Any = kde_common.scipy_bw_method(app_state.kde_bw_method)
    kwargs: dict[str, Any] = {
        "bw_adjust": kde_common.clamp_bw_adjust(app_state.kde_bw_adjust),
        "bw_method": bw_method,
        "gridsize": max(32, min(int(app_state.kde_gridsize), 1024)),
        "thresh": max(0.001, min(float(app_state.kde_thresh), 1.0)),
        "common_norm": bool(app_state.kde_common_norm),
        "warn_singular": bool(app_state.kde_warn_singular),
    }
    clip_min = app_state.kde_clip_min
    clip_max = app_state.kde_clip_max
    if clip_min is not None or clip_max is not None:
        low = float(clip_min) if clip_min is not None else -np.inf
        high = float(clip_max) if clip_max is not None else np.inf
        if high > low:
            kwargs["clip"] = (low, high)
    return kwargs


def _estimate_density_curve(
    values,
    *,
    bw_adjust: float,
    bandwidth: float,
    kernel: str,
    auto_bandwidth_method: str,
    gridsize: int,
    cut: float,
    log_transform: bool,
    clip_min: float | None = None,
    clip_max: float | None = None,
    cumulative: bool = False,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Estimate a 1D density (or cumulative) curve within optional clip bounds."""
    data = _to_float_array(values)
    if data.size < 2:
        return None
    if clip_min is not None or clip_max is not None:
        if clip_min is not None and clip_max is not None and float(clip_max) <= float(clip_min):
            return None
        keep = np.ones(data.shape, dtype=bool)
        if clip_min is not None:
            keep &= data >= float(clip_min)
        if clip_max is not None:
            keep &= data <= float(clip_max)
        data = data[keep]
        if data.size < 2:
            return None
    if np.nanstd(data) <= _KDE_MIN_STD:
        return None

    kernel_name = _resolve_kernel_name(kernel)
    auto_bw_method = _resolve_auto_bandwidth_method(auto_bandwidth_method)
    # scipy takes 'scott', 'silverman', a scalar or a callable - not 'lscv'. Passing the name
    # raised, the exception was swallowed by the except below, and the curve came back as None.
    auto_bw_method = kde_common.scipy_bw_method(auto_bw_method)
    bandwidth_value = max(0.0, float(bandwidth))

    try:
        std = float(np.nanstd(data))
        left = float(np.nanmin(data) - max(0.0, float(cut)) * std)
        right = float(np.nanmax(data) + max(0.0, float(cut)) * std)
        if clip_min is not None:
            left = max(left, float(clip_min))
        if clip_max is not None:
            right = min(right, float(clip_max))
        if not np.isfinite(left) or not np.isfinite(right) or right <= left:
            return None

        grid = np.linspace(left, right, int(max(32, gridsize)))
        density = None

        if kernel_name == _KDE_KERNEL_DEFAULT and bandwidth_value <= 0.0:
            kde = gaussian_kde(data)
            kde.set_bandwidth(bw_method=auto_bw_method)
            kde.set_bandwidth(bw_method=max(0.05, kde.factor * float(max(0.05, bw_adjust))))
            density = kde(grid)
        else:
            kernel_density_cls = _lazy_import_kernel_density()
            if kernel_density_cls is None:
                return None

            kde = kernel_density_cls(
                bandwidth=_resolve_kernel_bandwidth(
                    data,
                    bw_adjust=bw_adjust,
                    bandwidth=bandwidth_value,
                    auto_bandwidth_method=_resolve_auto_bandwidth_method(auto_bandwidth_method),
                ),
                kernel=kernel_name,
            )
            kde.fit(data.reshape(-1, 1))
            density = np.exp(kde.score_samples(grid.reshape(-1, 1)))

        density = np.clip(density, 0.0, None)
        if cumulative:
            # Integrate the curve to a CDF normalised to 1 so the marginal
            # panel can read cumulative probability instead of density.
            dx = float(grid[1] - grid[0]) if grid.size > 1 else 0.0
            total = float(np.nansum(density)) * dx
            density = np.cumsum(density) * dx / total if total > 0.0 else density
        elif log_transform:
            # Log + per-curve normalization prevents narrow spikes from dominating.
            density = np.log1p(density)
            peak = float(np.nanmax(density))
            if np.isfinite(peak) and peak > 0.0:
                density = density / peak
        return grid, density
    except Exception:
        return None


def _normalize_density_curve(density: np.ndarray) -> np.ndarray:
    """Scale a density curve to a peak of 1.0 (per-curve normalization).

    Marginal KDE axes share one y-scale; without normalization a group whose
    data is extremely concentrated produces a huge density spike that flattens
    every other group's curve against the axis bottom. Normalizing each curve
    to its own peak keeps all shapes comparable. Idempotent when the curve is
    already peak-normalized (e.g. after the log-transform path).
    """
    if density is None or density.size == 0:
        return density
    peak = float(np.nanmax(density))
    if not np.isfinite(peak) or peak <= 0.0:
        return density
    return density / peak


def _robust_peak_limit(peaks: list[float]) -> float:
    """Y-limit that contains the typical curves but clips extreme spikes.

    Uses the box-plot rule on the per-group density peaks: the upper limit
    is ``Q3 + 1.5 * IQR`` (when there is enough spread), so a tightly
    concentrated group's enormous spike no longer flattens every other
    curve, while normal groups keep their true relative density.
    """
    finite = [float(p) for p in peaks if np.isfinite(p) and p > 0.0]
    if not finite:
        return 1.0
    if len(finite) == 1:
        return float(finite[0])
    q75, q25 = np.percentile(finite, [75, 25])
    iqr = float(q75 - q25)
    if iqr <= 0.0:
        # All peaks equal (or nearly so): no outlier to clip.
        return float(np.max(finite))
    limit = float(q75 + 1.5 * iqr)
    if limit <= 0.0 or not np.isfinite(limit):
        return float(np.max(finite))
    return max(limit, float(np.max(finite)) * 0.05)


def marginal_axes_attached_to(fig: Any) -> bool:
    """True when *fig* carries the divider axes that cannot coexist with constrained layout.

    The bookkeeping of which figure holds marginals is this module's; a renderer that wants to turn
    constrained layout back on has to ask, because doing it while they are attached collapses them to zero.
    """
    if fig is None:
        return False
    if fig in _marginal_axes_for_figure:
        return True
    return any(getattr(axes, "figure", None) is fig for axes in list(_marginal_axes_for_axes))


def clear_marginal_axes(ax: Any) -> None:
    """Remove the marginal axes belonging to *ax*.

    The caller names the panel it is clearing. It used to take no argument and clear one list held on the
    application, so the second panel to render deleted the first panel's marginal axes.
    """
    fig = getattr(ax, 'figure', None) if ax is not None else None
    axes = _marginal_axes_for_axes.pop(ax, None) if ax is not None else None
    if fig is not None:
        recorded = _marginal_axes_for_figure.get(fig)
        if recorded is not None and recorded == axes:
            # The figure's mirror follows this panel, so it goes with the pair.
            _marginal_axes_for_figure.pop(fig, None)
        elif axes is None and recorded is not None:
            # No per-panel record: adopt the figure's pair only when this panel is the only one
            # that could own it. A composed figure holds two, and taking the pair here is what
            # removed the other panel's strips.
            others = [axes_now for axes_now in getattr(fig, 'axes', []) if axes_now not in recorded]
            if len(others) <= 1:
                axes = recorded
                _marginal_axes_for_figure.pop(fig, None)
    for marginal in axes or ():
        try:
            marginal.remove()
        except Exception as err:
            logger.warning("clear_marginal_axes failed: %s", err)
    still_attached = marginal_axes_attached_to(fig)
    if fig is not None and fig in _constrained_layout_disabled and not still_attached:
        _constrained_layout_disabled.discard(fig)
        try:
            configure_constrained_layout(fig)
        except Exception as err:
            logger.warning("clear_marginal_axes failed: %s", err)
    # The state mirrors the panel in force, which is what the export path snapshots and restores.
    state_gateway.set_marginal_axes(None)


def _figure_uses_constrained_layout(fig: Any) -> bool:
    """Detect whether a figure has constrained layout enabled."""
    if fig is None:
        return False
    try:
        engine = fig.get_layout_engine()
        if engine is not None:
            return True
    except Exception as err:
        logger.warning("_figure_uses_constrained_layout failed: %s", err)
    try:
        return bool(fig.get_constrained_layout())
    except Exception:
        return False


def _set_figure_constrained_layout(fig: Any, enabled: bool) -> None:
    """Enable/disable constrained layout (both API generations)."""
    try:
        if hasattr(fig, 'set_layout_engine'):
            fig.set_layout_engine('constrained' if enabled else 'none')
            return
    except Exception as err:
        logger.warning("_set_figure_constrained_layout failed: %s", err)
    try:
        fig.set_constrained_layout(enabled)
    except Exception as err:
        logger.warning("_set_figure_constrained_layout failed: %s", err)


def draw_marginal_kde(
    ax: Any,
    df_plot: Any,
    group_col: str,
    palette: dict[str, str],
    unique_cats: list[str],
    x_col: str = '_emb_x',
    y_col: str = '_emb_y',
) -> None:
    """Draw marginal KDEs on top/right axes for 2D plots."""
    if app_state.ax is not None and hasattr(app_state.ax, "set_ternary_lim"):
        # Marginals need rectangular top/right axes; a ternary simplex has none, and
        # attaching Cartesian twins produced wrong or empty axes.
        logger.info("Marginal KDE is not available for ternary plots; skipping.")
        return
    try:
        from mpl_toolkits.axes_grid1 import make_axes_locatable
    except Exception as import_err:
        logger.warning("Failed to import KDE dependencies: %s", import_err)
        return

    # Divider axes are incompatible with constrained layout (axes collapse
    # to zero and matplotlib warns on every draw). Disable it for as long as
    # the marginal axes are attached; clear_marginal_axes restores it.
    fig = getattr(ax, 'figure', None) if ax is not None else None
    if _figure_uses_constrained_layout(fig):
        _set_figure_constrained_layout(fig, False)
        _constrained_layout_disabled.add(fig)

    max_points = int(app_state.marginal_kde_max_points)

    rng = np.random.default_rng(42)

    divider = make_axes_locatable(ax)
    top_size = float(app_state.marginal_kde_top_size)
    right_size = float(app_state.marginal_kde_right_size)
    top_size = max(5.0, min(top_size, 40.0))
    right_size = max(5.0, min(right_size, 40.0))

    ax_top = divider.append_axes("top", size=f"{top_size:.0f}%", pad=0.06, sharex=ax)
    ax_right = divider.append_axes("right", size=f"{right_size:.0f}%", pad=0.06, sharey=ax)

    style = ensure_line_style(
        app_state,
        'marginal_kde_curve',
        {
            'color': None,
            'linewidth': 1.0,
            'linestyle': '-',
            'alpha': 0.25,
            'fill': True,
            'bw_adjust': float(app_state.marginal_kde_bw_adjust),
            'bandwidth': float(app_state.marginal_kde_bandwidth or 0.0),
            'kernel': _resolve_kernel_name(app_state.marginal_kde_kernel),
            'auto_bandwidth_method': _resolve_marginal_bandwidth_method(),
            'gridsize': int(app_state.marginal_kde_gridsize),
            'cut': float(app_state.marginal_kde_cut),
            'log_transform': bool(app_state.marginal_kde_log_transform),
            'clip_min': app_state.marginal_kde_clip_min,
            'clip_max': app_state.marginal_kde_clip_max,
            'cumulative': bool(app_state.marginal_kde_cumulative),
        }
    )
    kde_alpha = float(style.get('alpha', 0.25))
    kde_linewidth = float(style.get('linewidth', 1.0))
    kde_fill = bool(style.get('fill', True))
    # gridsize comes from app_state: the marginal style used to carry a duplicate seed
    # (bootstrap), which is what made the dialog's marginal_kde_gridsize inert.
    gridsize = kde_common.clamp_gridsize(app_state.marginal_kde_gridsize)
    bw_adjust = kde_common.clamp_bw_adjust(style.get('bw_adjust', _KDE_BW_ADJUST_DEFAULT))
    bandwidth = max(0.0, min(float(style.get('bandwidth', _KDE_BANDWIDTH_DEFAULT) or 0.0), 10.0))
    kernel = _resolve_kernel_name(style.get('kernel', _KDE_KERNEL_DEFAULT))
    auto_bandwidth_method = _resolve_auto_bandwidth_method(
        style.get('auto_bandwidth_method') or _resolve_marginal_bandwidth_method()
    )
    clip_min = style.get('clip_min')
    clip_max = style.get('clip_max')
    cumulative = bool(style.get('cumulative', False))
    cut = max(0.0, min(float(style.get('cut', _KDE_CUT_DEFAULT)), _KDE_CUT_MAX))
    log_transform = bool(style.get('log_transform', False))
    max_points = max(_KDE_MAX_POINTS_FLOOR, min(max_points, _KDE_MAX_POINTS_CEILING))

    logger.info(
        "Marginal KDE: rule=%s, absolute bandwidth=%s, bw_adjust=%.2f, gridsize=%d.",
        auto_bandwidth_method,
        f"{bandwidth:g}" if bandwidth > 0.0 else "none (rule decides)",
        bw_adjust,
        gridsize,
    )

    x_peaks: list[float] = []
    y_peaks: list[float] = []

    for cat in unique_cats:
        subset = df_plot[df_plot[group_col] == cat]
        if subset.empty:
            continue
        if x_col not in subset.columns or y_col not in subset.columns:
            continue
        xs = subset[x_col].to_numpy(dtype=float, copy=False)
        ys = subset[y_col].to_numpy(dtype=float, copy=False)

        if max_points > 0 and len(xs) > max_points:
            sample_idx = rng.choice(len(xs), size=max_points, replace=False)
            xs = xs[sample_idx]
            ys = ys[sample_idx]

        if len(xs) > 1:
            curve_x = _estimate_density_curve(
                xs,
                bw_adjust=bw_adjust,
                bandwidth=bandwidth,
                kernel=kernel,
                auto_bandwidth_method=auto_bandwidth_method,
                gridsize=gridsize,
                cut=cut,
                log_transform=log_transform,
                clip_min=clip_min,
                clip_max=clip_max,
                cumulative=cumulative,
            )
            if curve_x is not None:
                grid_x, density_x = curve_x
                # Keep the true density (relative heights preserved); the
                # y-limit below clips extreme spikes so one tightly grouped
                # category cannot flatten every other curve.
                x_peaks.append(float(np.nanmax(density_x)))
                try:
                    ax_top.plot(
                        grid_x,
                        density_x,
                        color=palette[cat],
                        linewidth=kde_linewidth,
                        alpha=kde_alpha,
                        linestyle='-'
                    )
                    if kde_fill:
                        ax_top.fill_between(
                            grid_x,
                            0.0,
                            density_x,
                            color=palette[cat],
                            alpha=min(kde_alpha * 0.75, 0.85),
                        )
                except Exception as kde_err:
                    logger.warning("Marginal KDE X failed for %s: %s", cat, kde_err)
        if len(ys) > 1:
            curve_y = _estimate_density_curve(
                ys,
                bw_adjust=bw_adjust,
                bandwidth=bandwidth,
                kernel=kernel,
                auto_bandwidth_method=auto_bandwidth_method,
                gridsize=gridsize,
                cut=cut,
                log_transform=log_transform,
                clip_min=clip_min,
                clip_max=clip_max,
                cumulative=cumulative,
            )
            if curve_y is not None:
                grid_y, density_y = curve_y
                # True density preserved; the x-limit below clips spikes.
                y_peaks.append(float(np.nanmax(density_y)))
                try:
                    ax_right.plot(
                        density_y,
                        grid_y,
                        color=palette[cat],
                        linewidth=kde_linewidth,
                        alpha=kde_alpha,
                        linestyle='-'
                    )
                    if kde_fill:
                        ax_right.fill_betweenx(
                            grid_y,
                            0.0,
                            density_y,
                            color=palette[cat],
                            alpha=min(kde_alpha * 0.75, 0.85),
                        )
                except Exception as kde_err:
                    logger.warning("Marginal KDE Y failed for %s: %s", cat, kde_err)

    # Clip extreme spikes on the shared marginal axes so a tightly grouped
    # category cannot flatten every other curve, while typical groups keep
    # their true relative density (baseline stays at 0).
    try:
        ax_top.set_ylim(0.0, _robust_peak_limit(x_peaks))
        ax_right.set_xlim(0.0, _robust_peak_limit(y_peaks))
    except Exception as limit_err:
        logger.warning("Failed to set marginal KDE limits: %s", limit_err)

    # Keep marginal panels visually clean: no ticks or tick marks.
    # NOTE: marginal axes share x/y with the main axes. Do not call
    # set_xticks/set_yticks here, or shared main-axis ticks will be cleared.
    ax_top.tick_params(axis='both', which='both', bottom=False, top=False, left=False, right=False, labelbottom=False, labeltop=False, labelleft=False, labelright=False, length=0)
    ax_right.tick_params(axis='both', which='both', bottom=False, top=False, left=False, right=False, labelbottom=False, labeltop=False, labelleft=False, labelright=False, length=0)
    ax_top.grid(False)
    ax_right.grid(False)
    ax_top.set_xlabel("")
    ax_top.set_ylabel("")
    ax_right.set_xlabel("")
    ax_right.set_ylabel("")
    ax_top.set_facecolor("none")
    ax_right.set_facecolor("none")
    ax_top.set_frame_on(False)
    ax_right.set_frame_on(False)
    try:
        ax_top.patch.set_visible(False)
        ax_right.patch.set_visible(False)
    except Exception as err:
        logger.warning("draw_marginal_kde failed: %s", err)
    for spine in ax_top.spines.values():
        spine.set_visible(False)
    for spine in ax_right.spines.values():
        spine.set_visible(False)

    if fig is not None:
        _marginal_axes_for_figure[fig] = (ax_top, ax_right)
    try:
        _marginal_axes_for_axes[ax] = (ax_top, ax_right)
    except Exception as err:
        logger.warning("Could not record the marginal axes of the panel: %s", err)
    state_gateway.set_marginal_axes((ax_top, ax_right))
    # NOTE: constrained layout stays OFF while the divider axes exist (see
    # the disable block at the top of this function); clear_marginal_axes
    # re-enables it. Re-enabling here would warn on every draw.
