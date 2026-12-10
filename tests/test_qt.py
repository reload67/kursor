import os
os.environ["LC_ALL"] = "it_IT.UTF-8"  # tests assert the Italian texts
"""Qt backend (Windows/macOS). Runs on any OS with PySide6 installed, headless."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
    HAVE_QT = True
except ImportError:  # pragma: no cover
    HAVE_QT = False

from kursor.config import Crosshair, Store  # noqa: E402


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class QtBackend(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_render_is_centred_and_sized(self):
        from kursor.qtui import render
        img = render.render_image(Crosshair())
        e = render.extent(Crosshair())
        self.assertEqual(img.width(), 2 * e)
        self.assertEqual(img.pixelColor(e + 6, e).name(), "#00ff66")   # right arm
        self.assertEqual(img.pixelColor(e, e).alpha(), 0)              # open centre

    def test_opacity_is_group_opacity(self):
        from kursor.qtui import render
        ch = Crosshair(opacity=0.5)
        e = render.extent(ch)
        self.assertAlmostEqual(render.render_image(ch).pixelColor(e + 6, e).alpha(), 128, delta=4)

    def test_rasterize_gives_odd_canvas(self):
        from kursor.qtui import render
        size, px = render.rasterize(Crosshair(), "shapes")
        self.assertEqual(size % 2, 1)
        self.assertIn("6,0", px)

    def test_app_commands_and_settings_edit(self):
        from kursor.qtui.app import App
        with tempfile.TemporaryDirectory() as tmp:
            app = App(config_path=os.path.join(tmp, "c.json"))
            app.refresh()
            self.assertTrue(app.overlay.isVisible())
            self.assertEqual(app.handle("toggle"), "nascosto")
            self.assertFalse(app.overlay.isVisible())
            self.assertEqual(app.handle("show"), "visibile")
            self.assertTrue(app.handle("profile nope").startswith("error"))
            app.open_settings()
            w = app.settings.widgets
            w["arm_length"].setValue(25)
            self.assertEqual(app.current().arm_length, 25)
            w["notebook"].setCurrentIndex(1)
            self.assertEqual(app.current().mode, "pixels")
            ed = w["pixel_editor"]
            app.current().pixels.clear()
            ed.color = "#ff0000"
            ed.paint_cell(3, 2, False)
            self.assertEqual(len(app.current().pixels), 4)   # mirrored both ways
            w["pixel_size"].setValue(22)
            self.assertEqual(app.current().pixel_size % 2, 1)
            app.flush_save()
            self.assertTrue(os.path.exists(os.path.join(tmp, "c.json")))
            app.overlay.destroy_overlay()
            app.settings.win.close()

    def _app(self, tmp):
        from kursor.qtui.app import App
        app = App(config_path=os.path.join(tmp, "c.json"))
        app.refresh()
        self.addCleanup(app.overlay.destroy_overlay)
        return app

    def test_shortcut_row_records_keys_and_detects_conflicts(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from kursor.qtui.shortcuts import combo_from_event

        def ev(key, mods=Qt.NoModifier, text=""):
            return QKeyEvent(QEvent.KeyPress, key, mods, text)

        self.assertEqual(combo_from_event(ev(Qt.Key_1, Qt.NoModifier, "1")), "1")
        self.assertEqual(combo_from_event(ev(Qt.Key_L, Qt.NoModifier, "l")), "l")
        self.assertEqual(combo_from_event(ev(Qt.Key_K, Qt.ControlModifier | Qt.ShiftModifier, "K")),
                         "ctrl+shift+k")
        self.assertEqual(combo_from_event(ev(Qt.Key_F5)), "f5")
        self.assertEqual(combo_from_event(ev(Qt.Key_Exclam, Qt.ShiftModifier, "!")), "shift+1")
        self.assertEqual(combo_from_event(ev(Qt.Key_Shift, Qt.ShiftModifier)), "")

        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            app.open_settings()
            w = app.settings.widgets
            row = w["hotkey"]
            self.assertEqual(row.label.text(), "(nessuno)")
            row.record.click()
            self.assertTrue(row.recording)
            self.qapp.sendEvent(app.settings.win, ev(Qt.Key_1, Qt.NoModifier, "1"))
            row.eventFilter(None, ev(Qt.Key_1, Qt.NoModifier, "1"))
            self.assertEqual(app.current().hotkey, "1")
            self.assertEqual(row.label.text(), "1")
            self.assertIn(("key", "1", "profile", app.store.active), app.store.bindings())
            row.clear.click()
            self.assertEqual(app.current().hotkey, "")
            # the same key on another crosshair is refused
            app.current().hotkey = "1"
            first = app.store.active
            app.store.add("Altro", Crosshair())
            app.switch_profile("Altro")
            row = app.settings.widgets["hotkey"]
            row.record.click()
            row.eventFilter(None, ev(Qt.Key_1, Qt.NoModifier, "1"))
            self.assertEqual(app.current().hotkey, "")
            self.assertIn(first, app.settings.status.text())
            app.settings.win.close()

    def test_pad_row_uses_the_controller_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            app.open_settings()
            row = app.settings.widgets["pad_button"]
            row.record.click()
            app.hotkeys.dispatcher.pad_event("lb", True)       # what a gamepad backend would send
            app.hotkeys.dispatcher.pad_event("lb", False)
            self.qapp.processEvents()
            self.assertEqual(app.current().pad_button, "lb")
            self.assertEqual(row.label.text(), "LB")
            app.settings.win.close()

    def test_shortcut_switches_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            names = app.store.names()
            app.store.profiles[names[1]].hotkey = "l"
            app.refresh()
            app.hotkeys.dispatcher.key_event("l", True)
            app.hotkeys.dispatcher.key_event("l", False)
            self.qapp.processEvents()
            self.assertEqual(app.store.active, names[1])

    def test_themes_fonts_and_options_dialog(self):
        from kursor.qtui.options import OptionsDialog
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            app.open_settings()
            self.assertIn("QPushButton", app.settings.win.styleSheet())
            dlg = OptionsDialog(app, app.settings.win)
            dlg.show()
            idx = dlg.widgets["theme"].findData("bubblegum")
            dlg.widgets["theme"].setCurrentIndex(idx)
            self.assertEqual(app.store.ui["theme"], "bubblegum")
            self.assertIn(app.store.ui["theme"], ("bubblegum",))
            self.assertIn("#", app.settings.win.styleSheet())
            dlg.widgets["font_size"].setValue(13)
            self.assertEqual(app.store.ui["font_size"], 13)
            self.assertIn("13pt", app.settings.win.styleSheet())
            dlg.widgets["theme"].setCurrentIndex(dlg.widgets["theme"].findData("system"))
            self.assertNotIn("QPushButton", app.settings.win.styleSheet())
            dlg.widgets["toggle_key"].put("ctrl+alt+h")
            dlg.widgets["ai_mode"].setCurrentIndex(1)
            dlg.widgets["ai_key"].setText("sk-x")
            self.assertEqual((app.store.ai["mode"], app.store.ai["api_key"]), ("claude", "sk-x"))
            app.flush_save()
            self.assertEqual(Store.load(app.store.path).ui["theme"], "system")
            dlg.dlg.close()
            app.settings.win.close()

    def test_chat_window_changes_the_crosshair(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            app.open_chat()
            chat = app.chat
            chat.entry.setText("fai il mirino rosso")
            chat.send_btn.click()
            self.qapp.processEvents()
            self.assertEqual(app.current().color, "#ff2a2a")
            self.assertTrue(chat.send_btn.isEnabled())
            chat.send("premi 1 per questo mirino")
            self.assertEqual(app.current().hotkey, "1")
            app.chat.win.close()

    def test_language_switch_rebuilds_chat_too(self):
        from kursor import i18n
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            app.open_settings()
            app.open_chat()
            try:
                app.set_language("en")
                self.qapp.processEvents()
                self.assertEqual(app.chat.win.windowTitle(), "Kursor assistant")
                self.assertEqual(app.settings.widgets["options"].text(), "Look & options…")
            finally:
                app.store.set_language("it")
                i18n.set_language("it")
            app.settings.win.close()
            app.chat.win.close()


if __name__ == "__main__":
    unittest.main()
