import os
os.environ["LC_ALL"] = "it_IT.UTF-8"
import unittest
from pathlib import Path

from kursor import keys
from kursor.config import Crosshair, Store
from kursor.hotkeys import Dispatcher, EvdevBackend, PygameBackend


class KeyNames(unittest.TestCase):
    def test_normalize_combo(self):
        self.assertEqual(keys.normalize_combo("Ctrl + Alt+K"), "ctrl+alt+k")
        self.assertEqual(keys.normalize_combo("shift+ctrl+1"), "ctrl+shift+1")
        for bad in ("", "ctrl", "a+b", "ctrl+ctrl+a", "ctrl+", "zz", None, 5, "f25"):
            self.assertEqual(keys.normalize_combo(bad), "", bad)

    def test_normalize_pad(self):
        self.assertEqual(keys.normalize_pad("LB + a"), "a+lb")
        for bad in ("", "zz", "a+a", "a+b+x+y", None, "lb+"):
            self.assertEqual(keys.normalize_pad(bad), "", bad)

    def test_translate_backend_names(self):
        self.assertEqual(keys.modifier_of("KEY_LEFTCTRL"), "ctrl")
        self.assertEqual(keys.modifier_of("Control_L"), "ctrl")
        self.assertEqual(keys.modifier_of("KEY_LEFTMETA"), "super")
        self.assertEqual(keys.modifier_of("cmd_r"), "super")
        self.assertIsNone(keys.modifier_of("KEY_L"))
        for raw, want in (("KEY_1", "1"), ("KEY_L", "l"), ("l", "l"), ("F8", "f8"),
                          ("KEY_KP1", "kp1"), ("KP_1", "kp1"), ("Page_Up", "pageup"),
                          ("Return", "enter"), ("KEY_ESC", "esc"), ("-", "minus"),
                          ("KEY_PLAYPAUSE", "")):
            self.assertEqual(keys.canonical_key(raw), want, raw)

    def test_pretty(self):
        self.assertEqual(keys.pretty_combo("ctrl+alt+k"), "Ctrl+Alt+K")
        self.assertEqual(keys.pretty_combo("1"), "1")
        self.assertEqual(keys.pretty_pad("a+lb"), "A + LB")


class Hits(list):
    def __call__(self, action, arg):
        self.append((action, arg))


def press(d, *names):
    for n in names:
        d.key_event(n, True)


def release(d, *names):
    for n in reversed(names):
        d.key_event(n, False)


class DispatcherKeyboard(unittest.TestCase):
    def setUp(self):
        self.hits = Hits()
        self.d = Dispatcher(self.hits)
        self.d.set_bindings([("key", "1", "profile", "Uno"), ("key", "l", "profile", "Ele"),
                             ("key", "ctrl+alt+k", "toggle", "")], True)

    def test_plain_key_switches_profile(self):
        press(self.d, "KEY_1"); release(self.d, "KEY_1")
        press(self.d, "KEY_L")
        self.assertEqual(self.hits, [("profile", "Uno"), ("profile", "Ele")])

    def test_modifier_combo(self):
        press(self.d, "KEY_LEFTCTRL", "KEY_LEFTALT", "KEY_K")
        self.assertEqual(self.hits, [("toggle", "")])

    def test_modifier_changes_meaning(self):
        press(self.d, "KEY_LEFTSHIFT", "KEY_1")     # shift+1 is not bound to anything
        self.assertEqual(self.hits, [])

    def test_autorepeat_fires_once(self):
        for _ in range(5):
            press(self.d, "KEY_1")
        self.assertEqual(len(self.hits), 1)
        release(self.d, "KEY_1"); press(self.d, "KEY_1")
        self.assertEqual(len(self.hits), 2)

    def test_disabled_and_blocked(self):
        self.d.enabled = False
        press(self.d, "KEY_1"); release(self.d, "KEY_1")
        self.assertEqual(self.hits, [])
        self.d.enabled = True
        self.d.is_blocked = lambda: True   # e.g. typing in the settings window
        press(self.d, "KEY_1"); release(self.d, "KEY_1")
        self.assertEqual(self.hits, [])

    def test_modifier_release_resets(self):
        press(self.d, "KEY_LEFTCTRL"); release(self.d, "KEY_LEFTCTRL")
        press(self.d, "KEY_1")
        self.assertEqual(self.hits, [("profile", "Uno")])

    def test_capture_key(self):
        got = []
        self.d.capture("key", got.append)
        press(self.d, "KEY_LEFTSHIFT", "KEY_F8")
        self.assertEqual(got, ["shift+f8"])
        self.assertEqual(self.hits, [])            # captured, not triggered
        release(self.d, "KEY_F8", "KEY_LEFTSHIFT"); press(self.d, "KEY_1")
        self.assertEqual(self.hits, [("profile", "Uno")])  # normal again


class DispatcherPad(unittest.TestCase):
    def setUp(self):
        self.hits = Hits()
        self.d = Dispatcher(self.hits)
        self.d.set_bindings([("pad", "a", "profile", "A"), ("pad", "lb+x", "profile", "LBX"),
                             ("pad", "dpad_up", "next", "")], True)

    def test_single_button(self):
        self.d.pad_event("a", True); self.d.pad_event("a", False)
        self.assertEqual(self.hits, [("profile", "A")])

    def test_combo_in_either_order_and_not_the_single(self):
        self.d.pad_event("lb", True); self.d.pad_event("x", True)
        self.d.pad_event("x", False); self.d.pad_event("lb", False)
        self.d.pad_event("x", True); self.d.pad_event("lb", True)
        self.assertEqual(self.hits, [("profile", "LBX")] * 2)

    def test_holding_other_button_blocks_single(self):
        self.d.pad_event("lb", True); self.d.pad_event("a", True)
        self.assertEqual(self.hits, [])

    def test_capture_waits_for_release(self):
        got = []
        self.d.capture("pad", got.append)
        self.d.pad_event("lb", True); self.d.pad_event("a", True)
        self.assertEqual(got, [])
        self.d.pad_event("a", False)
        self.assertEqual(got, [])                  # lb still held
        self.d.pad_event("lb", False)
        self.assertEqual(got, ["a+lb"]); self.assertEqual(self.hits, [])


class FakeDev:
    def __init__(self): self.path = "x"


class EvdevTranslation(unittest.TestCase):
    def test_hat_and_triggers(self):
        hits = Hits()
        d = Dispatcher(hits)
        d.set_bindings([("pad", "dpad_left", "prev", ""), ("pad", "lt", "toggle", "")], True)
        be = EvdevBackend(d, print)
        state, dev = {}, FakeDev()
        be.handle_abs(dev, "ABS_HAT0X", -1, state, lambda c: 255)
        be.handle_abs(dev, "ABS_HAT0X", 0, state, lambda c: 255)
        be.handle_abs(dev, "ABS_Z", 200, state, lambda c: 255)    # pressed
        be.handle_abs(dev, "ABS_Z", 210, state, lambda c: 255)    # still held: no repeat
        be.handle_abs(dev, "ABS_Z", 0, state, lambda c: 255)
        be.handle_abs(dev, "ABS_Z", 250, state, lambda c: 255)
        self.assertEqual(hits, [("prev", ""), ("toggle", ""), ("toggle", "")])

    def test_button_names_map(self):
        self.assertEqual(keys.EVDEV_PAD["BTN_SOUTH"], "a")
        self.assertEqual(keys.EVDEV_PAD["BTN_TL"], "lb")
        self.assertEqual(keys.SDL_PAD[9], "lb")
        self.assertTrue(set(keys.EVDEV_PAD.values()) <= set(keys.PAD_BUTTONS))
        self.assertTrue(set(keys.SDL_PAD.values()) <= set(keys.PAD_BUTTONS))


class FakePygame:
    CONTROLLERBUTTONDOWN, CONTROLLERBUTTONUP, CONTROLLERAXISMOTION = 1, 2, 3
    CONTROLLERDEVICEADDED = 4


class Ev:
    def __init__(self, type, **kw): self.type = type; self.__dict__.update(kw)


class PygameTranslation(unittest.TestCase):
    def test_buttons_and_triggers(self):
        hits = Hits(); d = Dispatcher(hits)
        d.set_bindings([("pad", "y", "profile", "Y"), ("pad", "rt", "toggle", "")], True)
        be = PygameBackend(d, print); P = FakePygame; trig = {4: False, 5: False}
        be.handle(Ev(P.CONTROLLERBUTTONDOWN, button=3), P, None, {}, trig)
        be.handle(Ev(P.CONTROLLERBUTTONUP, button=3), P, None, {}, trig)
        be.handle(Ev(P.CONTROLLERAXISMOTION, axis=5, value=30000), P, None, {}, trig)
        be.handle(Ev(P.CONTROLLERAXISMOTION, axis=5, value=0), P, None, {}, trig)
        self.assertEqual(hits, [("profile", "Y"), ("toggle", "")])


class StoreBindings(unittest.TestCase):
    def test_bindings_and_owner(self):
        import tempfile
        s = Store.load(os.path.join(tempfile.mkdtemp(), "c.json"))
        a, b = s.names()[:2]
        s.profiles[a].hotkey = "1"; s.profiles[b].pad_button = "a+lb"
        b_ = s.bindings()
        self.assertIn(("key", "1", "profile", a), b_)
        self.assertIn(("pad", "a+lb", "profile", b), b_)
        self.assertEqual(s.hotkey_owner("key", "1"), a)
        self.assertEqual(s.hotkey_owner("key", "1", ignore=a), "")
        self.assertEqual(s.hotkey_owner("key", "ctrl+alt+k"), "@toggle")
        self.assertEqual(s.hotkey_owner("key", "q"), "")

    def test_duplicate_profile_drops_shortcuts(self):
        import tempfile
        s = Store.load(os.path.join(tempfile.mkdtemp(), "c.json"))
        s.current().hotkey = "7"; s.current().pad_button = "b"
        name = s.add("copy", s.current())
        self.assertEqual((s.profiles[name].hotkey, s.profiles[name].pad_button), ("", ""))

    def test_settings_roundtrip_and_validation(self):
        import json, tempfile
        path = os.path.join(tempfile.mkdtemp(), "c.json")
        s = Store.load(path)
        s.ui.update(theme="forest", font="Fira Sans", font_size=12, accent="#FF00AA")
        s.hotkeys["toggle"]["key"] = "f8"; s.hotkeys_enabled = False
        s.save()
        r = Store.load(path)
        self.assertEqual((r.ui["theme"], r.ui["font"], r.ui["font_size"], r.ui["accent"]),
                         ("forest", "Fira Sans", 12, "#ff00aa"))
        self.assertEqual((r.hotkeys["toggle"]["key"], r.hotkeys_enabled), ("f8", False))
        raw = json.loads(Path(path).read_text())
        raw["ui"] = {"theme": "nope", "font_size": 999, "accent": "red", "radius": -4}
        raw["hotkeys"] = {"toggle": {"key": "zz", "pad": "lb+lb"}}
        raw["ai"] = {"mode": "evil", "api_key": 5}
        Path(path).write_text(json.dumps(raw))
        r = Store.load(path)
        self.assertEqual((r.ui["theme"], r.ui["font_size"], r.ui["accent"], r.ui["radius"]),
                         ("aurora", 20, "", 0))
        self.assertEqual(r.hotkeys["toggle"], {"key": "", "pad": ""})
        self.assertEqual(r.hotkeys["next"]["key"], "ctrl+alt+n")
        self.assertEqual(r.ai["mode"], "local")


if __name__ == "__main__":
    unittest.main()
