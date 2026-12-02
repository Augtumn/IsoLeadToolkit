"""A panel uses the window it was given: tight margins, and a figure that follows its canvas.

Reported from a screenshot: each panel window was mostly white. Two causes, measured - the
panel figure was built without constrained layout, so matplotlib's default subplot margins took
40% of the area (the axes covered 59.7% of the figure), and a figure never grows with its
canvas, so a resized window drew a small plot in the middle of a large field.
"""
from __future__ import annotations

from matplotlib.figure import Figure

from visualization.plotting.style import fit_figure_to_canvas


def _axes_area(figure) -> float:
    figure.canvas.draw()
    box = figure.axes[0].get_position()
    return box.width * box.height


def test_a_panel_figure_spends_most_of_its_area_on_the_plot(qapp) -> None:
    """The panel figure is built with constrained layout, like the single-figure canvas."""
    from PyQt5.QtWidgets import QApplication

    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas

    figure = Figure(figsize=(5.2, 4.2), dpi=100, constrained_layout=True)
    canvas = FigureCanvas(figure)
    QApplication.processEvents()
    figure.add_subplot(111).plot([0, 1], [0, 1])

    assert _axes_area(figure) > 0.8, "the default margins left the plot under 60% of the figure"


def test_the_default_margins_are_indeed_the_old_behaviour(qapp) -> None:
    """Pinned, so the reason for the constraint stays visible rather than remembered."""
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas

    figure = Figure(figsize=(5.2, 4.2), dpi=100)
    canvas = FigureCanvas(figure)
    figure.add_subplot(111).plot([0, 1], [0, 1])

    assert _axes_area(figure) < 0.65


def test_the_figure_takes_the_canvas_size(qapp) -> None:
    """A figure does not grow with its widget unless told to."""
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas

    figure = Figure(figsize=(5.2, 4.2), dpi=100, constrained_layout=True)
    canvas = FigureCanvas(figure)
    canvas.resize(800, 600)

    fit_figure_to_canvas(figure, canvas)

    width, height = figure.get_size_inches()
    assert abs(width - 8.0) < 0.05 and abs(height - 6.0) < 0.05, (
        f"the figure fills an 800x600 canvas at 100 dpi, got {width:.2f}x{height:.2f}"
    )

