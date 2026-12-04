"""Geo overlay rendering helpers for embedding plots."""
from __future__ import annotations
import logging

from typing import Any

import pandas as pd

from core import app_state
from ..core import _get_subset_dataframe, _get_pb_columns
from ..data import _lazy_import_geochemistry
from ..geochem.equation_overlays import _draw_equation_overlays
from ..geochem.isochron_fits import _draw_isochron_overlays
from ..geochem.model_age_lines import _draw_model_age_lines, _draw_model_age_lines_86
from ..geochem.overlay_helpers import (
    _draw_model_curves,
    _draw_mu_kappa_paleoisochrons,
    _draw_plumbotectonics_curves,
    _draw_plumbotectonics_isoage_lines,
)
from ..geochem.paleoisochron_overlays import _draw_paleoisochrons
from ..geochem.selected_isochron_overlay import _draw_selected_isochron

logger = logging.getLogger(__name__)


def _render_geo_overlays(
    actual_algorithm: str,
    axes: Any = None,
) -> None:
    """Draw the geochemical overlays into *axes* (default: the state's mirrored axes).

    Every overlay used to be drawn on ``target``, so in a multi-panel window the model
    curves, isochrons and paleoisochrons appeared in one panel only - and the panel in use
    collected the overlays of every render.
    """
    target = axes if axes is not None else app_state.ax
    if actual_algorithm in ('PB_EVOL_76', 'PB_EVOL_86'):
        geochemistry, _ = _lazy_import_geochemistry()
        params = geochemistry.engine.get_parameters() if geochemistry else {}
        if app_state.show_model_curves:
            _draw_model_curves(target, actual_algorithm, [params])

        if app_state.show_isochrons:
            _draw_isochron_overlays(target, actual_algorithm)

        if app_state.selected_isochron_data is not None:
            _draw_selected_isochron(target)

        if app_state.show_paleoisochrons:
            ages = app_state.paleoisochron_ages
            _draw_paleoisochrons(target, actual_algorithm, ages, params)

        if app_state.show_model_age_lines:
            df_subset, _ = _get_subset_dataframe()
            if df_subset is not None:
                col_206, col_207, _ = _get_pb_columns(df_subset.columns)
                if col_206 and col_207:
                    pb206 = pd.to_numeric(df_subset[col_206], errors='coerce').values
                    pb207 = pd.to_numeric(df_subset[col_207], errors='coerce').values
                    if actual_algorithm == 'PB_EVOL_76':
                        _draw_model_age_lines(target, pb206, pb207, params)
                    else:
                        col_208 = "208Pb/204Pb" if "208Pb/204Pb" in df_subset.columns else None
                        if col_208:
                            pb208 = pd.to_numeric(df_subset[col_208], errors='coerce').values
                            _draw_model_age_lines_86(target, pb206, pb207, pb208, params)

    if actual_algorithm in ('PLUMBOTECTONICS_76', 'PLUMBOTECTONICS_86'):
        if app_state.show_paleoisochrons:
            _draw_plumbotectonics_isoage_lines(target, actual_algorithm)
        if app_state.show_plumbotectonics_curves:
            _draw_plumbotectonics_curves(target, actual_algorithm)

    if actual_algorithm in ('PB_MU_AGE', 'PB_KAPPA_AGE'):
        if app_state.show_paleoisochrons:
            ages = app_state.paleoisochron_ages
            _draw_mu_kappa_paleoisochrons(target, ages)

    # The view belongs to the render sequence, which captures it and restores it for the same picture;
    # this layer draws overlays and nothing else.
    if actual_algorithm != 'TERNARY' and getattr(target, 'name', '') != '3d':
        _draw_equation_overlays(target)
