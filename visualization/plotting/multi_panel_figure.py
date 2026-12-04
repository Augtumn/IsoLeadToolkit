"""Figure-side work for a side-by-side panel figure: axes, captions, one legend.

Nothing here reads or writes application state, and nothing here knows what a render mode is.
It takes axes, captions them, merges their legends and places one under the panels - so the caller
that does own the application''s single-figure mirror can stay in the application layer where
that orchestration belongs.
"""
from __future__ import annotations

import logging
import math
from typing import Any, Iterable, Sequence

logger = logging.getLogger(__name__)

#: Panel captions, in order.
PANEL_LETTERS = ("a", "b", "c", "d")


#: Geometry of a two-panel figure, as a fraction of its own canvas. Each panel gets exactly the box
#: a single figure gives its axes: the canvas is DOUBLE_PANEL_WIDTH_FACTOR times as wide and an axes
#: takes 0.410 of it, so 0.410 x 2.05 = 0.840 - the single figure's own axes fraction.
#:
#: Measured on the science single preset (3.35x2.41 in, axes 2.81x1.90 in, left margin 0.50 in).
#: Panel a keeps that left margin; between the two frames there is 0.62 in, which is panel b's tick
#: labels and y label (0.52 in) plus a 0.10 in gutter - the previous 1.70 in was a guess at "enough
#: room for the label", and it read as an empty column between the panels.
#:
#: The shared legend does not take any of this room. It gets a band of its own, added under the
#: canvas by ``place_shared_legend``, which is why legend rows never shrink the plot: reserving a
#: strip inside the single figure's height made each panel 6% shorter than the figure beside it.
_PANEL_LEFT = 0.0728
_PANEL_RIGHT = 0.9825
_PANEL_TOP = 0.983
_PANEL_BOTTOM = 0.195
_PANEL_WSPACE = 0.2203


#: How many rows the shared legend may take before the panels stop being the point of the figure.
#: Five rows of six columns is thirty entries - more than a paper figure's legend ever holds; past
#: that the list is truncated *and said so*, instead of being silently cut in half.
MAX_SHARED_LEGEND_ROWS = 5

#: Room left around the legend band, in inches: above so it does not touch the x labels, below so
#: a tight bounding box keeps a margin instead of cutting the last row's descenders.
_LEGEND_BAND_PAD = 0.10


def build_panels(figure: Any, count: int) -> list[Any]:
    """Add *count* side-by-side axes to *figure* and return them in order."""
    if figure is None or count <= 0:
        return []
    axes = [figure.add_subplot(1, count, index + 1) for index in range(count)]
    # The box below is explicit, in fractions of the canvas, and it is what makes each panel
    # exactly the size a single figure gives its axes. A layout engine would reflow that box on
    # every draw, so it is replaced by the placeholder that lays nothing out - a caller whose
    # figure was built with constrained layout still gets the geometry set here.
    try:
        if figure.get_layout_engine() is not None:
            from matplotlib.layout_engine import PlaceHolderLayoutEngine

            figure.set_layout_engine(
                PlaceHolderLayoutEngine(adjust_compatible=True, colorbar_gridspec=False)
            )
    except Exception as err:
        logger.warning("Could not take the layout engine off the panel figure: %s", err)
    try:
        figure.subplots_adjust(
            left=_PANEL_LEFT,
            right=_PANEL_RIGHT,
            top=_PANEL_TOP,
            bottom=_PANEL_BOTTOM,
            wspace=_PANEL_WSPACE,
        )
    except Exception as err:
        logger.warning("Could not set the panel geometry: %s", err)
    return axes


def caption_panel(axes: Any, index: int) -> None:
    """Letter the panel a, b, c ... in its top-left corner."""
    if axes is None or not (0 <= index < len(PANEL_LETTERS)):
        return
    try:
        axes.set_title("")
        axes.annotate(
            PANEL_LETTERS[index],
            xy=(0.015, 0.985),
            xycoords="axes fraction",
            ha="left",
            va="top",
            fontsize=16,
            fontweight="bold",
        )
    except Exception as err:
        logger.warning("Could not caption panel %s: %s", index, err)


def share_x_range(axes_list: Sequence[Any]) -> tuple[float, float] | None:
    """Give every axes the union of their x ranges; return it, or None when there is no pair."""
    if not axes_list or len(axes_list) < 2:
        return None
    try:
        low = min(axes.get_xlim()[0] for axes in axes_list)
        high = max(axes.get_xlim()[1] for axes in axes_list)
        for axes in axes_list:
            axes.set_xlim(low, high)
        return (low, high)
    except Exception as err:
        logger.warning("Could not share the x range across panels: %s", err)
        return None


def link_x_axes(axes_list: Sequence[Any]) -> bool:
    """Keep the panels' x ranges coupled, so a toolbar zoom or pan moves both.

    ``share_x_range`` only copies the limits once. Anything that moves an axes afterwards - the
    preview's zoom, a pan, a double click to home - then moved that panel alone, and the figure
    stopped being one comparison: the two panels were showing different stretches of the same
    quantity. matplotlib's own ``sharex`` keeps them one view.

    Only x is shared: the panels plot the same quantity there, while their y quantities differ.
    A pair that does not share a quantity is never linked (the caller checks that first), and an
    axes that cannot share a cartesian x - 3D, ternary - is left alone.
    """
    if not axes_list or len(axes_list) < 2:
        return False
    candidates = [axes for axes in axes_list if getattr(axes, "name", "") not in ("3d", "ternary")]
    if len(candidates) < 2:
        return False
    first = candidates[0]
    linked = False
    for axes in candidates[1:]:
        try:
            axes.sharex(first)
            linked = True
        except Exception as err:
            logger.warning("Could not link the x axis of a panel: %s", err)
    return linked


def merge_legends(axes_list: Iterable[Any]) -> tuple[list[Any], list[str]]:
    """Collect every panel''s legend entries into one list, by label, and remove the per-panel ones.

    A group drawn in both panels appears once - the legend is shared, not repeated.
    """
    handles: list[Any] = []
    labels: list[str] = []
    seen: set[str] = set()
    for axes in axes_list:
        legend = None
        try:
            legend = axes.get_legend()
        except Exception as err:
            logger.warning("Could not read a panel legend: %s", err)
        if legend is None:
            continue
        try:
            source = getattr(legend, "legend_handles", None)
            if source is None:
                source = getattr(legend, "legendHandles", [])
            entries = list(source)
            texts = [text.get_text() for text in legend.get_texts()]
        except Exception as err:
            logger.warning("Could not read the panel legend entries: %s", err)
            entries, texts = [], []
        for handle, label in zip(entries, texts):
            if label in seen:
                continue
            seen.add(label)
            handles.append(handle)
            labels.append(label)
        legend.remove()
    return handles, labels


#: How a legend glyph is sized from the plotted point size: the plot's size is an area, so the
#: marker is its square root. Shared with the per-axes legend helper so one control means one thing.
def apply_legend_marker_size(legend: Any, point_size: float) -> None:
    """Scale *legend*'s marker glyphs to the plotted point size (an area, so the root)."""
    if legend is None:
        return
    area = max(1.0, float(point_size))
    marker_pt = max(2.0, math.sqrt(area))
    handles = getattr(legend, "legend_handles", None)
    if handles is None:
        handles = getattr(legend, "legendHandles", None)
    for handle in handles or ():
        try:
            if hasattr(handle, "set_markersize"):
                handle.set_markersize(marker_pt)
            elif hasattr(handle, "set_sizes"):
                handle.set_sizes([area])
        except Exception:
            continue


def legend_style_from_profile(style: dict | None) -> dict[str, Any]:
    """The matplotlib legend arguments a preset''s legend block describes.

    The shared legend is a figure legend, so it never passes through
    ``_normalize_export_legends`` - the preset''s spacing has to be applied here or the figure
    legend is the only text in the file that is not typeset by the preset.
    """
    block = dict(style or {})
    kwargs: dict[str, Any] = {
        "frameon": False,
        "handlelength": float(block.get("handlelength", 1.1)),
        "handletextpad": float(block.get("handletextpad", 0.35)),
        "labelspacing": float(block.get("labelspacing", 0.15)),
        "borderpad": float(block.get("borderpad", 0.2)),
        "columnspacing": float(block.get("columnspacing", 0.5)),
        "markerscale": float(block.get("markerscale", 0.9)),
    }
    font_size = block.get("fontsize")
    if font_size:
        try:
            kwargs["fontsize"] = float(font_size)
        except (TypeError, ValueError):
            pass
    return kwargs


def measure_legend_inches(
    handles: Sequence[Any],
    labels: Sequence[str],
    *,
    ncol: int,
    dpi: float,
    kwargs: dict[str, Any],
) -> tuple[float, float]:
    """The width and height a legend with *labels* takes, in inches.

    Measured, not estimated: an estimate is what let a six-column legend span a figure whose room
    for it was six columns of a much narrower entry. A scratch figure of its own keeps the real
    one untouched, so measuring cannot reflow the panels.
    """
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    probe = Figure(figsize=(1.0, 1.0), dpi=max(72.0, float(dpi)))
    canvas = FigureCanvasAgg(probe)
    try:
        legend = probe.legend(
            list(handles),
            list(labels),
            ncol=max(1, int(ncol)),
            loc="lower left",
            borderaxespad=0.0,
            **kwargs,
        )
        canvas.draw()
        bbox = legend.get_window_extent(canvas.get_renderer())
        return float(bbox.width) / probe.dpi, float(bbox.height) / probe.dpi
    except Exception as err:
        logger.warning("Could not measure the shared legend: %s", err)
        return float("nan"), float("nan")


def _widest_legend_that_fits(
    entries: int,
    room_inches: float,
    measure,
) -> int:
    """The largest column count whose legend is no wider than *room_inches* (at least one).

    Bisection: a legend's width grows with its column count, one measurement per probe, and the
    count is what decides the row count - the two are not independent.
    """
    entries = max(1, int(entries))
    if entries == 1:
        return 1
    low, high, best = 1, entries, 1
    while low <= high:
        middle = (low + high) // 2
        width, _ = measure(middle)
        if width <= room_inches or math.isnan(width):
            best = middle
            low = middle + 1
        else:
            high = middle - 1
    return max(1, min(best, entries))


def place_shared_legend(
    figure: Any,
    handles: Sequence[Any],
    labels: Sequence[str],
    *,
    columns: int = 0,
    style: dict | None = None,
    marker_size: float | None = None,
    max_rows: int = MAX_SHARED_LEGEND_ROWS,
) -> bool:
    """Put one legend under the panels, in rows, in a band added to the figure's own height.

    Three decisions are made here, and each of them was a reported defect when it was made by
    assumption instead:

    * **how many entries** - all of them. The list is truncated only when it cannot fit
      ``max_rows`` rows of the columns this canvas allows, and then the warning names the counts.
    * **how many columns** - the widest count whose *measured* legend fits the canvas.
    * **where it goes** - in a band under the canvas, so the rows cost the figure height and never
      the panels: their boxes are captured in inches, the canvas grows, the boxes are put back
      unchanged.
    """
    handles = list(handles or ())
    labels = [str(label) for label in (labels or ())]
    if figure is None or not handles or not labels or len(handles) != len(labels):
        return False
    try:
        width_inches, height_inches = (float(value) for value in figure.get_size_inches())
    except Exception as err:
        logger.warning("Could not read the figure size for the shared legend: %s", err)
        return False

    kwargs = legend_style_from_profile(style)
    dpi = float(getattr(figure, "dpi", 0) or 300)
    room_inches = max(1.0, width_inches - 2.0 * _LEGEND_BAND_PAD)

    def measure(ncol: int) -> tuple[float, float]:
        return measure_legend_inches(handles, labels, ncol=ncol, dpi=dpi, kwargs=kwargs)

    #: An explicit column count is the user's decision and is honoured to the end: choosing three
    #: columns for twenty-three entries gives eight rows and a taller band, not fifteen entries.
    #: The row budget exists to keep the *automatic* layout readable, not to overrule a person.
    explicit = bool(columns and int(columns) > 0)
    if explicit:
        ncol = max(1, min(int(columns), len(labels)))
    else:
        ncol = _widest_legend_that_fits(len(labels), room_inches, measure)

    rows = math.ceil(len(labels) / ncol)
    if rows > max_rows and not explicit:
        keep = max(1, ncol * max_rows)
        logger.warning(
            "The shared legend has %d entries; %d rows of %d columns hold %d and the rest are not "
            "drawn. Merge groups into parent groups, or export a single panel and put the list in "
            "the caption.",
            len(labels),
            max_rows,
            ncol,
            keep,
        )
        handles = handles[:keep]
        labels = labels[:keep]
        rows = max_rows

    _, legend_height = measure(ncol)
    if math.isnan(legend_height) or legend_height <= 0:
        legend_height = 0.14 * rows
    band = legend_height + _LEGEND_BAND_PAD

    # Keep every axes exactly where it is, in inches, while the canvas grows under it.
    boxes: list[tuple[Any, tuple[float, float, float, float]]] = []
    for axes in list(getattr(figure, "axes", []) or []):
        try:
            position = axes.get_position()
            boxes.append(
                (
                    axes,
                    (
                        float(position.x0) * width_inches,
                        float(position.y0) * height_inches,
                        float(position.width) * width_inches,
                        float(position.height) * height_inches,
                    ),
                )
            )
        except Exception as err:
            logger.warning("Could not measure a panel before the legend band: %s", err)
    total_height = height_inches + band
    try:
        figure.set_size_inches(width_inches, total_height)
    except Exception as err:
        logger.warning("Could not grow the figure for the shared legend: %s", err)
        return False
    for axes, (x0, y0, width, height) in boxes:
        try:
            axes.set_position(
                [
                    x0 / width_inches,
                    (y0 + band) / total_height,
                    width / width_inches,
                    height / total_height,
                ]
            )
        except Exception as err:
            logger.warning("Could not lift a panel over the legend band: %s", err)

    try:
        placed = figure.legend(
            handles,
            labels,
            loc="lower center",
            bbox_to_anchor=(0.5, (_LEGEND_BAND_PAD * 0.4) / total_height),
            ncol=ncol,
            borderaxespad=0.0,
            **kwargs,
        )
    except Exception as err:
        logger.warning("Could not place the shared legend: %s", err)
        return False
    if marker_size is not None:
        # The dialog's marker size, applied to the shared legend the same way the per-axes legend
        # helper applies it: it was inert here, because only axes legends passed through that helper.
        apply_legend_marker_size(placed, marker_size)
    logger.info(
        "Shared legend: %d entries in %d columns x %d rows, %.2f in tall; canvas %.2f x %.2f in",
        len(labels),
        ncol,
        rows,
        legend_height,
        width_inches,
        total_height,
    )
    return True
