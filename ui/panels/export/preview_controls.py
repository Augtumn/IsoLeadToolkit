"""The export preview''s control column: four groups, each a form, each one job.

The controls used to be four dense rows with several labelled widgets crammed side by side, which
clipped their labels ("图例标记大小", "图例字号") and put unrelated settings next to each other -
the canvas size beside the point size, the legend position beside the DPI. They are grouped now:
what the file is, how the marks look, how its legend looks, and how the canvas is trimmed. A
column of forms also means adding a control costs a row, not a squeeze.
"""
from __future__ import annotations

import logging
from types import SimpleNamespace

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core import app_state, translate

logger = logging.getLogger(__name__)


def _slider_spin(min_val: int, max_val: int, step: int, init_val: int) -> tuple[QSlider, QSpinBox]:
    """A slider and a spin box sharing one value; the caller wires the two together."""
    slider = QSlider(Qt.Horizontal)
    slider.setRange(min_val, max_val)
    slider.setSingleStep(step)
    slider.setValue(int(init_val))
    slider.setMinimumWidth(120)
    spin = QSpinBox()
    spin.setRange(min_val, max_val)
    spin.setSingleStep(step)
    spin.setValue(int(init_val))
    return slider, spin


def _pair_row(slider: QWidget, spin: QWidget) -> QWidget:
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    layout.addWidget(slider, 1)
    layout.addWidget(spin, 0)
    return row


def _group(title: str) -> tuple[QGroupBox, QFormLayout]:
    box = QGroupBox(translate(title))
    box.setProperty('translate_key', title)
    form = QFormLayout(box)
    form.setContentsMargins(10, 8, 10, 8)
    form.setSpacing(6)
    form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    return box, form


def _label(text: str) -> QLabel:
    widget = QLabel(translate(text))
    widget.setProperty('translate_key', text)
    return widget


def _build_export_controls(
    image_ext: str,
    label_size_for_export: int,
    legend_size_for_export: int,
    params: dict,
    point_size_for_export: int,
    preset_key: str,
    tick_size_for_export: int,
    title_size_for_export: int,
):
    """Build the control column and its widgets."""
    from application.use_cases.export_image import available_image_presets

    column = QWidget()
    column_layout = QVBoxLayout(column)
    column_layout.setContentsMargins(4, 4, 4, 4)
    column_layout.setSpacing(8)

    # ── 版面：一张图还是并排两张 ───────────────────────
    from core.render_modes import RENDER_MODE_CHOICES

    layout_group, layout_form = _group("Layout")
    layout_combo = QComboBox()
    layout_combo.addItem(translate("Single panel"), "single")
    layout_combo.addItem(translate("Two panels"), "double")
    layout_form.addRow(_label("Arrangement"), layout_combo)

    def _mode_combo(selected: str) -> QComboBox:
        combo = QComboBox()
        for label, value in RENDER_MODE_CHOICES:
            combo.addItem(translate(label), value)
        index = combo.findData(str(selected))
        combo.setCurrentIndex(index if index >= 0 else 0)
        return combo

    # Panel A follows the mode being looked at; panel B defaults to the other open panel, so
    # the pair on screen is the pair in the file unless the user says otherwise.
    panels_now = list(app_state.plot_panels or [])
    mode_now = str(app_state.render_mode or "")
    second_default = panels_now[1] if len(panels_now) > 1 else (
        "PB_EVOL_86" if mode_now == "PB_EVOL_76" else "PB_EVOL_76"
    )
    panel_a_combo = _mode_combo(mode_now or (panels_now[0] if panels_now else "PB_EVOL_76"))
    panel_b_combo = _mode_combo(second_default)
    layout_form.addRow(_label("Panel A"), panel_a_combo)
    layout_form.addRow(_label("Panel B"), panel_b_combo)
    column_layout.addWidget(layout_group)

    # ── 输出：文件是什么 ──────────────────────────────
    output_group, output_form = _group("Output")
    preset_combo = QComboBox()
    for _preset_key, _preset_label in available_image_presets():
        preset_combo.addItem(translate(_preset_label), _preset_key)
    idx = preset_combo.findData(str(preset_key))
    if idx >= 0:
        preset_combo.setCurrentIndex(idx)
    preset_combo.setToolTip(
        translate("The journal's canvas, type sizes and dpi. Sizes you changed are kept.")
    )
    output_form.addRow(_label("Journal Preset"), preset_combo)

    format_combo = QComboBox()
    for label, value in (("PNG", "png"), ("TIFF", "tiff"), ("PDF", "pdf"), ("SVG", "svg"), ("EPS", "eps")):
        format_combo.addItem(label, value)
    fidx = format_combo.findData(str(image_ext))
    if fidx >= 0:
        format_combo.setCurrentIndex(fidx)
    output_form.addRow(_label("Image Format"), format_combo)

    dpi_slider, dpi_spin = _slider_spin(72, 1200, 25, int(params['dpi']))
    output_form.addRow(_label("DPI"), _pair_row(dpi_slider, dpi_spin))
    column_layout.addWidget(output_group)

    # ── 图形：点的样子与字号 ──────────────────────────
    marks_group, marks_form = _group("Marks")
    ps_slider, ps_spin = _slider_spin(1, 80, 1, point_size_for_export)
    marks_form.addRow(_label("Data Point Size"), _pair_row(ps_slider, ps_spin))

    lab_slider, lab_spin = _slider_spin(4, 24, 1, label_size_for_export)
    marks_form.addRow(_label("Label Font Size"), _pair_row(lab_slider, lab_spin))

    tit_slider, tit_spin = _slider_spin(4, 24, 1, title_size_for_export)
    marks_form.addRow(_label("Title Font Size"), _pair_row(tit_slider, tit_spin))

    tck_slider, tck_spin = _slider_spin(4, 24, 1, tick_size_for_export)
    marks_form.addRow(_label("Tick Font Size"), _pair_row(tck_slider, tck_spin))
    column_layout.addWidget(marks_group)

    # ── 图例：只在导出的图里存在 ──────────────────────
    legend_group, legend_form = _group("Legend")
    legend_position_combo = QComboBox()
    legend_position_combo.addItem(translate("Not drawn"), "")
    for location, label_key in (
        ("upper left", "Upper left"), ("upper center", "Upper center"),
        ("upper right", "Upper right"), ("center left", "Center left"),
        ("center", "Center"), ("center right", "Center right"),
        ("lower left", "Lower left"), ("lower center", "Lower center"),
        ("lower right", "Lower right"),
    ):
        legend_position_combo.addItem(translate(label_key), location)
    position_now = app_state.legend_position
    current_position = str(position_now).strip().lower() if position_now else ""
    position_index = legend_position_combo.findData(current_position)
    legend_position_combo.setCurrentIndex(position_index if position_index >= 0 else 0)
    legend_form.addRow(_label("Legend in the figure"), legend_position_combo)

    legend_columns_spin = QSpinBox()
    # The shared legend of a two-panel figure measures seven or eight columns on a page-width
    # canvas; a cap of five made the automatic layout unreachable for the user.
    legend_columns_spin.setRange(0, 10)
    legend_columns_spin.setSpecialValueText(translate("Auto"))
    columns_now = app_state.legend_columns
    legend_columns_spin.setValue(int(columns_now) if columns_now is not None else 0)
    legend_columns_spin.setKeyboardTracking(False)
    legend_form.addRow(_label("Legend Columns"), legend_columns_spin)

    ls_slider, ls_spin = _slider_spin(1, 20, 1, legend_size_for_export)
    legend_form.addRow(_label("Legend Size"), _pair_row(ls_slider, ls_spin))

    lms_slider, lms_spin = _slider_spin(1, 80, 1, point_size_for_export)
    legend_form.addRow(_label("Legend Marker Size"), _pair_row(lms_slider, lms_spin))

    step_row = QWidget()
    step_layout = QHBoxLayout(step_row)
    step_layout.setContentsMargins(0, 0, 0, 0)
    step_layout.setSpacing(4)
    legend_step_spin = QDoubleSpinBox()
    legend_step_spin.setRange(0.001, 0.5)
    legend_step_spin.setDecimals(3)
    legend_step_spin.setSingleStep(0.005)
    legend_step_spin.setValue(float(app_state.legend_nudge_step))
    step_layout.addWidget(legend_step_spin, 1)
    nudge_buttons = {}
    for key, text, tooltip_key in (
        ("up", "\u2191", "Nudge legend up"),
        ("down", "\u2193", "Nudge legend down"),
        ("left", "\u2190", "Nudge legend left"),
        ("right", "\u2192", "Nudge legend right"),
    ):
        button = QToolButton()
        button.setText(text)
        button.setToolTip(translate(tooltip_key))
        button.setFixedSize(28, 26)
        nudge_buttons[key] = button
        step_layout.addWidget(button)
    legend_form.addRow(_label("Nudge Step"), step_row)
    column_layout.addWidget(legend_group)

    # ── 画布：尺寸与底色 ──────────────────────────────
    canvas_group, canvas_form = _group("Canvas")
    tight_bbox_check = QCheckBox(translate("Trim to content"))
    tight_bbox_check.setChecked(bool(params['tight_bbox']))
    canvas_form.addRow(tight_bbox_check)

    pad_spin = QDoubleSpinBox()
    pad_spin.setRange(0.0, 1.0)
    pad_spin.setSingleStep(0.01)
    pad_spin.setDecimals(2)
    pad_spin.setValue(float(params['pad_inches']))
    pad_spin.setEnabled(tight_bbox_check.isChecked())
    tight_bbox_check.toggled.connect(pad_spin.setEnabled)
    canvas_form.addRow(_label("Padding (inches)"), pad_spin)

    transparent_check = QCheckBox(translate("Transparent"))
    transparent_check.setChecked(bool(params['transparent']))
    canvas_form.addRow(transparent_check)
    column_layout.addWidget(canvas_group)
    column_layout.addStretch(1)

    return SimpleNamespace(
        widget=column,
        layout_combo=layout_combo,
        panel_a_combo=panel_a_combo,
        panel_b_combo=panel_b_combo,
        layout_form=layout_form,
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
        legend_form=legend_form,
        legend_group=legend_group,
    )


class ExportPreviewControlsMixin:
    """Kept as a mixin so the dialog keeps calling a method, not a free function."""

    def _build_preview_controls(
        self,
        parent,
        main_layout,
        image_ext,
        label_size_for_export,
        legend_size_for_export,
        params,
        point_size_for_export,
        preset_key,
        tick_size_for_export,
        title_size_for_export,
    ):
        return _build_export_controls(
            image_ext=image_ext,
            label_size_for_export=label_size_for_export,
            legend_size_for_export=legend_size_for_export,
            params=params,
            point_size_for_export=point_size_for_export,
            preset_key=preset_key,
            tick_size_for_export=tick_size_for_export,
            title_size_for_export=title_size_for_export,
        )
