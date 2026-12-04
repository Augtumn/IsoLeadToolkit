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
