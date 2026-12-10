import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kursor import config, geometry
from kursor.config import Crosshair


class ConfigPaths(unittest.TestCase):
    def test_legacy_config_is_copied_once(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}), \
                mock.patch.object(config.sys, "platform", "linux"):
            legacy = Path(tmp) / "chaos-crosshair" / "config.json"
            legacy.parent.mkdir()
            legacy.write_text('{"active": "X"}')
            new = config.config_path()
            self.assertEqual(new, Path(tmp) / "kursor" / "config.json")
            self.assertEqual(new.read_text(), '{"active": "X"}')
            new.write_text("changed")           # a later run must not overwrite it
            legacy.write_text("other")
            self.assertEqual(config.config_path().read_text(), "changed")

    def test_no_legacy_no_file(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}), \
                mock.patch.object(config.sys, "platform", "linux"):
            self.assertFalse(config.config_path().exists())

    def test_base_dir_per_os(self):
        home = Path("/h")
        with mock.patch.object(Path, "home", return_value=home):
            with mock.patch.object(config.sys, "platform", "darwin"):
                self.assertEqual(config._base_dir(), home / "Library" / "Application Support")
            with mock.patch.object(config.sys, "platform", "win32"), \
                    mock.patch.dict(os.environ, {"APPDATA": "C:\\Roam"}):
                self.assertEqual(config._base_dir(), Path("C:\\Roam"))


class Geometry(unittest.TestCase):
    def test_default_shapes(self):
        shapes = geometry.shape_list(Crosshair(), 100, 100)
        self.assertEqual(len(shapes), 4)
        self.assertTrue(all(s[0] == "rect" for s in shapes))

    def test_dot_and_ring(self):
        ch = Crosshair(arms=False, dot=True, dot_round=True, circle=True)
        kinds = [s[0] for s in geometry.shape_list(ch, 0, 0)]
        self.assertEqual(kinds, ["disc", "ring"])

    def test_extent_covers_everything_and_is_stable(self):
        ch = Crosshair(arm_gap=10, arm_length=30, outline=True, outline_thickness=2)
        self.assertGreaterEqual(geometry.extent(ch), 10 + 30 + 2)
        self.assertGreaterEqual(geometry.extent(Crosshair(arms=False)), 4)

    def test_extent_pixels_and_image(self):
        ch = Crosshair(mode="pixels", pixel_size=21, image_scale=2)
        self.assertEqual(geometry.extent(ch), 21 + 2)
        img = Crosshair(mode="image", image_path="x.png", image_scale=1)
        self.assertEqual(geometry.extent(img, lambda p: (40, 20)), 20 + 2)
        self.assertGreaterEqual(geometry.extent(img, lambda p: None), 4)  # unreadable image

    def test_pixel_cells_group_and_clip(self):
        ch = Crosshair(mode="pixels", pixel_size=5,
                       pixels={"0,0": "#ff0000", "2,-2": "#ff0000", "3,0": "#00ff00"})
        cells = geometry.pixel_cells(ch)
        self.assertEqual(sorted(cells["#ff0000"]), [(0, 0), (2, -2)])
        self.assertNotIn("#00ff00", cells)  # outside the 5x5 canvas

    def test_parse_color(self):
        self.assertEqual(geometry.parse_color("#ff8000"), (1.0, 128 / 255, 0.0))


if __name__ == "__main__":
    unittest.main()
