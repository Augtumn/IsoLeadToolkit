"""Application layer package.

Use lazy exports to avoid importing heavy optional dependencies at
package import time (for example during pytest collection in CI).
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

__all__ = [
    "append_selected_data_to_excel",
    "build_export_dataframe",
    "build_image_export_profile",
    "merged_preset_sizes",
    "collect_geochem_curve_data",
    "export_dataframe_to_file",
    "export_selected_data_to_file",
    "collect_origin_export_data",
    "DatasetImport",
    "export_origin_ready_data",
    "export_to_origin",
    "export_to_origin_detailed",
    "fallback_export_rc",
    "get_available_models",
    "get_current_model_name",
    "get_parameters",
    "hydrate_state_from_dataframe",
    "load_dataset",
    "load_preset",
    "normalize_export_target",
    "read_dataset_frame",
    "RenderPlotUseCase",
    "resolve_image_save_options",
    "save_export_figure",
    "SelectionInteractionUseCase",
    "SelectedIsochronUseCase",
    "TooltipContentUseCase",
    "update_parameters",
]


def __getattr__(name: str) -> Any:
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    use_cases = import_module(".use_cases", __name__)
    value = getattr(use_cases, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(__all__))
