"""Legend UI actions for main window."""
from __future__ import annotations

import logging
from typing import Any

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QColor, QCursor
from PyQt5.QtWidgets import (
    QAction,
    QCheckBox,
    QColorDialog,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from core import app_state, state_gateway, translate
from ui.icons import apply_color_swatch
from visualization.line_styles import resolve_line_style
from visualization.plotting.legend_model import OVERLAY_TOGGLE_MAP

logger = logging.getLogger(__name__)


from .legend_entries import build_legend_display_entries, reorder_legend_keys
from .legend_groups import MainWindowLegendGroupMixin
from .legend_interaction import MainWindowLegendInteractionMixin
from .legend_overlay import MainWindowLegendOverlayMixin
from .legend_styles import MainWindowLegendStyleMixin
from visualization.plotting.grouping import all_parents, parent_children
from core.legend_state import wants_docked_legend

#: Entries without a recorded position sort last, after every ordered one.
_LEGEND_SORT_FALLBACK = 10_000

#: Search keystrokes are debounced: each one rebuilds the whole list, and a thousand-group
#: list rebuilt per key is a stutter the user feels while typing.
_LEGEND_SEARCH_DEBOUNCE_MS = 200


#: Methods this class expects from the classes it is composed with
#: (explicit interface, UI review item I).
REQUIRES_MainWindowLegendActionsMixin = (
    "_add_overlay_legend_item",
    "_add_parent_legend_item",
    "_apply_legend_panel_layout",
    "_apply_legend_z_order",
    "_ensure_marker_shape_map",
    "_legend_order_key",
    "_on_group_checkbox_change",
    "_overlay_entries_for_legend",
    "_refresh_plot",
    "_set_legend_item_meta",
    "_show_color_shape_menu",
    "_show_section_dialog",
    "_update_marker_swatch",
)


def filter_legend_groups(
    groups: list,
    query: str,
    parent_children: dict[str, set] | None = None,
) -> list:
    """Groups matching the legend search box.

    No query shows every group - the panel used to display only the first 100 and
    silently hide the rest; with a query the labels and the parent-group names are
    searched.
    """
    text_query = str(query or "").strip().lower()
    if text_query:
        selected = []
        for group in groups:
            if text_query in str(group).lower():
                selected.append(group)
                continue
            for parent, children in (parent_children or {}).items():
                if text_query in str(parent).lower() and group in children:
                    selected.append(group)
                    break
        return selected

    return list(groups)


class MainWindowLegendActionsMixin(
    MainWindowLegendOverlayMixin,
    MainWindowLegendStyleMixin,
    MainWindowLegendGroupMixin,
    MainWindowLegendInteractionMixin,
):
    """Legend user interaction handlers and UI updates."""
    _legend_list = None
    _legend_panel_payload = None
    #: Parent groups whose children are folded away from the list. A view preference only - the
    #: children are still groups, with their own colour, shape and visibility.
    _collapsed_legend_parents = None
    legend_search_edit = None
    #: Debounces the legend search box; created on first use.
    _legend_search_timer = None

    def _toggle_parent_collapsed(self, parent) -> None:
        """Fold or unfold one parent group's rows, then redraw the list alone.

        The list is rebuilt from the payload already in hand, so folding never re-renders the plot:
        the children were never removed from it.
        """
        folded = set(self._collapsed_legend_parents or set())
        if parent in folded:
            folded.discard(parent)
        else:
            folded.add(parent)
        self._collapsed_legend_parents = folded
        logger.info(
            "Legend: %s parent group %r", "folded" if parent in folded else "unfolded", parent
        )
        payload = self._legend_panel_payload
        if payload is not None:
            self._update_legend_panel(*payload)

    # Declared by the class that uses them, so no probe is needed for widgets
    # that build() creates later (UI review item B).

    # ------------------------------------------------------------------
    # Parent group management (merge subgroups under one shape)
    # ------------------------------------------------------------------

    def _reload_legend_panel(self):
        title = app_state.legend_last_title
        handles = app_state.legend_last_handles
        labels = app_state.legend_last_labels
        if title and handles is not None and labels is not None:
            self._update_legend_panel(title, handles, labels)
        else:
            self._apply_legend_z_order()
        self._refresh_plot()

    def _find_legend_item(self, entry_key):
        """The row showing (type, key), or None."""
        entry_type, key = entry_key
        for index in range(self._legend_list.count()):
            item = self._legend_list.item(index)
            meta = item.data(Qt.UserRole) or {}
            if meta.get("type") == entry_type and meta.get("key") == key:
                return item
        return None

    def _on_legend_search_return(self):
        """Enter in the legend search box jumps to the next matching entry."""
        legend_list = self._legend_list
        if legend_list is None or legend_list.count() == 0:
            return
        current = legend_list.currentRow()
        for offset in range(1, legend_list.count() + 1):
            index = (current + offset) % legend_list.count()
            item = legend_list.item(index)
            if item is not None:
                legend_list.setCurrentItem(item)
                legend_list.scrollToItem(item)
                return

    def _on_legend_search_changed(self, _query=""):
        """Re-filter once the typing settles.

        Every filter rebuilds the list, so applying it per keystroke threw the list away
        while the user was still typing. The timer restarts on each key and fires once.
        """
        self._ensure_legend_search_timer().start(_LEGEND_SEARCH_DEBOUNCE_MS)

    def _ensure_legend_search_timer(self):
        """The debounce timer, created once per host."""
        if self._legend_search_timer is not None:
            return self._legend_search_timer
        from PyQt5.QtCore import QTimer

        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._apply_legend_search)
        self._legend_search_timer = timer
        return timer

    def _apply_legend_search(self):
        """Apply the debounced filter: rebuild the list from the payload in hand."""
        payload = self._legend_panel_payload
        if payload is None:
            return
        self._update_legend_panel(*payload)

    def _open_legend_settings(self):
        """Open the full legend settings dialog (same as Ctrl+L)."""
        try:
            self._show_section_dialog("legend")
        except Exception as exc:
            logger.warning("Failed to open legend settings: %s", exc)

    def _update_legend_panel(self, title, handles, labels):
        try:
            if self._legend_list is None:
                return
            self._ensure_legend_search_timer()
            # Keep the last payload so the search box can re-filter without a
            # full re-render.
            self._legend_panel_payload = (title, handles, labels)
            self._apply_legend_panel_layout()
            location_key = app_state.legend_location
            if not wants_docked_legend(location_key):
                return

            if self._legend_title_label is not None:
                self._legend_title_label.setText(str(title))

            # Preserve the scroll position across rebuilds (checkbox toggles
            # rebuild the whole list and would otherwise reset the view).
            scrollbar = self._legend_list.verticalScrollBar()
            previous_scroll = scrollbar.value() if scrollbar is not None else 0
            # The row under the cursor is remembered by key, not index: a rebuild that loses
            # it drops the user back at the top of a thousand-group list.
            previous_key = None
            current_item = self._legend_list.currentItem()
            if current_item is not None:
                meta = current_item.data(Qt.UserRole) or {}
                if meta.get("type") and meta.get("key") is not None:
                    previous_key = (meta.get("type"), meta.get("key"))

            self._legend_list.clear()

            has_groups = (
                app_state.last_group_col
                and app_state.df_global is not None
                and app_state.last_group_col in app_state.df_global.columns
            )
            # The entries are the render's group universe, not the values of the grouping column:
            # a decomposition splits a group into children, and a child is a group - it is drawn,
            # coloured and toggled like one. Reading the column left every child out of the list,
            # so the search box could not find them even though its own parent-name branch was
            # written to (the children it looked for were not in the list it searched).
            groups = []
            if has_groups:
                universe = [str(name) for name in (app_state.available_groups)]
                groups = universe or list(app_state.df_global[app_state.last_group_col].unique())
            overlay_entries = self._overlay_entries_for_legend()

            search_edit = self.legend_search_edit
            query = str(search_edit.text() or "") if search_edit is not None else ""
            parent_map = {
                parent: set(parent_children(app_state, parent))
                for parent in (app_state.parent_groups)
            }
            groups_to_show = filter_legend_groups(list(groups), query, parent_map)

            entries = []
            if has_groups:
                for group in groups_to_show:
                    entries.append({"type": "group", "key": group, "group": group})
            for overlay_entry in overlay_entries:
                entries.append(
                    {
                        "type": "overlay",
                        "key": overlay_entry["style_key"],
                        "label_key": overlay_entry["label_key"],
                        "default_color": overlay_entry.get("default_color"),
                        "fallback": overlay_entry.get("fallback"),
                    }
                )

            order_keys = app_state.legend_item_order
            order_index = {key: idx for idx, key in enumerate(order_keys)}
            entries.sort(key=lambda e: order_index.get(self._legend_order_key(e["type"], e["key"]), _LEGEND_SORT_FALLBACK))

            if has_groups:
                self._ensure_marker_shape_map()
                visible = set(app_state.visible_groups) if app_state.visible_groups is not None else set(groups)

            # Interleave parent rows before their children so the merge
            # structure is visible and draggable groups can be dropped on
            # them. Parent blocks follow the parent's legend_item_order
            # position; nested parents expand recursively inside their
            # ancestor's block.
            parents = all_parents(app_state)
            if parents:
                parent_names = set((app_state.parent_groups).keys())
                child_parent: dict[str, str] = {
                    child: parent
                    for parent in parent_names
                    for child in parent_children(app_state, parent)
                }
                entries = build_legend_display_entries(
                    entries,
                    parents,
                    child_parent,
                    parent_names,
                    order_index,
                    collapsed=self._collapsed_legend_parents or set(),
                )

            for entry in entries:
                if entry["type"] == "parent":
                    self._add_parent_legend_item(
                        entry["parent"],
                        depth=entry.get("depth", 0),
                        collapsed=bool(entry.get("collapsed")),
                    )
                elif entry["type"] == "group":
                    group = entry["group"]
                    in_parent = entry.get("in_parent")
                    depth = int(entry.get("depth", 1) if in_parent else 0)
                    item_widget = QWidget()
                    item_layout = QHBoxLayout()
                    # Children of a parent group are indented by nesting level.
                    left_margin = 4 + 24 * depth
                    item_layout.setContentsMargins(left_margin, 2, 4, 2)
                    item_layout.setSpacing(6)

                    color_btn = QPushButton()
                    color_btn.setFixedSize(22, 22)
                    self._update_marker_swatch(group, color_btn)
                    color_btn.setCursor(QCursor(Qt.PointingHandCursor))
                    color_btn.clicked.connect(
                        lambda checked=False, g=group, btn=color_btn: self._show_color_shape_menu(g, btn)
                    )
                    item_layout.addWidget(color_btn)

                    checkbox = QCheckBox()
                    checkbox.setChecked(group in visible)
                    checkbox.stateChanged.connect(lambda state, g=group: self._on_group_checkbox_change(g, state))
                    checkbox.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
                    checkbox.setFixedWidth(18)
                    item_layout.addWidget(checkbox)

                    label = QLabel(str(group))
                    if in_parent:
                        label.setToolTip(
                            translate("In parent group {parent}").format(parent=in_parent)
                        )
                    item_layout.addWidget(label, 1)
                    item_layout.addStretch()

                    item_widget.setLayout(item_layout)

                    item = QListWidgetItem()
                    item.setSizeHint(item_widget.sizeHint())
                    self._set_legend_item_meta(item, "group", group)
                    item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
                    self._legend_list.addItem(item)
                    self._legend_list.setItemWidget(item, item_widget)
                elif entry["type"] == "overlay":
                    self._add_overlay_legend_item(
                        entry["label_key"],
                        entry["key"],
                        default_color=entry.get("default_color"),
                        fallback=entry.get("fallback"),
                    )
            self._apply_legend_z_order()
            if scrollbar is not None:
                scrollbar.setValue(previous_scroll)
            if previous_key is not None:
                restored = self._find_legend_item(previous_key)
                if restored is not None:
                    self._legend_list.setCurrentItem(restored)
        except Exception as exc:
            import traceback

            logger.error("Legend panel update failed: %s", exc)
            traceback.print_exc()
