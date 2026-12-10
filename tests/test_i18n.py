import ast
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

from kursor import i18n
from kursor.assistant import FIELD_NAMES
from kursor.config import ACTION_LABELS, BUILTIN_PRESETS, Store
from kursor.themes import THEME_LABELS

PKG = Path(__file__).resolve().parent.parent / "kursor"
FIELD = re.compile(r"\{[a-z_]+\}")


def _calls():
    """Every literal passed to _() in the package: (file, line, text)."""
    for f in PKG.rglob("*.py"):
        if f.name == "i18n.py":
            continue
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_"
                    and n.args and isinstance(n.args[0], ast.Constant)):
                yield f.name, n.lineno, n.args[0].value


class Catalog(unittest.TestCase):
    def test_every_translatable_text_has_english(self):
        missing = [(f, ln, t[:50]) for f, ln, t in _calls() if t not in i18n.EN]
        self.assertEqual(missing, [])

    def test_no_unused_entries(self):
        used = {t for _f, _l, t in _calls()}
        used |= set(BUILTIN_PRESETS)
        used |= set(ACTION_LABELS.values()) | set(FIELD_NAMES.values()) | set(THEME_LABELS.values())
        # texts translated through a variable (help, dependency hints, window titles)
        indirect = {k for k in i18n.EN if k.startswith(("comandi:", "Dipendenze "))}
        unused = [k[:40] for k in i18n.EN if k not in used and k not in indirect]
        self.assertEqual(unused, [])

    def test_placeholders_match(self):
        for it, en in i18n.EN.items():
            self.assertEqual(sorted(FIELD.findall(it)), sorted(FIELD.findall(en)), it)

    def test_choices(self):
        self.assertEqual(i18n.set_language("it"), "it")
        self.assertEqual(i18n.set_language("en"), "en")
        self.assertIn(i18n.set_language("xx"), ("it", "en"))   # unknown -> system


class Switching(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("it")

    def test_translate(self):
        i18n.set_language("en")
        self.assertEqual(i18n._("Esci"), "Quit")
        self.assertEqual(i18n._("testo non tradotto"), "testo non tradotto")
        i18n.set_language("it")
        self.assertEqual(i18n._("Esci"), "Esci")

    def test_system_language(self):
        for var, expect in (("it_IT.UTF-8", "it"), ("en_US.UTF-8", "en"), ("de_DE.UTF-8", "en")):
            old = os.environ.get("LC_ALL")
            os.environ["LC_ALL"] = var
            try:
                self.assertEqual(i18n.system_language(), expect)
            finally:
                if old is None:
                    del os.environ["LC_ALL"]
                else:
                    os.environ["LC_ALL"] = old


class StoreLanguage(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("it")

    def path(self, tmp):
        return os.path.join(tmp, "c.json")

    def test_old_config_without_key_stays_italian(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(self.path(tmp)).write_text(json.dumps({"profiles": {"A": {}}, "active": "A"}))
            store = Store.load(self.path(tmp))
            self.assertEqual(store.language, "it")
            self.assertEqual(i18n.current(), "it")

    def test_language_roundtrip_and_english_presets(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.load(self.path(tmp))        # fresh file -> auto
            self.assertEqual(store.language, "auto")
            self.assertIn("Classico verde", store.names())     # test env is Italian
            fresh = os.path.join(tmp, "en.json")
            Path(fresh).write_text(json.dumps({"language": "en"}))
            en = Store.load(fresh)
            self.assertEqual(i18n.current(), "en")
            self.assertIn("Classic green", en.names())
            self.assertEqual(len(en.names()), len(BUILTIN_PRESETS))
            en.save()
            self.assertEqual(json.loads(Path(fresh).read_text())["language"], "en")

    def test_restore_presets_does_not_duplicate_across_languages(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.load(self.path(tmp))        # Italian preset names
            store.set_language("en")
            self.assertEqual(store.add_missing_presets(), 0)
            self.assertEqual(len(store.names()), len(BUILTIN_PRESETS))

    def test_invalid_language_value_falls_back_to_auto(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(self.path(tmp)).write_text(json.dumps({"language": 5, "profiles": {"A": {}}}))
            self.assertEqual(Store.load(self.path(tmp)).language, "auto")


class CommandLine(unittest.TestCase):
    def test_help_in_english(self):
        import contextlib
        import io
        from kursor.__main__ import main
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "c.json")
            Path(cfg).write_text(json.dumps({"language": "en", "profiles": {"A": {}}}))
            out = io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
                main(["--config", cfg, "--help"])
        self.assertIn("start the crosshair in the background", out.getvalue())
        i18n.set_language("it")


if __name__ == "__main__":
    unittest.main()
