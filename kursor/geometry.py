"""Toolkit-neutral crosshair geometry: which shapes/cells to draw and how big
the whole thing is. Cairo (GTK) and QPainter (Qt) both render from this."""

from __future__ import annotations

import math
from typing import Callable

from .config import Crosshair

ImageDims = Callable[[str], "tuple[int, int] | None"]


def parse_color(value: str) -> tuple[float, float, float]:
    return (int(value[1:3], 16) / 255, int(value[3:5], 16) / 255, int(value[5:7], 16) / 255)


def shape_list(ch: Crosshair, cx: float, cy: float) -> list[tuple]:
    """("rect", x, y, w, h) | ("disc", x, y, r) | ("ring", x, y, r, thickness)."""
    shapes: list[tuple] = []
    if ch.arms and ch.arm_length > 0:
        t, g, length = ch.arm_thickness, ch.arm_gap, ch.arm_length
        h = t // 2
        if ch.arm_right:
            shapes.append(("rect", cx + g, cy - h, length, t))
        if ch.arm_left:
            shapes.append(("rect", cx - g - length, cy - h, length, t))
        if ch.arm_top:
            shapes.append(("rect", cx - h, cy - g - length, t, length))
        if ch.arm_bottom:
            shapes.append(("rect", cx - h, cy + g, t, length))
    if ch.dot:
        s = ch.dot_size
        if ch.dot_round:
            shapes.append(("disc", cx, cy, s / 2))
        else:
            shapes.append(("rect", cx - s // 2, cy - s // 2, s, s))
    if ch.circle:
        shapes.append(("ring", cx, cy, ch.circle_radius, ch.circle_thickness))
    return shapes


def pixel_cells(ch: Crosshair) -> dict[str, list[tuple[int, int]]]:
    """Pixel-art cells that fall inside the canvas, grouped by colour."""
    half = ch.pixel_size // 2
    by_color: dict[str, list[tuple[int, int]]] = {}
    for key, color in ch.pixels.items():
        dx, dy = (int(v) for v in key.split(","))
        if abs(dx) <= half and abs(dy) <= half:
            by_color.setdefault(color, []).append((dx, dy))
    return by_color


def extent(ch: Crosshair, image_dims: ImageDims | None = None) -> int:
    """Half-size in pixels of the square that contains the whole crosshair.
    `image_dims(path)` returns (w, h) of the custom image or None."""
    if ch.mode == "pixels":
        return max(4, int(math.ceil(ch.pixel_size * ch.image_scale / 2)) + 2)
    if ch.mode == "image" and ch.image_path and image_dims is not None:
        dims = image_dims(ch.image_path)
        if dims is not None:
            return int(math.ceil(max(dims) * ch.image_scale / 2)) + 2
    e = 1.0
    if ch.arms:
        e = max(e, ch.arm_gap + ch.arm_length, ch.arm_thickness)
    if ch.dot:
        e = max(e, ch.dot_size / 2)
    if ch.circle:
        e = max(e, ch.circle_radius + ch.circle_thickness / 2)
    if ch.outline:
        e += ch.outline_thickness
    return max(4, int(math.ceil(e)) + 2)
