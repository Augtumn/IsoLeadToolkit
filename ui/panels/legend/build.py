"""Legend panel UI construction and editors."""
from __future__ import annotations

from ui.panels.widget_state import reset_widget_state

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QToolBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core import app_state, state_gateway, translate
from PyQt5.QtWidgets import QCheckBox

from ui.panels.base_panel import BasePanel
from ui.panels.panel_style import (
    legend_applies_to_all_panels,
    set_legend_applies_to_all_panels,
)
from core.legend_state import wants_inline_legend

#: Methods this class expects from the classes it is composed with
#: (explicit interface, UI review item I).
REQUIRES_LegendBuildMixin = (
    "_ensure_marker_shape_map",
    "_populate_base_shape_combo",
    "_populate_palette_combo",
    "_restore_toolbox_state",
)


#: Every widget this panel builds, with its fallback. One table instead of one assignment per line:
#: the set is visible in one place and a reset cannot forget a member.
_WIDGET_DEFAULTS: dict[str, object] = {
    'auto_palette_combo': None,
    'auto_shape_set_combo': None,
    'auto_base_shape_combo': None,
    'auto_style_btn': None,
    '_last_palette_name': None,
}


class LegendBuildMixin:
    """Build and helper methods for legend panel."""
    legend_inside_buttons = None
    legend_outside_buttons = None

    # Declared by the class that uses them, so no probe is needed for widgets
    # that build() creates later (UI review item B).

    def reset_state(self):
        super().reset_state()
        reset_widget_state(self, _WIDGET_DEFAULTS)


    def build(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        section_toolbox = QToolBox()
        section_toolbox.setObjectName('legend_section_toolbox')

        style_group = QGroupBox(translate("Group Style"))
        style_group.setProperty('translate_key', 'Group Style')
        style_layout = QVBoxLayout()

        self.legend_apply_all_check = QCheckBox(translate("Apply legend changes to all panels"))
        self.legend_apply_all_check.setProperty(
            'translate_key', 'Apply legend changes to all panels'
        )
        self.legend_apply_all_check.setChecked(legend_applies_to_all_panels())
        self.legend_apply_all_check.toggled.connect(set_legend_applies_to_all_panels)
        style_layout.addWidget(self.legend_apply_all_check)

        # Columns and nudge belong to the in-plot legend, which is an export concern; they are
        # set in the export preview, where the result is visible.

        auto_palette_row = QHBoxLayout()
        auto_palette_label = QLabel(translate("Color Scale"))
        auto_palette_label.setProperty('translate_key', 'Color Scale')
        auto_palette_row.addWidget(auto_palette_label)
        self.auto_palette_combo = QComboBox()
        self.auto_palette_combo.setIconSize(QSize(120, 12))
        try:
            from visualization.style_manager import style_manager_instance
            palette_names = style_manager_instance.get_palette_names()
        except Exception:
            palette_names = ['vibrant', 'bright', 'muted']
        self._populate_palette_combo(palette_names)
        current_scheme = app_state.color_scheme
        index = self.auto_palette_combo.findData(current_scheme)
        if index >= 0:
            self.auto_palette_combo.setCurrentIndex(index)
        self._last_palette_name = current_scheme
        self.auto_palette_combo.currentIndexChanged.connect(self._on_auto_palette_change)
        auto_palette_row.addWidget(self.auto_palette_combo)
        style_layout.addLayout(auto_palette_row)

        auto_shape_row = QHBoxLayout()
        auto_shape_label = QLabel(translate("Shape Set"))
        auto_shape_label.setProperty('translate_key', 'Shape Set')
        auto_shape_row.addWidget(auto_shape_label)
        self.auto_shape_set_combo = QComboBox()
        self.auto_shape_set_combo.addItem(translate("All Shapes"), "all")
        self.auto_shape_set_combo.addItem(translate("Preset shape set"), "basic")
        self.auto_shape_set_combo.addItem(translate("Custom…"), "__custom__")
        for name, shapes in app_state.custom_shape_sets.items():
            self.auto_shape_set_combo.addItem(name, list(shapes))
        self.auto_shape_set_combo.currentIndexChanged.connect(self._on_shape_set_change)
        auto_shape_row.addWidget(self.auto_shape_set_combo)
        style_layout.addLayout(auto_shape_row)

        base_shape_row = QHBoxLayout()
        base_shape_label = QLabel(translate("Base shape"))
        base_shape_label.setProperty('translate_key', 'Base Shape')
        base_shape_row.addWidget(base_shape_label)
        self._ensure_marker_shape_map()
        self.auto_base_shape_combo = QComboBox()
        self._populate_base_shape_combo()
        base_marker = app_state.plot_marker_shape
        for idx in range(self.auto_base_shape_combo.count()):
            if self.auto_base_shape_combo.itemData(idx) == base_marker:
                self.auto_base_shape_combo.setCurrentIndex(idx)
                break
        base_shape_row.addWidget(self.auto_base_shape_combo)
        style_layout.addLayout(base_shape_row)

        auto_btn = QPushButton(translate("Auto Style"))
        auto_btn.setProperty('translate_key', 'Auto Style')
        auto_btn.setToolTip(translate("Assign palette and shapes to all groups"))
        auto_btn.clicked.connect(self._auto_assign_styles)
        self.auto_style_btn = auto_btn
        style_layout.addWidget(auto_btn)

        style_group.setLayout(style_layout)
        BasePanel.add_group_page(section_toolbox, style_group, 'Group Style')

        self._restore_toolbox_state(section_toolbox, 'legend')

        layout.addWidget(section_toolbox)
        layout.addStretch()
        self._is_initialized = True
        return widget

