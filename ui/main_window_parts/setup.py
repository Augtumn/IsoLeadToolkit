"""UI setup mixin for main window."""
from __future__ import annotations

import logging
import os

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QLineEdit,
    QAbstractItemView,
    QAction,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QProgressBar,
    QPushButton,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from core import app_state, available_languages, set_language, state_gateway, translate

#: Methods this class expects from the classes it is composed with
#: (explicit interface, UI review item I).
REQUIRES_MainWindowSetupMixin = (
    "_show_section_dialog",
    "_reload_legend_panel",
)

logger = logging.getLogger(__name__)
QT_DEBUG_MODE = os.environ.get("ISOTOPES_QT_DEBUG", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}


class LegendListWidget(QListWidget):
    """Legend list widget with lightweight debug tracing for drag/drop.

    Drops are delegated to the main window handlers:
    - ``_legend_drop_handler`` — merge groups into parents / nest parents;
    - ``_legend_reorder_handler`` — plain reordering via legend_item_order.
    Qt's default InternalMove drop is bypassed so rows can never stack
    ("OnItem" ambiguity).
    """
    _legend_drop_handler = None
    _legend_reorder_handler = None

    # Declared by the class that uses them, so no probe is needed for widgets
    # that build() creates later (UI review item B).

    def startDrag(self, actions):
        # Remember which rows started the drag: during an internal move the
        # selection can change before dropEvent is delivered.
        self._dragging_items = list(self.selectedItems())
        super().startDrag(actions)

    def dropEvent(self, event):
        if QT_DEBUG_MODE:
            logger.debug("Legend dropEvent begin: count=%d", self.count())
        handler = self._legend_drop_handler
        if handler is not None and handler(self, event):
            if QT_DEBUG_MODE:
                logger.debug("Legend dropEvent handled by parent-group handler")
            event.acceptProposedAction()
            return
        reorder = self._legend_reorder_handler
        if reorder is not None and reorder(self, event):
            if QT_DEBUG_MODE:
                logger.debug("Legend dropEvent handled by reorder handler")
            event.acceptProposedAction()
            return
        super().dropEvent(event)
        if QT_DEBUG_MODE:
            logger.debug("Legend dropEvent end: count=%d", self.count())


class MainWindowSetupMixin:
    """Setup methods for main window widgets and menus."""
    _embedding_progress_bar = None
    _legend_layout_state = None
    _legend_list = None
    _legend_title_label = None
    _menu_actions = None
    file_menu = None
    lang_menu = None
    legend_settings_btn = None
    legend_splitter = None
    panels_menu = None

    # Declared by the class that uses them, so no probe is needed for widgets
    # that build() creates later (UI review item B).

    def _setup_ui(self):
        """设置 UI 基本属性"""
        self.setWindowTitle("Isotopes Analyse")
        self.resize(1200, 800)
        self.setMinimumSize(800, 600)

        # 中央部件
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)

        # 主布局
        self.main_layout = QVBoxLayout(self.central_widget)
        # Inline, non-blocking notices: the window owns one bar (the KDE KMessageWidget
        # pattern) and the rest of the application reaches it through the notify callback,
        # so code below the ui layer can show a notice without importing ui.
        from ui.widgets import install_message_bar, show_inline_message

        self._message_bar = install_message_bar(self.central_widget)
        state_gateway.set_notify_callback(
            lambda text, severity="warning", timeout_ms=6000:
                show_inline_message(self.central_widget, text, severity, timeout_ms)
        )
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        # Matplotlib 画布区域
        self.canvas_widget = QWidget()
        self.canvas_root_layout = QVBoxLayout(self.canvas_widget)
        self.canvas_root_layout.setContentsMargins(0, 0, 0, 0)
        self.canvas_root_layout.setSpacing(0)

        self.plot_container = QWidget()
        self.canvas_layout = QVBoxLayout(self.plot_container)
        self.canvas_layout.setContentsMargins(0, 0, 0, 0)
        self.canvas_layout.setSpacing(0)

        self.legend_panel = QWidget()
        legend_layout = QVBoxLayout(self.legend_panel)
        legend_layout.setContentsMargins(8, 8, 8, 8)
        legend_layout.setSpacing(6)
        legend_title = QLabel(translate("Legend"))
        legend_title.setProperty("keepStyle", True)  # survive _NativeStyleFilter
        legend_title.setStyleSheet("font-weight: bold;")
        legend_layout.addWidget(legend_title)

        # Legend settings entry (parents are created via context menu or by
        # dragging a parent row onto another parent row to nest it).
        settings_row = QWidget()
        settings_layout = QHBoxLayout(settings_row)
        settings_layout.setContentsMargins(0, 0, 0, 0)
        settings_layout.setSpacing(4)
        # The panel no longer configures a legend: it is the group list and the look of the
        # points, and the legend of a figure is set in the export preview.
        self.legend_settings_btn = QPushButton(translate("Point Settings…"))
        self.legend_settings_btn.setToolTip(
            translate("Open the point and group appearance settings")
        )
        self.legend_settings_btn.clicked.connect(self._open_legend_settings)
        settings_layout.addWidget(self.legend_settings_btn, 1)
        legend_layout.addWidget(settings_row)

        search_row = QWidget()
        search_layout = QHBoxLayout(search_row)
        search_layout.setContentsMargins(0, 0, 0, 0)
        search_layout.setSpacing(4)
        self.legend_search_edit = QLineEdit()
        self.legend_search_edit.setProperty('translate_key', 'Search legend...')
        self.legend_search_edit.setPlaceholderText(translate("Search legend…"))
        self.legend_search_edit.setClearButtonEnabled(True)
        self.legend_search_edit.textChanged.connect(self._on_legend_search_changed)
        self.legend_search_edit.returnPressed.connect(self._on_legend_search_return)
        search_layout.addWidget(self.legend_search_edit, 1)
        legend_layout.addWidget(search_row)

        batch_row = QWidget()
        batch_layout = QHBoxLayout(batch_row)
        batch_layout.setContentsMargins(0, 0, 0, 0)
        batch_layout.setSpacing(4)
        self.legend_select_all_btn = QPushButton(translate("Select all"))
        self.legend_select_all_btn.setToolTip(translate("Show every group again"))
        self.legend_select_all_btn.clicked.connect(self._on_legend_select_all)
        batch_layout.addWidget(self.legend_select_all_btn, 1)
        self.legend_invert_btn = QPushButton(translate("Invert Selection"))
        self.legend_invert_btn.setToolTip(
            translate("Hide the visible groups and show the hidden ones")
        )
        self.legend_invert_btn.clicked.connect(self._on_legend_invert_selection)
        batch_layout.addWidget(self.legend_invert_btn, 1)
        legend_layout.addWidget(batch_row)

        legend_list = LegendListWidget()
        legend_list.setSelectionMode(QAbstractItemView.SingleSelection)
        legend_list.setUniformItemSizes(False)
        legend_list.setIconSize(QSize(14, 14))
        legend_list.setDragDropMode(QAbstractItemView.InternalMove)
        legend_list.setDragDropOverwriteMode(False)
        legend_list.setDefaultDropAction(Qt.MoveAction)
        legend_list.setDragEnabled(True)
        legend_list.setAcceptDrops(True)
        legend_list.setDropIndicatorShown(True)
        legend_list.itemDoubleClicked.connect(self._on_legend_item_double_clicked)
        legend_list.setContextMenuPolicy(Qt.CustomContextMenu)
        legend_list.customContextMenuRequested.connect(self._show_legend_context_menu)
        legend_layout.addWidget(legend_list, 1)
        self.legend_panel.setMinimumWidth(160)
        self._legend_title_label = legend_title
        self._legend_list = legend_list
        legend_list._legend_drop_handler = self._handle_legend_drop
        legend_list._legend_reorder_handler = self._handle_legend_reorder
        try:
            legend_list.model().rowsMoved.connect(self._on_legend_rows_moved)
        except Exception as exc:
            logger.warning("Failed to connect legend rowsMoved signal: %s", exc)

        self.legend_splitter = QSplitter(Qt.Horizontal)
        self.legend_splitter.setChildrenCollapsible(False)
        self.legend_splitter.setOpaqueResize(False)
        self.legend_splitter.addWidget(self.legend_panel)
        self.legend_splitter.addWidget(self.plot_container)
        self.canvas_root_layout.addWidget(self.legend_splitter)
        self._apply_legend_panel_layout()

        self.main_layout.addWidget(self.canvas_widget)

        # 浮动dock区域
        self.dock_widgets = []

    def _setup_menubar(self):
        """设置菜单栏"""
        menubar = self.menuBar()
        self.menubar = menubar

        # 文件与编辑菜单：动作登记一次，菜单由声明组装（KActionCollection 模式）。
        # _menu_actions 保留为兼容别名，指向登记处的 QAction。
        from ui.action_registry import ActionRegistry

        self.action_registry = ActionRegistry(self)
        self.file_menu = menubar.addMenu(translate("File"))
        self._menu_actions = {}

        self.action_registry.register("reload", "Import data…", self._reload_data, shortcut="Ctrl+R")
        self.action_registry.register("export_session", "Export Session…", self._export_session)
        self.action_registry.register("import_session", "Import Session…", self._import_session)
        self.action_registry.register(
            "entry_workbook", "Data Entry (Excel)…", self._show_entry_workbook, shortcut="Ctrl+N",
            tooltip_key="Generate the TerraLID entry template, validate it, or import it",
        )
        self.action_registry.register("exit", "Exit", self.close, shortcut="Ctrl+Q")
        self.action_registry.register("log", "View Log…", self._show_log_viewer)
        self.action_registry.build_menu(self.file_menu, [
            "reload", "-", "export_session", "import_session", "-",
            "entry_workbook", "-", "exit", "-", "log",
        ])

        edit_menu = menubar.addMenu(translate("Edit"))
        store = app_state.state_store
        edit_menu.aboutToShow.connect(self.action_registry.update_enabled)
        self.file_menu.aboutToShow.connect(self.action_registry.update_enabled)
        self.action_registry.register(
            "undo", "Undo", self._undo_triggered, shortcut="Ctrl+Z",
            enabled_when=lambda: bool(store._undo_stack),
        )
        self.action_registry.register(
            "redo", "Redo", self._redo_triggered, shortcut="Ctrl+Y",
            enabled_when=lambda: bool(store._redo_stack),
        )
        self.action_registry.build_menu(edit_menu, ["undo", "redo"])
        self.edit_menu = edit_menu
        for action_id, action in (
            ("reload", None), ("exit", None), ("log", None),
            ("export_session", None), ("import_session", None), ("entry_workbook", None),
        ):
            self._menu_actions[action_id] = self.action_registry.get(action_id)

        panels_menu = menubar.addMenu(translate("Panels"))
        self.panels_menu = panels_menu

        for label, key, shortcut in [
            ("Data", "data", "Ctrl+D"),
            ("Display", "display", "Ctrl+Shift+D"),
            ("Analysis", "analysis", "Ctrl+Shift+A"),
            ("Export", "export", "Ctrl+E"),
            ("Legend", "legend", "Ctrl+L"),
            ("Geochemistry", "geochemistry", "Ctrl+G"),
        ]:
            action = QAction(translate(label), self)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(lambda checked, k=key: self._show_section_dialog(k))
            panels_menu.addAction(action)
            self._menu_actions[key] = action

        menubar.addSeparator()

        self.lang_menu = menubar.addMenu(translate("Language"))
        for code, label in dict(available_languages()).items():
            lang_action = QAction(label, self)
            lang_action.triggered.connect(lambda checked, c=code: set_language(c))
            self.lang_menu.addAction(lang_action)

        app_state.register_language_listener(self._refresh_language)

    def _show_log_viewer(self) -> None:
        """Open the in-app log viewer dialog."""
        try:
            from ui.dialogs.log_viewer import show_log_viewer

            show_log_viewer(self)
        except Exception as err:
            logger.warning("Failed to open log viewer: %s", err)

    def _show_entry_workbook(self) -> None:
        """Open the TerraLID lead-isotope data-entry (Excel workbook) dialog."""
        try:
            from ui.dialogs.entry_workbook import show_entry_workbook_dialog

            show_entry_workbook_dialog(self)
        except Exception as err:
            logger.warning("Failed to open entry workbook dialog: %s", err)

    def _setup_toolbar(self):
        """设置工具栏"""
        self.toolbar = QToolBar("Main Toolbar")
        self.toolbar.setMovable(False)
        self.toolbar.setIconSize(QSize(20, 20))
        self.toolbar.setObjectName("MainToolbar")
        self.addToolBar(self.toolbar)

    def _setup_statusbar(self):
        """设置状态栏，含异步嵌入计算进度条"""
        status_bar = self.statusBar()
        status_bar.showMessage(translate("Ready"))

        self._embedding_progress_bar = QProgressBar()
        self._embedding_progress_bar.setRange(0, 100)
        self._embedding_progress_bar.setValue(0)
        self._embedding_progress_bar.setTextVisible(True)
        self._embedding_progress_bar.setMaximumWidth(300)
        self._embedding_progress_bar.setMaximumHeight(18)
        self._embedding_progress_bar.hide()

        self._status_info_label = QLabel()
        self._status_info_label.setContentsMargins(4, 0, 8, 0)
        status_bar.addPermanentWidget(self._status_info_label)

        status_bar.addPermanentWidget(self._embedding_progress_bar)

        # Refresh the mode label whenever the render mode changes (panel
        # dialogs switch modes without rebuilding the status bar).
        app_state.register_render_mode_listener(lambda _mode: self._refresh_status_info())

        self._refresh_status_info()

        def _on_embedding_progress(percent: int, stage: str) -> None:
            bar = self._embedding_progress_bar
            if bar is None:
                return
            if percent >= 100 or stage == "done":
                bar.hide()
                status_bar.showMessage(translate("Ready"))
                return
            stage_names = {
                "prepare": translate("Preparing…"),
                "umap_init": translate("UMAP Initializing…"),
                "umap_fit": translate("UMAP Computing…"),
                "tsne_init": translate("t-SNE Initializing…"),
                "tsne_fit": translate("t-SNE Computing…"),
                "pca_scale": translate("PCA Scaling…"),
                "pca_fit": translate("PCA Computing…"),
                "robust_scale": translate("Robust PCA scaling…"),
                "robust_mcd_fit": translate("Robust PCA computing…"),
                "robust_fallback_pca_fit": translate("Robust PCA computing…"),
            }
            label = stage_names.get(stage, stage)
            bar.setFormat(f"{label}  %p%")
            bar.setValue(percent)
            bar.show()

        state_gateway.set_embedding_progress_callback(_on_embedding_progress)

    def _refresh_status_info(self) -> None:
        """Update status bar info label with current app state summary."""
        df = app_state.df_global
        if df is not None and len(df) > 0:
            n = len(df)
            # Show the user-friendly mode name (e.g. "Pb Evolution 206-207"
            # for the internal "PB_EVOL_76" code) via the locale table.
            mode = translate(str(app_state.render_mode))
            group_cols = app_state.group_cols
            g = len(group_cols)
            text = translate(
                "Samples: {n} | Mode: {mode} | Groups: {g}",
                n=n, mode=mode, g=g,
            )
        else:
            text = translate("No data loaded")
        self._status_info_label.setText(text)

    def _apply_legend_panel_layout(self):
        try:
            # The docked panel is the screen''s legend and is always shown; the outside/inside
            # distinction went away with the in-plot legend.
            is_outside = True
            if not self.legend_splitter is not None:
                return

            layout_state = (location_key, is_outside)
            if self._legend_layout_state == layout_state:
                return
            # Record the state here, not at the end: the "inside" branch below
            # returns early, and leaving the cache untouched made switching back
            # to the same outside side a no-op (the panel stayed hidden).
            self._legend_layout_state = layout_state

            self.legend_panel.setVisible(is_outside)
            if not is_outside:
                if self._legend_list is not None and self._legend_list is not None:
                    self._legend_list.clear()
                self.legend_splitter.setSizes([0, 1])
                return

            if self.legend_splitter.orientation() != Qt.Horizontal:
                self.legend_splitter.setOrientation(Qt.Horizontal)
            first = self.legend_panel if location_key == "outside_left" else self.plot_container
            second = self.plot_container if location_key == "outside_left" else self.legend_panel

            if self.legend_splitter.indexOf(first) != 0:
                self.legend_splitter.insertWidget(0, first)
            if self.legend_splitter.indexOf(second) != 1:
                self.legend_splitter.insertWidget(1, second)

            self.legend_splitter.setStretchFactor(0, 0)
            self.legend_splitter.setStretchFactor(1, 1)

            sizes = self.legend_splitter.sizes()
            if len(sizes) >= 2 and min(sizes) == 0:
                self.legend_splitter.setSizes([200, 800])
        except Exception as exc:
            import traceback

            logger.error("Legend splitter layout failed: %s", exc)
            traceback.print_exc()

    def _refresh_language(self):
        """刷新菜单与状态栏语言"""
        if self.file_menu is not None:
            self.file_menu.setTitle(translate("File"))
        actions = (self._menu_actions or {})
        if "reload" in actions:
            actions["reload"].setText(translate("Import data…"))
        if "exit" in actions:
            actions["exit"].setText(translate("Exit"))
        if "log" in actions:
            actions["log"].setText(translate("View Log…"))
        if "export_session" in actions:
            actions["export_session"].setText(translate("Export Session…"))
        if "import_session" in actions:
            actions["import_session"].setText(translate("Import Session…"))
        if "entry_workbook" in actions:
            actions["entry_workbook"].setText(translate("Data Entry (Excel)…"))
            actions["entry_workbook"].setToolTip(
                translate("Generate the TerraLID entry template, validate it, or import it")
            )
        if self.legend_settings_btn is not None and self.legend_settings_btn is not None:
            self.legend_settings_btn.setText(translate("Point Settings…"))
        if "data" in actions:
            actions["data"].setText(translate("Data"))
        if "display" in actions:
            actions["display"].setText(translate("Display"))
        if "analysis" in actions:
            actions["analysis"].setText(translate("Analysis"))
        # The canvas toolbar's own actions are QActions, which refresh_widget_tree below does not
        # reach (it walks widgets): the axis-scale lock carries copy, so it is retranslated here.
        if self._axis_lock_action is not None:
            self._axis_lock_action.setText(translate("Lock Axis Scale"))
            self._axis_lock_action.setToolTip(
                translate(
                    "Lock the axis scale so new data is drawn on the same ranges. "
                    "While it is on, the lock wins over a ternary zoom."
                )
            )
        # Panels keep a widget tree tagged with translate_key; BasePanel._update_translations
        # rewrites those texts in place. Nothing called it on a language change, so the data,
        # display and legend panels stayed in the language they were built in while the menus
        # switched - the panels are discovered by type so a new panel is covered automatically.
        try:
            from ui.panels.base_panel import BasePanel
            from ui.translation_refresh import refresh_placeholder_texts, refresh_widget_tree

            # Refresh the window's copy, then the widgets that tag themselves. The retranslator
            # only touches label-like widgets: window titles, combo entries and tab/toolbox
            # items are left alone, because those hold layout and data rather than copy.
            refresh_widget_tree(self)
            refresh_placeholder_texts(self)
            for panel in self.findChildren(BasePanel):
                panel._update_translations()
        except Exception as err:
            logger.warning("Could not refresh panel translations: %s", err)
        if "export" in actions:
            actions["export"].setText(translate("Export"))
        if "legend" in actions:
            actions["legend"].setText(translate("Legend"))
        if "geochemistry" in actions:
            actions["geochemistry"].setText(translate("Geochemistry"))
        if self.lang_menu is not None:
            self.lang_menu.setTitle(translate("Language"))
        if self.panels_menu is not None:
            self.panels_menu.setTitle(translate("Panels"))
        if self.statusBar() is not None:
            self.statusBar().showMessage(translate("Ready"))

        self._refresh_status_info()

        if self._legend_title_label is not None and self._legend_title_label is not None:
            last_title = app_state.legend_last_title
            if last_title:
                self._legend_title_label.setText(str(last_title))
            else:
                self._legend_title_label.setText(translate("Legend"))

    def _undo_triggered(self) -> None:
        """Undo, then make it visible: the selection marks and every panel repaint.

        The state revert alone changed numbers nobody could see - the reported "undo does
        nothing". The marks and the render are the part the user actually watches.
        """
        if not state_gateway.undo():
            self.statusBar().showMessage(translate("Nothing to undo."), 2000)
            return
        from visualization.events import repaint_panels, refresh_selection_overlay

        refresh_selection_overlay()
        repaint_panels()
        self._reload_legend_panel()
        # The legend check boxes follow the state: a reverted group visibility must show
        # reverted, which only a rebuild of the list reads back.
        self._reload_legend_panel()

    def _redo_triggered(self) -> None:
        """Redo, then repaint exactly as undo does."""
        if not state_gateway.redo():
            self.statusBar().showMessage(translate("Nothing to redo."), 2000)
            return
        from visualization.events import repaint_panels, refresh_selection_overlay

        refresh_selection_overlay()
        repaint_panels()
