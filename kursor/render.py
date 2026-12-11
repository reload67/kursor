"""Pure-cairo crosshair drawing. No GTK, so it is testable headless."""

from __future__ import annotations

import math
import os
import sys

import cairo

from .config import Crosshair
from .geometry import extent as _extent, parse_color, pixel_cells, shape_list

_MAX_IMAGE_DIM = 2048
_image_cache: dict[str, tuple[float, "cairo.ImageSurface | None"]] = {}


# -- image loading ---------------------------------------------------------
def load_image(path: str) -> "cairo.ImageSurface | None":
    """Load an image as a cairo surface (cached by mtime). PNG goes through
    cairo directly; other formats need GdkPixbuf. Returns None on any failure."""
    if not path:
        return None
    try:
        mtime = os.stat(path).st_mtime
    except OSError:
        return None
    cached = _image_cache.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    surface = None
    try:
        if path.lower().endswith(".png"):
            surface = cairo.ImageSurface.create_from_png(path)
        else:
            surface = _load_with_pixbuf(path)
    except Exception:
        surface = None
    if surface is not None and max(surface.get_width(), surface.get_height()) > _MAX_IMAGE_DIM:
        surface = None
    _image_cache[path] = (mtime, surface)
    return surface


def _load_with_pixbuf(path: str) -> "cairo.ImageSurface | None":
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    pb = GdkPixbuf.Pixbuf.new_from_file(path)
    w, h, n, rs = pb.get_width(), pb.get_height(), pb.get_n_channels(), pb.get_rowstride()
    if max(w, h) > _MAX_IMAGE_DIM:
        return None
    px = pb.get_pixels()
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    stride = surf.get_stride()
    surf.flush()
    buf = surf.get_data()
    little = sys.byteorder == "little"
    for y in range(h):
        for x in range(w):
            i = y * rs + x * n
            r, g, b = px[i], px[i + 1], px[i + 2]
            a = px[i + 3] if n == 4 else 255
            r, g, b = r * a // 255, g * a // 255, b * a // 255
            j = y * stride + x * 4
            buf[j:j + 4] = bytes((b, g, r, a) if little else (a, r, g, b))
    surf.mark_dirty()
    return surf


# -- geometry --------------------------------------------------------------
def _active_image(ch: Crosshair):
    if ch.mode == "image" and ch.image_path:
        return load_image(ch.image_path)
    return None


def _image_dims(path: str):
    img = load_image(path)
    return (img.get_width(), img.get_height()) if img is not None else None


def extent(ch: Crosshair) -> int:
    return _extent(ch, _image_dims)


def _paint_shapes(ctx: cairo.Context, shapes: list[tuple], grow: float) -> None:
    for shape in shapes:
        kind = shape[0]
        if kind == "rect":
            _, x, y, w, h = shape
            ctx.rectangle(x - grow, y - grow, w + 2 * grow, h + 2 * grow)
            ctx.fill()
        elif kind == "disc":
            _, x, y, r = shape
            ctx.arc(x, y, r + grow, 0, 2 * math.pi)
            ctx.fill()
        else:  # ring
            _, x, y, r, t = shape
            ctx.set_line_width(t + 2 * grow)
            ctx.arc(x, y, r, 0, 2 * math.pi)
            ctx.stroke()


def _draw_pixels(ctx: cairo.Context, ch: Crosshair, cx: float, cy: float) -> None:
    ctx.translate(cx, cy)
    ctx.scale(ch.image_scale, ch.image_scale)
    for color, cells in pixel_cells(ch).items():
        ctx.set_source_rgb(*parse_color(color))
        for dx, dy in cells:
            ctx.rectangle(dx, dy, 1, 1)
        ctx.fill()


def rasterize(ch: Crosshair, source: str = "shapes") -> tuple[int, dict[str, str]]:
    """Turn the shapes (or the image) of `ch` into pixel-art cells so they can
    be edited by hand. Returns (pixel_size, pixels)."""
    src = ch.copy()
    src.mode = source
    src.opacity = 1.0
    surf = render_surface(src)
    e = surf.get_width() // 2
    size = min(65, 2 * e + 1)
    half = size // 2
    w, stride, data = surf.get_width(), surf.get_stride(), surf.get_data()
    little = sys.byteorder == "little"
    pixels: dict[str, str] = {}
    for y in range(surf.get_height()):
        for x in range(w):
            i = y * stride + x * 4
            b, g, r, a = data[i:i + 4] if little else data[i:i + 4][::-1]
            if a < 128 or abs(x - e) > half or abs(y - e) > half:
                continue
            r, g, b = (min(255, v * 255 // a) for v in (r, g, b))
            pixels[f"{x - e},{y - e}"] = "#%02x%02x%02x" % (r, g, b)
    return size, pixels


def draw(ctx: cairo.Context, ch: Crosshair, cx: float, cy: float) -> None:
    """Draw the crosshair centred at (cx, cy). Opacity applies to the whole
    group, so outline and fill do not double-blend."""
    ctx.save()
    ctx.push_group()
    img = _active_image(ch)
    if ch.mode == "pixels":
        _draw_pixels(ctx, ch, cx, cy)
    elif img is not None:
        sc = ch.image_scale
        # Snap the top-left corner to a whole pixel so the image stays sharp.
        ctx.translate(round(cx - img.get_width() * sc / 2),
                      round(cy - img.get_height() * sc / 2))
        ctx.scale(sc, sc)
        ctx.set_source_surface(img, 0, 0)
        # Whole-number upscales keep hard pixel edges; anything else is smoothed.
        crisp = sc >= 1 and float(sc).is_integer()
        ctx.get_source().set_filter(cairo.FILTER_NEAREST if crisp else cairo.FILTER_BEST)
        ctx.paint()
    else:
        shapes = shape_list(ch, cx, cy)
        if ch.outline and ch.outline_thickness > 0:
            ctx.set_source_rgb(*parse_color(ch.outline_color))
            _paint_shapes(ctx, shapes, ch.outline_thickness)
        ctx.set_source_rgb(*parse_color(ch.color))
        _paint_shapes(ctx, shapes, 0)
    ctx.pop_group_to_source()
    ctx.paint_with_alpha(ch.opacity)
    ctx.restore()


def render_surface(ch: Crosshair, background: tuple[float, float, float, float] | None = None
                   ) -> cairo.ImageSurface:
    """Render the crosshair alone on a (2*extent)^2 surface, centre at extent."""
    e = extent(ch)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 2 * e, 2 * e)
    ctx = cairo.Context(surf)
    if background:
        ctx.set_source_rgba(*background)
        ctx.paint()
    draw(ctx, ch, e, e)
    surf.flush()
    return surf


def save_png(ch: Crosshair, path: str, zoom: int = 4) -> None:
    """Export the crosshair as a transparent PNG, `zoom` times its real size
    (capped so the picture stays at most 2048 px wide)."""
    e = extent(ch)
    zoom = max(1, min(int(zoom), 2048 // max(1, 2 * e)))
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 2 * e * zoom, 2 * e * zoom)
    ctx = cairo.Context(surf)
    ctx.scale(zoom, zoom)
    draw(ctx, ch, e, e)
    surf.flush()
    surf.write_to_png(path)
