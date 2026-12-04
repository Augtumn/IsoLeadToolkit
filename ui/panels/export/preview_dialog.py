"""Preview dialog for image export (controls, refresh, save)."""
from __future__ import annotations

import logging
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
    QVBoxLayout,
    QWidget,
)
from core import app_state, state_gateway, translate

#: Methods this class expects from the classes it is composed with
#: (explicit interface, UI review item I).
REQUIRES_ExportPreviewDialogMixin = (
    "_build_preview_controls",
    "_create_export_figure",
    "_image_export_profile",
    "_normalize_export_target",
    "_profile_default_params",
    "_refresh_preview_overlay_labels",
    "_resolve_export_save_options",
    "_save_export_figure",
)
logger = logging.getLogger(__name__)
_PREVIEW_DEBOUNCE_MS = 400
_IMAGE_FILE_FILTERS = (
    "PNG Files (*.png);;TIFF Files (*.tiff);;PDF Files (*.pdf);;"
    "SVG Files (*.svg);;EPS Files (*.eps);;All Files (*.*)"
)


def _hide_inert_subplot_action(toolbar) -> None:
    """Remove the toolbar's subplot tool: constrained_layout ignores it."""
    try:
        actions = list(toolbar.actions())
    except Exception:
        return
    for action in actions:
        label = str(action.text() or "").replace("&", "").strip().lower()
        if label == "configure subplots":
            action.setVisible(False)
            action.setEnabled(False)


class ExportPreviewDialogMixin:
    """Preview dialog for image export (controls, refresh, save)."""

    def _on_preview_image_clicked(self):
        """Preview export result with full parameter adjustment in a separate dialog."""
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_qt5agg import NavigationToolbar2QT

        if app_state.df_global is None or len(app_state.df_global) == 0:
            QMessageBox.warning(self, translate("Warning"), translate("No data loaded."))
            return
        if app_state.fig is None:
            QMessageBox.warning(self, translate("Warning"), translate("Plot figure is not initialized."))
            return

        preset_key = self.image_preset_combo.currentData() if self.image_preset_combo is not None else 'science_single'
        profile = self._image_export_profile(str(preset_key))
        defaults = self._profile_default_params(profile)
        params = dict(defaults)
        params['preset_key'] = str(preset_key)
        point_size_for_export = int(profile.get('point_size', 60))
        legend_fontsize = float((profile.get('legend', {}) or {}).get('fontsize', 8.0))
        legend_size_for_export = int(round(legend_fontsize))
        label_size_for_export = int(round(legend_fontsize + 2.0))
        title_size_for_export = int(round(legend_fontsize + 3.0))
        tick_size_for_export = int(round(legend_fontsize - 0.5))
        image_ext = str(params.get('image_ext', 'png'))

        # The legend of the figure being exported lives here while the dialog is open: the
        # controls edit this, and the application state is only written when the file is
        # saved, as the value to start from next time.
        from dataclasses import replace as _replace_spec

        from application.use_cases.export_spec import LegendSpec

        _offset_now = app_state.legend_offset
        state_legend = LegendSpec(
            position=app_state.legend_position,
            columns=int(app_state.legend_columns),
            offset=tuple(_offset_now) if _offset_now else (0.0, 0.0),
            nudge_step=float(app_state.legend_nudge_step),
            font_size=float(legend_size_for_export),
            frame_on=bool(app_state.legend_frame_on),
            frame_alpha=float(app_state.legend_frame_alpha),
        )

        try:
            preview_fig = self._create_export_figure(
                profile,
                point_size_for_export,
                legend_size_for_export,
                label_size_for_export,
                title_size_for_export,
                tick_size_for_export,
                legend_spec=state_legend,
                # The first preview is always the single panel of the current mode: the layout
                # controls belong to the dialog that is about to be built, and this render
                # happens before it exists.
                layout="single",
                panels=(),
            )
            preview_width_px = int(round(float(profile['figsize'][0]) * float(profile['dpi'])))
            preview_height_px = int(round(float(profile['figsize'][1]) * float(profile['dpi'])))

            dialog = QDialog(self)
            dialog.setWindowTitle(translate("Export Preview"))
            dialog.resize(
                min(1600, preview_width_px + 560), min(1000, preview_height_px + 220)
            )

            main_layout = QVBoxLayout(dialog)

            # ── Control panel ──────────────────────────────────────
            _controls = self._build_preview_controls(dialog, main_layout, image_ext, label_size_for_export, legend_size_for_export, params, point_size_for_export, preset_key, tick_size_for_export, title_size_for_export)
            dpi_slider = _controls.dpi_slider
            dpi_spin = _controls.dpi_spin
            format_combo = _controls.format_combo
            idx = _controls.idx
            lab_slider = _controls.lab_slider
            lab_spin = _controls.lab_spin
            lms_slider = _controls.lms_slider
            lms_spin = _controls.lms_spin
            ls_slider = _controls.ls_slider
            ls_spin = _controls.ls_spin
            pad_spin = _controls.pad_spin
            preset_combo = _controls.preset_combo
            ps_slider = _controls.ps_slider
            ps_spin = _controls.ps_spin
            tck_slider = _controls.tck_slider
            tck_spin = _controls.tck_spin
            tight_bbox_check = _controls.tight_bbox_check
            tit_slider = _controls.tit_slider
            tit_spin = _controls.tit_spin
            transparent_check = _controls.transparent_check

            # ── Output quality ─────────────────────────────────────
            from PyQt5.QtWidgets import QGroupBox

            quality_box = QGroupBox(translate("Output Quality"))
            quality_box.setProperty('translate_key', 'Output Quality')
            quality_row = QHBoxLayout(quality_box)
            embed_fonts_check = QCheckBox(translate("Embed Fonts"))
            embed_fonts_check.setObjectName('preview_embed_fonts_check')
            embed_fonts_check.setChecked(bool(params.get('embed_fonts', True)))
            embed_fonts_check.setToolTip(
                translate("Embed TrueType fonts in PDF/EPS and keep SVG text editable.")
            )
            quality_row.addWidget(embed_fonts_check)
            white_background_check = QCheckBox(translate("White Background"))
            white_background_check.setObjectName('preview_white_background_check')
            white_background_check.setChecked(bool(params.get('white_background', True)))
            white_background_check.setToolTip(
                translate("Export on a white background regardless of the current theme.")
            )
            quality_row.addWidget(white_background_check)
            quality_row.addStretch()
            quality_panel = quality_box

            # ── Preview pane on the left, controls in a scrolling column on the right ──
            # Controls used to stack above the figure, so every added one squeezed the picture.
            from ui.panels.export.preview_canvas import PreviewCanvasHost, ScaledFigureCanvas

            # The pane scales the drawing, not the figure: a canvas that resizes the figure would
            # write the pane's size into the file.
            canvas = ScaledFigureCanvas(preview_fig)
            toolbar = NavigationToolbar2QT(canvas, dialog)
            _hide_inert_subplot_action(toolbar)
            canvas_host = PreviewCanvasHost(
                canvas, toolbar, preview_width_px, preview_height_px, dialog
            )

            controls_column = QWidget(dialog)
            column_layout = QVBoxLayout(controls_column)
            column_layout.setContentsMargins(4, 4, 4, 4)
            column_layout.setSpacing(6)
            column_layout.addWidget(_controls.widget)
            column_layout.addWidget(quality_panel)
            column_layout.addStretch()

            column_scroll = QScrollArea(dialog)
            column_scroll.setWidget(controls_column)
            column_scroll.setWidgetResizable(True)
            column_scroll.setMinimumWidth(400)
            column_scroll.setMaximumWidth(520)
            column_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

            left_column = QWidget(dialog)
            left_layout = QVBoxLayout(left_column)
            left_layout.setContentsMargins(0, 0, 0, 0)
            left_layout.addWidget(canvas_host, 0, Qt.AlignCenter)
            left_layout.addStretch(1)

            body = QHBoxLayout()
            body.addWidget(left_column, 1)
            body.addWidget(column_scroll, 0)
            main_layout.addLayout(body, 1)

            main_preview_ax = preview_fig.axes[0] if preview_fig.axes else None

            # The layout controls are read when the state dict below is built, so they are taken
            # from the controls here - not in the wiring block further down.
            layout_combo = _controls.layout_combo
            panel_a_combo = _controls.panel_a_combo
            panel_b_combo = _controls.panel_b_combo

            # ── State references for closures ──────────────────────
            state = {
                'preview_fig': preview_fig,
                'canvas': canvas,
                'toolbar': toolbar,
                'profile': profile,
                'params': dict(params),
                'point_size': point_size_for_export,
                'legend_marker_size': point_size_for_export,
                'legend_size': legend_size_for_export,
                'label_size': label_size_for_export,
                'title_size': title_size_for_export,
                'tick_size': tick_size_for_export,
                'main_ax': main_preview_ax,
                'axis_callbacks': [],
                'canvas_callbacks': [],
                'canvas_host': canvas_host,
                'debounce_timer': QTimer(dialog),
                'refreshing': False,
                #: A control moved while a refresh was drawing. The render takes seconds, and the
                #: timer that fired during it used to be dropped without a trace: the preview kept
                #: the previous figure and the save wrote it.
                'refresh_pending': False,
                'legend_spec': state_legend,
                # Which size controls the user has moved in this dialog. A preset change adopts
                # the new journal's sizes for the ones they have not touched and leaves the rest
                # alone, so switching preset no longer throws away a deliberate adjustment.
                'touched': set(),
                'layout': 'single',
                'panels': (
                    str(panel_a_combo.currentData() or ""),
                    str(panel_b_combo.currentData() or ""),
                ),
            }
            state['debounce_timer'].setSingleShot(True)
            state['debounce_timer'].setInterval(_PREVIEW_DEBOUNCE_MS)

            # ── Re-render: full figure regen via _create_export_figure ──
            def _do_refresh():
                if state['refreshing']:
                    # The newest change must survive the refresh that is already drawing: remember
                    # it and run again when that one ends, instead of dropping it.
                    state['refresh_pending'] = True
                    return
                state['refreshing'] = True
                try:
                    old_fig = state['preview_fig']
                    old_ax = state['main_ax']

                    # Disconnect old callbacks
                    for cid in state['axis_callbacks']:
                        try:
                            if old_ax is not None:
                                old_ax.callbacks.disconnect(cid)
                        except Exception as err:
                            logger.warning("_do_refresh failed: %s", err)
                    state['axis_callbacks'] = []
                    for cid in state['canvas_callbacks']:
                        try:
                            state['canvas'].mpl_disconnect(cid)
                        except Exception as err:
                            logger.warning("_do_refresh failed: %s", err)
                    state['canvas_callbacks'] = []

                    # Apply current DPI to the profile for figure creation.
                    # Cap the preview render DPI so huge slider values do not
                    # allocate a multi-thousand-pixel canvas; the saved file
                    # still uses the user's requested DPI.
                    effective_profile = dict(state['profile'])
                    preview_dpi = min(
                        int(state['params'].get('dpi', effective_profile.get('dpi', 400))),
                        300,
                    )
                    effective_profile['dpi'] = preview_dpi

                    new_fig = self._create_export_figure(
                        effective_profile,
                        state['point_size'],
                        state['legend_size'],
                        state['label_size'],
                        state['title_size'],
                        state['tick_size'],
                        legend_marker_size=state['legend_marker_size'],
                        legend_spec=state['legend_spec'],
                        layout=str(state.get('layout', 'single')),
                        panels=tuple(state.get('panels', ())),
                    )
                    state['preview_fig'] = new_fig
                    new_ax = new_fig.axes[0] if new_fig.axes else None
                    state['main_ax'] = new_ax

                    # Release the previous preview figure; otherwise every
                    # preview adjustment leaks one full Figure.
                    if old_fig is not None and old_fig is not new_fig:
                        try:
                            old_fig.clear()
                        except Exception as err:
                            logger.warning("_do_refresh failed: %s", err)

                    # Update canvas size to match new figure (use the capped
                    # preview DPI so huge requested values do not allocate a
                    # multi-thousand-pixel canvas widget). A double panel is twice as wide,
                    # so the pane has to know the real size or it reports the single one.
                    # Read the size off the figure that was just built: the builder is the only
                    # place that knows how wide a double panel is, and recomputing it here is how
                    # the status line came to disagree with the file.
                    figure_inches = new_fig.get_size_inches()
                    new_w = int(round(float(figure_inches[0]) * preview_dpi))
                    new_h = int(round(float(figure_inches[1]) * preview_dpi))
                    state['canvas'].figure = new_fig
                    # Keep the reverse reference so code reaching the canvas
                    # through the figure (draw paths) does not hit None.
                    try:
                        new_fig.canvas = state['canvas']
                    except Exception as err:
                        logger.warning("_do_refresh failed: %s", err)
                    host = state.get('canvas_host')
                    if host is not None:
                        host.set_export_size(new_w, new_h)
                        # A double panel is twice as wide: widen the window so both panels stay
                        # readable instead of being displayed at half size.
                        host.grow_window_to_fit(dialog)
                    else:
                        state['canvas'].setFixedSize(new_w, new_h)

                    # Re-register overlay label callbacks
                    if new_ax is not None:
                        try:
                            cid1 = new_ax.callbacks.connect('xlim_changed', lambda _ax: _refresh_labels_preview())
                            cid2 = new_ax.callbacks.connect('ylim_changed', lambda _ax: _refresh_labels_preview())
                            state['axis_callbacks'] = [cid1, cid2]
                        except Exception as err:
                            logger.warning("_do_refresh failed: %s", err)
                    try:
                        cid3 = state['canvas'].mpl_connect('button_release_event', lambda _evt: _refresh_labels_preview())
                        state['canvas_callbacks'] = [cid3]
                    except Exception as err:
                        logger.warning("_do_refresh failed: %s", err)

                    _refresh_labels_preview()
                    state['canvas'].draw_idle()

                    # Replace the toolbar so it stays connected to the new figure. The pane owns
                    # it now - re-inserting it into the dialog layout was the old stacked layout
                    # and put the toolbar at the bottom of the window.
                    host = state.get('canvas_host')
                    if host is not None:
                        host.replace_toolbar(NavigationToolbar2QT(state['canvas'], dialog))
                        state['toolbar'] = host.toolbar
                        _hide_inert_subplot_action(state['toolbar'])
                    else:
                        state['toolbar'] = NavigationToolbar2QT(state['canvas'], dialog)
                        _hide_inert_subplot_action(state['toolbar'])
                except Exception as err:
                    logger.warning("Preview re-render failed: %s", err)
                finally:
                    state['refreshing'] = False
                    if state.get('refresh_pending'):
                        state['refresh_pending'] = False
                        state['debounce_timer'].start()

            # Connect after _do_refresh is defined
            state['debounce_timer'].timeout.connect(_do_refresh)

            def _schedule_refresh():
                # Restart single-shot timer — safe, auto-cancels previous
                state['debounce_timer'].start()

            def _refresh_labels_preview():
                try:
                    self._refresh_preview_overlay_labels(state['preview_fig'], state['main_ax'])
                except Exception as err:
                    logger.warning("_refresh_labels_preview failed: %s", err)

            # Initial label refresh
            _refresh_labels_preview()

            if main_preview_ax is not None:
                try:
                    cid1 = main_preview_ax.callbacks.connect('xlim_changed', lambda _ax: _refresh_labels_preview())
                    cid2 = main_preview_ax.callbacks.connect('ylim_changed', lambda _ax: _refresh_labels_preview())
                    state['axis_callbacks'] = [cid1, cid2]
                except Exception as err:
                    logger.warning("_on_preview_image_clicked failed: %s", err)
            try:
                cid3 = canvas.mpl_connect('button_release_event', lambda _evt: _refresh_labels_preview())
                state['canvas_callbacks'] = [cid3]
            except Exception as err:
                logger.warning("_on_preview_image_clicked failed: %s", err)

            # ── Wire slider ↔ spin bi-directional sync ─────────────
            def _wire_pair(slider, spin, state_key):
                def _apply_value(v):
                    state[state_key] = v
                    state['touched'].add(state_key)
                    _schedule_refresh()

                def _slider_changed(v):
                    spin.blockSignals(True)
                    spin.setValue(v)
                    spin.blockSignals(False)
                    # Debounced apply also covers keyboard arrows, which only
                    # emit valueChanged (sliderReleased is mouse-only).
                    _apply_value(v)

                def _spin_changed(v):
                    slider.blockSignals(True)
                    slider.setValue(v)
                    slider.blockSignals(False)
                    _apply_value(v)

                slider.valueChanged.connect(_slider_changed)       # sync spin + debounced apply
                slider.sliderReleased.connect(lambda: _apply_value(slider.value()))  # apply on release
                spin.valueChanged.connect(_spin_changed)            # spin: apply immediately

            # The in-figure legend belongs to the exported figure: its position is chosen here,
            # where the preview shows the result, and it is written through the gateway so the
            # export render (which runs in the export scope) picks it up.
            def _apply_layout_truth() -> None:
                """Say what the chosen layout can honour, instead of offering what it cannot.

                A two-panel figure carries one shared legend under the canvas and captions its
                panels a/b rather than naming them, so the in-plot position, the nudge and the
                title size have nothing to act on. Left live they promised effects the figure never
                had: "not drawn" still produced a legend, and the arrows moved nothing that lasted.
                """
                double = str(state.get('layout', 'single')) == 'double'
                shared_hint = translate("A two-panel figure shares one legend under the canvas")
                title_hint = translate("A two-panel figure captions its panels a/b instead of a title")

                for widget in (_controls.legend_position_combo, _controls.legend_step_spin):
                    widget.setEnabled(not double)
                    widget.setToolTip(shared_hint if double else "")
                for button in _controls.nudge_buttons.values():
                    button.setEnabled(not double)
                    button.setToolTip(shared_hint if double else "")
                for widget in (_controls.tit_slider, _controls.tit_spin):
                    widget.setEnabled(not double)
                    widget.setToolTip(title_hint if double else "")

            def _apply_layout(*_args) -> None:
                state['layout'] = str(layout_combo.currentData() or "single")
                state['panels'] = (
                    str(panel_a_combo.currentData() or ""),
                    str(panel_b_combo.currentData() or ""),
                )
                _apply_layout_truth()
                _schedule_refresh()

            layout_combo.currentIndexChanged.connect(_apply_layout)
            panel_a_combo.currentIndexChanged.connect(_apply_layout)
            panel_b_combo.currentIndexChanged.connect(_apply_layout)
            _apply_layout_truth()

            legend_position_combo = _controls.legend_position_combo

            def _apply_legend_position(_index: int = 0) -> None:
                value = legend_position_combo.currentData()
                state['legend_spec'] = _replace_spec(
                    state['legend_spec'], position=str(value) if value else None
                )
                _schedule_refresh()

            legend_position_combo.currentIndexChanged.connect(_apply_legend_position)

            def _apply_legend_columns(value: int = 0) -> None:
                state['legend_spec'] = _replace_spec(state['legend_spec'], columns=int(value))
                _schedule_refresh()

            _controls.legend_columns_spin.valueChanged.connect(_apply_legend_columns)

            def _nudge(dx: float, dy: float) -> None:
                step = float(_controls.legend_step_spin.value())
                # The nudge belongs to this export, like the position and the columns beside it:
                # it edits the dialog's legend spec, which the render reads and the save writes
                # back. Writing the application's offset here nudge the screen's legend and left
                # the spec at zero, so the saved figure disagreed with the arrows.
                current = state['legend_spec'].offset or (0.0, 0.0)
                try:
                    offset = (float(current[0]) + dx * step, float(current[1]) + dy * step)
                except Exception as err:
                    logger.warning("Could not read the legend offset (%s); starting from zero", err)
                    offset = (dx * step, dy * step)
                state['legend_spec'] = _replace_spec(state['legend_spec'], offset=offset)
                _schedule_refresh()

            def _apply_nudge_step(value: float = 0.0) -> None:
                state['legend_spec'] = _replace_spec(
                    state['legend_spec'], nudge_step=float(value)
                )
                _schedule_refresh()

            _controls.legend_step_spin.valueChanged.connect(_apply_nudge_step)

            for _key, (_dx, _dy) in (
                ("up", (0.0, 1.0)), ("down", (0.0, -1.0)),
                ("left", (-1.0, 0.0)), ("right", (1.0, 0.0)),
            ):
                _controls.nudge_buttons[_key].clicked.connect(
                    lambda checked=False, dx=_dx, dy=_dy: _nudge(dx, dy)
                )

            _wire_pair(ps_slider, ps_spin, 'point_size')
            _wire_pair(lms_slider, lms_spin, 'legend_marker_size')
            _wire_pair(ls_slider, ls_spin, 'legend_size')
            _wire_pair(lab_slider, lab_spin, 'label_size')
            _wire_pair(tit_slider, tit_spin, 'title_size')
            _wire_pair(tck_slider, tck_spin, 'tick_size')

            # DPI needs bidirectional slider↔spin sync but writes to params dict
            def _wire_dpi_sync():
                def _apply_dpi(v):
                    state['params']['dpi'] = v
                    state['touched'].add('dpi')
                    _schedule_refresh()

                def _dpi_slider_changed(v):
                    dpi_spin.blockSignals(True)
                    dpi_spin.setValue(v)
                    dpi_spin.blockSignals(False)
                    _apply_dpi(v)

                def _dpi_spin_changed(v):
                    dpi_slider.blockSignals(True)
                    dpi_slider.setValue(v)
                    dpi_slider.blockSignals(False)
                    _apply_dpi(v)

                dpi_slider.valueChanged.connect(_dpi_slider_changed)
                dpi_slider.sliderReleased.connect(lambda: _apply_dpi(dpi_slider.value()))
                dpi_spin.valueChanged.connect(_dpi_spin_changed)
            _wire_dpi_sync()
            state['params']['dpi'] = params['dpi']  # initial value

            def _format_changed(idx):
                ext = format_combo.itemData(idx) or 'png'
                state['params']['image_ext'] = str(ext)
                _apply_font_truth()

            #: A raster image stores pixels, not glyphs: there is nothing to embed. The checkbox was
            #: live for every format, so choosing PNG left a control that could not do anything.
            _RASTER_FORMATS = {'png', 'tiff', 'jpg', 'jpeg'}

            def _apply_font_truth() -> None:
                ext = str(format_combo.currentData() or 'png').lower()
                vector = ext not in _RASTER_FORMATS
                embed_fonts_check.setEnabled(vector)
                embed_fonts_check.setToolTip(
                    translate("Embed TrueType fonts in PDF/EPS and keep SVG text editable.")
                    if vector
                    else translate("A raster image has no fonts to embed.")
                )

            format_combo.currentIndexChanged.connect(_format_changed)
            _apply_font_truth()

            def _tight_changed(checked):
                state['params']['tight_bbox'] = bool(checked)
                # tight_bbox only affects save, no re-render needed
            tight_bbox_check.toggled.connect(_tight_changed)

            def _transparent_changed(checked):
                state['params']['transparent'] = bool(checked)
            transparent_check.toggled.connect(_transparent_changed)

            def _pad_changed(v):
                state['params']['pad_inches'] = float(v)
            pad_spin.valueChanged.connect(_pad_changed)

            def _preset_changed(idx):
                new_preset_key = preset_combo.itemData(idx) or 'science_single'
                state['params']['preset_key'] = str(new_preset_key)
                new_profile = self._image_export_profile(str(new_preset_key))
                state['profile'] = new_profile
                new_defaults = self._profile_default_params(new_profile)

                # A preset describes a journal: its canvas, its type sizes and its dpi. The sizes the
                # user has already adjusted are theirs - this used to reset all seven, so choosing a
                # preset after tuning the point size silently undid the tuning. The rule itself lives
                # in merged_preset_sizes, where it is testable; here it is only applied to widgets.
                from application import merged_preset_sizes

                controls = {
                    'dpi': (dpi_slider, dpi_spin),
                    'point_size': (ps_slider, ps_spin),
                    'legend_marker_size': (lms_slider, lms_spin),
                    'legend_size': (ls_slider, ls_spin),
                    'label_size': (lab_slider, lab_spin),
                    'title_size': (tit_slider, tit_spin),
                    'tick_size': (tck_slider, tck_spin),
                }
                current = {'dpi': state['params'].get('dpi')}
                for key in controls:
                    if key != 'dpi':
                        current[key] = state.get(key)
                for key, value in merged_preset_sizes(
                    new_defaults, state['touched'], current
                ).items():
                    if key not in controls or value is None:
                        continue
                    slider, spin = controls[key]
                    _block_and_set(slider, spin, value)
                    if key == 'dpi':
                        state['params']['dpi'] = value
                    else:
                        state[key] = value
                        if key != 'legend_marker_size':
                            state['params'][key] = value
                state['params']['preset_key'] = str(new_preset_key)

                _schedule_refresh()
            preset_combo.currentIndexChanged.connect(_preset_changed)

            def _block_and_set(slider, spin, value):
                slider.blockSignals(True)
                spin.blockSignals(True)
                slider.setValue(int(value))
                spin.setValue(int(value))
                slider.blockSignals(False)
                spin.blockSignals(False)

            # ── Save ───────────────────────────────────────────────
            def _save_preview_image():
                filters = _IMAGE_FILE_FILTERS
                file_path, _ = QFileDialog.getSaveFileName(
                    dialog,
                    translate("Save"),
                    "",
                    filters,
                )
                if not file_path:
                    return
                # The legend settings of this export become the values to start from next time.
                # They are written now - not while the controls move - so closing the dialog
                # without saving leaves the application as it was.
                legend_used = state['legend_spec']
                state_gateway.set_legend_position(legend_used.position)
                state_gateway.set_legend_columns(int(legend_used.columns))
                state_gateway.set_legend_offset(tuple(legend_used.offset))
                state_gateway.set_legend_nudge_step(float(legend_used.nudge_step))
                file_path, export_ext = self._normalize_export_target(file_path, str(state['params'].get('image_ext', 'png')))
                state['params']['embed_fonts'] = bool(embed_fonts_check.isChecked())
                state['params']['white_background'] = bool(white_background_check.isChecked())
                save_options = self._resolve_export_save_options(state['profile'], overrides=state['params'])
                # A control moved a moment ago may still be waiting for the debounce, or its render
                # may have been queued behind one that was running. The file is written from the
                # preview figure, so that figure is brought up to date first - saving the previous
                # state was a real way to get a file with the old settings.
                if state.get('refresh_pending') or state['debounce_timer'].isActive():
                    state['debounce_timer'].stop()
                    state['refresh_pending'] = False
                    _do_refresh()
                figure_for_file = state['preview_fig']
                # The pane shows the figure scaled; the file is the preset's size. Anything that
                # resized the preview while the dialog was open is undone for the save and put
                # back afterwards, so what is written is what the status line promised.
                intended_inches = getattr(figure_for_file, 'export_inches', None)
                shown_inches = tuple(float(value) for value in figure_for_file.get_size_inches())
                if intended_inches:
                    figure_for_file.set_size_inches(*intended_inches)
                try:
                    self._save_export_figure(
                        figure_for_file,
                        file_path,
                        export_ext,
                        export_dpi=int(save_options['dpi']),
                        bbox_tight=bool(save_options['bbox_tight']),
                        pad_inches=float(save_options['pad_inches']),
                        transparent=bool(save_options['transparent']),
                        embed_fonts=bool(embed_fonts_check.isChecked()),
                        white_background=bool(white_background_check.isChecked()),
                    )
                except Exception as save_err:
                    logger.exception("Failed to save preview image: %s", save_err)
                    QMessageBox.critical(
                        dialog,
                        translate("Error"),
                        translate("Failed to save preview image: {error}").format(error=str(save_err)),
                    )
                    return
                finally:
                    if intended_inches:
                        try:
                            figure_for_file.set_size_inches(*shown_inches)
                        except Exception as err:
                            logger.warning("Could not put the preview back after saving: %s", err)
                QMessageBox.information(
                    dialog,
                    translate("Success"),
                    translate("Figure exported successfully to {file}").format(file=file_path),
                )

            button_box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
            save_button = button_box.button(QDialogButtonBox.Save)
            if save_button is not None:
                save_button.setText(translate("Save"))
                save_button.setDefault(True)  # Enter saves
                save_button.clicked.connect(_save_preview_image)
            close_button = button_box.button(QDialogButtonBox.Close)
            if close_button is not None:
                close_button.setText(translate("Close"))
                close_button.setAutoDefault(False)
                close_button.clicked.connect(dialog.reject)
            main_layout.addWidget(button_box)

            # ── Cleanup ────────────────────────────────────────────
            def _cleanup_preview(_result):
                try:
                    state['debounce_timer'].stop()
                    if state['main_ax'] is not None:
                        for cid in state['axis_callbacks']:
                            try:
                                state['main_ax'].callbacks.disconnect(cid)
                            except Exception as err:
                                logger.warning("_cleanup_preview failed: %s", err)
                    for cid in state['canvas_callbacks']:
                        try:
                            state['canvas'].mpl_disconnect(cid)
                        except Exception as err:
                            logger.warning("_cleanup_preview failed: %s", err)
                finally:
                    try:
                        state['preview_fig'].clear()
                    except Exception as err:
                        logger.warning("_cleanup_preview failed: %s", err)

            dialog.finished.connect(_cleanup_preview)
            dialog.exec_()
        except Exception as err:
            logger.exception("Failed to generate export preview: %s", err)
            QMessageBox.critical(
                self,
                translate("Error"),
                translate("Failed to generate export preview: {error}").format(error=str(err)),
            )
