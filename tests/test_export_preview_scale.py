"""The preview pane shows the figure scaled; the file is written at the export's own size.

Reported: "single to double lowered the dpi". It did - not the dpi setting, which is unchanged,
but the *figure*: matplotlib's Qt canvas writes the widget's size into the figure on every resize,
so the figure inside the preview was as large as the pane. An 8.03 x 2.84 in two-panel figure was
written at 6.03 in because the pane happened to be at 75%, and a figure swapped into a smaller pane
was drawn at full dpi and clipped, which is the half-visible giant panel in the report.
"""
from __future__ import annotations

import matplotlib
import pytest

matplotlib.use("Agg")

from matplotlib.figure import Figure  # noqa: E402
from PIL import Image  # noqa: E402
from PyQt5.QtWidgets import QDialog, QVBoxLayout  # noqa: E402

from application.use_cases.export_image import save_export_figure  # noqa: E402
from ui.panels.export.preview_canvas import PreviewCanvasHost, ScaledFigureCanvas  # noqa: E402

EXPORT_W, EXPORT_H = 2409, 723  # an 8.03 x 2.41 in figure at 300 dpi


def _pane(qapp, width_px: int = EXPORT_W, height_px: int = EXPORT_H):
    figure = Figure(figsize=(width_px / 300, height_px / 300), dpi=300)
    axes = figure.add_subplot(111)
    # The axes fills the canvas, so a tight bounding box is the canvas: this test is about the
    # canvas' size, not about how much margin default axes leave.
    figure.subplots_adjust(left=0.0, right=1.0, bottom=0.0, top=1.0)
    axes.set_axis_off()
    canvas = ScaledFigureCanvas(figure)
    dialog = QDialog(None)
    dialog.resize(1840, 900)
    layout = QVBoxLayout(dialog)
    host = PreviewCanvasHost(canvas, None, width_px, height_px, dialog)
    layout.addWidget(host)
    dialog.show()
    qapp.processEvents()
    return figure, canvas, host, dialog


def test_the_pane_never_resizes_the_figure(qapp) -> None:
    figure, canvas, host, dialog = _pane(qapp)
    try:
        before = tuple(round(float(value), 3) for value in figure.get_size_inches())
        assert before == (8.03, 2.41)

        host.set_export_size(EXPORT_W, EXPORT_H)  # the same fit the dialog performs
        qapp.processEvents()

        after = tuple(round(float(value), 3) for value in figure.get_size_inches())
        assert after == before, "the pane scaled the drawing, not the figure"
        assert canvas.width() < EXPORT_W, "and the widget really is smaller than the export"
        assert figure.get_size_inches()[0] * figure.dpi == pytest.approx(canvas.width(), abs=2), (
            "the drawing covers the widget exactly, so nothing is clipped"
        )
    finally:
        dialog.close()


def test_a_figure_swapped_into_the_pane_is_rescaled(qapp) -> None:
    """A new figure arrives at export size; the pane has to rescale it or it is drawn clipped."""
    _figure, canvas, host, dialog = _pane(qapp, 1005, 723)
    try:
        bigger = Figure(figsize=(8.04, 3.01), dpi=300)
        bigger.add_subplot(111)
        canvas.figure = bigger
        bigger.canvas = canvas

        host.set_export_size(int(round(8.04 * 300)), int(round(3.01 * 300)))
        qapp.processEvents()

        assert tuple(round(float(value), 2) for value in bigger.get_size_inches()) == (8.04, 3.01)
        assert bigger.dpi < 300, "the drawing follows the widget"
        assert bigger.get_size_inches()[0] * bigger.dpi == pytest.approx(canvas.width(), abs=2)
    finally:
        dialog.close()


def test_the_file_keeps_the_export_size_after_the_pane_shrank(qapp, tmp_path) -> None:
    from matplotlib import pyplot as plt

    figure, canvas, host, dialog = _pane(qapp)
    try:
        host.set_export_size(EXPORT_W, EXPORT_H)
        qapp.processEvents()
        assert figure.dpi < 300, "the pane is showing it scaled"

        target = tmp_path / "out.png"
        intended = (8.03, 2.41)
        figure.set_size_inches(*intended)  # what the dialog does before saving
        save_export_figure(
            figure,
            str(target),
            "png",
            export_dpi=300,
            bbox_tight=True,
            pad_inches=0.02,
            transparent=False,
            white_background=True,
        )
        image = Image.open(target)
        dpi = image.info.get("dpi") or (300, 300)
        assert image.size[0] / dpi[0] == pytest.approx(intended[0], abs=0.25), (
            f"the file is {image.size[0]} px at {dpi[0]:.0f} dpi"
        )
    finally:
        dialog.close()
        plt.close(figure)
