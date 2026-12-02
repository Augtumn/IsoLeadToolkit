"""Style helpers for plotting (facade)."""
from __future__ import annotations
import logging

from typing import Any

from core import app_state
from .event_bridge import refresh_selection_overlay_safe
from .styling.core import _apply_current_style, _apply_axis_text_style, _enforce_plot_style
from .styling.legend import _legend_columns_for_layout, _legend_layout_config, _style_legend
from .styling.overlays import refresh_overlay_styles, refresh_overlay_visibility

logger = logging.getLogger(__name__)

_last_style_params: dict[str, Any] = {}

def configure_constrained_layout(
    fig: Any,
    *,
    w_pad: float = 0.02,
    h_pad: float = 0.02,
    wspace: float = 0.02,
    hspace: float = 0.02,
) -> None:
    """Configure constrained layout using modern engine API with fallback."""
    if fig is None:
        return

    try:
        set_layout_engine = getattr(fig, 'set_layout_engine', None)
        get_layout_engine = getattr(fig, 'get_layout_engine', None)
        if callable(set_layout_engine):
            set_layout_engine('constrained')
            if callable(get_layout_engine):
                layout_engine = get_layout_engine()
                if layout_engine is not None:
                    engine_set = getattr(layout_engine, 'set', None)
                    if callable(engine_set):
                        engine_set(
                            w_pad=w_pad,
                            h_pad=h_pad,
                            wspace=wspace,
                            hspace=hspace,
                        )
            return
    except Exception as err:
        logger.warning("configure_constrained_layout failed: %s", err)

    try:
        fig.set_constrained_layout(True)
        fig.set_constrained_layout_pads(
            w_pad=w_pad,
            h_pad=h_pad,
            wspace=wspace,
            hspace=hspace,
        )
    except Exception as err:
        logger.warning("configure_constrained_layout failed: %s", err)


def fit_figure_to_canvas(figure: Any, canvas: Any) -> None:
    """Let a figure fill the widget that shows it.

    matplotlib never resizes a figure to its canvas: a figure created at 5.2 x 4.2 inches stays
    that size however large the window grows, so a maximised panel drew a small plot centred in
    a large white field. The figure takes the canvas size in inches on every resize, and once at
    once so the first paint is already right.

    ``forward=False`` keeps ``set_size_inches`` from emitting the resize it is answering.
    """
    if figure is None or canvas is None:
        return

    def _fit(_event=None) -> None:
        try:
            width = max(int(canvas.width()), 1) / float(figure.dpi)
            height = max(int(canvas.height()), 1) / float(figure.dpi)
            current_width, current_height = figure.get_size_inches()
            if abs(current_width - width) < 1e-3 and abs(current_height - height) < 1e-3:
                return
            figure.set_size_inches(width, height, forward=False)
        except Exception as err:
            logger.warning("Could not fit the figure to its canvas: %s", err)

    try:
        canvas.mpl_connect("resize_event", _fit)
    except Exception as err:
        logger.warning("Could not follow the canvas size: %s", err)
        return
    _fit()


def refresh_plot_style() -> None:
    """Refresh plot styling without recomputing embeddings."""
    _apply_current_style()

    axes = []
    for record in list(app_state.plot_panel_windows or []):
        panel_axes = record.get("axes") if isinstance(record, dict) else None
        if panel_axes is not None and panel_axes not in axes:
            axes.append(panel_axes)
    if not axes:
        # A single-figure window: the state's figure and axes are the only ones there are.
        ax = app_state.ax
        fig = app_state.fig
        if fig is not None:
            axes.extend(list(getattr(fig, 'axes', [])))
        if ax is not None and ax not in axes:
            axes.append(ax)

    for target_ax in axes:
        _enforce_plot_style(target_ax)
        _apply_axis_text_style(target_ax)
        _style_legend(target_ax.get_legend(), show_marginal_kde=app_state.show_marginal_kde)
        # Every panel carries its own title, so the title is kept responsive in all of them.
        try:
            show_title = bool(app_state.show_plot_title)
            title_pad = float(app_state.title_pad)
            current_title = app_state.current_plot_title or target_ax.get_title()
            if show_title:
                target_ax.set_title(current_title, pad=title_pad)
            else:
                target_ax.set_title("")
        except Exception as err:
            logger.warning("refresh_plot_style failed: %s", err)

    try:
        base_size = app_state.plot_marker_size
        base_alpha = app_state.plot_marker_alpha
        edgecolor = app_state.scatter_edgecolor
        edgewidth = app_state.scatter_edgewidth
        show_edge = bool(app_state.scatter_show_edge)
        resolved_edgecolor = edgecolor if show_edge else 'none'
        resolved_edgewidth = edgewidth if show_edge else 0.0

        current_params = {
            'size': base_size,
            'alpha': base_alpha,
            'edgecolor': resolved_edgecolor,
            'edgewidth': resolved_edgewidth,
        }

        if current_params != _last_style_params:
            for sc in list(app_state.scatter_collections):
                if sc is None:
                    continue
                try:
                    # matplotlib >=3.10 rejects scalar sizes (len() of 0-d
                    # array raises TypeError); broadcast to per-point sizes.
                    sc.set_sizes([base_size] * len(sc.get_offsets()))
                    sc.set_alpha(base_alpha)
                    sc.set_edgecolor(resolved_edgecolor)
                    sc.set_linewidths(resolved_edgewidth)
                except Exception as err:
                    logger.warning("refresh_plot_style failed: %s", err)
            _last_style_params.update(current_params)
    except Exception as err:
        logger.warning("refresh_plot_style failed: %s", err)

    try:
        if app_state.selected_indices:
            refresh_selection_overlay_safe()
    except Exception as err:
        logger.warning("refresh_plot_style failed: %s", err)

    # Every panel is repainted: the state's figure used to be the one drawn, which is a single
    # panel, so a style change reached that one only.
    from visualization.events import repaint_panels

    repaint_panels()


# refresh_overlay_styles and refresh_overlay_visibility are re-exported from styling.overlays.
