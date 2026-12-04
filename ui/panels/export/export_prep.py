"""Shared helper methods for export panel."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from PyQt5.QtCore import Qt

from matplotlib.colors import to_hex

from application import (
    build_image_export_profile,
    fallback_export_rc,
    normalize_export_target,
    resolve_image_save_options,
    save_export_figure,
)
from core import CONFIG, app_state, state_gateway

#: Methods this class expects from the classes it is composed with
#: (explicit interface, UI review item I).
REQUIRES_ExportPanelPrepMixin = (
    "_attach_preview_label_state",
    "_fallback_export_rc",
    "_is_scienceplots_available",
    "_normalize_export_legends",
)

logger = logging.getLogger(__name__)
_LEGEND_BBOX_POINT_EPSILON = 1e-9

class ExportPanelPrepMixin:
    """Prepare the figure/columns to export (mode rendering, axis view, palettes)."""

    def _resolve_group_col(self) -> str | None:
        """Resolve group column using current state fallback rules."""
        group_col = app_state.last_group_col
        group_cols = list(app_state.group_cols)
        if not group_col or group_col not in group_cols:
            if group_cols:
                return group_cols[0]
            return None
        return group_col

    def _default_numeric_cols(self) -> list[str]:
        """Return numeric data columns available in current dataframe."""
        df_global = app_state.df_global
        if df_global is None:
            return []
        data_cols = list(app_state.data_cols)
        return [c for c in data_cols if c in df_global.columns]

    def _resolve_2d_cols(self) -> list[str]:
        """Return valid 2D column selection with fallback defaults."""
        available = self._default_numeric_cols()
        selected = [c for c in list(app_state.selected_2d_cols) if c in available]
        if len(selected) >= 2:
            return selected[:2]
        return available[:2]

    def _resolve_3d_cols(self) -> list[str]:
        """Return valid 3D column selection with fallback defaults."""
        available = self._default_numeric_cols()
        selected = [c for c in list(app_state.selected_3d_cols) if c in available]
        if len(selected) >= 3:
            return selected[:3]
        return available[:3]

    def _render_current_mode_sync(self, point_size: int | None = None) -> bool:
        """Render current mode synchronously onto app_state.fig/app_state.ax."""
        from visualization.plotting import plot_2d_data, plot_3d_data, plot_embedding

        render_mode = str(app_state.render_mode or '')
        group_col = self._resolve_group_col()
        if not group_col:
            logger.warning("No group column available for image export")
            return False

        size = int(point_size if point_size is not None else app_state.point_size)

        if render_mode == '2D':
            cols_2d = self._resolve_2d_cols()
            if len(cols_2d) != 2:
                return False
            is_kde = bool(app_state.show_kde or getattr(app_state, 'show_2d_kde', False))
            return bool(plot_2d_data(group_col, cols_2d, size=size, show_kde=is_kde))

        if render_mode == '3D':
            cols_3d = self._resolve_3d_cols()
            if len(cols_3d) != 3:
                return False
            return bool(plot_3d_data(group_col, cols_3d, size=size))

        mode_normalized = str(render_mode).strip().upper()
        if mode_normalized == 'TSNE':
            expected_embedding_type = 'tSNE'
        elif mode_normalized == 'ROBUSTPCA':
            expected_embedding_type = 'RobustPCA'
        else:
            expected_embedding_type = render_mode

        cached_embedding = app_state.last_embedding
        cached_type = app_state.last_embedding_type
        use_cached_embedding = (
            cached_embedding is not None
            and str(cached_type or '') == str(expected_embedding_type)
        )

        precomputed_meta = {
            'last_pca_variance': app_state.last_pca_variance,
            'last_pca_components': app_state.last_pca_components,
            'current_feature_names': app_state.current_feature_names,
        }

        return bool(
            plot_embedding(
                group_col,
                render_mode,
                umap_params=app_state.umap_params,
                tsne_params=app_state.tsne_params,
                pca_params=app_state.pca_params,
                robust_pca_params=app_state.robust_pca_params,
                size=size,
                precomputed_embedding=cached_embedding if use_cached_embedding else None,
                precomputed_meta=precomputed_meta if use_cached_embedding else None,
            )
        )

    @staticmethod
    def _capture_axis_view(ax) -> dict | None:
        """Capture axis limits and camera so export matches current view."""
        if ax is None:
            return None
        try:
            view = {
                'is3d': getattr(ax, 'name', '') == '3d',
                'xlim': ax.get_xlim(),
                'ylim': ax.get_ylim(),
            }
            if view['is3d']:
                view['zlim'] = ax.get_zlim()
                view['elev'] = getattr(ax, 'elev', None)
                view['azim'] = getattr(ax, 'azim', None)
            return view
        except Exception:
            return None

    @staticmethod
    def _apply_axis_view(ax, view: dict | None) -> None:
        """Apply previously captured axis view when axes are compatible."""
        if ax is None or not view:
            return
        try:
            is3d_now = getattr(ax, 'name', '') == '3d'
            if bool(view.get('is3d', False)) != is3d_now:
                return
            ax.set_xlim(view['xlim'])
            ax.set_ylim(view['ylim'])
            if is3d_now and 'zlim' in view:
                ax.set_zlim(view['zlim'])
                elev = view.get('elev')
                azim = view.get('azim')
                if elev is not None or azim is not None:
                    ax.view_init(
                        elev=elev if elev is not None else getattr(ax, 'elev', None),
                        azim=azim if azim is not None else getattr(ax, 'azim', None),
                    )
        except Exception as err:
            logger.warning("_apply_axis_view failed: %s", err)

    @staticmethod
    def _palette_from_axis_collections(ax, fallback_palette: dict) -> dict:
        """Extract visible scatter colors from current axis to preserve user-edited colors."""
        palette = dict(fallback_palette or {})
        if ax is None:
            return palette
        for collection in list(getattr(ax, 'collections', []) or []):
            try:
                label = str(collection.get_label() or '')
                if not label or label.startswith('_'):
                    continue
                facecolors = collection.get_facecolors()
                if facecolors is None or len(facecolors) == 0:
                    continue
                rgba = facecolors[0]
                palette[label] = to_hex(rgba, keep_alpha=False)
            except Exception:
                continue
        return palette

    def _create_export_figure(
        self,
        profile: dict,
        point_size_for_export: int,
        legend_size_for_export: int | None = None,
        label_size_for_export: int | None = None,
        title_size_for_export: int | None = None,
        tick_size_for_export: int | None = None,
        legend_marker_size: int | None = None,
        legend_spec: "object | None" = None,
        layout: str = "single",
        panels: tuple[str, ...] = (),
    ):
        """Create an offscreen figure rendered with current mode and export profile.

        *layout* is ``single`` or ``double``; a double panel is twice as wide and is drawn by the
        composer, so the single-axes path below is skipped for it.
        """
        import matplotlib.pyplot as plt
        from matplotlib.figure import Figure
        from visualization.plotting import refresh_paleoisochron_labels

        original_fig = app_state.fig
        original_ax = app_state.ax
        original_view = self._capture_axis_view(original_ax)
        original_palette = dict(app_state.current_palette)
        original_marker_map = dict(app_state.group_marker_map)
        locked_palette = self._palette_from_axis_collections(original_ax, original_palette)
        locked_marker_map = dict(original_marker_map)
        original_marginal_axes = app_state.marginal_axes
        original_show_marginal_kde = bool(app_state.show_marginal_kde)
        original_ternary_cols = list(app_state.selected_ternary_cols or [])
        original_ternary_confirmed = bool(getattr(app_state, 'selected_ternary_confirmed', False))
        original_marker_size = int(app_state.plot_marker_size)
        original_font_sizes = dict(app_state.plot_font_sizes)

        from PyQt5.QtWidgets import QApplication

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            use_scienceplots = self._is_scienceplots_available()
            style_chain = profile['styles'] if use_scienceplots else ['default']
            with plt.style.context(style_chain):
                if not use_scienceplots:
                    plt.rcParams.update(self._fallback_export_rc(
                        profile,
                        label_fontsize=label_size_for_export,
                        title_fontsize=title_size_for_export,
                        tick_fontsize=tick_size_for_export,
                    ))
                # A side-by-side figure is twice as wide: one preset width would squeeze two
                # panels into the space of one.
                from application.use_cases.export_spec import DOUBLE_PANEL_WIDTH_FACTOR

                is_double = str(layout).strip().lower() == "double"
                figure_size = tuple(profile['figsize'])
                if is_double:
                    # Width doubles, height does not: the panels keep the single figure's plotting
                    # area and the shared legend sits in the figure's own bottom margin.
                    figure_size = (
                        float(figure_size[0]) * DOUBLE_PANEL_WIDTH_FACTOR,
                        float(figure_size[1]),
                    )
                export_fig = Figure(
                    figsize=figure_size,
                    dpi=int(profile['dpi']),
                    constrained_layout=not is_double,
                )
                if str(layout).strip().lower() == "double":
                    # The composer builds its own panels; the single-axes path below would
                    # otherwise add a third.
                    block_axes = None
                else:
                    block_axes = export_fig.add_subplot(111)
                    state_gateway.set_figure_axes(export_fig, block_axes)

                state_gateway.set_palette_and_marker_map(locked_palette, locked_marker_map)
                # Override marker size so plot functions use the export value
                state_gateway.set_plot_marker_size(point_size_for_export)
                # Override font sizes so _apply_current_style uses export values
                state_gateway.set_plot_font_sizes({
                    'title': int(title_size_for_export) if title_size_for_export else 12,
                    'label': int(label_size_for_export) if label_size_for_export else 10,
                    'tick': int(tick_size_for_export) if tick_size_for_export else 9,
                    'legend': int(legend_size_for_export) if legend_size_for_export else 8,
                })

                # The marginal KDEs are part of the figure when the plot shows them: the strips are
                # carved out of each panel's own box, so the file is what the screen is. What used
                # to go wrong was the bookkeeping - the strips were recorded per figure, so in a
                # two-panel figure the second panel's clear removed the first panel's strips and
                # left it shrunk with nothing above it.

                # A ternary panel needs three columns named on its top/left/right axes. The screen
                # fills that selection in when it renders one; an export that skipped it drew an
                # empty panel and said so only in the log. Restored in the finally block, so
                # exporting never decides the screen's ternary columns.
                drawn_modes = [str(mode) for mode in (panels or ())] or [str(app_state.render_mode)]
                if any(mode == "Ternary" for mode in drawn_modes) and len(original_ternary_cols) != 3:
                    ternary_fallback = list(self._resolve_3d_cols())
                    if len(ternary_fallback) == 3:
                        state_gateway.set_selected_ternary_columns(ternary_fallback, confirmed=False)

                # The in-plot legend is drawn only for a file, so the export render marks
                # itself: the screen keeps the legend panel and its plot area.
                from application.use_cases.export_spec import LegendSpec, spec_from_params
                from visualization.plotting.rendering.export_scope import for_export

                # The spec is built at the boundary from what the dialog already holds; the
                # renderer then reads the export's own parameters instead of the application's.
                legend_offset = app_state.legend_offset
                # Only what the renderer reads: the save-path options (padding, trim, transparent)
                # stay in the dialog's own dict, which is what the save call already takes.
                export_spec = spec_from_params(
                    {
                        "dpi": int(profile['dpi']),
                        "figsize": (float(profile['figsize'][0]), float(profile['figsize'][1])),
                        "point_size": point_size_for_export,
                    },
                    legend_spec
                    if legend_spec is not None
                    else LegendSpec(
                        position=app_state.legend_position,
                        columns=int(app_state.legend_columns),
                        offset=tuple(legend_offset) if legend_offset else (0.0, 0.0),
                        nudge_step=float(app_state.legend_nudge_step),
                        font_size=legend_size_for_export,
                        frame_on=bool(app_state.legend_frame_on),
                        frame_alpha=float(app_state.legend_frame_alpha),
                    ),
                )
                if str(layout).strip().lower() == "double":
                    from ui.panels.export.double_panel import render_double_panel

                    pair = [str(mode) for mode in (panels or ()) if mode][:2]
                    if len(pair) < 2:
                        pair = [str(app_state.render_mode), str(app_state.render_mode)]
                    # 2D and 3D do not plot the same columns, and the composer cannot read the
                    # selection for itself: each panel gets its own list here.
                    pair_columns = tuple(self._resolve_2d_cols())
                    # The legend the file carries is the one the dialog describes: its position,
                    # its column count and its font size, not whatever the screen last used.
                    double_legend_style = dict(profile.get('legend', {}) or {})
                    if export_spec.legend.font_size:
                        double_legend_style['fontsize'] = float(export_spec.legend.font_size)
                    render_double_panel(
                        export_fig,
                        pair,
                        group_col=str(app_state.last_group_col),
                        columns=pair_columns if any(mode in ("2D", "3D") for mode in pair) else (),
                        mode_columns={
                            "2D": self._resolve_2d_cols(),
                            "3D": self._resolve_3d_cols(),
                        },
                        legend_style=double_legend_style,
                        legend_spec=export_spec.legend,
                        legend_marker_size=legend_marker_size,
                    )
                else:
                    with for_export(export_spec):
                        render_ok = self._render_current_mode_sync(
                            point_size=point_size_for_export
                        )
                    if not render_ok:
                        raise RuntimeError("Failed to render export figure.")

                # Re-run overlay label placement for the export/preview canvas.
                try:
                    refresh_paleoisochron_labels()
                except Exception as label_err:
                    logger.warning("_create_export_figure failed: %s", label_err)

                # Keep exported geometry consistent with what user sees currently. A double
                # panel has no single axes to replay a zoom onto.
                if block_axes is not None:
                    self._apply_axis_view(block_axes, original_view)
                try:
                    refresh_paleoisochron_labels()
                except Exception as err:
                    logger.warning("_create_export_figure failed: %s", err)
                self._normalize_export_legends(
                    export_fig,
                    profile,
                    legend_size_override=legend_size_for_export,
                    legend_marker_override=legend_marker_size,
                )
                self._attach_preview_label_state(export_fig)
                # The figure's own size, kept on it: the preview scales the drawing and the save
                # writes this size, so a pane resized after the render cannot shrink the file.
                export_fig.export_inches = tuple(float(v) for v in export_fig.get_size_inches())
                return export_fig
        finally:
            # The restore runs whatever happened above, and the wait cursor is restored even when a step of the
            # restore itself fails: a cursor stuck on the wait arrow makes the application look frozen, and it is
            # the one piece of state the user notices at once. One restore call, not two - the cursor stack would
            # lose an entry of the application's own.
            try:
                state_gateway.set_plot_marker_size(original_marker_size)
                state_gateway.set_plot_font_sizes(original_font_sizes)
                state_gateway.set_figure_axes(original_fig, original_ax)
                state_gateway.set_palette_and_marker_map(original_palette, original_marker_map)
                state_gateway.set_show_marginal_kde(original_show_marginal_kde)
                state_gateway.set_marginal_axes(original_marginal_axes)
                if list(app_state.selected_ternary_cols or []) != original_ternary_cols:
                    state_gateway.set_selected_ternary_columns(
                        original_ternary_cols, confirmed=original_ternary_confirmed
                    )
                try:
                    self._render_current_mode_sync(point_size=int(app_state.point_size))
                    # Restore the user's zoom/pan on the interactive canvas: the
                    # re-render above resets limits, but the captured view must
                    # be reapplied so exports do not silently reset the plot.
                    self._apply_axis_view(original_ax, original_view)
                    from visualization.events import repaint_panels

                    repaint_panels()
                except Exception as restore_err:
                    logger.warning("Failed to restore interactive canvas after export: %s", restore_err)
            except Exception as state_err:
                logger.warning("Failed to restore the state after export: %s", state_err)
            finally:
                # Keep the wait cursor through the restore re-render so the user
                # does not see a frozen UI without feedback after exporting.
                QApplication.restoreOverrideCursor()
