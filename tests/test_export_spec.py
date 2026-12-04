"""The export spec: one value for one export, and the scope that carries it.'

Two channels fed one dialog before this - a params dict for DPI and sizes, and the application
state for the legend position, columns and nudge. The state outlived the dialog, so changing a
legend position for one figure changed it for every later export and every later start.'
"""
from __future__ import annotations

from application.use_cases.export_spec import ExportSpec, LegendSpec, spec_from_params
from visualization.plotting.rendering.export_scope import (
    current_export_spec,
    for_export,
    in_export_render,
)


def test_a_screen_render_carries_no_spec() -> None:
    assert in_export_render() is False
    assert current_export_spec() is None


def test_the_scope_carries_the_spec_to_the_renderer() -> None:
    spec = ExportSpec(dpi=600, legend=LegendSpec(position="center"))
    with for_export(spec):
        assert in_export_render() is True
        assert current_export_spec() is spec
    assert in_export_render() is False
    assert current_export_spec() is None


def test_the_scope_without_a_spec_still_marks_an_export() -> None:
    """Older call sites pass nothing while the preview is migrated."""
    with for_export():
        assert in_export_render() is True
        assert current_export_spec() is None


def test_nested_scopes_restore_the_outer_one() -> None:
    outer = ExportSpec(dpi=300)
    inner = ExportSpec(dpi=1200)
    with for_export(outer):
        with for_export(inner):
            assert current_export_spec() is inner
        assert current_export_spec() is outer, "the inner scope restores the outer spec"
    assert current_export_spec() is None


def test_a_legend_position_is_normalised_for_matplotlib() -> None:
    assert LegendSpec(position="Center").normalized_position() == "center"
    assert LegendSpec(position=" Upper Left ").normalized_position() == "upper left"
    assert LegendSpec(position=None).normalized_position() is None
    assert LegendSpec(position="outside_left").normalized_position() is None


def test_the_spec_is_frozen_and_copied_rather_than_mutated() -> None:
    spec = ExportSpec(dpi=300)
    changed = spec.with_legend(position="upper right", columns=3)
    assert spec.legend.position is None, "the original export request is untouched"
    assert changed.legend.position == "upper right"
    assert changed.legend.columns == 3
    assert changed.dpi == 300


def test_a_spec_can_be_built_from_the_dialogs_params() -> None:
    spec = spec_from_params(
        {"dpi": 600, "image_ext": "pdf", "figsize": [7.0, 4.0], "tight_bbox": False},
        LegendSpec(position="lower center"),
    )
    assert spec.dpi == 600
    assert spec.image_ext == "pdf"
    assert spec.figsize == (7.0, 4.0)
    assert spec.tight_bbox is False
    assert spec.legend.position == "lower center"

