"""The action registry: declared once, assembled everywhere.

The KActionCollection shape: an action declares its translated text, handler, shortcut and
enabled predicate; menus are assembled from the declarations; a language switch re-reads the
texts. The registry replaces the hand-assembled File menu and carries Undo/Redo - the state
layer's undo history had no way to reach the user until this existed.
"""
from __future__ import annotations

from PyQt5.QtWidgets import QMenu, QWidget

from core import app_state, state_gateway
from ui.action_registry import ActionRegistry


def test_register_builds_a_translated_action(qapp) -> None:
    host = QWidget()
    registry = ActionRegistry(host)
    action = registry.register("export", "Export Session…", lambda: None)
    assert action.text() in ("Export Session…", "导出会话…")
    assert registry.get("export") is action


def test_reregistering_an_id_returns_the_same_action(qapp) -> None:
    registry = ActionRegistry(QWidget())
    first = registry.register("export", "Export Session…", lambda: None)
    again = registry.register("export", "Export Session…", lambda: None)
    assert first is again


def test_build_menu_assembles_in_order_with_separators(qapp) -> None:
    registry = ActionRegistry(QWidget())
    registry.register("a", "A", lambda: None)
    registry.register("b", "B", lambda: None)
    menu = QMenu()
    registry.build_menu(menu, ["a", "-", "b"])
    assert len(menu.actions()) == 3
    assert menu.actions()[1].isSeparator()


def test_a_menu_reference_to_an_unknown_action_raises(qapp) -> None:
    registry = ActionRegistry(QWidget())
    menu = QMenu()
    try:
        registry.build_menu(menu, ["missing"])
    except KeyError:
        pass
    else:
        raise AssertionError("an unregistered menu entry must fail loudly")


def test_refresh_texts_follows_the_language(qapp, monkeypatch) -> None:
    import ui.action_registry as module

    registry = ActionRegistry(QWidget())
    registry.register("export", "Export Session…", lambda: None)
    monkeypatch.setattr(module, "translate", lambda key: f"[{key}]")
    registry.refresh_texts()
    assert registry.get("export").text() == "[Export Session…]"


def test_update_enabled_applies_the_predicates(qapp) -> None:
    registry = ActionRegistry(QWidget())
    state = {"open": False}
    registry.register("act", "A", lambda: None, enabled_when=lambda: state["open"])
    registry.update_enabled()
    assert not registry.get("act").isEnabled()
    state["open"] = True
    registry.update_enabled()
    assert registry.get("act").isEnabled()


def test_the_main_window_menus_carry_undo_redo(main_window) -> None:
    """The undo mechanism had no way to reach the user until the registry existed."""
    edit_menu = main_window.edit_menu
    texts = [action.text() for action in edit_menu.actions()]
    assert texts == ["撤销", "重做"] or texts == ["Undo", "Redo"]
    undo = main_window.action_registry.get("undo")
    assert undo.shortcut().toString() == "Ctrl+Z"
    redo = main_window.action_registry.get("redo")
    assert redo.shortcut().toString() == "Ctrl+Y"


def test_undo_action_runs_the_state_mechanism(main_window, monkeypatch) -> None:
    """The action is wired to the store, not to a stub."""
    state_gateway.set_plot_style_grid(not app_state.plot_style_grid)
    assert main_window.action_registry.get("undo").isEnabled()
    main_window.action_registry.get("undo").trigger()
    assert main_window.action_registry.get("redo").isEnabled()


def test_undo_repaints_the_marks_and_panels(main_window, monkeypatch) -> None:
    """The user's report, pinned: a state revert without repaint looks like nothing happened."""
    import visualization.events as events

    repaints = []
    overlays = []
    monkeypatch.setattr(events, "repaint_panels", lambda: repaints.append(1))
    monkeypatch.setattr(events, "refresh_selection_overlay", lambda: overlays.append(1))
    state_gateway.set_plot_style_grid(not app_state.plot_style_grid)
    main_window._undo_triggered()
    assert repaints and overlays
    main_window._redo_triggered()
    assert len(repaints) >= 2


def test_undo_with_empty_history_tells_the_status_bar(main_window, monkeypatch) -> None:
    import visualization.events as events

    monkeypatch.setattr(events, "repaint_panels", lambda: None)
    monkeypatch.setattr(events, "refresh_selection_overlay", lambda: None)
    store = app_state.state_store
    store._undo_stack.clear()
    store._redo_stack.clear()
    main_window._undo_triggered()
    assert main_window.statusBar().currentMessage()

