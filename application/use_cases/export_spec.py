"""What one export is asked for, as a value instead of a set of globals.

The preview dialog used to drive an export through two different channels: DPI, format, padding
and the font sizes went into a local ``params`` dict, while the legend position, its column count
and its nudge went into the application state - persisted, theme-carried, and still in force
after the dialog closed. One export's parameters belonged to that export; the others belonged to
the application.

This module gives them one home. A spec is frozen, so an export cannot change under itself, and
nothing here imports Qt or reads application state: the dialog builds one, the renderer reads one.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any


#: How much wider a two-panel figure is than the preset's single-panel width.
#: Measured on the real export path, not estimated: for a Science single column the single figure's
#: axes is 2.81 in wide, and a two-panel figure gives each panel 2.60 in at 2.2, 2.83 in at 2.4 and
#: 3.07 in at 2.6. A side-by-side figure exists so each projection keeps its own full plot, so the
#: factor is the one that matches the single figure - shrinking both panels was the complaint.
DOUBLE_PANEL_WIDTH_FACTOR = 2.4

#: Extra height, in inches, reserved under the panels for the shared legend. The panels keep the
#: single figure's height instead of losing a slice of it to the legend.
DOUBLE_PANEL_LEGEND_STRIP_INCHES = 0.42


@dataclass(frozen=True)
class LegendSpec:
    """How the legend of an exported figure looks.

    ``position`` of ``None`` means the figure carries no legend - the screen never does, and a
    file only when asked for.
    """

    position: str | None = None
    columns: int = 0
    offset: tuple[float, float] = (0.0, 0.0)
    nudge_step: float = 0.02
    font_size: float | None = None
    frame_on: bool = True
    frame_alpha: float = 0.95

    def normalized_position(self) -> str | None:
        """The matplotlib ``loc`` name, or None when no legend is wanted."""
        if not self.position:
            return None
        text = str(self.position).strip().lower()
        if text.startswith("outside_"):
            return None
        return text


@dataclass(frozen=True)
class ExportSpec:
    """One export request: where it saves, how big, and what the figure carries."""

    preset: str | None = None
    image_ext: str = "png"
    dpi: int = 300
    point_size: int = 60
    figsize: tuple[float, float] | None = None
    label_size: float | None = None
    title_size: float | None = None
    tick_size: float | None = None
    tight_bbox: bool = True
    pad_inches: float = 0.05
    transparent: bool = False
    embed_fonts: bool = True
    white_background: bool = True
    legend: LegendSpec = field(default_factory=LegendSpec)
    layout: str = "single"
    panels: tuple[str, ...] = ()

    @property
    def is_double(self) -> bool:
        return str(self.layout).strip().lower() == "double"

    def with_legend(self, **changes: Any) -> "ExportSpec":
        """A copy carrying a modified legend spec, for the preview's controls."""
        return replace(self, legend=replace(self.legend, **changes))


def spec_from_params(params: dict[str, Any], legend: LegendSpec | None = None) -> ExportSpec:
    """Build a spec from the preview's existing ``params`` dict.

    The dict is what the dialog already carries; this keeps the two channels from growing a
    third by converting at the boundary instead of teaching the renderer about the dict.
    """
    figsize = params.get("figsize")
    return ExportSpec(
        preset=params.get("preset"),
        image_ext=str(params.get("image_ext", "png")),
        dpi=int(params.get("dpi", 300) or 300),
        point_size=int(params.get("point_size", 60) or 60),
        figsize=tuple(figsize) if figsize else None,
        label_size=params.get("label_size"),
        title_size=params.get("title_size"),
        tick_size=params.get("tick_size"),
        tight_bbox=bool(params.get("tight_bbox", True)),
        pad_inches=float(params.get("pad_inches", 0.05) or 0.0),
        transparent=bool(params.get("transparent", False)),
        embed_fonts=bool(params.get("embed_fonts", True)),
        white_background=bool(params.get("white_background", True)),
        legend=legend or LegendSpec(),
    )


#: The quantity each mode puts on its x axis, for deciding whether two panels share a scale.
#: Kept beside the spec because the export is the only thing that needs to compare two modes.
_X_AXIS_BY_MODE: dict[str, str] = {
    "PB_EVOL_76": "206Pb/204Pb",
    "PB_EVOL_86": "206Pb/204Pb",
    "PLUMBOTECTONICS_76": "206Pb/204Pb",
    "PLUMBOTECTONICS_86": "206Pb/204Pb",
    "PB_MU_AGE": "Age (Ma)",
    "PB_KAPPA_AGE": "Age (Ma)",
    "V1V2": "V1",
}


def axis_identity(mode: str, *, data_columns: tuple[str, ...] = ()) -> str | None:
    """The quantity *mode* plots on its x axis, or None when it has none.

    Two panels may share an x scale only when they plot the same quantity there - sharing a
    ratio axis with an embedding axis lines up nothing. Ternary has no x axis at all, and the
    embedding modes each live in their own space, so a pair of those never shares.
    """
    key = str(mode or "").strip()
    if key in _X_AXIS_BY_MODE:
        return _X_AXIS_BY_MODE[key]
    if key in ("2D", "3D"):
        return str(data_columns[0]) if data_columns else None
    if key in ("PCA", "RobustPCA"):
        return "PC"
    if key == "Ternary":
        return None
    return f"{key} Dimension 1"


def panels_share_x(mode_a: str, mode_b: str, *, columns_a: tuple[str, ...] = (),
                    columns_b: tuple[str, ...] = ()) -> bool:
    """Whether the two panels plot the same quantity on x, and so can share its scale."""
    first = axis_identity(mode_a, data_columns=columns_a)
    second = axis_identity(mode_b, data_columns=columns_b)
    return first is not None and first == second
