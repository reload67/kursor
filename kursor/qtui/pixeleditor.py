"""Grid widget to paint a crosshair pixel by pixel (Qt)."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class PixelEditor(QWidget):
    """Left button paints, right button erases. Cells are stored relative to
    the centre cell, which is the aiming point (highlighted)."""

    def __init__(self, get_ch, on_change) -> None:
        super().__init__()
        self.get_ch = get_ch
        self.on_change = on_change
        self.color = "#00ff66"
        self.erase = False
        self.mirror_h = True
        self.mirror_v = True
        self._drag_button = Qt.NoButton
        self._last: tuple[int, int] | None = None
        self.setMinimumSize(300, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    # -- geometry -------------------------------------------------------
    def _geometry(self) -> tuple[int, int, int, int]:
        n = self.get_ch().pixel_size
        w, h = self.width(), self.height()
        cell = max(2, min(w, h) // n)
        return n, cell, (w - cell * n) // 2, (h - cell * n) // 2

    def cell_at(self, x: float, y: float) -> tuple[int, int] | None:
        n, cell, ox, oy = self._geometry()
        ix, iy = int((x - ox) // cell), int((y - oy) // cell)
        if 0 <= ix < n and 0 <= iy < n and x >= ox and y >= oy:
            return ix - n // 2, iy - n // 2
        return None

    # -- painting ---------------------------------------------------------
    def paint_cell(self, dx: int, dy: int, erase: bool) -> bool:
        """Paint/erase a cell and its mirror images. True if anything changed."""
        ch = self.get_ch()
        targets = {(dx, dy)}
        if self.mirror_h:
            targets |= {(-x, y) for x, y in targets}
        if self.mirror_v:
            targets |= {(x, -y) for x, y in targets}
        changed = False
        for x, y in targets:
            key = f"{x},{y}"
            if erase:
                if ch.pixels.pop(key, None) is not None:
                    changed = True
            elif ch.pixels.get(key) != self.color:
                ch.pixels[key] = self.color
                changed = True
        if changed:
            self.update()
            self.on_change()
        return changed

    def _stroke(self, to: tuple[int, int]) -> None:
        erase = self.erase or self._drag_button == Qt.RightButton
        start = self._last or to
        steps = max(abs(to[0] - start[0]), abs(to[1] - start[1]), 1)
        for i in range(1, steps + 1):  # fill the gaps of fast mouse moves
            self.paint_cell(round(start[0] + (to[0] - start[0]) * i / steps),
                            round(start[1] + (to[1] - start[1]) * i / steps), erase)
        self._last = to

    def mousePressEvent(self, e) -> None:
        if e.button() not in (Qt.LeftButton, Qt.RightButton):
            return
        self._drag_button = e.button()
        self._last = None
        cell = self.cell_at(e.position().x(), e.position().y())
        if cell:
            self._stroke(cell)

    def mouseMoveEvent(self, e) -> None:
        if self._drag_button == Qt.NoButton:
            return
        cell = self.cell_at(e.position().x(), e.position().y())
        if cell:
            self._stroke(cell)

    def mouseReleaseEvent(self, _e) -> None:
        self._drag_button = Qt.NoButton
        self._last = None

    def clear(self) -> None:
        self.get_ch().pixels.clear()
        self.update()
        self.on_change()

    # -- drawing ----------------------------------------------------------
    def paintEvent(self, _event) -> None:
        ch = self.get_ch()
        n, cell, ox, oy = self._geometry()
        half = n // 2
        p = QPainter(self)
        for iy in range(n):
            for ix in range(n):
                shade = 43 if (ix + iy) % 2 == 0 else 54
                p.fillRect(ox + ix * cell, oy + iy * cell, cell, cell, QColor(shade, shade, shade))
        for key, color in ch.pixels.items():
            dx, dy = (int(v) for v in key.split(","))
            if abs(dx) > half or abs(dy) > half:
                continue
            p.fillRect(ox + (dx + half) * cell, oy + (dy + half) * cell, cell, cell, QColor(color))
        if cell >= 8:
            p.setPen(QPen(QColor(255, 255, 255, 18), 1))
            for i in range(n + 1):
                p.drawLine(ox + i * cell, oy, ox + i * cell, oy + n * cell)
                p.drawLine(ox, oy + i * cell, ox + n * cell, oy + i * cell)
        p.setPen(QPen(QColor(255, 199, 26, 242), 2))  # the aiming cell
        p.drawRect(QRect(ox + half * cell + 1, oy + half * cell + 1, cell - 3, cell - 3))
        p.end()
