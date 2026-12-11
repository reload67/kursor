import os
os.environ["LC_ALL"] = "it_IT.UTF-8"  # tests assert the Italian texts
"""The built-in assistant: local rules, action validation, optional Claude engine."""
import json
import tempfile
import unittest
import urllib.error

from kursor import assistant
from kursor.config import Store, clean_ui


class FakeApp:
    """What the assistant needs from a daemon."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.load(os.path.join(self.tmp.name, "c.json"))
        self.calls: list[str] = []
        self.post = lambda fn: fn()

    def current(self): return self.store.current()
    def changed(self): self.calls.append("changed")
    def library_changed(self): self.calls.append("library")
    def switch_profile(self, name): return self.store.set_active(name)
    def set_visible(self, v): self.store.visible = v
    def set_language(self, c): self.store.set_language(c)
    def set_ui(self, **kw): self.store.ui = clean_ui({**self.store.ui, **kw})
    def hotkeys_changed(self): self.calls.append("hotkeys")
    def available_fonts(self): return ["DejaVu Sans", "Fira Sans", "Noto Serif"]


class LocalRules(unittest.TestCase):
    def setUp(self):
        self.app = FakeApp()
        self.eng = assistant.LocalEngine(self.app)
        self.addCleanup(self.app.tmp.cleanup)

    def say(self, text):
        return self.eng.reply(text)

    def test_colour_and_size(self):
        before = self.app.current().arm_length
        r = self.say("fai il mirino rosso e più grande")
        self.assertEqual(self.app.current().color, "#ff2a2a")
        self.assertGreater(self.app.current().arm_length, before)
        self.assertTrue(r.actions)

    def test_numbers_toggles_and_outline(self):
        self.say("spessore 3")
        self.assertEqual(self.app.current().arm_thickness, 3)
        self.say("opacità 70%")
        self.assertAlmostEqual(self.app.current().opacity, 0.7)
        self.say("togli la linea in alto")
        self.assertFalse(self.app.current().arm_top)
        self.say("aggiungi un punto tondo")
        self.assertTrue(self.app.current().dot and self.app.current().dot_round)
        self.say("contorno nero spessore 2")
        self.assertEqual(self.app.current().outline_color, "#000000")
        self.assertEqual(self.app.current().outline_thickness, 2)

    def test_removal_carries_over_to_next_clause(self):
        self.say("aggiungi un cerchio e un contorno")
        self.assertTrue(self.app.current().circle and self.app.current().outline)
        self.say("togli il cerchio e il contorno")
        self.assertFalse(self.app.current().circle or self.app.current().outline)
        self.say("togli le linee in alto e in basso")
        self.assertFalse(self.app.current().arm_top or self.app.current().arm_bottom)
        self.assertTrue(self.app.current().arm_left)

    def test_key_shortcuts(self):
        r = self.say("premi 1 per questo mirino")
        self.assertEqual(self.app.current().hotkey, "1")
        self.say("premi ctrl+shift+K per questo mirino")
        self.assertEqual(self.app.current().hotkey, "ctrl+shift+k")
        self.say("rimuovi il tasto")
        self.assertEqual(self.app.current().hotkey, "")
        self.assertIn("hotkeys", self.app.calls)

    def test_controller_shortcuts(self):
        self.say("con il controller premi LB per questo mirino")
        self.assertEqual(self.app.current().pad_button, "lb")
        self.say("con il joypad premi A + B per questo mirino")
        self.assertEqual(self.app.current().pad_button, "a+b")

    def test_shortcut_conflict_is_refused(self):
        self.say("premi 1 per questo mirino")
        first = self.app.store.active
        self.say("crea un mirino chiamato Sniper")
        self.assertEqual(self.app.store.active, "Sniper")
        r = self.say("premi 1 per questo mirino")
        self.assertEqual(self.app.current().hotkey, "")
        self.assertIn(first, r.text)
        self.assertEqual(self.app.store.profiles[first].hotkey, "1")

    def test_profiles_and_names_are_not_commands(self):
        self.say("crea un mirino chiamato Sniper")
        self.assertIn("Sniper", self.app.store.names())
        self.assertEqual(self.app.current().color, "#00ff66")
        r = self.say("usa Classico verde")           # "verde" is part of a name here
        self.assertEqual(self.app.store.active, "Classico verde")
        self.assertIn("Ora usi", r.text)

    def test_never_deletes(self):
        n = len(self.app.store.names())
        r = self.say("elimina questo mirino")
        self.assertEqual(len(self.app.store.names()), n)
        self.assertIn("Elimina", r.text)

    def test_theme_font_and_language(self):
        self.say("tema rosa")
        self.assertEqual(self.app.store.ui["theme"], "bubblegum")
        self.say("tema arancione")
        self.assertEqual(self.app.store.ui["theme"], "ember")
        self.say("tema scuro con accento arancione")
        self.assertEqual(self.app.store.ui["theme"], "midnight")
        self.assertEqual(self.app.store.ui["accent"], "#ff8a00")
        self.say("font Noto Serif 12")
        self.assertEqual(self.app.store.ui["font"], "Noto Serif")
        self.assertEqual(self.app.store.ui["font_size"], 12)
        r = self.say("font Comic Papyrus")
        self.assertEqual(self.app.store.ui["font"], "Noto Serif")
        self.assertIn("Non trovo", r.text)
        self.say("dimensione testo 14")
        self.assertEqual(self.app.store.ui["font_size"], 14)
        self.assertNotEqual(self.app.current().dot_size, 14)   # not the crosshair's dot
        self.say("lingua inglese")
        self.assertEqual(self.app.store.language, "en")
        self.addCleanup(lambda: self.app.store.set_language("it"))

    def test_help_and_unknown(self):
        self.assertIn("Posso modificare", self.say("ciao").text)
        self.assertIn("controller", self.say("come funziona il controller?").text.lower())
        self.assertIn("Non ho capito", self.say("xyzzy").text)
        self.assertEqual(self.say("xyzzy").actions, [])
        self.assertTrue(self.say("   ").text)


class ExecutorSafety(unittest.TestCase):
    def setUp(self):
        self.app = FakeApp()
        self.ex = assistant.Executor(self.app)
        self.addCleanup(self.app.tmp.cleanup)

    def test_limits_are_enforced(self):
        self.ex.apply({"op": "set", "field": "arm_thickness", "value": 10_000})
        self.assertLessEqual(self.app.current().arm_thickness, 64)
        self.ex.apply({"op": "set", "field": "color", "value": "not a colour"})
        self.assertEqual(self.app.current().color, "#00ff66")

    def test_unsafe_fields_and_ops_are_refused(self):
        for field in ("pixels", "image_path", "hotkey", "monitor", "__class__"):
            msg = self.ex.apply({"op": "set", "field": field, "value": "x"})
            self.assertIn("non si può cambiare", msg)
        self.assertEqual(self.ex.apply({"op": "delete"}), "Azione non supportata.")
        self.assertEqual(self.ex.apply({"op": "shell", "cmd": "rm -rf /"}), "Azione non supportata.")
        self.assertEqual(self.app.current().image_path, "")

    def test_bad_shortcut_values(self):
        self.assertIn("tasto", self.ex.apply({"op": "bind_key", "key": "ctrl+ctrl", "profile": ""}).lower())
        self.assertIn("pulsante", self.ex.apply({"op": "bind_pad", "button": "turbo", "profile": ""}).lower())


class ClaudeMode(unittest.TestCase):
    def setUp(self):
        self.app = FakeApp()
        self.app.store.ai.update(mode="claude", api_key="sk-test")
        self.addCleanup(self.app.tmp.cleanup)
        self.sent = []

    def reply_with(self, text=None, error=None):
        def post_json(url, headers, body):
            self.sent.append((url, headers, body))
            if error:
                raise error
            return {"content": [{"type": "text", "text": text}]}
        got = []
        asst = assistant.Assistant(self.app, self.app.post, post_json)
        asst.send("rendi il mirino viola", got.append)
        import time
        for _i in range(100):
            if got:
                break
            time.sleep(0.02)
        return got[0]

    def test_parse_model_reply(self):
        text, acts = assistant.parse_model_reply(
            'Ecco!\n```json\n{"actions":[{"op":"set","field":"color","value":"#a855f7"},"junk",{"x":1}]}\n```')
        self.assertEqual(text, "Ecco!")
        self.assertEqual(acts, [{"op": "set", "field": "color", "value": "#a855f7"}])
        self.assertEqual(assistant.parse_model_reply("solo testo"), ("solo testo", []))
        self.assertEqual(assistant.parse_model_reply("```json\n{broken\n```")[1], [])

    def test_actions_from_the_model_are_validated_and_applied(self):
        r = self.reply_with('Fatto, viola.\n```json\n{"actions":['
                            '{"op":"set","field":"color","value":"#a855f7"},'
                            '{"op":"set","field":"image_path","value":"/etc/passwd"},'
                            '{"op":"delete"}]}\n```')
        self.assertEqual(self.app.current().color, "#a855f7")
        self.assertEqual(self.app.current().image_path, "")
        self.assertIn("Fatto, viola.", r.text)
        url, headers, body = self.sent[0]
        self.assertEqual(url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(headers["x-api-key"], "sk-test")
        self.assertNotIn("sk-test", json.dumps(body))               # the key never goes in the text
        self.assertNotIn("pixels", body["system"].split("Current state:")[1])

    def test_failure_falls_back_to_local_rules(self):
        err = urllib.error.HTTPError("u", 401, "no", {}, None)
        r = self.reply_with(error=err)
        self.assertIn("401", r.text)
        self.assertEqual(self.app.current().color, "#a855f7")       # the local rules understood "viola"
        r = self.reply_with(error=OSError("offline"))
        self.assertIn("OSError", r.text)

    def test_without_a_key_it_stays_local(self):
        self.app.store.ai["api_key"] = ""
        os.environ.pop("ANTHROPIC_API_KEY", None)
        asst = assistant.Assistant(self.app, self.app.post, lambda *a: self.fail("network used"))
        self.assertEqual(asst.mode(), "local")
        got = []
        asst.send("spessore 4", got.append)
        self.assertEqual(self.app.current().arm_thickness, 4)


if __name__ == "__main__":
    unittest.main()
