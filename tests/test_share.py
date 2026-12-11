import os
os.environ["LC_ALL"] = "it_IT.UTF-8"
"""Share codes, favourites, "aim" (hold to hide/swap) and position helpers."""
import base64
import json
import tempfile
import unittest
import zlib

from kursor import i18n
from kursor.appcore import CoreMixin
from kursor.config import Crosshair, Store, clean_aim
from kursor.hotkeys import Dispatcher
from kursor.share import PREFIX, ShareError, decode, encode


def _raw_code(payload: bytes) -> str:
    return PREFIX + base64.urlsafe_b64encode(zlib.compress(payload)).decode().rstrip("=")


class ShareCodes(unittest.TestCase):
    def test_round_trip_keeps_the_design_only(self):
        ch = Crosshair(color="#ff8800", arm_length=12, dot=True, hotkey="1", pad_button="lb",
                       favorite=True, offset_x=40, offset_y=-3, monitor="DP-1")
        name, back = decode(encode("Il mio  mirino", ch))
        self.assertEqual(name, "Il mio mirino")
        self.assertEqual((back.color, back.arm_length, back.dot), ("#ff8800", 12, True))
        self.assertEqual((back.hotkey, back.pad_button, back.favorite), ("", "", False))
        self.assertEqual((back.offset_x, back.offset_y, back.monitor), (0, 0, "auto"))

    def test_pixel_art_travels(self):
        ch = Crosshair(mode="pixels", pixel_size=9, pixels={"0,0": "#ff0000", "2,-1": "#00ff00"})
        _name, back = decode(encode("px", ch))
        self.assertEqual(back.mode, "pixels")
        self.assertEqual(back.pixels, {"0,0": "#ff0000", "2,-1": "#00ff00"})

    def test_code_is_one_line_and_tolerates_spaces(self):
        code = encode("a", Crosshair(color="#123456"))
        self.assertTrue(code.startswith(PREFIX))
        self.assertNotIn("\n", code)
        spaced = code[:15] + "\n  " + code[15:] + " "
        self.assertEqual(decode(spaced)[1].color, "#123456")
        self.assertEqual(decode("kursor-" + code[len(PREFIX):])[1].color, "#123456")

    def test_image_crosshairs_cannot_be_shared(self):
        with self.assertRaises(ShareError):
            encode("img", Crosshair(mode="image", image_path="/home/me/secret.png"))

    def test_bad_codes_are_refused(self):
        for bad in ("", "hello", PREFIX, PREFIX + "!!!!", PREFIX + "AAAA",
                    _raw_code(b"[1,2]"), _raw_code(b'{"c": 5}'), _raw_code(b"\xff\xfe")):
            with self.assertRaises(ShareError, msg=bad):
                decode(bad)

    def test_hostile_values_are_cleaned(self):
        payload = json.dumps({"n": "x‮\x00" + "y" * 500, "c": {
            "arm_length": 1e9, "color": "red; drop", "image_path": "/etc/passwd", "mode": "image",
            "hotkey": "ctrl+alt+delete", "pixels": {"999,0": "#ffffff", "1,1": "#ABCDEF"}}}).encode()
        name, ch = decode(_raw_code(payload))
        self.assertLessEqual(len(name), 60)
        self.assertNotIn("\x00", name)
        self.assertNotIn("‮", name)
        self.assertEqual(ch.arm_length, 300)
        self.assertEqual(ch.color, Crosshair().color)
        self.assertEqual((ch.image_path, ch.mode, ch.hotkey), ("", "shapes", ""))
        self.assertEqual(ch.pixels, {"1,1": "#abcdef"})

    def test_decompression_bomb_is_refused(self):
        bomb = b'{"n":"x","c":{"color":"' + b"a" * 5_000_000 + b'"}}'
        code = _raw_code(bomb)
        self.assertLess(len(code), 20000)   # tiny code, huge payload
        with self.assertRaises(ShareError):
            decode(code)

    def test_messages_are_translated(self):
        try:
            i18n.set_language("en")
            with self.assertRaises(ShareError) as ctx:
                decode("hello")
            self.assertIn("not a Kursor code", str(ctx.exception))
        finally:
            i18n.set_language("it")


class StoreExtras(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "c.json")

    def test_favourite_and_aim_persist(self):
        s = Store.load(self.path)
        names = s.names()
        s.profiles[names[1]].favorite = True
        s.aim = clean_aim({"mode": "swap", "profile": names[2], "mouse": False, "pad": "rt"})
        s.save()
        r = Store.load(self.path)
        self.assertTrue(r.profiles[names[1]].favorite)
        self.assertEqual(r.aim, {"mode": "swap", "profile": names[2], "mouse": False, "pad": "rt"})

    def test_aim_is_validated(self):
        self.assertEqual(clean_aim({"mode": "nuke", "mouse": "yes", "pad": "lb+a", "profile": 5}),
                         {"mode": "off", "profile": "", "mouse": True, "pad": ""})
        self.assertEqual(clean_aim(None)["pad"], "lt")

    def test_rename_and_delete_follow_the_aim_profile(self):
        s = Store.load(self.path)
        name = s.names()[2]
        s.aim["profile"] = name
        new = s.rename(name, "Cecchino")
        self.assertEqual(s.aim["profile"], new)
        s.delete(new)
        self.assertEqual(s.aim["profile"], "")

    def test_import_profile_and_apply_position(self):
        s = Store.load(self.path)
        first = s.active
        final = s.import_profile(s.names()[0], Crosshair(favorite=True), activate=False)
        self.assertNotEqual(final, first)          # never overwrites
        self.assertEqual(s.active, first)
        self.assertFalse(s.profiles[final].favorite)
        s.current().offset_x, s.current().monitor = 7, "HDMI-A-1"
        self.assertEqual(s.apply_position_to_all(), len(s.profiles))
        self.assertTrue(all(c.offset_x == 7 and c.monitor == "HDMI-A-1" for c in s.profiles.values()))


class ExampleNames(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("it")

    def test_example_crosshairs_follow_the_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = Store.load(os.path.join(tmp, "c.json"))
            st.set_language("it")
            st.add("Punto rosso (copia)", st.profiles["Punto rosso"])
            st.add("Mio mirino", st.current())
            st.profiles["Punto rosso"].hotkey = "l"
            st.aim["profile"] = "Punto rosso"
            st.set_active("Cerchio")
            st.set_language("en")
            self.assertEqual(st.names()[:2], ["Classic green", "Red dot"])
            self.assertIn("Red dot (copy)", st.profiles)
            self.assertIn("Mio mirino", st.profiles)          # typed by the user: kept
            self.assertEqual(st.profiles["Red dot"].hotkey, "l")
            self.assertEqual((st.active, st.aim["profile"]), ("Circle", "Red dot"))
            self.assertTrue(st.set_active("Croce + punto"))   # old name still works
            self.assertEqual(st.active, "Cross + dot")
            st.save()
            st.set_language("it")
            self.assertIn("Punto rosso (copia)", st.profiles)
            # a saved file in the other language is renamed when loaded
            again = Store.load(st.path)
            self.assertIn("Red dot", again.profiles)

    def test_never_overwrites_an_existing_crosshair(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = Store.load(os.path.join(tmp, "c.json"))
            st.set_language("it")
            st.add("Red dot", Crosshair(color="#00ff00"))   # same name as the translation
            st.set_language("en")
            self.assertIn("Punto rosso", st.profiles)        # left alone: no clash
            self.assertEqual(st.profiles["Red dot"].color, "#00ff00")
            self.assertEqual(len(st.profiles), 9)


class AimDispatcher(unittest.TestCase):
    def setUp(self):
        self.fired = []
        self.blocked = False
        self.d = Dispatcher(lambda a, b: self.fired.append((a, b)), lambda: self.blocked)

    def test_off_by_default(self):
        self.d.aim_event("mouse", True)
        self.d.pad_event("lt", True)
        self.assertEqual(self.fired, [])

    def test_mouse_and_pad_hold(self):
        self.d.set_aim(True, "lt", True)
        self.d.aim_event("mouse", True)
        self.d.pad_event("lt", True)       # already aiming: no second start
        self.d.aim_event("mouse", False)   # pad still held
        self.assertEqual(self.fired, [("aim", "1")])
        self.d.pad_event("lt", False)
        self.assertEqual(self.fired, [("aim", "1"), ("aim", "0")])

    def test_mouse_can_be_left_out(self):
        self.d.set_aim(False, "lt", True)
        self.d.aim_event("mouse", True)
        self.assertEqual(self.fired, [])

    def test_blocked_while_our_window_has_focus(self):
        self.d.set_aim(True, "", True)
        self.blocked = True
        self.d.aim_event("mouse", True)
        self.d.aim_event("mouse", False)
        self.assertEqual(self.fired, [])

    def test_keys_work_with_our_window_in_front_unless_typing(self):
        typing = [False]
        d = Dispatcher(lambda a, b: self.fired.append((a, b)), lambda: True, lambda: typing[0])
        d.set_bindings([("key", "l", "profile", "Red dot"), ("pad", "a", "next", "")], True)
        d.key_event("l", True)
        d.key_event("l", False)
        d.pad_event("a", True)
        d.pad_event("a", False)
        self.assertEqual(self.fired, [("profile", "Red dot"), ("next", "")])
        typing[0] = True   # typing a name, or recording a shortcut
        d.key_event("l", True)
        d.key_event("l", False)
        self.assertEqual(len(self.fired), 2)
        d.set_aim(True, "", True)
        typing[0] = False
        d.aim_event("mouse", True)  # aim still waits until our window is not in front
        self.assertEqual(len(self.fired), 2)

    def test_disabling_releases(self):
        self.d.set_aim(True, "", True)
        self.d.aim_event("mouse", True)
        self.d.set_aim(True, "", False)
        self.assertEqual(self.fired, [("aim", "1"), ("aim", "0")])

    def test_pad_capture_is_not_aim(self):
        self.d.set_aim(False, "lt", True)
        got = []
        self.d.capture("pad", got.append)
        self.d.pad_event("lt", True)
        self.d.pad_event("lt", False)
        self.assertEqual(got, ["lt"])
        self.assertEqual(self.fired, [])


class _Overlay:
    def __init__(self):
        self.shown = None

    def apply(self, ch, visible):
        self.shown = (ch, visible)


class _Hotkeys:
    def update(self, store):
        pass


class FakeApp(CoreMixin):
    backend_name = "fake"

    def __init__(self, path):
        self.store = Store.load(path)
        self.overlay, self.hotkeys, self.settings = _Overlay(), _Hotkeys(), None
        self.saves = 0

    def schedule_save(self):
        self.saves += 1


class CoreCommands(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = FakeApp(os.path.join(self.tmp.name, "c.json"))

    def test_share_and_import_over_the_socket(self):
        app = self.app
        app.current().color = "#abcdef"
        code = app.handle("share")
        self.assertTrue(code.startswith(PREFIX))
        before = len(app.store.profiles)
        self.assertTrue(app.handle("import " + code).startswith("Importato"))
        self.assertEqual(len(app.store.profiles), before + 1)
        self.assertEqual(app.current().color, "#abcdef")
        self.assertTrue(app.handle("import nope").startswith("error"))

    def test_aim_changes_what_is_shown(self):
        app = self.app
        names = app.store.names()
        app.store.aim.update(mode="hide")
        app.on_trigger("aim", "1")
        self.assertFalse(app.overlay.shown[1])
        app.on_trigger("aim", "0")
        self.assertTrue(app.overlay.shown[1])
        app.store.aim.update(mode="swap", profile=names[3])
        app.on_trigger("aim", "1")
        self.assertIs(app.overlay.shown[0], app.store.profiles[names[3]])
        app.on_trigger("aim", "0")
        self.assertIs(app.overlay.shown[0], app.current())

    def test_favourite_toggle(self):
        name = self.app.store.names()[0]
        self.assertTrue(self.app.toggle_favorite(name))
        self.assertFalse(self.app.toggle_favorite(name))
        self.assertFalse(self.app.toggle_favorite("missing"))


if __name__ == "__main__":
    unittest.main()
