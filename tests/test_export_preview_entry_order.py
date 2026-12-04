"""The preview entry point must not read a value before it creates it.'

Three times the same mistake in the same method: the legend spec, the layout dict, and the layout
combos were each created inside the dialog's closure while an earlier line already used them.
Every one was an UnboundLocalError the moment the button was pressed, and none was visible to the
suite.

So this checks the property rather than the three instances: for every name the method binds, its
first read must not come before its first binding. Parameters and names bound inside nested
functions are excluded, since a closure legitimately reads a value its enclosing scope assigns
later in a different order.'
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


def _own_nodes(method: ast.FunctionDef):
    """Walk the method body without descending into nested functions or classes."""
    stack = list(method.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def _bound_and_read(method: ast.FunctionDef) -> tuple[dict[str, int], dict[str, int]]:
    bound: dict[str, int] = {}
    read: dict[str, int] = {}
    for node in _own_nodes(method):
        if isinstance(node, ast.Name):
            table = bound if isinstance(node.ctx, (ast.Store, ast.Del)) else read
            current = table.get(node.id)
            if current is None or node.lineno < current:
                table[node.id] = node.lineno
    parameters = {a.arg for a in method.args.args + method.args.kwonlyargs}
    if method.args.vararg:
        parameters.add(method.args.vararg.arg)
    if method.args.kwarg:
        parameters.add(method.args.kwarg.arg)
    bound = {name: line for name, line in bound.items() if name not in parameters}
    return bound, read


def test_no_local_is_read_before_it_is_bound() -> None:
    """A read before the only binding is exactly the UnboundLocalError the owner kept seeing."""
    bound, read = _bound_and_read(_method())
    offences = [
        f"{name}: read on line {read[name]}, first bound on line {line}"
        for name, line in sorted(bound.items())
        if name in read and read[name] < line
    ]
    assert offences == [], "read before assignment in " + METHOD + ":\\n  " + "\\n  ".join(offences)


@pytest.mark.parametrize("name", ["state", "state_legend", "layout_combo", "panel_a_combo"])
def test_the_names_that_broke_it_are_covered(name: str) -> None:
    """Each of the three crashes by name, so a regression names the value it broke."""
    bound, read = _bound_and_read(_method())
    if name not in bound or name not in read:
        pytest.skip(f"{name} is not bound in {METHOD}")
    assert bound[name] <= read[name], (
        f"{name} is read on line {read[name]} but first bound on line {bound[name]}"
    )

