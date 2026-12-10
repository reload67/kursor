import os
os.environ["LC_ALL"] = "it_IT.UTF-8"  # tests assert the Italian texts
import json
import tempfile
import unittest
from pathlib import Path

from kursor.config import BUILTIN_PRESETS, Crosshair, Store
from kursor.render import extent, rasterize, render_surface
from test_render import alpha_bbox, pixel


class PixelConfig(unittest.TestCase):
    def test_pixels_validated(self):
        ch = Crosshair.from_dict({"mode": "pixels", "pixels": {
            "0,0": "#FF0000", "-3,2": "#00ff00", "40,0": "#ffffff",  # out of range
            "a,b": "#ffffff", "1,1": "red", 5: "#ffffff"}})
        self.assertEqual(ch.pixels, {"0,0": "#ff0000", "-3,2": "#00ff00"})
        self.assertEqual(ch.mode, "pixels")

    def test_bad_mode_and_non_dict_pixels(self):
        ch = Crosshair.from_dict({"mode": "banana", "pixels": [1, 2]})
        self.assertEqual((ch.mode, ch.pixels), ("shapes", {}))

    def test_pixel_size_forced_odd_and_clamped(self):
        self.assertEqual(Crosshair.from_dict({"pixel_size": 20}).pixel_size, 21)
        self.assertEqual(Crosshair.from_dict({"pixel_size": 1}).pixel_size, 3)
        self.assertEqual(Crosshair.from_dict({"pixel_size": 999}).pixel_size, 65)

    def test_legacy_use_image_migrates(self):
        self.assertEqual(Crosshair.from_dict({"use_image": True}).mode, "image")
        self.assertEqual(Crosshair.from_dict({"use_image": False}).mode, "shapes")
        # an explicit mode wins over the legacy flag
        self.assertEqual(Crosshair.from_dict({"use_image": True, "mode": "pixels"}).mode, "pixels")

    def test_copy_does_not_share_pixels(self):
        a = Crosshair(pixels={"0,0": "#ffffff"})
        b = a.copy()
        b.pixels["1,1"] = "#000000"
        self.assertNotIn("1,1", a.pixels)

    def test_roundtrip_through_json(self):
        ch = Crosshair(mode="pixels", pixels={"-1,0": "#123456"})
        again = Crosshair.from_dict(json.loads(json.dumps(ch.to_dict())))
        self.assertEqual(again, ch)

    def test_builtin_pixel_presets_exist_and_valid(self):
        for name in ("Pixel rombo", "Pixel chevron"):
            ch = Crosshair.from_dict(BUILTIN_PRESETS[name])
            self.assertEqual(ch.mode, "pixels")
            self.assertGreater(len(ch.pixels), 5)


class StoreOps(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.load(Path(self.tmp.name) / "c.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_rename_keeps_order_and_active(self):
        names = self.store.names()
        self.store.set_active(names[2])
        final = self.store.rename(names[2], "Nuovo nome")
        self.assertEqual(final, "Nuovo nome")
        self.assertEqual(self.store.names()[2], "Nuovo nome")
        self.assertEqual(self.store.active, "Nuovo nome")
        self.assertEqual(len(self.store.names()), len(names))

    def test_rename_collision_and_noops(self):
        a, b = self.store.names()[:2]
        self.assertEqual(self.store.rename(a, b), f"{b} 2")
        self.assertEqual(self.store.rename("ghost", "x"), "ghost")
        self.assertEqual(self.store.rename(b, "  "), b)

    def test_add_missing_presets(self):
        self.store.delete("Pixel rombo")
        self.store.delete("Cerchio")
        self.assertEqual(self.store.add_missing_presets(), 2)
        self.assertEqual(self.store.add_missing_presets(), 0)
        self.assertIn("Pixel rombo", self.store.profiles)


class PixelRender(unittest.TestCase):
    def test_pixel_mode_geometry(self):
        ch = Crosshair(mode="pixels", pixel_size=9,
                       pixels={"0,0": "#ff0000", "-2,1": "#00ff00", "3,-3": "#0000ff"})
        s = render_surface(ch)
        e = s.get_width() // 2
        self.assertEqual(pixel(s, e, e), (255, 0, 0, 255))
        self.assertEqual(pixel(s, e - 2, e + 1), (0, 255, 0, 255))
        self.assertEqual(pixel(s, e + 3, e - 3), (0, 0, 255, 255))
        self.assertEqual(alpha_bbox(s) is not None, True)
        self.assertEqual(pixel(s, e + 1, e)[3], 0)

    def test_cells_outside_canvas_are_hidden(self):
        ch = Crosshair(mode="pixels", pixel_size=5, pixels={"0,0": "#ff0000", "4,0": "#ffffff"})
        s = render_surface(ch)
        e = s.get_width() // 2
        self.assertEqual(pixel(s, e + 4, e)[3] if e + 4 < s.get_width() else 0, 0)

    def test_scale_multiplies_cells(self):
        ch = Crosshair(mode="pixels", pixel_size=5, image_scale=3.0, pixels={"0,0": "#ffffff"})
        s = render_surface(ch)
        x0, y0, x1, y1 = alpha_bbox(s)
        self.assertEqual((x1 - x0 + 1, y1 - y0 + 1), (3, 3))
        self.assertEqual(extent(ch), 8 + 2)  # ceil(5*3/2)=8, +2

    def test_empty_canvas_is_fine(self):
        self.assertIsNone(alpha_bbox(render_surface(Crosshair(mode="pixels"))))

    def test_rasterize_reproduces_the_shapes(self):
        shapes = Crosshair(color="#ff8800", outline=True, arm_length=6, arm_gap=3,
                           arm_thickness=2, opacity=0.4)
        size, pixels = rasterize(shapes, "shapes")
        self.assertEqual(size % 2, 1)
        converted = Crosshair(mode="pixels", pixel_size=size, pixels=pixels)
        a, b = render_surface(shapes.copy()), render_surface(converted)
        e = min(a.get_width(), b.get_width()) // 2
        ca, cb = a.get_width() // 2, b.get_width() // 2
        for dy in range(-e + 1, e):
            for dx in range(-e + 1, e):
                pa = pixel(a, ca + dx, ca + dy)
                pb = pixel(b, cb + dx, cb + dy)
                # rasterize drops opacity (1.0) and anti-alias fringes
                self.assertEqual(pa[3] > 0, pb[3] > 0, (dx, dy))
                if pb[3]:
                    self.assertEqual(pb[:3], pixel(render_surface(Crosshair(**{**shapes.to_dict(), "opacity": 1.0})),
                                                   ca + dx, ca + dy)[:3])

    def test_rasterize_image_without_file_falls_back_to_shapes(self):
        size, pixels = rasterize(Crosshair(image_path="/nope.png"), "image")
        self.assertTrue(pixels)

    def test_rasterize_caps_size(self):
        size, pixels = rasterize(Crosshair(arm_length=300, arm_gap=200), "shapes")
        self.assertEqual(size, 65)
        self.assertTrue(all(abs(int(v)) <= 32 for k in pixels for v in k.split(",")))


if __name__ == "__main__":
    unittest.main()
