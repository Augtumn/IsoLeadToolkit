"""Plot figure and event wiring helpers for Qt startup flow."""
from __future__ import annotations

import logging

from core import CONFIG, app_state, state_gateway
from visualization.plotting.style import configure_constrained_layout

logger = logging.getLogger(__name__)


class Qt5AppPlottingMixin:
    """Plot construction and runtime event setup methods for Qt5Application."""

    def _create_plot_figure(self):
        """Create the main matplotlib figure and connect redraw hooks."""
        import matplotlib.pyplot as plt

        logger.info("Creating plot figure...")

        fig, ax = plt.subplots(figsize=CONFIG["figure_size"], constrained_layout=True)
        state_gateway.set_figure_axes(fig, ax)
        configure_constrained_layout(app_state.fig)

        def _on_resize(event):
            try:
                if app_state.fig is None:
                    return
                configure_constrained_layout(app_state.fig)
                app_state.fig.canvas.draw_idle()
            except Exception as err:
                logger.warning("_on_resize failed: %s", err)

        try:
            app_state.fig.canvas.mpl_connect("resize_event", _on_resize)

            def _on_draw(event):
                try:
                    if app_state.paleo_label_refreshing:
                        state_gateway.set_paleo_label_refreshing(False)
                        return
                    # Skip the label-reposition cycle entirely unless overlay
                    # labels actually exist; otherwise every draw doubles
                    # itself with a second draw_idle.
                    if not app_state.paleoisochron_label_data \
                            and not app_state.plumbotectonics_label_data:
                        return
                    from visualization.plotting import refresh_paleoisochron_labels

                    refresh_paleoisochron_labels()
                    if app_state.fig is not None and app_state.fig.canvas is not None:
                        state_gateway.set_paleo_label_refreshing(True)
                        app_state.fig.canvas.draw_idle()
                except Exception:
                    state_gateway.set_paleo_label_refreshing(False)

            app_state.fig.canvas.mpl_connect("draw_event", _on_draw)

            def _on_view_change(event):
                try:
                    from visualization.plotting import refresh_paleoisochron_labels

                    # Reset the draw-event gate in case it was left stuck.
                    state_gateway.set_paleo_label_refreshing(False)
                    refresh_paleoisochron_labels()
                    if app_state.fig is not None and app_state.fig.canvas is not None:
                        app_state.fig.canvas.draw_idle()
                except Exception as err:
                    logger.warning("_on_view_change failed: %s", err)

            app_state.fig.canvas.mpl_connect("button_release_event", _on_view_change)
            app_state.fig.canvas.mpl_connect("scroll_event", _on_view_change)
        except Exception as err:
            logger.warning("_create_plot_figure failed: %s", err)

        logger.info("Plot figure created.")
        plt.ion()


    def _connect_event_handlers(self, canvas=None):
        """Connect interactive matplotlib handlers.

        Defaults to the active figure's canvas, which is what a single-figure window wants.
        A window that shows several figures - each with its own canvas - passes each one in,
        because a handler connected to one canvas never sees another's events.
        """
        from visualization.events import on_click, on_hover, on_legend_click

        target = canvas
        if target is None:
            target = app_state.fig.canvas if app_state.fig is not None else None
        if target is None:
            logger.warning("No canvas to connect the event handlers to.")
            return False
        logger.info("Connecting event handlers...")
        target.mpl_connect("motion_notify_event", on_hover)
        target.mpl_connect("button_press_event", on_click)
        target.mpl_connect("button_press_event", on_legend_click)

        def _on_canvas_view_change(event, canvas=target):
            """Reposition the labels of the canvas that changed.

            Only the single figure had this hook, so zooming a panel left its overlay labels
            where they were - the labels drifted out of the view they describe.
            """
            try:
                from visualization.plotting import refresh_paleoisochron_labels

                state_gateway.set_paleo_label_refreshing(False)
                refresh_paleoisochron_labels()
                canvas.draw_idle()
            except Exception as err:
                logger.warning("_on_canvas_view_change failed: %s", err)

        target.mpl_connect("button_release_event", _on_canvas_view_change)
        target.mpl_connect("scroll_event", _on_canvas_view_change)
        logger.info("Event handlers connected.")
        return True

    def _render_initial_plot(self):
        """Render the initial plot after data and UI are ready."""
        from visualization.events import on_slider_change

        logger.info("Rendering initial plot...")
        on_slider_change()
        logger.info("Plot ready.")

    def _print_instructions(self):
        """Print startup interaction hints to log."""
        logger.info("Application Controls:")
        logger.info("  * Use top-menu dialogs (Data/Display/Analysis/Export/Legend/Geochemistry)")
        logger.info("  * Render Mode -> switch UMAP/t-SNE/PCA/RobustPCA/2D/3D/Ternary and geochem views")
        logger.info("  * Display settings -> adjust marker, palette, legend, and plot style")
        logger.info("  * Hover over points -> View Lab No. / Site / Period (when the readout is on)")
        logger.info("  * Double click a point -> Reveal its group and mark the sample")
        logger.info("  * Selection tool armed -> Drag a box or a lasso to add/remove samples")
        logger.info("  * Click a legend entry -> Toggle that group's visibility")
        logger.info("  * Ctrl+Z / Ctrl+Y -> Undo / redo a selection or a setting")
        logger.info("Application started. Close the windows to exit.")
