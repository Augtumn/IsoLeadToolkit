"""Core legend ordering and state helpers for main window."""
from __future__ import annotations

import logging
import os

from PyQt5.QtCore import QSize, Qt, QTimer

from core import app_state, state_gateway, translate
from ui.icons import build_marker_icon, marker_shape_map
from visualization.plotting.legend_model import OVERLAY_TOGGLE_MAP, normalize_render_mode, overlay_legend_items
from visualization.plotting.tooltip import raise_tooltip_above_data

#: Methods this class expects from the classes it is composed with
#: (explicit interface, UI review item I).
REQUIRES_MainWindowLegendCoreMixin = (
    "_update_legend_panel",
)

logger = logging.getLogger(__name__)
QT_DEBUG_MODE = os.environ.get("ISOTOPES_QT_DEBUG", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}


class MainWindowLegendCoreMixin:
    """Legend model helpers shared by legend UI actions."""
    _legend_list = None
    _marker_shape_map = None

    # Declared by the class that uses them, so no probe is needed for widgets
    # that build() creates later (UI review item B).

    def _build_marker_icon(self, color, marker, size=14):
        return build_marker_icon(color, marker, size)

    def _ensure_marker_shape_map(self):
        if self._marker_shape_map is None:
            self._marker_shape_map = marker_shape_map()

    def _overlay_entries_for_legend(self):
        mode = normalize_render_mode(app_state.render_mode)
        return list(overlay_legend_items(render_mode=mode, include_disabled=True))

    def _is_plumbotectonics_group_style(self, style_key):
        return isinstance(style_key, str) and style_key.startswith("plumbotectonics_curve:")

    def _legend_order_key(self, entry_type, key):
        return f"{entry_type}:{key}"

    def _set_legend_item_meta(self, item, entry_type, key):
        if item is None:
            return
        item.setData(Qt.UserRole, {"type": entry_type, "key": key})

    def _overlay_artists_for_style(self, style_key, overlay_map=None):
        if overlay_map is None:
            overlay_map = app_state.overlay_artists
        artists = []

        def _extend_artists(value):
            if value is None:
                return
            if isinstance(value, dict):
                for nested in value.values():
                    _extend_artists(nested)
                return
            if isinstance(value, (list, tuple, set)):
                for artist in value:
                    if artist is not None:
                        artists.append(artist)
                return
            artists.append(value)

        _extend_artists(overlay_map.get(style_key))

        style_to_category = {
            "model_curve": "model_curves",
            "plumbotectonics_curve": "plumbotectonics_curves",
            "paleoisochron": "paleoisochrons",
            "model_age_line": "model_age_lines",
            "isochron": "isochrons",
            "growth_curve": "growth_curves",
        }
        category_key = style_to_category.get(style_key)
        if category_key:
            _extend_artists(overlay_map.get(category_key))

        if style_key == "isochron":
            _extend_artists(overlay_map.get("selected_isochron"))

        def _extend_text_artists(entries):
            for entry in entries or []:
                if not isinstance(entry, dict):
                    continue
                if entry.get("style_key") != style_key:
                    continue
                text_artist = entry.get("text")
                if text_artist is not None:
                    artists.append(text_artist)

        _extend_text_artists(app_state.overlay_curve_label_data)
        if style_key == "paleoisochron":
            _extend_text_artists(app_state.paleoisochron_label_data)
            _extend_text_artists(app_state.plumbotectonics_isoage_label_data)
            _extend_text_artists(app_state.plumbotectonics_label_data)

        if not artists:
            return []

        unique = []
        seen = set()
        for artist in artists:
            aid = id(artist)
            if aid in seen:
                continue
            seen.add(aid)
            unique.append(artist)
        return unique

    def _apply_legend_z_order(self):
        """Re-stack every panel from the legend order, then its tooltip on top."""
        from visualization.events import panel_figures, repaint_panels

        records = list(app_state.plot_panel_windows or [])
        from visualization.event_handlers.pointer_events import existing_annotation_for

        order = self._legend_order_from_list()
        for record in records:
            axes = record.get("axes") if isinstance(record, dict) else None
            if axes is None:
                continue
            # Called for every panel whatever the order is: the restack also keeps each
            # panel's tooltip above its data, which an empty legend must not skip.
            self._apply_legend_z_order_inner(axes, order)
            raise_tooltip_above_data(axes, existing_annotation_for(getattr(axes, "figure", None)))
        if not records:
            # A single-figure window: the state's axes are the only ones there are.
            self._apply_legend_z_order_inner(order=order)
            raise_tooltip_above_data(app_state.ax, app_state.annotation)
        if order:
            state_gateway.set_legend_item_order(
                [self._legend_order_key(entry_type, entry_key) for entry_type, entry_key in order],
            )
        repaint_panels()

    def _legend_order_from_list(self):
        """The (type, key) order the legend list shows, top to bottom."""
        if self._legend_list is None:
            return []
        order = []
        for i in range(self._legend_list.count()):
            item = self._legend_list.item(i)
            meta = item.data(Qt.UserRole)
            if not meta:
                continue
            entry_type = meta.get("type")
            entry_key = meta.get("key")
            if entry_type and entry_key is not None:
                order.append((entry_type, entry_key))
        return order

    def _apply_legend_z_order_inner(self, axes=None, order=None):
        if self._legend_list is None:
            return
        ax = axes if axes is not None else app_state.ax
        if ax is None:
            return

        if order is None:
            order = self._legend_order_from_list()

        if not order:
            return

        max_z = 2
        from visualization.event_handlers.pointer_events import existing_annotation_for

        # This panel's own tooltip: the state's annotation belongs to whichever panel is mirrored,
        # and raising that one above the data of this panel would move the wrong artist.
        tooltip = existing_annotation_for(getattr(ax, "figure", None))
        tooltip_arrow = getattr(tooltip, "arrow_patch", None) if tooltip is not None else None
        try:
            for artist in ax.get_children():
                if artist is tooltip or (tooltip_arrow is not None and artist is tooltip_arrow):
                    continue
                try:
                    max_z = max(max_z, artist.get_zorder())
                except Exception:
                    continue
        except Exception as err:
            logger.warning("_apply_legend_z_order_inner failed: %s", err)

        target_z = max_z + len(order)
        overlay_map = app_state.overlay_artists
        group_map = app_state.group_to_scatter or {}

        # Density overlays tag their artists with the group they belong to
        # (visualization/plotting/rendering/kde.py). Stack them from the legend too, half a
        # slot below their own scatter so the points stay readable - their z-order is baked
        # in at draw time, which is why dragging a legend row used to leave the density
        # stacked the old way.
        density_artists: dict[str, list] = {}
        for artist in ax.get_children():
            group_key = getattr(artist, "_legend_group", None)
            if group_key is not None:
                density_artists.setdefault(group_key, []).append(artist)

        def _stack_density(group_key, slot):
            for artist in density_artists.get(group_key, ()):
                try:
                    artist.set_zorder(slot - 0.5)
                except Exception as err:
                    logger.warning("Could not restack a density artist: %s", err)

        # Parent groups form stacking blocks: a top-level parent row occupies
        # one z-slot shared by ALL descendant groups (nested parents expand
        # recursively), so dragging the parent row moves the whole merged
        # subtree above/below other entries.
        from visualization.plotting.grouping import all_parents, descendant_groups

        child_of: dict[str, set[str]] = {
            parent: set(descendant_groups(app_state, parent)) for parent in all_parents(app_state)
        }
        handled_children: set[str] = set()
        for children in child_of.values():
            handled_children |= children

        for entry_type, entry_key in order:
            if entry_type == "parent":
                if entry_key not in child_of:
                    # Nested parent rows are structure inside a top-level
                    # block; they do not consume a z-slot of their own.
                    continue
                for child in child_of[entry_key]:
                    artist = group_map.get(child)
                    if artist is not None:
                        try:
                            artist.set_zorder(target_z)
                        except Exception as err:
                            logger.warning("_apply_legend_z_order_inner failed: %s", err)
                    _stack_density(child, target_z)
            elif entry_type == "group":
                if entry_key in handled_children:
                    # Z-order of children is decided by their parent row.
                    continue
                artist = group_map.get(entry_key)
                if artist is not None:
                    try:
                        artist.set_zorder(target_z)
                    except Exception as err:
                        logger.warning("_apply_legend_z_order_inner failed: %s", err)
                _stack_density(entry_key, target_z)
            elif entry_type == "overlay":
                for artist in self._overlay_artists_for_style(entry_key, overlay_map=overlay_map):
                    try:
                        z_value = target_z + 0.25 if hasattr(artist, "get_text") else target_z
                        artist.set_zorder(z_value)
                    except Exception as err:
                        logger.warning("_apply_legend_z_order_inner failed: %s", err)
            target_z -= 1

        # The order is one fact about the legend, not one per panel: the caller records it
        # once. Writing it here meant a dispatch (and its sync) for every panel, and the
        # repaint this function ended with doubled the caller's own.

    def _on_legend_rows_moved(self, *args):
        QTimer.singleShot(0, self._rebuild_legend_after_reorder)

    def _rebuild_legend_after_reorder(self):
        self._apply_legend_z_order()
        title = app_state.legend_last_title
        handles = app_state.legend_last_handles
        labels = app_state.legend_last_labels
        if not title or handles is None or labels is None:
            return
        self._update_legend_panel(title, handles, labels)

    def _move_legend_item_to_top(self, entry_type, entry_key):
        if self._legend_list is None:
            return
        if QT_DEBUG_MODE:
            logger.debug("Move legend item to top: type=%s key=%s", entry_type, entry_key)
        order = []
        target = (entry_type, entry_key)
        for i in range(self._legend_list.count()):
            item = self._legend_list.item(i)
            meta = item.data(Qt.UserRole)
            if not meta:
                continue
            current_type = meta.get("type")
            current_key = meta.get("key")
            if current_type and current_key is not None:
                order.append((current_type, current_key))

        if not order:
            return
        if order[0] == target or target not in order:
            return

        new_order = [target] + [entry for entry in order if entry != target]
        state_gateway.set_legend_item_order(
            [self._legend_order_key(current_type, current_key) for current_type, current_key in new_order],
        )

        title = app_state.legend_last_title
        handles = app_state.legend_last_handles
        labels = app_state.legend_last_labels
        if title and handles is not None and labels is not None:
            self._update_legend_panel(title, handles, labels)
        else:
            self._apply_legend_z_order()

    def _overlay_checked_state(self, style_key):
        if self._is_plumbotectonics_group_style(style_key):
            visibility = app_state.plumbotectonics_group_visibility
            return bool(app_state.show_plumbotectonics_curves and visibility.get(style_key, True))
        attr = OVERLAY_TOGGLE_MAP.get(style_key)
        if attr:
            return bool(getattr(app_state, attr, True))
        if style_key == "isochron":
            return bool(app_state.show_isochrons or app_state.selected_isochron_data)
        return True


    def _update_marker_swatch(self, group, swatch):
        from visualization.plotting.grouping import resolve_group_marker

        color = app_state.current_palette.get(group, "#cccccc")
        marker = resolve_group_marker(app_state, group)
        icon = self._build_marker_icon(color, marker, size=16)
        swatch.setIcon(icon)
        swatch.setIconSize(QSize(16, 16))
        swatch.setProperty("keepStyle", True)  # survive _NativeStyleFilter
        swatch.setStyleSheet("border: 1px solid #111827; border-radius: 3px; background: transparent;")

