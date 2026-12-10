import os
import tempfile
import unittest

import cairo

from kursor.config import Crosshair
from kursor.render import extent, load_image, render_surface


def pixel(surf, x, y):
    """(r, g, b, a) un-premultiplied, 0-255."""
    surf.flush()
    stride = surf.get_stride()
    b, g, r, a = surf.get_data()[y * stride + x * 4: y * stride + x * 4 + 4]
    if a:
        r, g, b = (min(255, v * 255 // a) for v in (r, g, b))
    return r, g, b, a


def alpha_bbox(surf):
    surf.flush()
    w, h, stride, data = surf.get_width(), surf.get_height(), surf.get_stride(), surf.get_data()
    xs, ys = [], []
    for y in range(h):
        for x in range(w):
            if data[y * stride + x * 4 + 3]:
                xs.append(x)
                ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


class RenderTests(unittest.TestCase):
    def test_plain_cross_geometry(self):
        ch = Crosshair(color="#ff0000", outline=False, arm_length=8, arm_gap=4,
                       arm_thickness=2)
        s = render_surface(ch)
        e = s.get_width() // 2
        self.assertEqual(pixel(s, e, e)[3], 0)                 # centre empty (gap)
        self.assertEqual(pixel(s, e + 4, e), (255, 0, 0, 255))   # first px of right arm
        self.assertEqual(pixel(s, e + 11, e), (255, 0, 0, 255))  # last px of right arm
        self.assertEqual(pixel(s, e + 12, e)[3], 0)
        self.assertEqual(pixel(s, e - 5, e - 1)[3], 255)       # left arm, 2px thick
        self.assertEqual(pixel(s, e - 5, e + 1)[3], 0)
        self.assertEqual(pixel(s, e, e - 5)[3], 255)           # top arm
        self.assertEqual(pixel(s, e, e + 5)[3], 255)           # bottom arm

    def test_symmetric_for_even_thickness(self):
        s = render_surface(Crosshair(outline=False, arm_thickness=2))
        x0, y0, x1, y1 = alpha_bbox(s)
        e = s.get_width()
        self.assertEqual((x0, y0), (e - 1 - x1, e - 1 - y1))

    def test_arm_toggles_make_a_T(self):
        s = render_surface(Crosshair(outline=False, arm_top=False))
        e = s.get_width() // 2
        self.assertEqual(pixel(s, e, e - 6)[3], 0)
        self.assertEqual(pixel(s, e, e + 6)[3], 255)

    def test_outline_surrounds_fill(self):
        ch = Crosshair(color="#00ff00", outline=True, outline_color="#000000",
                       outline_thickness=1, arm_thickness=2)
        s = render_surface(ch)
        e = s.get_width() // 2
        self.assertEqual(pixel(s, e + 6, e), (0, 255, 0, 255))   # fill
        self.assertEqual(pixel(s, e + 6, e - 2), (0, 0, 0, 255))  # outline above
        self.assertEqual(pixel(s, e + 6, e + 1), (0, 0, 0, 255))   # outline below
        self.assertEqual(pixel(s, e + 6, e + 2)[3], 0)
        self.assertEqual(pixel(s, e + 6, e - 3)[3], 0)

    def test_opacity_applies_once(self):
        ch = Crosshair(color="#ffffff", outline=True, outline_color="#000000", opacity=0.5)
        s = render_surface(ch)
        e = s.get_width() // 2
        a = pixel(s, e + 6, e)[3]
        self.assertTrue(126 <= a <= 129, a)  # not 25% from double blending

    def test_dot_and_ring(self):
        ch = Crosshair(arms=False, dot=True, dot_size=4, circle=True, circle_radius=10,
                       circle_thickness=2, outline=False)
        s = render_surface(ch)
        e = s.get_width() // 2
        self.assertEqual(pixel(s, e, e)[3], 255)
        self.assertGreater(pixel(s, e + 10, e)[3], 200)  # ring is anti-aliased
        self.assertEqual(pixel(s, e + 6, e)[3], 0)

    def test_extent_contains_everything(self):
        cases = [Crosshair(), Crosshair(arm_length=300, arm_gap=200),
                 Crosshair(arms=False, circle=True, circle_radius=300, circle_thickness=40),
                 Crosshair(arms=False, dot=True, dot_size=80, outline_thickness=10),
                 Crosshair(outline_thickness=10, arm_length=20, arm_thickness=40)]
        for ch in cases:
            s = render_surface(ch)
            x0, y0, x1, y1 = alpha_bbox(s)
            n = s.get_width() - 1
            self.assertGreater(x0, 0, ch)
            self.assertGreater(y0, 0, ch)
            self.assertLess(x1, n, ch)
            self.assertLess(y1, n, ch)

    def test_nothing_visible_does_not_crash(self):
        s = render_surface(Crosshair(arms=False, dot=False, circle=False))
        self.assertIsNone(alpha_bbox(s))

    def test_image_mode(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.png")
            src = cairo.ImageSurface(cairo.FORMAT_ARGB32, 10, 10)
            c = cairo.Context(src)
            c.set_source_rgb(0, 0, 1)
            c.paint()
            src.write_to_png(path)
            ch = Crosshair(mode="image", image_path=path, image_scale=2.0, opacity=1.0)
            self.assertEqual(extent(ch), 10 + 2)  # 10*2/2 + 2
            s = render_surface(ch)
            e = s.get_width() // 2
            self.assertEqual(pixel(s, e, e), (0, 0, 255, 255))
            x0, y0, x1, y1 = alpha_bbox(s)
            self.assertEqual((x1 - x0 + 1, y1 - y0 + 1), (20, 20))

    def test_missing_or_bad_image_falls_back_to_shapes(self):
        with tempfile.TemporaryDirectory() as d:
            bad = os.path.join(d, "bad.png")
            with open(bad, "wb") as fh:
                fh.write(b"not a png")
            for path in ("/nonexistent/x.png", bad):
                ch = Crosshair(mode="image", image_path=path, outline=False)
                self.assertIsNone(load_image(path))
                s = render_surface(ch)
                e = s.get_width() // 2
                self.assertEqual(pixel(s, e + 6, e)[3], 255)

    def test_non_png_image_via_pixbuf(self):
        try:
            import gi
            gi.require_version("GdkPixbuf", "2.0")
            from gi.repository import GdkPixbuf
        except (ImportError, ValueError):
            self.skipTest("GdkPixbuf not available")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.jpg")
            pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 6, 6)
            pb.fill(0xFF0000FF)  # opaque red
            pb.savev(path, "jpeg", ["quality"], ["100"])
            surf = load_image(path)
            self.assertIsNotNone(surf)
            self.assertEqual((surf.get_width(), surf.get_height()), (6, 6))
            r, g, b, a = pixel(surf, 3, 3)
            self.assertEqual(a, 255)
            self.assertGreater(r, 200)
            self.assertLess(g + b, 80)


if __name__ == "__main__":
    unittest.main()
