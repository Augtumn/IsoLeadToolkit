"""Helpers for AppState initialization bootstrap."""
from __future__ import annotations

from typing import Any

from .coercers import (
    DEFAULT_EXPORT_IMAGE_OPTIONS,
    DEFAULT_PLOT_FONT_SIZES,
    DEFAULT_TERNARY_MANUAL_LIMITS,
)

DEFAULT_ELLIPSE_CONFIDENCE = 0.95


#: The snapshot-held runtime fields whose defaults the store init used to read through
#: getattr probes. The store now reads the concrete singletons directly, and the sync
#: write-back used to create these attributes dynamically after construction - which made
#: every reader probe. Declaring them here, before the store is attached, is what makes a
#: direct read of a managed field sound. Defaults extracted mechanically from the probes
#: they replace, not re-typed by hand.
_EXPLICIT_SNAPSHOT_DEFAULTS = {
    'active_subset_indices': None,
    'adjust_text_in_progress': False,
    'available_groups': [],
    'current_feature_names': [],
    'current_plot_title': '',
    'data_version': 0,
    'df_global': None,
    'embedding_task_running': False,
    'embedding_task_token': 0,
    'initial_render_done': False,
    'isochron_results': {},
    'last_2d_cols': None,
    'last_embedding': None,
    'last_embedding_type': '',
    'last_pca_components': None,
    'last_pca_variance': None,
    'legend_last_handles': None,
    'legend_last_labels': None,
    'legend_last_title': None,
    'marginal_axes': None,
    'ml_last_model_meta': None,
    'ml_last_result': None,
    'model_curve_models': None,
    'overlay_artists': {},
    'overlay_curve_label_data': [],
    'overlay_label_refreshing': False,
    'paleo_label_refreshing': False,
    'paleoisochron_label_data': [],
    'plumbotectonics_isoage_label_data': [],
    'plumbotectonics_label_data': [],
    'preserve_import_render_mode': False,
    'saved_themes': {},
    'selected_2d_confirmed': False,
    'selected_3d_confirmed': False,
    'selected_indices': set(),
    'selected_isochron_data': None,
    'selected_ternary_cols': [],
    'selected_ternary_confirmed': False,
    'selection_mode': False,
    'selection_tool': None,
}


def declare_snapshot_fields(state: Any) -> None:
    """Declare every snapshot-managed field on *state* with its default.

    Registry fields come from fields.py; the runtime ones whose defaults the store used
    to probe for come from the table above. Fields that are real properties or holders on
    AppState are skipped; container defaults are instantiated fresh per AppState.
    """
    from .fields import SIMPLE_FIELDS

    for field in SIMPLE_FIELDS:
        name = field.name
        if hasattr(type(state), name) or hasattr(state, name):
            continue
        default = field.default
        if isinstance(default, (list, dict, set)):
            default = type(default)()
        setattr(state, name, default)
    for name, default in _EXPLICIT_SNAPSHOT_DEFAULTS.items():
        if hasattr(type(state), name) or hasattr(state, name):
            continue
        if isinstance(default, (list, dict, set)):
            default = type(default)()
        setattr(state, name, default)


def sync_overlay_kde_styles(state: Any) -> None:
    """Initialize KDE style defaults and mirror them into overlay line styles.

    Only presentation keys are seeded here. The marginal computation options
    (``auto_bandwidth_method``, ``gridsize``) are deliberately *not* seeded: once they
    exist in the style dict they win over the fallback in ``ensure_line_style``, so the
    live ``app_state`` values - the ones the dialog and the state layer own - never
    reached the estimator, and the marginal silently kept 'scott'/256.
    """
    state.overlay.line_styles.setdefault('kde_curve', {}).update({
        'linewidth': 1.0,
        'alpha': 0.6,
        'fill': True,
        'levels': 10,
    })
    state.overlay.line_styles.setdefault('marginal_kde_curve', {}).update({
        'linewidth': 1.0,
        'alpha': 0.25,
        'fill': True,
        'bw_adjust': 1.0,
        'bandwidth': 0.0,
        'kernel': 'gaussian',
        'cut': 1.0,
        'log_transform': False,
    })
    state.overlay._init_equation_styles()


def init_runtime_defaults(state: Any, config: dict[str, Any]) -> None:
    """Initialize runtime defaults for rendering, interaction, and styling."""
    # PCA/RobustPCA Dimension Selection
    state.pca_component_indices = [0, 1]
    state.last_pca_variance = None
    state.last_pca_components = None
    state.current_feature_names = []

    state.standardize_data = True
    state.show_ellipses = config.get('show_ellipses', False)
    state.show_kde = False
    state.show_marginal_kde = True

    state.marginal_kde_top_size = 15.0
    state.marginal_kde_right_size = 15.0
    state.marginal_kde_max_points = 5000
    state.marginal_kde_bw_adjust = 1.0
    state.marginal_kde_bandwidth = 0.0
    state.marginal_kde_kernel = 'gaussian'
    state.marginal_kde_auto_bandwidth_method = 'scott'
    state.marginal_kde_gridsize = 256
    state.marginal_kde_cut = 1.0
    state.marginal_kde_log_transform = False

    # 2D KDE (contour) computation options
    state.kde_bw_adjust = 1.0
    state.kde_bw_method = 'scott'
    state.kde_gridsize = 200
    state.kde_thresh = 0.05
    state.kde_clip_min = None
    state.kde_clip_max = None
    state.kde_common_norm = False
    state.kde_warn_singular = False
    # Marginal KDE additions
    state.marginal_kde_clip_min = None
    state.marginal_kde_clip_max = None
    state.marginal_kde_cumulative = False
    state.ellipse_confidence = config.get('ellipse_confidence', DEFAULT_ELLIPSE_CONFIDENCE)
    state.point_size = config['point_size']
    state.last_group_col = None
    state.render_mode = 'UMAP'
    state.active_subset_indices = None
    state.selected_2d_cols = []
    state.selected_3d_cols = []
    state.selected_ternary_cols = []
    state.ternary_auto_zoom = True
    state.ternary_limit_mode = 'both'
    state.ternary_manual_limits_enabled = False
    state.ternary_manual_limits = dict(DEFAULT_TERNARY_MANUAL_LIMITS)
    state.ternary_limit_anchor = 'min'
    state.ternary_render_margin = 0.002
    state.ui_theme = 'Modern Light'
    state.available_groups = []
    state.visible_groups = None
    state.selected_2d_confirmed = False
    state.selected_3d_confirmed = False
    state.selected_ternary_confirmed = False
    state.selection_mode = False
    state.selection_tool = None
    state.draw_selection_ellipse = False
    state.selected_indices = set()
    state.selection_button = None
    state.rectangle_selector = None
    state.sample_coordinates = {}
    state.artist_to_sample = {}
    state.selection_overlay = None
    state.selection_ellipse = None
    state.marginal_axes = None
    state.paleo_label_refreshing = False
    state.overlay_label_refreshing = False
    state.adjust_text_in_progress = False
    state.mixing_groups = {'endmembers': {}, 'mixtures': {}}
    state.mixing_results = []
    state.mixing_calc_cols = []
    state.language = config.get('default_language', 'zh')
    state.language_labels = config.get('languages', {'zh': '中文', 'en': 'English'})
    state.language_listeners = []
    state.render_mode_listeners = []

    # Legend and color state
    state.current_palette = {}
    state.current_groups = []

    # Dynamic column configuration
    state.group_cols = []
    state.data_cols = []

    # File information
    state.file_path = None
    state.sheet_name = None
    state.recent_files = []

    # GUI components
    state.fig = None
    state.ax = None
    state.scatter_collections = []
    state.sample_index_map = {}
    state.annotation = None
    state.exported_indices = set()
    state.initial_render_done = False

    # Tooltip configuration
    state.tooltip_columns = ['Lab No.', 'Discovery site', 'Period']
    state.show_tooltip = False

    # Plot style configuration
    state.plot_style_grid = False
    state.color_scheme = 'vibrant'
    state.custom_primary_font = ''
    state.custom_cjk_font = ''

    # Advanced style configuration
    state.plot_font_sizes = dict(DEFAULT_PLOT_FONT_SIZES)
    state.show_plot_title = False
    state.custom_palettes = {}
    state.custom_shape_sets = {}
    state.v1_value = 0.0
    state.v2_value = 0.0
    state.plot_marker_size = 60
    state.plot_marker_alpha = 0.8
    state.plot_marker_shape = 'o'
    state.group_marker_map = {}

    # Common plot styling
    state.plot_figsize = config.get('figure_size', (13, 9))
    state.plot_dpi = config.get('figure_dpi', 130)
    state.export_image_options = {
        **DEFAULT_EXPORT_IMAGE_OPTIONS,
        'dpi': config.get('savefig_dpi', DEFAULT_EXPORT_IMAGE_OPTIONS['dpi']),
    }
    state.plot_facecolor = '#ffffff'
    state.axes_facecolor = '#ffffff'
    state.grid_color = '#e2e8f0'
    state.grid_linewidth = 0.6
    state.grid_alpha = 0.7
    state.grid_linestyle = '--'
    state.minor_grid = False
    state.minor_grid_color = '#e2e8f0'
    state.minor_grid_linewidth = 0.4
    state.minor_grid_alpha = 0.4
    state.minor_grid_linestyle = ':'
    state.tick_direction = 'out'
    state.tick_length = 4.0
    state.tick_width = 0.8
    state.tick_color = '#1f2937'
    state.minor_ticks = False
    state.minor_tick_length = 2.5
    state.minor_tick_width = 0.6
    state.axis_linewidth = 1.0
    state.axis_line_color = '#1f2937'
    state.show_top_spine = True
    state.show_right_spine = True
    state.scatter_show_edge = True
    state.scatter_edgecolor = '#1e293b'
    state.scatter_edgewidth = 0.4
    state.label_color = '#1f2937'
    state.label_weight = 'normal'
    state.label_pad = 6.0
    state.title_color = '#111827'
    state.title_weight = 'bold'
    state.title_pad = 20.0
    state.adjust_text_force_text = (0.8, 1.0)
    state.adjust_text_force_static = (0.4, 0.6)
    state.adjust_text_expand = (1.08, 1.20)
    state.adjust_text_iter_lim = 120
    state.adjust_text_time_lim = 0.25
    state.saved_themes = {}
    state.last_2d_cols = None



