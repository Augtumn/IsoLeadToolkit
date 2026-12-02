"""The write path of a legend decomposition: data column, parent map and state.

The arithmetic is covered in ``test_group_decomposition.py``; this file covers what the
window does with it - materialising the labels into a grouping column, registering the
children as a parent group, and restoring the original grouping when it is collapsed.

The mixin is driven directly with the two collaborators a real window supplies, so the
logic is exercised without building a window.
"""
from __future__ import annotations

import pandas as pd
import pytest

from core import app_state, state_gateway
from ui.main_window_parts.legend_groups import MainWindowLegendGroupMixin


class _Window(MainWindowLegendGroupMixin):
    """The grouping mixin with its window collaborators recorded instead of run."""

    def __init__(self) -> None:
        self.reloaded = 0
        self.refreshed: list = []

    def window(self):
        """Complete the host duck type: the mixin reports through its window."""
        return self

    def _reload_legend_panel(self) -> None:
        self.reloaded += 1

    def _refresh_after_decomposition(self, spec) -> None:
        self.refreshed.append(dict(spec))


@pytest.fixture()
def restore_state():
    previous = (
        app_state.df_global,
        list(app_state.group_cols or []),
        list(app_state.data_cols or []),
        app_state.last_group_col,
        dict(app_state.parent_groups or {}),
        dict(app_state.group_decomposition or {}),
        app_state.visible_groups,
    )
    yield
    (
        frame,
        group_cols,
        data_cols,
        last_group_col,
        parents,
        decomposition,
        visible,
    ) = previous
    state_gateway.set_dataframe_and_source(
        frame, file_path=app_state.file_path, sheet_name=app_state.sheet_name
    )
    state_gateway.set_group_data_columns(group_cols, data_cols)
    state_gateway.set_last_group_col(last_group_col)
    state_gateway.set_parent_groups(parents)
    state_gateway.set_group_decomposition(decomposition)
    state_gateway.set_visible_groups(visible)


def _install() -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            "Site": ["Tarim", "Tarim", "Tarim", "Bronze", "Bronze"],
            "Phase": ["casting", "forging", "casting", "casting", "casting"],
            "Pb206_204": [18.1, 18.2, 18.3, 19.1, 19.2],
        }
    )
    state_gateway.set_dataframe_and_source(
        frame, file_path=app_state.file_path, sheet_name=app_state.sheet_name
    )
    state_gateway.set_group_data_columns(["Site", "Phase"], ["Pb206_204"])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_parent_groups({})
    state_gateway.set_group_decomposition({})
    state_gateway.set_visible_groups(None)
    return frame


def test_the_legend_panel_is_told_the_name_the_user_chose(qapp, restore_state) -> None:
    """The panel shows the title it is told, so it must not be told the working column's name."""
    from visualization.plotting.rendering.common.legend import _notify_legend_panel

    _install()
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True

    seen: list[str] = []
    state_gateway.set_legend_update_callback(
        lambda title, handles, labels: seen.append(title)
    )
    _notify_legend_panel(window.DECOMPOSED_GROUP_COLUMN, [], [])

    assert seen, "the panel was told"
    assert all(window.DECOMPOSED_GROUP_COLUMN not in str(title) for title in seen), (
        f"the working column is not a name to show, got {seen}"
    )
    assert any("Site" in str(title) for title in seen), (
        f"the column the user chose, got {seen}"
    )


def test_a_usable_grouping_column_is_found_even_when_the_recorded_one_is_gone(
    qapp, restore_state
) -> None:
    """Reported: "Choose a grouping column before decomposing" although one was chosen.

    Two ways the base a decomposition starts from stops being usable: a map restored from a session
    whose data does not have that column, and a column in force that something other than the data panel
    set - a role column from an analysis dialog. Neither means the user has not chosen a grouping column.
    """
    _install()
    window = _Window()

    state_gateway.set_group_decomposition(
        {window.BASE_DECOMPOSITION_KEY: "OldSheetColumn", "Tarim": "Phase"}
    )
    state_gateway.set_last_group_col("Site")
    _spec, base = window._decomposition_spec()
    assert base == "Site", f"the recorded base is gone; the data's own column is the base, got {base}"

    state_gateway.set_group_decomposition({})
    state_gateway.set_last_group_col("ROLE")
    _spec, base = window._decomposition_spec()
    assert base == "Site", f"a role column is not a grouping column, got {base}"

    state_gateway.set_last_group_col("Phase")
    _spec, base = window._decomposition_spec()
    assert base == "Phase", f"the column in force wins when it is usable, got {base}"


def test_a_split_that_produced_the_base_can_still_be_refined(qapp, restore_state) -> None:
    """The computed column is a valid base: refining a group step by step is the feature."""
    _install()
    window = _Window()
    state_gateway.set_group_decomposition({window.BASE_DECOMPOSITION_KEY: window.DECOMPOSED_GROUP_COLUMN})
    _spec, base = window._decomposition_spec()
    assert base == window.DECOMPOSED_GROUP_COLUMN


def test_the_title_names_the_column_the_user_chose(qapp, restore_state) -> None:
    """Reported: a group name turned into __decomposed_group__.

    The titles say "Colored by <the grouping column>", and a decomposition groups by a column it wrote
    itself - which the user never chose and cannot recognise.
    """
    from visualization.plotting.rendering.common.title import display_group_col

    _install()
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True

    shown = display_group_col(window.DECOMPOSED_GROUP_COLUMN)
    assert window.DECOMPOSED_GROUP_COLUMN not in shown, f"not the working column, got {shown!r}"
    assert "Site" in shown, f"the column the user chose, got {shown!r}"
    assert display_group_col("Site") == "Site", "an ordinary column is named as it is"

    # A session that lost the record of the base column still gets a readable name.
    state_gateway.set_group_decomposition({"Tarim": "Phase"})
    fallback = display_group_col(window.DECOMPOSED_GROUP_COLUMN)
    assert window.DECOMPOSED_GROUP_COLUMN not in fallback, f"got {fallback!r}"


def test_the_columns_the_user_sees_never_include_the_working_column(
    qapp, restore_state
) -> None:
    """Reported: a group name turned into __decomposed_group__.

    The column a decomposition writes its labels into is materialised into the frame, so anything
    that lists the frame's columns showed it as though the user had chosen it.
    """
    from PyQt5.QtCore import Qt

    from ui.panels.data.dialogs.data_config import Qt5DataConfigDialog

    _install()
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True
    assert window.DECOMPOSED_GROUP_COLUMN in app_state.df_global.columns, (
        "the working column is in the frame - the renderer draws from it"
    )

    dialog = Qt5DataConfigDialog(
        app_state.df_global,
        default_group_cols=list(app_state.group_cols),
        default_data_cols=[],
    )
    try:
        shown = [
            dialog.group_list.item(index).data(Qt.UserRole)
            for index in range(dialog.group_list.count())
        ]
        assert window.DECOMPOSED_GROUP_COLUMN not in shown, f"not offered to the user, got {shown}"
        assert "Site" in shown and "Phase" in shown, "their own columns are still there"
    finally:
        dialog.close()


def test_deleting_a_group_a_decomposition_produced_cancels_that_step(qapp, restore_state) -> None:
    """A group that exists because of a split goes away with it, in both directions.

    The parent map and the decomposition are two pieces of state, and the delete paths used to touch
    only the map: the step stayed in the spec and the next render brought the group back.
    """
    _install()
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True
    children = list(app_state.parent_groups["Tarim"])

    window._remove_group_from_parent(children[0])

    assert app_state.group_decomposition == {}, "the step that produced the child is cancelled"
    assert app_state.parent_groups == {}, "so the parent map goes with it"
    assert app_state.last_group_col == "Site", "and the grouping column is the original one again"

    _install()
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True

    window._delete_parent_group("Tarim")

    assert app_state.group_decomposition == {}, "deleting the parent cancels its split too"
    assert app_state.parent_groups == {}, "and leaves no parent map behind"


def test_the_legend_search_finds_a_child_group(qapp, restore_state) -> None:
    """A child a decomposition produced is a group, so the search finds it by its own name.

    The legend list was built from the values of the grouping column, which only ever holds the
    top-level groups: the children were absent from the very list the search filters, so their names
    matched nothing and the parent-name branch - which looks children up in that list - never fired.
    """
    from ui.main_window_parts.legend_actions import filter_legend_groups

    _install()
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True

    children = list(app_state.parent_groups["Tarim"])
    parent_map = {
        parent: set(names) for parent, names in (app_state.parent_groups or {}).items()
    }
    universe = ["Tarim", *children]
    column_values = [str(value) for value in app_state.df_global["Site"].unique()]

    # The reported symptom: over the column's own values the search finds nothing for a child.
    assert filter_legend_groups(column_values, "casting", parent_map) == []
    # And the group universe, which is what the legend list is built from now, finds it.
    assert filter_legend_groups(universe, "casting", parent_map) == ["Tarim / casting"]
    # Searching the parent's name still lists its children.
    assert sorted(filter_legend_groups(universe, "tarim", parent_map)) == sorted(
        ["Tarim", *children]
    )


def test_undoing_a_decomposition_leaves_a_selection_that_exists(qapp, restore_state) -> None:
    """The children go with the split; the group they came from is not left hidden with them.

    The children stayed in the visible selection and the parent was never in it, so after the split
    was undone the plot treated the group as hidden - a group nobody had hidden.
    """

    def visible_after_undoing(keep) -> list | None:
        _install()
        window = _Window()
        assert window.decompose_group_by("Tarim", "Phase") is True
        children = list(app_state.parent_groups["Tarim"])
        state_gateway.set_visible_groups(["Bronze", *keep(children)])
        window.clear_group_decomposition()
        return app_state.visible_groups

    # A child was shown, so the group it came from is still shown - and the child itself is gone.
    visible = visible_after_undoing(lambda names: names[:1])
    assert visible is None or "Tarim" in visible, "the group is not hidden by a vanished child"
    assert not [
        name for name in (visible or []) if name in ("Tarim / casting", "Tarim / forging")
    ], "and no child the split produced is left in the selection"

    # Every child was hidden, so the group the user meant to hide stays hidden.
    visible = visible_after_undoing(lambda names: [])
    assert visible is not None and "Tarim" not in visible
    assert "Bronze" in visible, "while the group the user really hid is still hidden"


def test_a_parent_group_shows_and_hides_all_its_children(qapp, restore_state, monkeypatch) -> None:
    """The parent row is a group of groups: one click shows or hides every child under it."""
    from PyQt5.QtCore import Qt

    import ui.main_window_parts.legend_interaction as legend_interaction
    from ui.main_window_parts.legend_interaction import MainWindowLegendInteractionMixin

    class _Host(MainWindowLegendGroupMixin, MainWindowLegendInteractionMixin):
        def _refresh_plot(self):  # the plot refresh is not what this test is about
            pass

    written: list[object] = []
    monkeypatch.setattr(
        legend_interaction,
        "state_gateway",
        type(
            "G",
            (),
            {"set_visible_groups": staticmethod(lambda groups: written.append(groups))},
        )(),
    )

    _install()
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True
    children = list(app_state.parent_groups["Tarim"])

    host = _Host()
    host._on_parent_checkbox_change("Tarim", Qt.Unchecked)
    assert written and written[-1] is not None, "hiding a group is written as a selection"
    assert not (set(children) & set(written[-1])), "every child hidden at once"

    host._on_parent_checkbox_change("Tarim", Qt.Checked)
    assert written[-1] is None, "and shown again, which the state spells as 'all visible'"


def test_decomposing_writes_labels_children_and_state(qapp, restore_state, monkeypatch) -> None:
    _install()
    notices: list[str] = []
    monkeypatch.setattr(
        "ui.widgets.show_inline_message",
        lambda host, text, severity="warning", timeout_ms=6000: notices.append(text),
    )
    window = _Window()

    assert window.decompose_group_by("Tarim", "Phase") is True

    frame = app_state.df_global
    assert list(frame[window.DECOMPOSED_GROUP_COLUMN]) == [
        "Tarim / casting",
        "Tarim / forging",
        "Tarim / casting",
        "Bronze",
        "Bronze",
    ]
    # Children are registered as a parent group; the untouched value stays whole.
    assert app_state.parent_groups == {"Tarim": ["Tarim / casting", "Tarim / forging"]}
    assert app_state.last_group_col == window.DECOMPOSED_GROUP_COLUMN
    assert window.DECOMPOSED_GROUP_COLUMN in app_state.group_cols
    # The state records both what was split and what it was split from.
    assert app_state.group_decomposition == {
        window.BASE_DECOMPOSITION_KEY: "Site",
        "Tarim": "Phase",
    }
    assert app_state.visible_groups is None
    assert window.reloaded == 1 and window.refreshed
    assert notices == []


def test_collapsing_restores_the_original_grouping(qapp, restore_state, monkeypatch) -> None:
    """The falsification case: after collapsing, the data is as it was before."""
    frame = _install()
    monkeypatch.setattr(
        "ui.main_window_parts.legend_groups.QMessageBox.warning",
        staticmethod(lambda *args, **kwargs: None),
    )
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True

    assert window.clear_group_decomposition("Tarim") is True

    restored = app_state.df_global
    assert window.DECOMPOSED_GROUP_COLUMN not in restored.columns
    assert list(restored["Site"]) == list(frame["Site"])
    assert app_state.last_group_col == "Site"
    assert window.DECOMPOSED_GROUP_COLUMN not in (app_state.group_cols or [])
    assert app_state.group_decomposition == {}
    assert app_state.parent_groups == {}


def test_a_column_cannot_split_its_own_grouping(qapp, restore_state, monkeypatch) -> None:
    _install()
    warned: list[str] = []
    monkeypatch.setattr(
        "ui.main_window_parts.legend_groups.QMessageBox.warning",
        staticmethod(lambda *args, **kwargs: warned.append(str(args[2]))),
    )
    window = _Window()

    assert window.decompose_group_by("Tarim", "Site") is False
    # Refused loudly rather than skipped: the data is untouched. The message is translated, so the
    # test asserts that one was shown instead of matching English text.
    assert warned, "the refusal is reported, not silent"
    assert window.DECOMPOSED_GROUP_COLUMN not in app_state.df_global.columns
    assert app_state.parent_groups == {}


def test_decomposing_without_a_dataframe_is_refused(qapp, restore_state, monkeypatch) -> None:
    _install()
    notices: list[str] = []
    monkeypatch.setattr(
        "ui.widgets.show_inline_message",
        lambda host, text, severity="warning", timeout_ms=6000: notices.append(text),
    )
    state_gateway.set_dataframe_and_source(None, file_path=None, sheet_name=None)
    window = _Window()

    assert window.decompose_group_by("Tarim", "Phase") is False
    assert notices, "the refusal is reported, not silent"


def test_every_column_is_offered_and_used_ones_are_disabled(qapp, restore_state) -> None:
    """Reported: too few columns were listed, and a window was wanted instead of a submenu.

    The window offers everything the data has - which columns make sense to refine by is the
    user's call - and shows the ones that cannot be used disabled rather than hiding them.
    """
    frame = pd.DataFrame(
        {
            "Site": ["Tarim", "Bronze"],
            "Phase": ["casting", "forging"],
            "Pb206_204": [18.0, 19.0],
        }
    )
    state_gateway.set_dataframe_and_source(
        frame, file_path=app_state.file_path, sheet_name=app_state.sheet_name
    )
    state_gateway.set_group_data_columns(["Site"], ["Pb206_204"])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_group_decomposition({})
    window = _Window()

    columns = window._decomposition_columns()
    assert "Phase" in columns, "a category column must be offered"
    assert "Pb206_204" in columns, "a measurement is offered too; the user decides"

    used = window._used_decomposition_columns()
    assert "Site" in used, "the active column cannot refine the groups it produced"
    assert "Phase" not in used


def test_columns_used_deeper_in_the_chain_are_disabled_too(qapp, restore_state, monkeypatch) -> None:
    frame = pd.DataFrame({"Site": ["Tarim"], "Phase": ["casting"], "Kind": ["tool"]})
    state_gateway.set_dataframe_and_source(
        frame, file_path=app_state.file_path, sheet_name=app_state.sheet_name
    )
    state_gateway.set_group_data_columns(["Site", "Phase", "Kind"], [])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_parent_groups({})
    state_gateway.set_group_decomposition({})
    monkeypatch.setattr(
        "ui.main_window_parts.legend_groups.QMessageBox.warning",
        staticmethod(lambda *args, **kwargs: None),
    )
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True

    used = window._used_decomposition_columns("Tarim / casting")
    assert {"Site", "Phase"} <= used, "the active column and Phase are both already in use"
    assert "Kind" not in used


def test_the_choose_window_disables_used_columns(qapp) -> None:
    from PyQt5.QtCore import Qt

    from ui.main_window_parts.legend_decompose_dialog import LegendDecomposeDialog

    dialog = LegendDecomposeDialog(
        None, ["Site", "Phase", "Kind"], used=["Site", "Phase"], group_label="Tarim"
    )
    try:
        items = {
            dialog.list_widget.item(row).text(): dialog.list_widget.item(row)
            for row in range(dialog.list_widget.count())
        }
        assert not (items["Site"].flags() & Qt.ItemIsEnabled), "a used column is disabled"
        assert not (items["Phase"].flags() & Qt.ItemIsEnabled)
        assert items["Kind"].flags() & Qt.ItemIsEnabled, "an unused column stays selectable"
        assert dialog.selected_column() == "Kind", "the first usable column is preselected"
    finally:
        dialog.deleteLater()


def test_a_split_keeps_the_selection_the_user_had(qapp, restore_state, monkeypatch) -> None:
    """Reported: decomposing ticked everything, undoing the selection that was made."""
    frame = pd.DataFrame(
        {
            "Site": ["Tarim", "Tarim", "Bronze"],
            "Phase": ["casting", "forging", "casting"],
        }
    )
    state_gateway.set_dataframe_and_source(
        frame, file_path=app_state.file_path, sheet_name=app_state.sheet_name
    )
    state_gateway.set_group_data_columns(["Site", "Phase"], [])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_parent_groups({})
    state_gateway.set_group_decomposition({})
    state_gateway.set_visible_groups(["Tarim"])  # only one group is ticked
    monkeypatch.setattr(
        "ui.main_window_parts.legend_groups.QMessageBox.warning",
        staticmethod(lambda *args, **kwargs: None),
    )
    window = _Window()

    assert window.decompose_group_by("Tarim", "Phase") is True

    # Tarim's children take its place; nothing else becomes visible.
    assert set(app_state.visible_groups or []) == {"Tarim / casting", "Tarim / forging"}


def test_no_columns_are_offered_without_data(qapp, restore_state) -> None:
    state_gateway.set_dataframe_and_source(None, file_path=None, sheet_name=None)
    assert _Window()._decomposition_columns() == []


def test_drilling_into_a_child_refines_that_child_only(qapp, restore_state, monkeypatch) -> None:
    """The recursive case: a group is split, then one of its children is split again."""
    frame = pd.DataFrame(
        {
            "Site": ["Tarim", "Tarim", "Tarim", "Bronze"],
            "Phase": ["casting", "casting", "forging", "casting"],
            "Kind": ["weapon", "tool", "tool", "weapon"],
        }
    )
    state_gateway.set_dataframe_and_source(
        frame, file_path=app_state.file_path, sheet_name=app_state.sheet_name
    )
    state_gateway.set_group_data_columns(["Site", "Phase", "Kind"], [])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_parent_groups({})
    state_gateway.set_group_decomposition({})
    state_gateway.set_visible_groups(None)
    warned: list[str] = []
    monkeypatch.setattr(
        "ui.main_window_parts.legend_groups.QMessageBox.warning",
        staticmethod(lambda *args, **kwargs: warned.append(str(args[2]))),
    )
    window = _Window()

    # Step one, then a second step inside the group the first one produced.
    assert window.decompose_group_by("Tarim", "Phase") is True
    assert window.decompose_group_by("Tarim / casting", "Kind") is True

    column = window.DECOMPOSED_GROUP_COLUMN
    assert list(app_state.df_global[column]) == [
        "Tarim / casting / weapon",
        "Tarim / casting / tool",
        "Tarim / forging",
        "Bronze",
    ]
    # A child that was split again is a parent in its own right; the flat map is still a tree.
    assert app_state.parent_groups == {
        "Tarim": ["Tarim / casting", "Tarim / forging"],
        "Tarim / casting": ["Tarim / casting / weapon", "Tarim / casting / tool"],
    }
    assert warned == []

    # Collapsing the child undoes that step only.
    assert window.clear_group_decomposition("Tarim / casting") is True
    assert list(app_state.df_global[column]) == [
        "Tarim / casting",
        "Tarim / casting",
        "Tarim / forging",
        "Bronze",
    ]
    assert "Tarim / casting" not in app_state.parent_groups
    assert app_state.parent_groups == {"Tarim": ["Tarim / casting", "Tarim / forging"]}

    # Collapsing the top removes the column and restores the grouping that was in force.
    assert window.clear_group_decomposition("Tarim") is True
    assert column not in app_state.df_global.columns
    assert app_state.last_group_col == "Site"
    assert app_state.group_decomposition == {}
    assert app_state.parent_groups == {}
    assert list(app_state.df_global["Site"]) == list(frame["Site"])


def test_a_column_used_in_one_branch_is_free_in_another(qapp, restore_state, monkeypatch) -> None:
    """Reported: "the same group locks the column it used - why does a different group lock it?"

    Only the columns on a group's own path are constant inside it. A column used elsewhere in
    the legend says nothing about this group and stays selectable.
    """
    frame = pd.DataFrame(
        {
            "Site": ["Tarim", "Tarim", "Bronze", "Bronze"],
            "Phase": ["casting", "forging", "casting", "forging"],
            "Kind": ["tool", "tool", "weapon", "weapon"],
        }
    )
    state_gateway.set_dataframe_and_source(
        frame, file_path=app_state.file_path, sheet_name=app_state.sheet_name
    )
    state_gateway.set_group_data_columns(["Site", "Phase", "Kind"], [])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_parent_groups({})
    state_gateway.set_group_decomposition({})
    monkeypatch.setattr(
        "ui.main_window_parts.legend_groups.QMessageBox.warning",
        staticmethod(lambda *args, **kwargs: None),
    )
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True

    # Inside Tarim, Phase is the column that produced those children, so it is locked there.
    assert window._used_decomposition_columns("Tarim / casting") == {"Site", "Phase"}
    # Bronze was never split: Phase is still free for it.
    assert window._used_decomposition_columns("Bronze") == {"Site"}, (
        "a column used by another group must not be locked here"
    )


def test_collapsing_frees_the_columns_again(qapp, restore_state, monkeypatch) -> None:
    """Reported: after cancelling the decomposition, the used column stayed locked."""
    frame = pd.DataFrame(
        {
            "Site": ["Tarim", "Tarim", "Bronze"],
            "Phase": ["casting", "forging", "casting"],
            "Kind": ["tool", "tool", "weapon"],
        }
    )
    state_gateway.set_dataframe_and_source(
        frame, file_path=app_state.file_path, sheet_name=app_state.sheet_name
    )
    state_gateway.set_group_data_columns(["Site", "Phase", "Kind"], [])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_parent_groups({})
    state_gateway.set_group_decomposition({})
    state_gateway.set_visible_groups(None)
    monkeypatch.setattr(
        "ui.main_window_parts.legend_groups.QMessageBox.warning",
        staticmethod(lambda *args, **kwargs: None),
    )
    window = _Window()

    assert window.decompose_group_by("Tarim", "Phase") is True
    assert "Phase" in window._used_decomposition_columns("Tarim / casting")

    assert window.clear_group_decomposition("Tarim") is True

    assert app_state.group_decomposition == {}
    assert window._used_decomposition_columns("Tarim") == {"Site"}, "Phase is free again"
    assert window._used_decomposition_columns("Tarim / casting") == {"Site"}


def test_a_locked_column_is_refused_by_the_method_too(qapp, restore_state, monkeypatch) -> None:
    """The window disables it, but the method must not accept it either."""
    frame = pd.DataFrame({"Site": ["Tarim"], "Phase": ["casting"], "Kind": ["tool"]})
    state_gateway.set_dataframe_and_source(
        frame, file_path=app_state.file_path, sheet_name=app_state.sheet_name
    )
    state_gateway.set_group_data_columns(["Site", "Phase", "Kind"], [])
    state_gateway.set_last_group_col("Site")
    state_gateway.set_parent_groups({})
    state_gateway.set_group_decomposition({})
    warned: list[str] = []
    monkeypatch.setattr(
        "ui.main_window_parts.legend_groups.QMessageBox.warning",
        staticmethod(lambda *args, **kwargs: warned.append(str(args[2]))),
    )
    window = _Window()
    assert window.decompose_group_by("Tarim", "Phase") is True

    # Site is constant inside Tarim and Phase produced Tarim/casting: neither can refine it.
    assert window.decompose_group_by("Tarim / casting", "Site") is False
    assert window.decompose_group_by("Tarim / casting", "Phase") is False
    assert warned, "the refusal is reported, not silent"
    assert app_state.group_decomposition.get("Tarim\x1fcasting") is None


def test_a_decomposition_written_for_another_dataset_is_dropped(qapp, restore_state) -> None:
    """Reported from the log: "value 'A' is not present in 'metal_province'".

    The map's paths are values of the grouping column. Loading a different sheet keeps the column name and
    changes its values, so every stored path names a group this data does not have - decompose() rejected the
    map and the user's action was refused. The stale map is dropped instead, and the split starts from the
    data in front of the user.
    """
    from core import app_state

    _install()
    window = _Window()

    first = pd.DataFrame({"metal_province": ["A", "B"], "Phase": ["casting", "casting"]})
    state_gateway.set_dataframe_and_source(first, file_path="one.xlsx", sheet_name="s1")
    state_gateway.set_group_data_columns(["metal_province", "Phase"], [])
    state_gateway.set_last_group_col("metal_province")
    assert window.decompose_group_by("A", "Phase") is True
    assert "A" in app_state.group_decomposition

    second = pd.DataFrame({"metal_province": ["X", "Y"], "Phase": ["casting", "casting"]})
    state_gateway.set_dataframe_and_source(second, file_path="one.xlsx", sheet_name="s2")

    assert window.decompose_group_by("X", "Phase") is True, (
        "the action succeeds; the map from the earlier data is dropped, not applied to this one"
    )
    assert "A" not in app_state.group_decomposition, "the stale path is gone"
