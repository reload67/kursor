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

    def test_themes_fonts_and_settings_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            app.open_settings()
            sw = app.settings
            w = sw.widgets
            self.assertIn("QPushButton", sw.win.styleSheet())
            sw.open_settings_category("look")
            self.assertIs(sw.stack.currentWidget(), sw._pages["settings"])
            w["theme"].setCurrentIndex(w["theme"].findData("bubblegum"))
            self.assertEqual(app.store.ui["theme"], "bubblegum")
            w["font_size"].setValue(13)
            self.assertEqual(app.store.ui["font_size"], 13)
            self.assertIn("13pt", sw.win.styleSheet())
            w["theme"].setCurrentIndex(w["theme"].findData("system"))
            self.assertNotIn("QPushButton", sw.win.styleSheet())
            w["toggle_key"].put("ctrl+alt+h")
            self.assertEqual(app.store.hotkeys["toggle"]["key"], "ctrl+alt+h")
            w["ai_mode"].setCurrentIndex(1)
            w["ai_key"].setText("sk-x")
            self.assertEqual((app.store.ai["mode"], app.store.ai["api_key"]), ("claude", "sk-x"))
            # position page: arrows move the active crosshair, "apply to all" copies it
            w["offset_x"].stepUp()
            w["offset_x"].stepUp()
            self.assertEqual(app.current().offset_x, 2)
            w["apply_all"].click()
            self.assertTrue(all(c.offset_x == 2 for c in app.store.profiles.values()))
            w["offset_x_reset"].click()
            self.assertEqual(app.current().offset_x, 0)
            app.flush_save()
            self.assertEqual(Store.load(app.store.path).ui["theme"], "system")
            sw.win.close()

    def test_library_cards_favourites_and_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            app.open_settings()
            sw = app.settings
            names = app.store.names()
            self.assertEqual(len(sw._cards), len(names))
            sw._cards[names[2]].star.click()
            self.assertTrue(app.store.profiles[names[2]].favorite)
            sw.widgets["filter_fav"].click()
            shown = [n for n, c in sw._cards.items() if not c.isHidden()]
            self.assertEqual(shown, [names[2]])
            sw.widgets["filter_all"].click()
            sw.widgets["search"].setText(names[1][:4])
            self.assertIn(names[1], [n for n, c in sw._cards.items() if not c.isHidden()])
            sw.widgets["search"].setText("zzzz-nothing")
            self.assertFalse(sw.empty_label.isHidden())
            sw.widgets["search"].setText("")
            sw._cards[names[3]].activated.emit(names[3])
            self.assertEqual(app.store.active, names[3])
            self.assertTrue(sw._cards[names[3]].property("active"))
            sw._cards[names[4]].opened.emit(names[4])
            self.assertIs(sw.stack.currentWidget(), sw._pages["designer"])
            self.assertEqual(sw.widgets["top_profile"].currentData(), names[4])
            sw.widgets["top_profile"].setCurrentIndex(0)
            self.assertEqual(app.store.active, names[0])
            sw.win.close()

    def test_share_code_import_and_png_export(self):
        from kursor.share import decode
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            app.open_settings()
            sw = app.settings
            app.current().color = "#123456"
            sw._on_share()
            code = sw.widgets["share_code"].text()
            sw._share_dlg.close()
            self.assertEqual(decode(code)[1].color, "#123456")
            before = len(app.store.profiles)
            self.assertIsNone(sw.import_text(code))
            self.assertEqual(len(app.store.profiles), before + 1)
            self.assertEqual(app.current().color, "#123456")
            self.assertIn(app.store.active, sw._cards)
            self.assertIsNotNone(sw.import_text("not a code"))
            out = os.path.join(tmp, "x")
            sw.export_png(out)
            self.assertTrue(os.path.getsize(out + ".png") > 0)
            sw.win.close()

    def test_aim_hides_or_swaps_the_crosshair(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            app.open_settings()
            w = app.settings.widgets
            names = app.store.names()
            w["aim_mode"].setCurrentIndex(w["aim_mode"].findData("hide"))
            self.assertEqual(app.store.aim["mode"], "hide")
            d = app.hotkeys.dispatcher
            d.aim_event("mouse", True)
            self.qapp.processEvents()
            self.assertFalse(app.overlay.isVisible())
            d.aim_event("mouse", False)
            self.qapp.processEvents()
            self.assertTrue(app.overlay.isVisible())
            w["aim_mode"].setCurrentIndex(w["aim_mode"].findData("swap"))
            w["aim_profile"].setCurrentIndex(w["aim_profile"].findData(names[1]))
            d.pad_event("lt", True)
            self.qapp.processEvents()
            self.assertIs(app.shown()[0], app.store.profiles[names[1]])
            d.pad_event("lt", False)
            self.qapp.processEvents()
            self.assertIs(app.shown()[0], app.current())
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
                self.assertEqual(app.settings.widgets["nav_settings"].text(), "Settings")
            finally:
                app.store.set_language("it")
                i18n.set_language("it")
            app.settings.win.close()
            app.chat.win.close()

    def test_wheel_scrolls_the_page_not_the_values(self):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QApplication, QScrollArea

        def wheel(widget):
            pos = QPointF(widget.width() / 2, widget.height() / 2)
            ev = QWheelEvent(pos, widget.mapToGlobal(pos), QPoint(0, 0), QPoint(0, -120),
                             Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            QApplication.sendEvent(widget, ev)

        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            app.open_settings()
            sw = app.settings
            w = sw.widgets
            sw.win.resize(900, 420)
            sw.show_page("shortcuts")
            QApplication.processEvents()
            mode = w["aim_mode"].currentIndex()
            area = w["aim_mode"].parent()
            while not isinstance(area, QScrollArea):
                area = area.parent()
            for _ in range(3):
                wheel(w["aim_mode"])
            self.assertEqual(w["aim_mode"].currentIndex(), mode)
            self.assertGreater(area.verticalScrollBar().value(), 0)
            sw.open_settings_category("look")
            theme = app.store.ui["theme"]
            wheel(w["theme"])
            wheel(w["font_size"])
            self.assertEqual(app.store.ui["theme"], theme)
            # typing in a field holds shortcuts back; buttons do not
            w["ai_key"].setFocus()
            app._focus_changed(None, w["ai_key"])
            self.assertTrue(app.hotkeys.dispatcher.is_typing())
            app._focus_changed(w["ai_key"], w["restore"])
            self.assertFalse(app.hotkeys.dispatcher.is_typing())
            app.settings.win.close()


if __name__ == "__main__":
    unittest.main()
