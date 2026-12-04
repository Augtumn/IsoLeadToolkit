"""Widget construction for the export preview dialog."""
from __future__ import annotations

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from types import SimpleNamespace
from application.use_cases.export_image import available_image_presets
from core import app_state, state_gateway, translate


class ExportPreviewControlsMixin:
    """Widget construction for the export preview dialog."""

    def _build_preview_controls(self, dialog, main_layout, image_ext, label_size_for_export, legend_size_for_export, params, point_size_for_export, preset_key, tick_size_for_export, title_size_for_export):
        """Build the preview dialog controls (rows 1-4) and return them."""
        control_widget = QWidget()
        control_layout = QVBoxLayout(control_widget)
        control_layout.setContentsMargins(4, 4, 4, 4)
        control_layout.setSpacing(4)

        # Row 1: Preset + Format
        row1 = QHBoxLayout()
        row1.addWidget(QLabel(translate("Journal Preset")))
        preset_combo = QComboBox()
        for _preset_key, _preset_label in available_image_presets():
            preset_combo.addItem(translate(_preset_label), _preset_key)
        idx = preset_combo.findData(str(preset_key))
        if idx >= 0:
            preset_combo.setCurrentIndex(idx)
        row1.addWidget(preset_combo)

        row1.addSpacing(12)
        row1.addWidget(QLabel(translate("Image Format")))
        format_combo = QComboBox()
        format_combo.addItem("PNG", "png")
        format_combo.addItem("TIFF", "tiff")
        format_combo.addItem("PDF", "pdf")
        format_combo.addItem("SVG", "svg")
        format_combo.addItem("EPS", "eps")
        fidx = format_combo.findData(str(image_ext))
        if fidx >= 0:
            format_combo.setCurrentIndex(fidx)
        row1.addWidget(format_combo)
        row1.addStretch()
        control_layout.addLayout(row1)

        # Helper: slider + spin pair
        def _add_slider_spin(parent_layout, label_text, translate_key, min_val, max_val, step, init_val):
            row = QHBoxLayout()
            label = QLabel(label_text)
            label.setProperty('translate_key', translate_key)
            row.addWidget(label)
            slider = QSlider(Qt.Horizontal)
            slider.setRange(min_val, max_val)
            slider.setSingleStep(step)
            slider.setValue(int(init_val))
            spin = QSpinBox()
            spin.setRange(min_val, max_val)
            spin.setSingleStep(step)
            spin.setValue(int(init_val))
            row.addWidget(slider, 1)
            row.addWidget(spin)
            parent_layout.addLayout(row)
            return slider, spin

        # Row 2: DPI + Data Point Size + Legend Marker Scale
        row2 = QHBoxLayout()
        dpi_slider, dpi_spin = _add_slider_spin(row2, translate("DPI"), "DPI", 72, 1200, 25, params['dpi'])
        ps_slider, ps_spin = _add_slider_spin(row2, translate("Data Point Size"), "Data Point Size", 1, 80, 1, point_size_for_export)
        lms_slider, lms_spin = _add_slider_spin(row2, translate("Legend Marker Size"), "Legend Marker Size", 1, 80, 1, point_size_for_export)
        control_layout.addLayout(row2)

        # Row 3: Label / Title / Tick / Legend Font sizes
        row3 = QHBoxLayout()
        lab_slider, lab_spin = _add_slider_spin(row3, translate("Label Font Size"), "Label Font Size", 4, 24, 1, label_size_for_export)
        tit_slider, tit_spin = _add_slider_spin(row3, translate("Title Font Size"), "Title Font Size", 4, 24, 1, title_size_for_export)
        tck_slider, tck_spin = _add_slider_spin(row3, translate("Tick Font Size"), "Tick Font Size", 4, 24, 1, tick_size_for_export)
        ls_slider, ls_spin = _add_slider_spin(row3, translate("Legend Size"), "Legend Size", 1, 20, 1, legend_size_for_export)
        control_layout.addLayout(row3)

        # Row 4: Tight BBox + Padding + Transparent
        row4 = QHBoxLayout()
        tight_bbox_check = QCheckBox(translate("Trim to content"))
        tight_bbox_check.setChecked(bool(params['tight_bbox']))
        row4.addWidget(tight_bbox_check)

        row4.addWidget(QLabel(translate("Padding (inches)")))
        pad_spin = QDoubleSpinBox()
        pad_spin.setRange(0.0, 1.0)
        pad_spin.setSingleStep(0.01)
        pad_spin.setDecimals(2)
        pad_spin.setValue(float(params['pad_inches']))
        pad_spin.setEnabled(tight_bbox_check.isChecked())
        tight_bbox_check.toggled.connect(pad_spin.setEnabled)
        row4.addWidget(pad_spin)

        transparent_check = QCheckBox(translate("Transparent"))
        transparent_check.setChecked(bool(params['transparent']))
        row4.addWidget(transparent_check)
        row4.addStretch()
        control_layout.addLayout(row4)

        # Row 5: where the in-plot legend goes. It belongs to the exported figure - the screen
        # leaves the legend to its panel - and this is where the result is visible, so the
        # choice lives here rather than in the legend panel.
        row5 = QHBoxLayout()
        legend_position_label = QLabel(translate("Legend in the figure"))
        legend_position_label.setProperty('translate_key', 'Legend in the figure')
        row5.addWidget(legend_position_label)
        legend_position_combo = QComboBox()
        legend_position_combo.addItem(translate("Not drawn"), "")
        for _location, _label_key in (
            ("upper left", "Upper left"), ("upper center", "Upper center"),
            ("upper right", "Upper right"), ("center left", "Center left"),
            ("center", "Center"), ("center right", "Center right"),
            ("lower left", "Lower left"), ("lower center", "Lower center"),
            ("lower right", "Lower right"),
        ):
            legend_position_combo.addItem(translate(_label_key), _location)
        _position_now = app_state.legend_position
        current_position = str(_position_now).strip().lower() if _position_now else ""
        position_index = legend_position_combo.findData(current_position)
        legend_position_combo.setCurrentIndex(position_index if position_index >= 0 else 0)
        legend_position_combo.setToolTip(
            translate("Place the legend inside the plot area: {position}.").format(
                position=legend_position_combo.currentText()
            )
        )
        row5.addWidget(legend_position_combo)

        row5.addSpacing(12)
        legend_columns_label = QLabel(translate("Legend Columns"))
        legend_columns_label.setProperty('translate_key', 'Legend Columns')
        row5.addWidget(legend_columns_label)
        legend_columns_spin = QSpinBox()
        legend_columns_spin.setRange(0, 5)
        legend_columns_spin.setSpecialValueText(translate("Auto"))
        _columns_now = app_state.legend_columns
        legend_columns_spin.setValue(int(_columns_now) if _columns_now is not None else 0)
        legend_columns_spin.setKeyboardTracking(False)
        row5.addWidget(legend_columns_spin)

        row5.addSpacing(12)
        nudge_label = QLabel(translate("Nudge Legend"))
        nudge_label.setProperty('translate_key', 'Nudge Legend')
        row5.addWidget(nudge_label)
        nudge_step_label = QLabel(translate("Nudge Step"))
        nudge_step_label.setProperty('translate_key', 'Nudge Step')
        row5.addWidget(nudge_step_label)
        legend_step_spin = QDoubleSpinBox()
        legend_step_spin.setRange(0.001, 0.5)
        legend_step_spin.setDecimals(3)
        legend_step_spin.setSingleStep(0.005)
        legend_step_spin.setValue(float(app_state.legend_nudge_step))
        row5.addWidget(legend_step_spin)
        nudge_buttons = {}
        for key, text, tooltip_key in (
            ("up", "↑", "Nudge legend up"),
            ("down", "↓", "Nudge legend down"),
            ("left", "←", "Nudge legend left"),
            ("right", "→", "Nudge legend right"),
        ):
            button = QToolButton()
            button.setText(text)
            button.setToolTip(translate(tooltip_key))
            button.setFixedSize(28, 26)
            nudge_buttons[key] = button
            row5.addWidget(button)

        row5.addStretch()
        control_layout.addLayout(row5)

        main_layout.addWidget(control_widget)
        return SimpleNamespace(
            dpi_slider=dpi_slider,
            dpi_spin=dpi_spin,
            format_combo=format_combo,
            idx=idx,
            lab_slider=lab_slider,
            lab_spin=lab_spin,
            lms_slider=lms_slider,
            lms_spin=lms_spin,
            ls_slider=ls_slider,
            ls_spin=ls_spin,
            pad_spin=pad_spin,
            preset_combo=preset_combo,
            ps_slider=ps_slider,
            ps_spin=ps_spin,
            tck_slider=tck_slider,
            tck_spin=tck_spin,
            tight_bbox_check=tight_bbox_check,
            tit_slider=tit_slider,
            tit_spin=tit_spin,
            transparent_check=transparent_check,
            legend_position_combo=legend_position_combo,
            legend_columns_spin=legend_columns_spin,
            legend_step_spin=legend_step_spin,
            nudge_buttons=nudge_buttons,
        )
