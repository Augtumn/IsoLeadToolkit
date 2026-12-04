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
from core.legend_state import wants_docked_legend
from core.legend_state import wants_inline_legend

#: Methods this class expects from the classes it is composed with
#: (explicit interface, UI review item I).
REQUIRES_LegendBuildMixin = (
    "_debounce",
    "_ensure_marker_shape_map",
    "_nudge_legend",
    "_on_legend_columns_change",
    "_on_legend_inside_position_change",
    "_on_legend_outside_position_change",
    "_populate_base_shape_combo",
    "_populate_palette_combo",
    "_restore_toolbox_state",
)


#: Every widget this panel builds, with its fallback. One table instead of one assignment per line:
#: the set is visible in one place and a reset cannot forget a member.
_WIDGET_DEFAULTS: dict[str, object] = {
    'legend_inside_buttons': dict,
    'legend_outside_buttons': dict,
    'legend_columns_spin': None,
    'legend_step_spin': None,
    'auto_palette_combo': None,
    'auto_shape_set_combo': None,
    'auto_base_shape_combo': None,
    'auto_style_btn': None,
    'legend_nudge_step': 0.02,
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

        position_group = QGroupBox(translate("Legend Position"))
        position_group.setProperty('translate_key', 'Legend Position')
        position_layout = QVBoxLayout()

        position_grid = QGridLayout()
        position_grid.setHorizontalSpacing(6)
        position_grid.setVerticalSpacing(6)

        outer_grid = QGridLayout()
        outer_grid.setHorizontalSpacing(6)
        outer_grid.setVerticalSpacing(6)

        self.legend_inside_buttons = {}
        self.legend_outside_buttons = {}

        # matplotlib accepts only the lowercase location names, so that is what the state
        # stores; the readable form is the button's tooltip. Storing 'Upper left' made every
        # inside-position button raise "'Upper left' is not a valid value for loc".
        grid_positions = [
            (0, 0, 'upper left', 'Upper left', 'NW'),
            (0, 1, 'upper center', 'Upper center', 'N'),
            (0, 2, 'upper right', 'Upper right', 'NE'),
            (1, 0, 'center left', 'Center left', 'W'),
            (1, 1, 'center', 'Center', 'C'),
            (1, 2, 'center right', 'Center right', 'E'),
            (2, 0, 'lower left', 'Lower left', 'SW'),
            (2, 1, 'lower center', 'Lower center', 'S'),
            (2, 2, 'lower right', 'Lower right', 'SE'),
        ]

        for row, col, location, label_key, label in grid_positions:
            btn = QToolButton()
            btn.setText(label)
            btn.setToolTip(
                translate("Place the legend inside the plot area: {position}.").format(
                    position=translate(label_key)
                )
            )
            btn.setCheckable(True)
            btn.setFixedSize(40, 32)
            btn.clicked.connect(
                lambda checked=False, loc=location: self._on_legend_inside_position_change(loc)
            )
            self.legend_inside_buttons[location] = btn
            position_grid.addWidget(btn, row, col)

        for key, text, tooltip_key, row, col, align in [
            (
                'outside_left', translate("Outside left"),
                "Place the legend outside the plot area, on the left.", 1, 0, Qt.AlignHCenter,
            ),
            (
                'outside_right', translate("Outside right"),
                "Place the legend outside the plot area, on the right.", 1, 2, Qt.AlignHCenter,
            ),
        ]:
            btn = QToolButton()
            btn.setText(text)
            btn.setToolTip(translate(tooltip_key))
            btn.setCheckable(True)
            btn.setFixedSize(56, 32)
            btn.clicked.connect(lambda checked=False, loc=key: self._on_legend_outside_position_change(loc))
            self.legend_outside_buttons[key] = btn

        outer_grid.addWidget(self.legend_outside_buttons['outside_left'], 1, 0, Qt.AlignHCenter)
        outer_grid.addLayout(position_grid, 1, 1)
        outer_grid.addWidget(self.legend_outside_buttons['outside_right'], 1, 2, Qt.AlignHCenter)

        position_layout.addLayout(outer_grid)

        inside_location = app_state.legend_position
        outside_location = app_state.legend_location

        if outside_location and not wants_docked_legend(outside_location):
            outside_location = None

        if inside_location not in self.legend_inside_buttons:
            inside_location = None
        if outside_location not in self.legend_outside_buttons:
            outside_location = None

        # Only write normalized position state when it actually differs:
        # dispatching during panel construction would otherwise fire an
        # unnecessary observer/sync cycle on every build.
        if app_state.legend_position != inside_location:
            state_gateway.set_legend_position(inside_location)
        if app_state.legend_location != outside_location:
            state_gateway.set_legend_location(outside_location)

        self._set_legend_inside_position_button(inside_location)
        self._set_legend_outside_position_button(outside_location)

        position_group.setLayout(position_layout)
        BasePanel.add_group_page(section_toolbox, position_group, 'Legend Position')

        style_group = QGroupBox(translate("Inline Legend Style"))
        style_group.setProperty('translate_key', 'Inline Legend Style')
        style_layout = QVBoxLayout()

        columns_row = QHBoxLayout()
        columns_label = QLabel(translate("Legend Columns"))
        columns_label.setProperty('translate_key', 'Legend Columns')
        columns_row.addWidget(columns_label)
        self.legend_columns_spin = QSpinBox()
        self.legend_columns_spin.setRange(0, 5)
        self.legend_columns_spin.setSpecialValueText(translate("Auto"))
        self.legend_columns_spin.setValue(app_state.legend_columns)
        # Full re-render on every spin tick is expensive; debounce like the
        # data panel's slider callbacks.
        self.legend_columns_spin.setKeyboardTracking(False)
        self.legend_columns_spin.valueChanged.connect(self._schedule_legend_columns_change)
        columns_row.addWidget(self.legend_columns_spin)
        style_layout.addLayout(columns_row)

        step_row = QHBoxLayout()
        step_label = QLabel(translate("Nudge Step"))
        step_label.setProperty('translate_key', 'Nudge Step')
        step_row.addWidget(step_label)
        self.legend_step_spin = QDoubleSpinBox()
        self.legend_step_spin.setRange(0.001, 0.5)
        self.legend_step_spin.setDecimals(3)
        self.legend_step_spin.setSingleStep(0.005)
        self.legend_step_spin.setValue(float(app_state.legend_nudge_step))
        self.legend_step_spin.valueChanged.connect(self._on_nudge_step_change)
        step_row.addWidget(self.legend_step_spin)
        style_layout.addLayout(step_row)

        self.legend_apply_all_check = QCheckBox(translate("Apply legend changes to all panels"))
        self.legend_apply_all_check.setProperty(
            'translate_key', 'Apply legend changes to all panels'
        )
        self.legend_apply_all_check.setChecked(legend_applies_to_all_panels())
        self.legend_apply_all_check.toggled.connect(set_legend_applies_to_all_panels)
        style_layout.addWidget(self.legend_apply_all_check)

        nudge_label = QLabel(translate("Nudge Legend"))
        nudge_label.setProperty('translate_key', 'Nudge Legend')
        style_layout.addWidget(nudge_label)

        nudge_grid = QGridLayout()
        nudge_grid.setHorizontalSpacing(6)
        nudge_grid.setVerticalSpacing(6)

        up_btn = QToolButton()
        up_btn.setText("↑")
        up_btn.setToolTip(translate("Nudge legend up"))
        up_btn.setFixedSize(32, 28)
        up_btn.clicked.connect(lambda checked=False: self._nudge_legend(0.0, self.legend_nudge_step))

        down_btn = QToolButton()
        down_btn.setText("↓")
        down_btn.setToolTip(translate("Nudge legend down"))
        down_btn.setFixedSize(32, 28)
        down_btn.clicked.connect(lambda checked=False: self._nudge_legend(0.0, -self.legend_nudge_step))

        left_btn = QToolButton()
        left_btn.setText("←")
        left_btn.setToolTip(translate("Nudge legend left"))
        left_btn.setFixedSize(32, 28)
        left_btn.clicked.connect(lambda checked=False: self._nudge_legend(-self.legend_nudge_step, 0.0))

        right_btn = QToolButton()
        right_btn.setText("→")
        right_btn.setToolTip(translate("Nudge legend right"))
        right_btn.setFixedSize(32, 28)
        right_btn.clicked.connect(lambda checked=False: self._nudge_legend(self.legend_nudge_step, 0.0))

        nudge_grid.addWidget(up_btn, 0, 1)
        nudge_grid.addWidget(left_btn, 1, 0)
        nudge_grid.addWidget(right_btn, 1, 2)
        nudge_grid.addWidget(down_btn, 2, 1)
        style_layout.addLayout(nudge_grid)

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
        BasePanel.add_group_page(section_toolbox, style_group, 'Inline Legend Style')

        self._restore_toolbox_state(section_toolbox, 'legend')
        self.legend_nudge_step = float(app_state.legend_nudge_step)

        layout.addWidget(section_toolbox)
        layout.addStretch()
        self._is_initialized = True
        return widget

    def _schedule_legend_columns_change(self, _value=None):
        """Debounced legend-columns update (full re-render)."""
        self._debounce(
            "legend_columns",
            lambda: self._on_legend_columns_change(self.legend_columns_spin.value()),
            300,
        )

    # ------ 位置 ------

    def _set_legend_inside_position_button(self, location):
        buttons = (self.legend_inside_buttons or {})
        if not buttons:
            return
        target = buttons.get(location)
        for value, btn in buttons.items():
            btn.blockSignals(True)
            btn.setChecked(btn is target)
            btn.blockSignals(False)

    def _set_legend_outside_position_button(self, location):
        buttons = (self.legend_outside_buttons or {})
        if not buttons:
            return
        target = buttons.get(location)
        for value, btn in buttons.items():
            btn.blockSignals(True)
            btn.setChecked(btn is target)
            btn.blockSignals(False)

    def _set_legend_position_button(self, location):
        if location and not wants_inline_legend(location):
            self._set_legend_outside_position_button(location)
        else:
            self._set_legend_inside_position_button(location)
