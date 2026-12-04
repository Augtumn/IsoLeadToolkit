"""A preset change keeps the sizes the user chose and adopts the rest.

Reported from the dialog: set the point size, switch the journal preset, and the size was gone -
every one of the seven size controls was reset unconditionally. A preset exists so the file matches
a journal, so it has to move the sizes; it must not move the ones the user already settled.
"""
from __future__ import annotations

import pytest

from application import merged_preset_sizes

DEFAULTS = {
    "dpi": 300,
    "point_size": 52,
    "legend_size": 8,
    "label_size": 10,
    "title_size": 11,
    "tick_size": 7,
}
CURRENT = {
    "dpi": 400,
    "point_size": 31,
    "legend_size": 8,
    "legend_marker_size": 31,
    "label_size": 10,
    "title_size": 11,
    "tick_size": 7,
}


def test_an_untouched_control_follows_the_preset() -> None:
    sizes = merged_preset_sizes(DEFAULTS, (), CURRENT)

    assert sizes["dpi"] == 300, "the preset's dpi won"
    assert sizes["point_size"] == 52, "and its point size"
    assert sizes["legend_size"] == 8
    assert sizes["tick_size"] == 7


def test_a_touched_control_keeps_the_users_value() -> None:
    sizes = merged_preset_sizes(DEFAULTS, {"point_size"}, CURRENT)

    assert sizes["point_size"] == 31, "the adjustment survived the preset change"
    assert sizes["dpi"] == 300, "while the untouched dpi still followed"


def test_the_marker_size_follows_the_point_size_until_it_is_touched() -> None:
    following = merged_preset_sizes(DEFAULTS, (), CURRENT)
    assert following["legend_marker_size"] == 52, "untouched: it takes the point size default"

    kept = merged_preset_sizes(DEFAULTS, {"legend_marker_size"}, CURRENT)
    assert kept["legend_marker_size"] == 31, "touched: it is the user's own size"


def test_a_missing_default_falls_back_to_what_the_dialog_shows() -> None:
    """A preset without a key must not blank a control: the current value stands."""
    sizes = merged_preset_sizes({"dpi": 300}, (), {"dpi": 300, "point_size": 44, "tick_size": 9})

    assert sizes["point_size"] == 44
    assert sizes["tick_size"] == 9
