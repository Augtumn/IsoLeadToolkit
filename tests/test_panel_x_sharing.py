"""A shared x range stays shared while the toolbar moves a panel.

Reported from the preview: after zooming one panel with matplotlib's own toolbar, the other panel
kept the range the figure was composed with - so the two projections no longer showed the same
stretch of the same quantity, which is the whole point of putting them side by side. The range was
copied once by ``share_x_range`` and nothing kept the axes together afterwards.
"""
from __future__ import annotations

import matplotlib
import pytest

matplotlib.use("Agg")

from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from core import app_state, state_gateway  # noqa: E402
from visualization.plotting.panel_composition import compose_panels  # noqa: E402


@pytest.fixture(autouse=True)
def restored_state():
    store = app_state.state_store
    original = dict(store._snapshot)
    yield
    store._snapshot.clear()
    store._snapshot.update(original)
    store._sync_state()


def _composed(modes: list[str], columns: tuple[str, ...]) -> list:
    figure = Figure(figsize=(6.0, 2.4), dpi=100)
    FigureCanvasAgg(figure)

    def _draw(axes, mode: str) -> None:
        axes.plot([10.0, 12.0, 20.0], [1.0, 2.0, 3.0] if mode.endswith("76") else [31.0, 35.0, 39.0])

    compose_panels(
        figure,
        modes,
        draw=_draw,
        enter_axes=lambda axes: None,
        columns=columns,
    )
    return figure.axes


def test_a_zoom_on_one_panel_moves_the_other() -> None:
    left, right = _composed(["PB_EVOL_76", "PB_EVOL_86"], ("206Pb/204Pb", "207Pb/204Pb"))

    left.set_xlim(14.0, 17.0)
    assert tuple(right.get_xlim()) == pytest.approx((14.0, 17.0)), "the toolbar zoom reached one panel"

    right.set_xlim(11.0, 20.0)
    assert tuple(left.get_xlim()) == pytest.approx((11.0, 20.0)), "and it works from either side"


def test_only_x_is_shared() -> None:
    left, right = _composed(["PB_EVOL_76", "PB_EVOL_86"], ("206Pb/204Pb", "207Pb/204Pb"))
    before = tuple(right.get_ylim())

    left.set_ylim(10.0, 12.0)

    assert tuple(right.get_ylim()) == pytest.approx(before), (
        "the y quantities differ, so a y zoom stays on its own panel"
    )


def test_panels_that_plot_different_quantities_are_left_alone() -> None:
    """2D on 207/204 next to an evolution panel on 206/204 shares no x, so nothing may couple."""
    left, right = _composed(["2D", "PB_EVOL_76"], ("207Pb/204Pb", "206Pb/204Pb"))
    before = tuple(right.get_xlim())

    left.set_xlim(14.0, 17.0)

    assert tuple(right.get_xlim()) == pytest.approx(before), "unrelated axes must not move together"
