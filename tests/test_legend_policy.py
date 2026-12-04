"""The legend display policy lives in one place (core.legend_state).'

The docked-side policy is gone with the outside legend: on screen the legend panel is the'
legend, and a figure carries a legend only when an export asks for one. What remains here is'
the inline-position policy that the export renderer reads.'
"""
from __future__ import annotations

import pytest

from core.legend_state import inline_legend_location, wants_inline_legend


@pytest.mark.parametrize("position", ["upper right", "lower left", "best"])
def test_inside_positions_want_an_inline_legend(position: str) -> None:
    assert inline_legend_location(position) == position
    assert wants_inline_legend(position)


@pytest.mark.parametrize("position", [None, "", "outside_left", "outside_right", "outside_top"])
def test_outside_values_want_no_inline_legend(position) -> None:
    """A position stored by an older build must not revive a docked side."""
    assert inline_legend_location(position) is None
    assert not wants_inline_legend(position)


def test_a_position_is_normalised_to_the_lowercase_loc_name() -> None:
    """matplotlib accepts only lowercase, and old sessions hold 'Upper left'."""
    assert inline_legend_location("Upper Left") == "upper left"
    assert inline_legend_location("  center  ") == "center"

