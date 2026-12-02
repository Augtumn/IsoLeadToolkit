"""Neighborhood search dialog — interactive radius adjustment."""
from __future__ import annotations
import logging
import numpy as np
import pandas as pd

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QSlider, QDoubleSpinBox, QSpinBox, QTableWidget,
    QTableWidgetItem, QGroupBox, QMessageBox, QCheckBox, QHeaderView,
    QLineEdit, QFileDialog,
)
from PyQt5.QtCore import Qt, QTimer

from core import app_state, state_gateway, translate

logger = logging.getLogger(__name__)


def show_neighborhood_search(parent=None):
    """Open the neighborhood search dialog."""
    if app_state.df_global is None:
        QMessageBox.warning(
            parent if parent else None,
            translate("Warning"),
            translate("Please load data first."),
        )
        return
    if app_state.last_embedding is None:
        QMessageBox.warning(
            parent if parent else None,
            translate("Warning"),
            translate("No embedding data. Run a dimensionality reduction first."),
        )
        return
    dialog = NeighborhoodSearchDialog(parent)
    dialog.exec_()


class NeighborhoodSearchDialog(QDialog):
    """Search for background points within radius of query group in embedding space."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(translate("Neighborhood Search"))
        self.setMinimumWidth(720)
        self.setMinimumHeight(560)
        self._result = None
        self._orig_indices: np.ndarray | None = None  # tracks original df indices
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        # ── Query group selection ──────────────────────────────────
        group_row = QHBoxLayout()
        group_row.addWidget(QLabel(translate("Query Group:")))
        self.query_combo = QComboBox()
        self.query_combo.setMinimumWidth(200)
        group_row.addWidget(self.query_combo, 1)
        layout.addLayout(group_row)

        # ── Radius control ─────────────────────────────────────────
        radius_group = QGroupBox(translate("Search Radius"))
        radius_layout = QVBoxLayout(radius_group)

        # Radius slider + spin
        radius_row = QHBoxLayout()
        radius_row.addWidget(QLabel(translate("Radius:")))
        self.radius_slider = QSlider(Qt.Horizontal)
        self.radius_slider.setRange(1, 200)
        self.radius_slider.setValue(10)  # 10/200*10 = 0.5, matching the spin
        self.radius_spin = QDoubleSpinBox()
        # Must match the slider mapping (1..200 → 0.005..10.0); a wider spin
        # range silently clamps at the slider maximum.
        self.radius_spin.setRange(0.01, 10.0)
        self.radius_spin.setSingleStep(0.05)
        self.radius_spin.setDecimals(3)
        self.radius_spin.setValue(0.5)
        radius_row.addWidget(self.radius_slider, 1)
        radius_row.addWidget(self.radius_spin)
        radius_layout.addLayout(radius_row)

        # Min neighbors
        min_row = QHBoxLayout()
        min_row.addWidget(QLabel(translate("Min Neighbors:")))
        self.min_neighbors_spin = QSpinBox()
        self.min_neighbors_spin.setRange(0, 100)
        self.min_neighbors_spin.setValue(1)
        min_row.addWidget(self.min_neighbors_spin)
        min_row.addStretch()
        radius_layout.addLayout(min_row)

        layout.addWidget(radius_group)

        # ── Column name ─────────────────────────────────────────────
        col_name_row = QHBoxLayout()
        col_name_row.addWidget(QLabel(translate("Column Name:")))
        self.col_name_edit = QLineEdit(f"_Neighbor_r{0.5:.2f}")
        col_name_row.addWidget(self.col_name_edit, 1)
        layout.addLayout(col_name_row)

        # ── Action buttons ─────────────────────────────────────────
        btn_row = QHBoxLayout()
        search_btn = QPushButton(translate("Search"))
        search_btn.clicked.connect(self._do_search)
        search_btn.setDefault(True)  # Enter triggers the search
        btn_row.addWidget(search_btn)

        self.apply_check = QCheckBox(translate("Add as group column"))
        self.apply_check.setChecked(True)
        btn_row.addWidget(self.apply_check)

        apply_btn = QPushButton(translate("Apply to Data"))
        apply_btn.clicked.connect(self._apply_as_group)
        btn_row.addWidget(apply_btn)

        export_btn = QPushButton(translate("Export Data"))
        export_btn.setToolTip(translate("Export data with new group column to CSV/Excel"))
        export_btn.clicked.connect(self._export_data)
        btn_row.addWidget(export_btn)

        btn_row.addStretch()
        layout.addLayout(btn_row)

        # ── Summary label ──────────────────────────────────────────
        self.info_label = QLabel("")
        self.info_label.setWordWrap(True)
        self.info_label.setProperty("keepStyle", True)  # survive _NativeStyleFilter
        self.info_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(self.info_label)

        # ── Results table ──────────────────────────────────────────
        self.result_table = QTableWidget()
        self.result_table.setColumnCount(4)
        self.result_table.setHorizontalHeaderLabels([
            translate("Query Point"),
            translate("# Neighbors"),
            translate("Avg Distance"),
            translate("BG Indices"),
        ])
        self.result_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.Stretch)
        self.result_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.Stretch)
        layout.addWidget(self.result_table)

        # ── Wire radius sync ──────────────────────────────────────
        def _slider_to_spin(v):
            self.radius_spin.blockSignals(True)
            self.radius_spin.setValue(v / 200.0 * 10.0)
            self.radius_spin.blockSignals(False)

        def _spin_to_slider(v):
            self.radius_slider.blockSignals(True)
            self.radius_slider.setValue(int(v / 10.0 * 200))
            self.radius_slider.blockSignals(False)

        self.radius_slider.valueChanged.connect(_slider_to_spin)
        self.radius_spin.valueChanged.connect(_spin_to_slider)
        # Live preview on slider change, debounced: the search over the full
        # embedding is too heavy to run on every slider tick.
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(350)
        self._search_timer.timeout.connect(self._do_search)

        def _schedule_search(*_args):
            self._search_timer.start()

        self.radius_slider.valueChanged.connect(_schedule_search)
        self.radius_spin.valueChanged.connect(_schedule_search)
        self.min_neighbors_spin.valueChanged.connect(_schedule_search)
        # Update column name when radius changes
        def _update_col_name(v):
            self.col_name_edit.setText(f"_Neighbor_r{float(v):.2f}")
        self.radius_spin.valueChanged.connect(_update_col_name)

        # Populate groups
        self._populate_groups()

    def _populate_groups(self):
        """Fill query group combo from current group column."""
        group_col = app_state.last_group_col
        if not group_col:
            groups = app_state.group_cols
            group_col = groups[0] if groups else None
        if not group_col:
            return
        df = app_state.df_global
        if df is None or group_col not in df.columns:
            return
        for val in sorted(df[group_col].dropna().unique(), key=str):
            self.query_combo.addItem(str(val), str(val))

    def _get_embedding_and_groups(self):
        """Get the embedding array and group labels, handling subset."""
        embedding = app_state.last_embedding
        if embedding is None:
            return None, None, None

        group_col = app_state.last_group_col
        if not group_col:
            return None, None, None

        df = app_state.df_global
        if df is None or group_col not in df.columns:
            return None, None, None

        groups = df[group_col].fillna("Unknown").astype(str).values

        indices = app_state.active_subset_indices
        if indices and len(indices) > 0:
            # The subset carries dataframe index *labels*, which are not positions: with a
            # non-default index the old code indexed the embedding by label, which either
            # raised IndexError or - worse - silently took the wrong rows. Labels are
            # resolved to positions here and only positions are used from then on.
            labels = sorted(indices)
            positions = np.asarray(df.index.get_indexer(labels), dtype=int)
            found = positions >= 0
            if not found.all():
                logger.info(
                    "Neighborhood search: %d subset index label(s) are not in the frame; skipped",
                    int((~found).sum()),
                )
            positions = positions[found]
            emb = embedding[positions]  # slice embedding to match subset
            grp = groups[positions]
            self._orig_indices = positions
        else:
            emb = embedding
            grp = groups
            self._orig_indices = np.arange(len(groups))

        n = min(len(emb), len(grp))
        if len(emb) != len(grp):
            logger.warning(
                "Neighborhood search: embedding has %d row(s) but the group column has %d; "
                "using the first %d",
                len(emb), len(grp), n,
            )
        return emb[:n], grp[:n], group_col

    def _do_search(self):
        """Run the neighborhood search and update results table."""
        query_group = self.query_combo.currentText()
        if not query_group:
            return

        radius = self.radius_spin.value()
        min_neighbors = self.min_neighbors_spin.value()

        emb, grp, group_col = self._get_embedding_and_groups()
        if emb is None:
            from ui.widgets import show_inline_message

            show_inline_message(self, translate("No embedding or group data available."))
            return

        from plugins.registry import plugin_manager
        plugin = plugin_manager.get("neighborhood_plugin")
        if plugin is None:
            from ui.widgets import show_inline_message

            show_inline_message(self, translate("Neighborhood search plugin not loaded."))
            return

        self._result = plugin.search(
            emb, grp, query_group, radius, min_neighbors=min_neighbors,
        )

        matches = self._result.get("matches", [])
        summary = self._result.get("summary", "")
        self.info_label.setText(summary)

        self.result_table.setRowCount(len(matches))
        for i, m in enumerate(matches):
            self.result_table.setItem(
                i, 0, QTableWidgetItem(str(m["query_label"])))
            self.result_table.setItem(
                i, 1, QTableWidgetItem(str(m["neighbor_count"])))
            avg_d = float(np.mean(m["distances"])) if m["distances"] else 0.0
            self.result_table.setItem(i, 2, QTableWidgetItem(f"{avg_d:.4f}"))
            # Show first few neighbor indices
            nbr_str = ", ".join(str(ni) for ni in m["neighbor_indices"][:5])
            if len(m["neighbor_indices"]) > 5:
                nbr_str += f" … (+{len(m['neighbor_indices']) - 5})"
            self.result_table.setItem(i, 3, QTableWidgetItem(nbr_str))

        self.result_table.resizeColumnsToContents()

    def _apply_as_group(self):
        """Add a new column to the dataframe marking query/neighbor points."""
        if self._result is None:
            QMessageBox.warning(
                self, translate("Warning"),
                translate("Please run the search first."))
            return

        query_group = self.query_combo.currentText()
        radius = self.radius_spin.value()
        matches = self._result.get("matches", [])

        # Copy before mutating: df_global is store-managed state.
        df = app_state.df_global.copy() if app_state.df_global is not None else None
        if df is None:
            return
        n = len(df)
        new_col = np.full(n, "Other", dtype=object)

        for m in matches:
            qi_local = m["query_index"]
            if self._orig_indices is not None and qi_local < len(self._orig_indices):
                orig_qi = int(self._orig_indices[qi_local])
                if 0 <= orig_qi < n:
                    new_col[orig_qi] = f"Query_{query_group}"

        for m in matches:
            qi_local = m["query_index"]
            for ni_local in m.get("neighbor_indices", []):
                if self._orig_indices is not None and ni_local < len(self._orig_indices):
                    orig_ni = int(self._orig_indices[ni_local])
                    if 0 <= orig_ni < n and new_col[orig_ni] == "Other":
                        new_col[orig_ni] = f"Neighbor_{query_group}"

        col_name = self.col_name_edit.text().strip() or f"_Neighbor_r{radius:.2f}"
        df[col_name] = new_col

        # Use gateway for coordinated state updates
        state_gateway.set_dataframe_and_source(
            df,
            file_path=app_state.file_path,
            sheet_name=app_state.sheet_name,
        )
        groups = list(app_state.group_cols)
        if col_name not in groups:
            groups.append(col_name)
        data_cols = list(app_state.data_cols)
        state_gateway.set_group_data_columns(groups, data_cols)
        state_gateway.set_last_group_col(col_name)
        # One bump for the whole apply: the data changed once, and each bump is a
        # re-render downstream.
        state_gateway.bump_data_version()

        # Trigger plot refresh with new group column
        try:
            from visualization.events import on_slider_change
            on_slider_change()
        except Exception as err:
            logger.warning("_apply_as_group failed: %s", err)

        from ui.widgets import show_inline_message

        show_inline_message(
            self,
            translate("Neighborhood results added as group column: {col}").format(col=col_name),
            "success",
        )

    def _export_data(self):
        """Export the current dataframe with new group column to CSV or Excel."""
        df = app_state.df_global
        if df is None:
            QMessageBox.warning(self, translate("Warning"), translate("No data to export."))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, translate("Export Data"),
            "", "CSV (*.csv);;Excel (*.xlsx)")
        if not path:
            return
        try:
            if path.lower().endswith('.csv'):
                df.to_csv(path, index=False, encoding='utf-8-sig')
                # Export match details alongside
                match_path = path.replace('.csv', '_matches.csv')
                self._export_match_table(match_path)
            else:
                with pd.ExcelWriter(path) as writer:
                    df.to_excel(writer, sheet_name="Data", index=False)
                    self._export_match_table(writer)
            QMessageBox.information(
                self, translate("Done"),
                translate("Data exported to: {path}").format(path=path))
        except Exception as e:
            QMessageBox.critical(
                self, translate("Error"),
                translate("Export failed: {error}").format(error=str(e)))

    def _export_match_table(self, target):
        """Export query-background match details with full original data columns."""
        if self._result is None or not self._result.get("matches"):
            return
        rows = []
        df = app_state.df_global
        if df is None:
            return
        from plugins.builtins.neighborhood_plugin import map_local_to_original
        # Drop internal grouping columns to keep only original data
        keep_cols = [c for c in df.columns if not c.startswith("_")]
        for m in self._result["matches"]:
            qi = map_local_to_original(m["query_index"], self._orig_indices)
            query_row = df.iloc[qi][keep_cols].to_dict() if 0 <= qi < len(df) else {}
            for ni_local, dist in zip(m["neighbor_indices"], m["distances"]):
                ni = map_local_to_original(ni_local, self._orig_indices)
                match_row = df.iloc[ni][keep_cols].to_dict() if 0 <= ni < len(df) else {}
                row = {}
                for col in keep_cols:
                    row[f"Query_{col}"] = query_row.get(col)
                    row[f"Match_{col}"] = match_row.get(col)
                row["Distance"] = round(float(dist), 6)
                rows.append(row)

        if not rows:
            return
        match_df = pd.DataFrame(rows)
        # Reorder: Distance last
        cols = [c for c in match_df.columns if c != "Distance"] + ["Distance"]
        match_df = match_df[cols]
        if isinstance(target, str):
            match_df.to_csv(target, index=False, encoding='utf-8-sig')
        else:
            match_df.to_excel(target, sheet_name="Matches", index=False)
