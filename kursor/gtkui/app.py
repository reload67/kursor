"""The daemon: owns the profile store, the overlay, the shortcuts and the
control socket."""

from __future__ import annotations

import signal
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .. import ipc  # noqa: E402
from ..appcore import CoreMixin  # noqa: E402
from ..config import Store  # noqa: E402
from ..hotkeys import Hotkeys  # noqa: E402
from ..i18n import _  # noqa: E402
from . import style  # noqa: E402
from .overlay import Overlay  # noqa: E402

SAVE_DELAY_MS = 400
ASSETS = Path(__file__).resolve().parent.parent / "assets"


def post(fn) -> None:
    """Run fn on the GTK main thread (safe to call from any thread)."""
    GLib.idle_add(lambda: (fn(), False)[1])


class App(CoreMixin):
    backend_name = "gtk"

    def __init__(self, show_settings: bool = False, config_path: str | None = None):
        GLib.set_prgname("kursor")
        try:
            Gtk.Window.set_default_icon_from_file(str(ASSETS / "kursor.png"))
        except GLib.Error:
            pass
        GLib.set_application_name("Kursor")
        self.store = Store.load(config_path)
        self.overlay = Overlay()
        self.settings = None
        self.chat = None
        self._show_settings = show_settings
        self._save_source = 0
        self.post = post
        self.recording_key = False   # a "Registra" button is waiting for a key
        self._typing = False         # read by the input thread, written on the UI thread
        self._typing_source = 0
        self.hotkeys = Hotkeys(self.on_trigger, post, self.settings_focused,
                               is_typing=lambda: self._typing or self.recording_key)
        self.server = ipc.Server(self.handle)
        self.apply_style()

    # -- lifecycle ----------------------------------------------------
    def run(self) -> int:
        try:
            self.server.start()
        except ipc.AlreadyRunning:
            print(_("kursor è già in esecuzione."), file=sys.stderr)
            return 1
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self._on_signal)
        self.refresh()
        self.hotkeys.start()
        if self._show_settings:
            self.open_settings()
        try:
            Gtk.main()
        finally:
            self.flush_save()
            self.hotkeys.stop()
            self.overlay.destroy()
            self.server.stop()
        return 0

    def _on_signal(self) -> bool:
        self.quit()
        return False

    def quit(self) -> None:
        Gtk.main_quit()

    def quit_soon(self) -> None:
        GLib.idle_add(self.quit)

    # -- saving ---------------------------------------------------------
    def schedule_save(self) -> None:
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_source = GLib.timeout_add(SAVE_DELAY_MS, self._save_cb)

    def _save_cb(self) -> bool:
        self._save_source = 0
        self.flush_save()
        return False

    def flush_save(self) -> None:
        if self._save_source:
            GLib.source_remove(self._save_source)
            self._save_source = 0
        try:
            self.store.save()
        except OSError as exc:
            self.save_error(exc)

    # -- look ---------------------------------------------------------------
    def apply_style(self) -> None:
        style.apply(self.store.ui)

    def available_fonts(self) -> list[str]:
        return style.font_families()

    # -- windows --------------------------------------------------------------
    def settings_focused(self) -> bool:
        """True while one of our windows has the keyboard: typing there must
        not trigger shortcuts."""
        wins = [w for w in (self.settings and self.settings.win, self.chat and self.chat.win) if w]
        return any(w.is_active() or any(c.is_active() for c in Gtk.Window.list_toplevels()
                                        if c.get_transient_for() is w) for w in wins)

    def watch_typing(self, win: Gtk.Window) -> None:
        """Keep `_typing` current while one of our windows (or its dialogs) is in front."""
        win.connect("set-focus", lambda *_a: self._update_typing())
        win.connect("notify::is-active", lambda *_a: self._update_typing())

    def _update_typing(self) -> bool:
        wins = [w for w in (self.settings and self.settings.win, self.chat and self.chat.win) if w]
        dialogs = [w for w in Gtk.Window.list_toplevels()
                   if w.get_visible() and w not in wins and w.get_transient_for() in wins]
        front = [w for w in wins + dialogs if w.is_active()]
        self._typing = any(isinstance(w.get_focus(), (Gtk.Entry, Gtk.TextView)) for w in front)
        # a dialog emits no signal we listen to: check again while one is open or we are in front
        if (front or dialogs) and not self._typing_source:
            self._typing_source = GLib.timeout_add(150, self._poll_typing)
        return False

    def _poll_typing(self) -> bool:
        self._typing_source = 0
        self._update_typing()
        return False

    def open_settings(self) -> None:
        from .settings import SettingsWindow

        if self.settings is None:
            self.settings = SettingsWindow(self)
        self.settings.present()

    def open_chat(self) -> None:
        from .chat import ChatWindow

        if self.chat is None:
            self.chat = ChatWindow(self)
        self.chat.present()

    def set_language(self, choice: str) -> None:
        """Switch language: windows are rebuilt so every label changes at once."""
        self.store.set_language(choice)   # also renames the example crosshairs
        self.refresh()                     # shortcuts point at crosshairs by name
        self.schedule_save()
        GLib.idle_add(self.rebuild_settings)

    def rebuild_settings(self) -> bool:
        for attr, opener in (("settings", self.open_settings), ("chat", self.open_chat)):
            win = getattr(self, attr)
            if win is not None:
                was_visible = win.win.get_visible()
                win.win.destroy()
                setattr(self, attr, None)
                if was_visible:
                    opener()
        return False
