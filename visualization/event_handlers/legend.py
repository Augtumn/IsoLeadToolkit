"""Legend click interaction handlers."""
from __future__ import annotations
import logging

from typing import Any

from .shared import SELECTION_USE_CASE, app_state, logger, state_gateway

logger = logging.getLogger(__name__)


def on_legend_click(event: Any) -> None:
    """Toggle the visibility of the group whose legend entry was clicked.

    The panel the click landed in supplies the legend and the collections: reading the
    single mirrored ones checked one panel's legend against another panel's artists, so a
    click in a second window could toggle the wrong group. Only the state is written here -
    the artist is left to the repaint, which is what keeps the picture and the state from
    disagreeing after an undo.
    """
    try:
        if event is None or not hasattr(event, 'inaxes'):
            return

        if not hasattr(event, 'button') or event.button != 1:
            return

        from .pointer_events import _panel_for

        axes = event.inaxes
        panel = _panel_for(axes)
        legend = axes.get_legend() if axes is not None else None
        collections = (
            list(panel.collections) if panel is not None
            else list(app_state.scatter_collections)
        )
        if legend is None or not collections:
            return

        try:
            contains, _ = legend.contains(event)
            if not contains:
                return
        except Exception:
            return

        leg_texts = legend.get_texts()
        scatter_labels = {sc.get_label(): sc for sc in collections if sc}

        for leg_text in leg_texts:
            label = leg_text.get_text()
            if label not in scatter_labels:
                continue
            try:
                bbox = leg_text.get_window_extent()
                if event.x is None or event.y is None or not bbox.contains(event.x, event.y):
                    continue

                new_visible = not scatter_labels[label].get_visible()
                visible_groups = SELECTION_USE_CASE.next_visible_groups(
                    current_visible_groups=(
                        list(app_state.visible_groups)
                        if app_state.visible_groups is not None
                        else None
                    ),
                    # app_state.current_groups is never populated; use the rendered group
                    # universe, otherwise a hide-click is a no-op and a show-click hides
                    # every other group.
                    all_groups=list(app_state.available_groups or app_state.current_palette.keys()),
                    target_group=label,
                    target_visible=new_visible,
                )
                state_gateway.set_visible_groups(visible_groups)
                logger.info('Toggled visibility for: %s to %s', label, new_visible)
                try:
                    from visualization.events import repaint_panels

                    repaint_panels()
                except Exception as err:
                    logger.warning("on_legend_click repaint failed: %s", err)
                return
            except Exception as err:
                logger.warning("on_legend_click failed: %s", err)

    except Exception as err:
        logger.warning("on_legend_click failed: %s", err)
