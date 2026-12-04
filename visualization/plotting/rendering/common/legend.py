"""Legend construction and placement helpers for rendering."""
from __future__ import annotations

import logging
from typing import Any

from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from core import app_state, state_gateway, translate
from core.legend_state import inline_legend_location
from visualization.line_styles import resolve_line_style

from ...legend_model import group_legend_items, overlay_legend_items
from ...style import _legend_columns_for_layout, _legend_layout_config, _style_legend
from core.legend_state import wants_inline_legend

logger = logging.getLogger(__name__)

#: Beyond this many entries a legend inside the axes stops being readable and starts destroying
#: the plot: with twenty groups matplotlib''s constrained layout shrank the axes to 0.25 in to make
#: room for the legend, so the figure became a legend with a sliver of plot. Twelve entries in two
#: rows of six fits a single-column width; anything past that is reported, not drawn.
_MAX_INLINE_LEGEND_ENTRIES = 12

#: How many entries may be drawn *inside* the axes. Beyond this the legend is wider than the plot
#: it describes, and a tight-bbox export grows to the legend instead of the legend fitting the plot.
_MAX_IN_AXES_ENTRIES = 6

#: How many entries a *figure* legend of a composed two-panel export may collect. The shared legend
#: is laid out in rows under the canvas, so the width limit that protects a single axes does not
#: apply to it: capping at six is what cut a twenty-group legend down to a third of its groups.
_MAX_SHARED_LEGEND_ENTRIES = 30


def _inline_entry_capacity(spec: Any) -> int:
    """How many legend entries one axes may carry for this render.

    A side-by-side export has no legend inside its panels - the composer merges the panels'
    entries into one figure legend under the canvas - so its entries are collected for that
    legend and the per-axes width limit would only throw groups away.
    """
    layout = str(getattr(spec, "layout", "") or "").strip().lower()
    if layout == "double":
        return _MAX_SHARED_LEGEND_ENTRIES
    return min(_MAX_INLINE_LEGEND_ENTRIES, _MAX_IN_AXES_ENTRIES)


def legend_order_permutation(labels: list[Any], order_keys: list[Any]) -> list[int]:
    """Indices that reorder *labels* to follow the legend panel's order.

    *order_keys* are the panel's entries (``app_state.legend_item_order``, i.e.
    ``"type:key"`` strings). A label matches ``group:<label>`` or ``parent:<label>``;
    anything without a known key keeps its relative order after the known ones, which
    is where overlays and derived entries end up. The returned permutation applies to
    every parallel list (handles, scatters).
    """
    indices = list(range(len(labels)))
    if not order_keys:
        return indices

    position: dict[str, int] = {}
    for index, key in enumerate(order_keys):
        position.setdefault(str(key), index)

    def rank(item: tuple[int, Any]) -> tuple[int, int]:
        index, label = item
        for prefix in ("group", "parent"):
            found = position.get(f"{prefix}:{label}")
            if found is not None:
                return found, index
        return len(position), index

    return [index for index, _ in sorted(enumerate(labels), key=rank)]


def apply_permutation(values: list[Any], permutation: list[int]) -> list[Any]:
    """Reorder *values* by *permutation* (a no-op for an empty or identity input)."""
    if not values or len(values) != len(permutation):
        return list(values)
    return [values[index] for index in permutation]


def _notify_legend_panel(title: str, handles: list[Any], labels: list[str]) -> None:
    # The panel shows this title, and the panel is read by the user: a decomposition groups by a
    # column it wrote itself, so the group it is split into is what the title has to name.
    from .title import display_group_col

    callback = app_state.legend_update_callback
    if callable(callback):
        try:
            callback(display_group_col(title), handles, labels)
        except Exception as err:
            logger.warning("_notify_legend_panel failed: %s", err)


def _build_legend_proxies(handles: list[Any], labels: list[str]) -> list[Any]:
    """Build proxy legend handles from group_legend_items data."""
    items = group_legend_items(all_groups=list(labels))
    use_patch = any(isinstance(h, Patch) for h in handles)
    proxies = []
    for item in items:
        color = item['color']
        if use_patch:
            proxies.append(Patch(facecolor=color, edgecolor='none'))
        else:
            proxies.append(
                Line2D(
                    [0],
                    [0],
                    marker=item['marker'],
                    linestyle='None',
                    markerfacecolor=color,
                    markeredgecolor=app_state.scatter_edgecolor,
                    markeredgewidth=app_state.scatter_edgewidth,
                    markersize=8,
                )
            )
    return proxies


def _build_overlay_legend_entries(actual_algorithm: str) -> list[tuple[Line2D, str]]:
    """Build legend entries for geochemistry overlay curves."""
    entries = []
    for item in overlay_legend_items(actual_algorithm=actual_algorithm):
        style = resolve_line_style(app_state, item['style_key'], item['fallback'])
        color = style.get('color') or item['default_color']
        handle = Line2D(
            [0], [0],
            color=color,
            linewidth=style['linewidth'],
            linestyle=style['linestyle'],
            alpha=style['alpha'],
        )
        entries.append((handle, translate(item['label_key'])))
    return entries


def _merge_parent_groups_for_inline(
    handles: list[Any],
    labels: list[str],
) -> tuple[list[Any], list[str]] | None:
    """Collapse parent-group children into single in-plot legend entries.

    Returns ``(merged_handles, merged_labels)`` or None when no parent
    groups exist. Overlay entries (Line2D handles) are passed through
    unchanged; each top-level parent becomes one entry using the parent's
    shared shape, followed by the ungrouped groups in their original order.
    """
    from matplotlib.lines import Line2D as _Line2D

    from visualization.plotting.grouping import (
        all_parents,
        parent_children,
        parent_shape,
    )

    parents = all_parents(app_state)
    if not parents:
        return None

    child_to_parent: dict[str, str] = {}
    for parent in parents:
        for child in parent_children(app_state, parent):
            child_to_parent[str(child)] = parent
    if not child_to_parent:
        return None

    group_handles: list[Any] = []
    group_labels: list[str] = []
    overlay_handles: list[Any] = []
    overlay_labels: list[str] = []
    for handle, label in zip(handles, labels):
        if isinstance(handle, _Line2D):
            overlay_handles.append(handle)
            overlay_labels.append(str(label))
        else:
            group_handles.append(handle)
            group_labels.append(str(label))

    merged_handles: list[Any] = []
    merged_labels: list[str] = []
    for parent in parents:
        color = '#94a3b8'
        for child in parent_children(app_state, parent):
            if str(child) in group_labels:
                color = app_state.current_palette.get(str(child), '#94a3b8')
                break
        marker = parent_shape(app_state, parent)
        merged_handles.append(
            Line2D(
                [0],
                [0],
                marker=marker,
                linestyle='None',
                markerfacecolor=color,
                markeredgecolor=app_state.scatter_edgecolor,
                markeredgewidth=app_state.scatter_edgewidth,
                markersize=8,
            )
        )
        merged_labels.append(f"{translate('Parent')}: {parent}")

    for group_label, group_handle in zip(group_labels, group_handles):
        if group_label not in child_to_parent:
            merged_handles.append(group_handle)
            merged_labels.append(group_label)

    merged_handles.extend(overlay_handles)
    merged_labels.extend(overlay_labels)
    return merged_handles, merged_labels


def _place_inline_legend(
    ax: Any,
    group_col: str,
    legend_handles: list[Any],
    legend_labels: list[str],
    *,
    show_marginal_kde: bool = False,
    scatters: list[Any] | None = None,
    is_kde_mode: bool = False,
    inline_handles: list[Any] | None = None,
    inline_labels: list[str] | None = None,
) -> None:
    """Place in-plot legend and notify the outside legend panel.

    *inline_handles*/*inline_labels* optionally override what is drawn
    inside the plot (e.g. parent-merged entries) while the snapshot and the
    outside panel keep the full original list.
    """
    state_gateway.set_legend_snapshot(group_col, legend_handles, legend_labels)
    _notify_legend_panel(group_col, legend_handles, legend_labels)

    draw_handles = inline_handles if inline_handles is not None else legend_handles
    draw_labels = inline_labels if inline_labels is not None else legend_labels
    merged = inline_handles is not None

    # How many of these entries reach the figure is decided below, once the render knows whether
    # the legend is drawn inside one axes or collected into a figure legend, and it is reported
    # there. A second warning here said "showing the first N" while nothing was cut yet.

    # The in-plot legend is for the file, not for the screen: the legend panel is the screen's
    # legend (interactive, scrollable, free of plot area) and an exported figure has no panel.
    from ..export_scope import current_export_spec, in_export_render

    if not in_export_render():
        return

    # The legend of an exported figure is described by the export's own spec, so one figure's
    # position, columns and nudge never have to become the application's. A render that marks
    # itself an export without a spec - an older call site - falls back to the state, which is
    # where these values used to live for everything.
    spec = current_export_spec()
    legend_spec = getattr(spec, "legend", None)
    if legend_spec is not None:
        inside_location = legend_spec.normalized_position()
        columns_setting = int(legend_spec.columns or 0)
        offset = legend_spec.offset
        frame_on = bool(legend_spec.frame_on)
        frame_alpha = float(legend_spec.frame_alpha)
        font_size = legend_spec.font_size
    else:
        # Normalised before use, not only before testing: a session saved by an older build
        # holds 'Upper left', which is not a valid loc and raised on every draw.
        inside_location = inline_legend_location(app_state.legend_position)
        _columns = app_state.legend_columns
        columns_setting = int(_columns) if _columns is not None else 0
        offset = app_state.legend_offset
        frame_on = bool(app_state.legend_frame_on)
        frame_alpha = float(app_state.legend_frame_alpha)
        font_size = None

    if not inside_location:
        return

    location_key = inside_location
    auto_ncol = _legend_columns_for_layout(draw_labels, ax, location_key)
    if auto_ncol is None:
        if columns_setting > 0:
            ncol = columns_setting
        else:
            # Columns come from the room the axes has, not from the entry count: six entries in
            # six columns is 5.7 in of legend inside a 2.6 in axes, which is what widened the
            # saved figure to three times its requested aspect.
            ncol = _columns_that_fit(ax, len(draw_labels))
    else:
        ncol = auto_ncol

    legend_kwargs = {
        'title': group_col,
        'frameon': frame_on,
        'fancybox': True,
        'ncol': ncol,
    }
    if font_size:
        legend_kwargs['fontsize'] = float(font_size)

    loc, bbox, mode, borderaxespad = _legend_layout_config(
        ax, show_marginal_kde=show_marginal_kde, location_key=location_key, offset=offset,
    )
    legend_kwargs['loc'] = loc
    legend_kwargs['bbox_to_anchor'] = bbox if bbox else None
    if mode:
        legend_kwargs['mode'] = mode
    if borderaxespad is not None:
        legend_kwargs['borderaxespad'] = borderaxespad

    legend = ax.legend(handles=draw_handles, labels=draw_labels, **legend_kwargs)

    if legend is not None and bbox:
        try:
            legend.set_bbox_to_anchor(bbox, transform=ax.transAxes)
        except Exception as err:
            logger.warning("_place_inline_legend failed: %s", err)

    # The export's own position, offset and frame: they were just applied above, and re-reading the
    # application here is what let the screen's last nudge drag move a file's legend.
    _style_legend(
        legend,
        show_marginal_kde=show_marginal_kde,
        location_key=location_key,
        offset=offset if legend_spec is not None else None,
        frame_on=frame_on if legend_spec is not None else None,
        frame_alpha=frame_alpha if legend_spec is not None else None,
    )
    if legend is not None and legend_spec is not None:
        try:
            legend.get_frame().set_alpha(frame_alpha)
        except Exception as err:
            logger.warning("Could not apply the export legend's frame alpha: %s", err)

    # Only map patch->scatter when the entry order is untouched; parent
    # merging reorders entries so a zip would map wrongly.
    if legend is not None and scatters and not is_kde_mode and not merged:
        try:
            for leg_patch, sc in zip(legend.get_patches(), scatters):
                app_state.legend_to_scatter[leg_patch] = sc
        except Exception as err:
            logger.warning("_place_inline_legend failed: %s", err)



def _columns_that_fit(ax: Any, entry_count: int, entry_inches: float = 0.95) -> int:
    """How many legend columns fit across *ax*; at least one, at most *entry_count*."""
    try:
        figure_width = float(ax.figure.get_size_inches()[0])
        axes_inches = figure_width * float(ax.get_position().width)
    except Exception as err:
        logger.warning("Could not measure the axes for the legend (%s); using one column", err)
        return 1
    columns = max(1, int(axes_inches / entry_inches))
    return max(1, min(columns, max(1, entry_count)))


def _render_legend(
    actual_algorithm: str,
    group_col: str,
    unique_cats: list[str],
    scatters: list[Any],
    axes: Any = None,
) -> None:
    """Draw the in-plot legend into *axes* (default: the state's mirrored axes).

    The legend used to be placed on ``app_state.ax`` whatever panel was being rendered, so
    every panel's legend landed on the active one - the other windows showed none, and a
    re-render stacked another legend on the same axes.
    """
    try:
        handles = []
        labels = []
        is_kde_mode = app_state.show_kde
        show_marginal_kde = app_state.show_marginal_kde

        if is_kde_mode:
            for cat in unique_cats:
                color = app_state.current_palette[cat]
                patch = Patch(facecolor=color, edgecolor='none', label=cat, alpha=0.6)
                handles.append(patch)
                labels.append(cat)

        legend_handles = handles if handles else list(scatters)
        legend_labels = labels if labels else list(unique_cats)
        for handle, label in _build_overlay_legend_entries(actual_algorithm):
            if label in legend_labels:
                continue
            legend_handles.append(handle)
            legend_labels.append(label)

        # An in-axes legend wider than its axes widens a tight-bbox export until the plot is the
        # smaller part of the picture - measured on a twenty-group workbook: a 3.35 in figure was
        # saved as 8.03 in. Six entries fit a single-column axes; beyond that the group panel is
        # the right place to read the list, so the figure carries the first six and says so.
        # A composed two-panel figure is the exception, and it is a different drawing: its entries
        # go to one figure legend under the canvas, so the axes width limit does not apply.
        from ..export_scope import current_export_spec

        capacity = _inline_entry_capacity(current_export_spec())
        if len(legend_labels) > capacity:
            logger.warning(
                "The legend has %d entries; showing the first %d inside the axes. The rest are in "
                "the group panel, or merge them into parent groups.",
                len(legend_labels),
                capacity,
            )
            legend_handles = legend_handles[:capacity]
            legend_labels = legend_labels[:capacity]

        # In-plot legend honors parent groups: children collapse into one
        # entry per parent, which also keeps the entry count under the
        # 30-category cap (the outside panel keeps the full list).
        inline_handles = inline_labels = None
        if not is_kde_mode:
            merged = _merge_parent_groups_for_inline(legend_handles, legend_labels)
            if merged is not None:
                inline_handles, inline_labels = merged

        # The legend panel list is the model for ordering; the inline legend is a
        # projection of it (UI review item C). Ordering is applied to the parallel
        # lists together so legend patch -> scatter stays aligned.
        order_keys = list(app_state.legend_item_order)
        if order_keys:
            permutation = legend_order_permutation(legend_labels, order_keys)
            legend_handles = apply_permutation(legend_handles, permutation)
            legend_labels = apply_permutation(legend_labels, permutation)
            if scatters:
                scatters = apply_permutation(list(scatters), permutation)
            if inline_handles is not None:
                inline_permutation = legend_order_permutation(inline_labels or [], order_keys)
                inline_handles = apply_permutation(inline_handles, inline_permutation)
                inline_labels = apply_permutation(inline_labels or [], inline_permutation)

        _place_inline_legend(
            axes if axes is not None else app_state.ax,
            group_col,
            legend_handles,
            legend_labels,
            show_marginal_kde=show_marginal_kde,
            scatters=scatters,
            is_kde_mode=is_kde_mode,
            inline_handles=inline_handles,
            inline_labels=inline_labels,
        )
    except Exception as err:
        logger.warning('Legend creation error: %s', err)
