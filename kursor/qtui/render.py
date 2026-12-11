"""QPainter crosshair drawing (Windows/macOS backend). Same geometry as the
cairo renderer: both read the shape lists from `kursor.geometry`."""

from __future__ import annotations

import math
import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from ..config import Crosshair
from ..geometry import extent as _extent, pixel_cells, shape_list

_MAX_IMAGE_DIM = 2048
_image_cache: dict[str, tuple[float, "QImage | None"]] = {}


def load_image(path: str) -> "QImage | None":
    """Load an image (cached by mtime). Returns None on any failure."""
    if not path:
        return None
    try:
        mtime = os.stat(path).st_mtime
    except OSError:
        return None
    cached = _image_cache.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    img: QImage | None = QImage(path)
    if img.isNull() or max(img.width(), img.height()) > _MAX_IMAGE_DIM:
        img = None
    else:
        img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    _image_cache[path] = (mtime, img)
    return img


def _image_dims(path: str):
    img = load_image(path)
    return (img.width(), img.height()) if img is not None else None


def extent(ch: Crosshair) -> int:
    return _extent(ch, _image_dims)


def _paint_shapes(p: QPainter, shapes: list[tuple], color: QColor, grow: float) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    for shape in shapes:
        kind = shape[0]
        if kind == "rect":
            _, x, y, w, h = shape
            p.setRenderHint(QPainter.Antialiasing, False)
            p.drawRect(QRectF(x - grow, y - grow, w + 2 * grow, h + 2 * grow))
        elif kind == "disc":
            _, x, y, r = shape
            p.setRenderHint(QPainter.Antialiasing, True)
            p.drawEllipse(QPointF(x, y), r + grow, r + grow)
        else:  # ring
            _, x, y, r, t = shape
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(color, t + 2 * grow))
            p.drawEllipse(QPointF(x, y), r, r)
            p.setPen(Qt.NoPen)
            p.setBrush(color)


def _draw_layer(p: QPainter, ch: Crosshair, cx: float, cy: float) -> None:
    img = load_image(ch.image_path) if ch.mode == "image" and ch.image_path else None
    if ch.mode == "pixels":
        p.save()
        p.setRenderHint(QPainter.Antialiasing, False)
        p.translate(cx, cy)
        p.scale(ch.image_scale, ch.image_scale)
        for color, cells in pixel_cells(ch).items():
            qc = QColor(color)
            for dx, dy in cells:
                p.fillRect(QRectF(dx, dy, 1, 1), qc)
        p.restore()
    elif img is not None:
        sc = ch.image_scale
        crisp = sc >= 1 and float(sc).is_integer()
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform, not crisp)
        x0 = round(cx - img.width() * sc / 2)
        y0 = round(cy - img.height() * sc / 2)
        p.drawImage(QRectF(x0, y0, img.width() * sc, img.height() * sc), img)
        p.restore()
    else:
        shapes = shape_list(ch, cx, cy)
        p.save()
        if ch.outline and ch.outline_thickness > 0:
            _paint_shapes(p, shapes, QColor(ch.outline_color), ch.outline_thickness)
        _paint_shapes(p, shapes, QColor(ch.color), 0)
        p.restore()


def draw(p: QPainter, ch: Crosshair, cx: float, cy: float) -> None:
    """Draw the crosshair centred at (cx, cy). It is composed on its own
    layer first so opacity applies to the whole group (no double blending)."""
    e = extent(ch)
    layer = QImage(2 * e, 2 * e, QImage.Format_ARGB32_Premultiplied)
    layer.fill(Qt.transparent)
    lp = QPainter(layer)
    _draw_layer(lp, ch, e, e)
    lp.end()
    p.save()
    p.setOpacity(ch.opacity)
    p.setRenderHint(QPainter.SmoothPixmapTransform, False)  # keep hard pixel edges
    p.drawImage(round(cx - e), round(cy - e), layer)
    p.restore()


def render_image(ch: Crosshair) -> QImage:
    """The crosshair alone on a (2*extent)^2 image, centre at extent."""
    e = extent(ch)
    img = QImage(2 * e, 2 * e, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    draw(p, ch, e, e)
    p.end()
    return img


def rasterize(ch: Crosshair, source: str = "shapes") -> tuple[int, dict[str, str]]:
    """Turn the shapes (or the image) of `ch` into editable pixel-art cells.
    Returns (pixel_size, pixels)."""
    src = ch.copy()
    src.mode = source
    src.opacity = 1.0
    img = render_image(src)
    e = img.width() // 2
    size = min(65, 2 * e + 1)
    half = size // 2
    pixels: dict[str, str] = {}
    for y in range(img.height()):
        for x in range(img.width()):
            if abs(x - e) > half or abs(y - e) > half:
                continue
            c = img.pixelColor(x, y)
            if c.alpha() < 128:
                continue
            pixels[f"{x - e},{y - e}"] = "#%02x%02x%02x" % (c.red(), c.green(), c.blue())
    return size, pixels


def draw_fitted(p: QPainter, ch: Crosshair, w: int, h: int, margin: int, max_zoom: int) -> float:
    """Draw the crosshair centred and as large as fits. Returns the zoom."""
    avail = min(w, h) - margin
    size = 2 * extent(ch)
    zoom = avail / size if size > avail else max(1, min(max_zoom, int(avail // size)))
    p.save()
    p.translate(w // 2, h // 2)
    p.scale(zoom, zoom)
    draw(p, ch, 0, 0)
    p.restore()
    return zoom


def paint_checker(p: QPainter, w: int, h: int, tile: int = 12) -> None:
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            shade = 56 if (x // tile + y // tile) % 2 == 0 else 77
            p.fillRect(x, y, tile, tile, QColor(shade, shade, shade))


def save_png(ch: Crosshair, path: str, zoom: int = 4) -> bool:
    """Export the crosshair as a transparent PNG, `zoom` times its real size
    (capped so the picture stays at most 2048 px wide)."""
    e = extent(ch)
    zoom = max(1, min(int(zoom), 2048 // max(1, 2 * e)))
    img = QImage(2 * e * zoom, 2 * e * zoom, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.scale(zoom, zoom)
    draw(p, ch, e, e)
    p.end()
    return img.save(path, "PNG")
