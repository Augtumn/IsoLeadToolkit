"""The preview pane: the figure scaled to the room it has, with its real size stated.

The dialog used to size the canvas to the export''s pixel size and cap itself at 1400x1000, so a
300 dpi preset overflowed and was clipped while a small one floated in empty space. Here the
canvas keeps the export''s aspect ratio and shrinks to fit, and the status line says what the file
will actually be - the on-screen scale is a display detail, not the export''s.
"""
from __future__ import annotations

import logging
from typing import Any

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from core import translate

logger = logging.getLogger(__name__)

#: How much room the pane tries to leave for the controls beside it.
_NARROWEST = 360


class PreviewCanvasHost(QWidget):
    """A canvas that fits its box, a toolbar above it and a status line below."""

    def __init__(self, canvas: Any, toolbar: Any, width_px: int, height_px: int, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self.toolbar = toolbar
        self._width_px = max(1, int(width_px))
        self._height_px = max(1, int(height_px))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(toolbar)

        # The canvas keeps the size it computed; the pane around it absorbs the rest, so a small
        # export does not get a canvas stretched over a large empty area.
        self.canvas.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.canvas.setMinimumSize(QSize(_NARROWEST // 2, _NARROWEST // 3))
        layout.addWidget(self.canvas, 0, Qt.AlignTop | Qt.AlignHCenter)

        self.status = QLabel(self)
        self.status.setProperty('translate_key', '')
        self.status.setAlignment(Qt.AlignRight)
        layout.addWidget(self.status)
        self._update_status(1.0)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        return QSize(self._width_px, self._height_px + 40)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """Scale the canvas to the available box, keeping the export''s aspect ratio."""
        available = self.canvas.parentWidget().size() if self.canvas.parentWidget() else self.size()
        room_w = max(80, available.width() - 8)
        room_h = max(80, available.height() - 8)
        scale = min(room_w / self._width_px, room_h / self._height_px, 1.0)
        try:
            self.canvas.setFixedSize(
                max(80, int(self._width_px * scale)), max(80, int(self._height_px * scale))
            )
        except Exception as err:
            logger.warning("Could not size the preview canvas: %s", err)
            return
        self._update_status(scale)

    def set_export_size(self, width_px: int, height_px: int) -> None:
        """Tell the pane what the file will be; it refits and restates the size."""
        self._width_px = max(1, int(width_px))
        self._height_px = max(1, int(height_px))
        self._fit()

    def grow_window_to_fit(self, dialog: Any, reserved: int = 520, floor: float = 0.8) -> bool:
        """Widen *dialog* so the export is legible, rather than shrinking it to fit.

        A double panel is twice as wide; fitting it into a single-panel window made every panel
        look half-size. If the window can be widened - the screen allows it - it is, and only a
        figure larger than the screen is scaled down.
        """
        if dialog is None:
            return False
        try:
            screen = dialog.screen().availableGeometry() if dialog.screen() else None
            limit = screen.width() - 80 if screen is not None else 1920
            wanted = int(self._width_px * floor) + int(reserved)
            if wanted <= dialog.width() or dialog.width() >= limit:
                return False
            dialog.resize(min(wanted, limit), dialog.height())
            self._fit()
            return True
        except Exception as err:
            logger.warning("Could not widen the preview window: %s", err)
            return False

    def replace_toolbar(self, toolbar: Any) -> None:
        """Swap the toolbar in place, keeping its position above the canvas."""
        layout = self.layout()
        if layout is None:
            return
        old = self.toolbar
        if old is not None:
            layout.removeWidget(old)
            old.setParent(None)
            old.deleteLater()
        self.toolbar = toolbar
        layout.insertWidget(0, toolbar)

    def _update_status(self, scale: float) -> None:
        self.status.setText(
            translate("{width} x {height} px  ·  shown at {percent}%").format(
                width=self._width_px, height=self._height_px, percent=int(round(scale * 100))
            )
        )
