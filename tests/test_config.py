import os
os.environ["LC_ALL"] = "it_IT.UTF-8"  # tests assert the Italian texts
import json
import os
import tempfile
import unittest
from pathlib import Path

from kursor.config import BUILTIN_PRESETS, Crosshair, Store


class CrosshairFromDict(unittest.TestCase):
    def test_defaults_for_garbage(self):
        self.assertEqual(Crosshair.from_dict(None), Crosshair())
        self.assertEqual(Crosshair.from_dict("x"), Crosshair())
        self.assertEqual(Crosshair.from_dict([1, 2]), Crosshair())

    def test_unknown_keys_ignored(self):
        ch = Crosshair.from_dict({"arm_length": 12, "nope": 5})
        self.assertEqual(ch.arm_length, 12)
        self.assertFalse(hasattr(ch, "nope"))

    def test_numbers_clamped(self):
        ch = Crosshair.from_dict({"arm_length": 99999, "arm_thickness": -3,
                                  "opacity": 7, "offset_x": -99999})
        self.assertEqual(ch.arm_length, 300)
        self.assertEqual(ch.arm_thickness, 1)
        self.assertEqual(ch.opacity, 1.0)
        self.assertEqual(ch.offset_x, -2000)

    def test_wrong_types_keep_default(self):
        ch = Crosshair.from_dict({"arm_length": "abc", "arms": "yes", "color": "red",
                                  "opacity": float("nan"), "dot": 1})
        d = Crosshair()
        self.assertEqual(ch.arm_length, d.arm_length)
        self.assertEqual(ch.arms, d.arms)
        self.assertEqual(ch.color, d.color)
        self.assertEqual(ch.opacity, d.opacity)
        self.assertEqual(ch.dot, d.dot)  # int is not a bool

    def test_numeric_string_and_float_to_int(self):
        ch = Crosshair.from_dict({"arm_length": "9", "arm_gap": 3.6})
        self.assertEqual((ch.arm_length, ch.arm_gap), (9, 4))

    def test_color_normalised(self):
        self.assertEqual(Crosshair.from_dict({"color": "#AABBCC"}).color, "#aabbcc")

    def test_roundtrip(self):
        ch = Crosshair(color="#123456", arm_length=20, circle=True, offset_y=-7)
        self.assertEqual(Crosshair.from_dict(ch.to_dict()), ch)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "sub" / "config.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_run_seeds_presets(self):
        s = Store.load(self.path)
        self.assertEqual(s.names(), list(BUILTIN_PRESETS))
        self.assertEqual(s.active, s.names()[0])

    def test_save_load_roundtrip(self):
        s = Store.load(self.path)
        s.current().color = "#ff0000"
        s.visible = False
        s.set_active("Cerchio")
        s.save()
        s2 = Store.load(self.path)
        self.assertEqual(s2.active, "Cerchio")
        self.assertFalse(s2.visible)
        self.assertEqual(s2.profiles["Classico verde"].color, "#ff0000")

    def test_corrupt_file_is_kept_and_replaced(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{not json")
        s = Store.load(self.path)
        self.assertEqual(s.names(), list(BUILTIN_PRESETS))
        self.assertTrue(self.path.with_suffix(".json.bad").exists())

    def test_unknown_active_falls_back(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"active": "ghost", "profiles": {"A": {}}}))
        s = Store.load(self.path)
        self.assertEqual(s.active, "A")

    def test_add_unique_names_and_cycle(self):
        s = Store.load(self.path)
        n1 = s.add("Mio", Crosshair())
        n2 = s.add("Mio", Crosshair())
        self.assertEqual((n1, n2), ("Mio", "Mio 2"))
        names = s.names()
        s.active = names[-1]
        self.assertEqual(s.cycle(1), names[0])
        self.assertEqual(s.cycle(-1), names[-1])

    def test_add_copies(self):
        s = Store.load(self.path)
        ch = Crosshair()
        s.add("X", ch)
        ch.color = "#010101"
        self.assertNotEqual(s.profiles["X"].color, "#010101")

    def test_delete_moves_active_and_reseeds_when_empty(self):
        s = Store.load(self.path)
        first = s.names()[0]
        s.delete(first)
        self.assertNotIn(first, s.profiles)
        self.assertIn(s.active, s.profiles)
        for n in s.names():
            s.delete(n)
        self.assertTrue(s.profiles)  # never empty
        self.assertIn(s.active, s.profiles)

    def test_save_leaves_no_temp_files(self):
        s = Store.load(self.path)
        s.save()
        self.assertEqual(os.listdir(self.path.parent), ["config.json"])


if __name__ == "__main__":
    unittest.main()
