"""The preview entry point must not read a value before it creates it.'

Twice the same mistake: the legend spec, then the layout dict, were created inside the dialog's
closure while the first render - which runs before that closure - already used them. Both were
UnboundLocalError the moment the button was pressed, and neither was visible to the suite.

An offscreen Qt host cannot exercise that entry point (it crashes in the platform plugin), so this
checks the property that actually failed, statically: within the method, no name is read on a line
before the line that assigns it.'
"""
from __future__ import annotations

import ast
import pathlib

import pytest

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "ui" / "panels" / "export" / "preview_dialog.py"
METHOD = "_on_preview_image_clicked"


def _method() -> ast.FunctionDef:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == METHOD:
            return node
    raise AssertionError(f"{METHOD} not found in {SOURCE.name}")


def _first_assignment_line(method: ast.FunctionDef, name: str) -> int | None:
    """The first line that binds *name* in the method body, as a plain store."""
    lines = []
    for node in ast.walk(method):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    lines.append(node.lineno)
    return min(lines) if lines else None


def _first_read_line(method: ast.FunctionDef, name: str) -> int | None:
    lines = [
        node.lineno
        for node in ast.walk(method)
        if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load)
    ]
    return min(lines) if lines else None


@pytest.mark.parametrize("name", ["state", "state_legend"])
def test_no_value_is_read_before_it_is_created(name: str) -> None:
    """The exact shape of both crashes: a load on an earlier line than the only store."""
    method = _method()
    assigned = _first_assignment_line(method, name)
    read = _first_read_line(method, name)
    if assigned is None or read is None:
        pytest.skip(f"{name} is not bound in {METHOD}")
    assert assigned <= read, (
        f"{name} is read on line {read} but first assigned on line {assigned} - the preview "
        f"would raise UnboundLocalError before the dialog exists"
    )

