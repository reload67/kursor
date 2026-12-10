"""Grid widget to paint a crosshair pixel by pixel."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from ..render import parse_color  # noqa: E402


class PixelEditor(Gtk.DrawingArea):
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
        self._drag_button = 0
        self._last: tuple[int, int] | None = None
        self.set_size_request(300, 300)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.BUTTON_MOTION_MASK)
        self.connect("draw", self._on_draw)
        self.connect("button-press-event", self._on_press)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("button-release-event", self._on_release)

    # -- geometry -------------------------------------------------------
    def _geometry(self) -> tuple[int, int, int, int]:
        n = self.get_ch().pixel_size
        w, h = self.get_allocated_width(), self.get_allocated_height()
        cell = max(2, min(w, h) // n)
        return n, cell, (w - cell * n) // 2, (h - cell * n) // 2

    def cell_at(self, x: float, y: float) -> tuple[int, int] | None:
        n, cell, ox, oy = self._geometry()
        ix, iy = int((x - ox) // cell), int((y - oy) // cell)
        if 0 <= ix < n and 0 <= iy < n and x >= ox and y >= oy:
            return ix - n // 2, iy - n // 2
        return None

    # -- painting ---------------------------------------------------------
    def paint(self, dx: int, dy: int, erase: bool) -> bool:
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
            self.queue_draw()
            self.on_change()
        return changed

    def _stroke(self, to: tuple[int, int]) -> None:
        erase = self.erase or self._drag_button == 3
        start = self._last or to
        steps = max(abs(to[0] - start[0]), abs(to[1] - start[1]), 1)
        for i in range(1, steps + 1):  # fill the gaps of fast mouse moves
            self.paint(round(start[0] + (to[0] - start[0]) * i / steps),
                       round(start[1] + (to[1] - start[1]) * i / steps), erase)
        self._last = to

    def _on_press(self, _w, event) -> bool:
        if event.button not in (1, 3):
            return False
        self._drag_button = event.button
        self._last = None
        cell = self.cell_at(event.x, event.y)
        if cell:
            self._stroke(cell)
        return True

    def _on_motion(self, _w, event) -> bool:
        cell = self.cell_at(event.x, event.y)
        if cell and self._drag_button:
            self._stroke(cell)
        return True

    def _on_release(self, _w, _event) -> bool:
        self._drag_button = 0
        self._last = None
        return True

    def clear(self) -> None:
        self.get_ch().pixels.clear()
        self.queue_draw()
        self.on_change()

    # -- drawing ----------------------------------------------------------
    def _on_draw(self, widget, ctx) -> bool:
        ch = self.get_ch()
        n, cell, ox, oy = self._geometry()
        half = n // 2
        for iy in range(n):
            for ix in range(n):
                shade = 0.17 if (ix + iy) % 2 == 0 else 0.21
                ctx.set_source_rgb(shade, shade, shade)
                ctx.rectangle(ox + ix * cell, oy + iy * cell, cell, cell)
                ctx.fill()
        for key, color in ch.pixels.items():
            dx, dy = (int(v) for v in key.split(","))
            if abs(dx) > half or abs(dy) > half:
                continue
            ctx.set_source_rgb(*parse_color(color))
            ctx.rectangle(ox + (dx + half) * cell, oy + (dy + half) * cell, cell, cell)
            ctx.fill()
        if cell >= 8:
            ctx.set_source_rgba(1, 1, 1, 0.07)
            ctx.set_line_width(1)
            for i in range(n + 1):
                ctx.move_to(ox + i * cell + 0.5, oy)
                ctx.line_to(ox + i * cell + 0.5, oy + n * cell)
                ctx.move_to(ox, oy + i * cell + 0.5)
                ctx.line_to(ox + n * cell, oy + i * cell + 0.5)
            ctx.stroke()
        ctx.set_source_rgba(1, 0.78, 0.1, 0.95)  # the aiming cell
        ctx.set_line_width(2)
        ctx.rectangle(ox + half * cell + 1, oy + half * cell + 1, cell - 2, cell - 2)
        ctx.stroke()
        return False
