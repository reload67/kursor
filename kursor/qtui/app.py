"""The daemon (Qt): owns the profile store, the overlay, the tray icon, the
control socket and the global shortcuts."""

from __future__ import annotations

import signal
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QFontDatabase, QIcon
from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox,
                               QApplication, QComboBox, QLineEdit, QMenu, QPlainTextEdit,
                               QScrollBar, QSystemTrayIcon, QTextEdit)

from .. import ipc
from ..appcore import CoreMixin
from ..config import Store
from ..hotkeys import Hotkeys
from ..i18n import _
from .overlay import Overlay

SAVE_DELAY_MS = 400
ASSETS = Path(__file__).resolve().parent.parent / "assets"


class _Invoker(QObject):
    """Runs callables on the Qt thread; safe to emit from any thread."""
    call = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.call.connect(self._run)

    @Slot(object)
    def _run(self, fn) -> None:
        fn()


class WheelGuard(QObject):
    """Scrolling over a slider, list or number box scrolls the page instead of
    changing the value (it used to change the theme or the crosshair by accident).
    A number box you clicked into keeps the wheel."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if event.type() != QEvent.Wheel or not isinstance(obj, (QComboBox, QAbstractSlider, QAbstractSpinBox)):
            return False
        if isinstance(obj, QAbstractSpinBox) and obj.hasFocus():
            return False
        if isinstance(obj, QScrollBar):
            return False  # scroll bars are what the wheel is for
        area = obj.parent()
        while area is not None and not isinstance(area, QAbstractScrollArea):
            area = area.parent()
        if area is not None:
            QApplication.sendEvent(area.verticalScrollBar(), event)
        return True


class App(CoreMixin):
    backend_name = "qt"

    def __init__(self, show_settings: bool = False, config_path: str | None = None):
        self.qapp = QApplication.instance() or QApplication(sys.argv[:1])
        self.qapp.setApplicationName("Kursor")
        self.qapp.setQuitOnLastWindowClosed(False)  # the daemon lives in the tray
        self.icon = QIcon(str(ASSETS / "kursor.png"))
        self.qapp.setWindowIcon(self.icon)
        self.store = Store.load(config_path)
        self.overlay = Overlay()
        self.settings = None
        self.chat = None
        self._show_settings = show_settings
        self._invoker = _Invoker()
        self.post = self._invoker.call.emit
        self._save_timer = QTimer()
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self.flush_save)
        self.server = ipc.ThreadServer(self.handle, ipc.future_runner(self.post))
        self.recording_key = False   # a "Registra" button is waiting for a key
        self._typing = False         # read by the input thread, written on the UI thread
        self.qapp.focusChanged.connect(self._focus_changed)
        self._wheel_guard = WheelGuard()
        self.qapp.installEventFilter(self._wheel_guard)
        self.hotkeys = Hotkeys(self.on_trigger, self.post, self.settings_focused,
                               is_typing=lambda: self._typing or self.recording_key)
        self.tray: QSystemTrayIcon | None = None
        self.apply_style()

    # -- lifecycle ----------------------------------------------------
    def run(self) -> int:
        try:
            self.server.start()
        except ipc.AlreadyRunning:
            print(_("kursor è già in esecuzione."), file=sys.stderr)
            return 1
        self._build_tray()
        # Python only handles signals while it runs: wake it up regularly.
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_a: self.quit())
        self._tick = QTimer()
        self._tick.timeout.connect(lambda: None)
        self._tick.start(250)
        self.refresh()
        self.hotkeys.start()
        if self._show_settings or not QSystemTrayIcon.isSystemTrayAvailable():
            self.open_settings()  # without a tray the window is the only way in
        try:
            self.qapp.exec()
        finally:
            self.flush_save()
            self.hotkeys.stop()
            self.overlay.destroy_overlay()
            if self.tray is not None:
                self.tray.hide()
            self.server.stop()
        return 0

    def quit(self) -> None:
        self.qapp.quit()

    def quit_soon(self) -> None:
        QTimer.singleShot(0, self.quit)

    # -- saving ---------------------------------------------------------
    def schedule_save(self) -> None:
        self._save_timer.start(SAVE_DELAY_MS)

    def flush_save(self) -> None:
        self._save_timer.stop()
        try:
            self.store.save()
        except OSError as exc:
            self.save_error(exc)

    # -- look -----------------------------------------------------------
    def apply_style(self) -> None:
        from .. import themes

        self._qss = themes.qt_qss(self.store.ui)
        for win in (self.settings and self.settings.win, self.chat and self.chat.win):
            if win is not None:
                win.setStyleSheet(self._qss)

    def available_fonts(self) -> list[str]:
        return sorted(QFontDatabase.families(), key=str.lower)

    # -- windows --------------------------------------------------------
    def settings_focused(self) -> bool:
        active = self.qapp.activeWindow()
        if active is None:
            return False
        wins = [w for w in (self.settings and self.settings.win, self.chat and self.chat.win) if w]
        return any(active is w or w.isAncestorOf(active) or active.parent() is w for w in wins)

    def _focus_changed(self, _old, new) -> None:
        self._typing = isinstance(new, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)) or (
            isinstance(new, QComboBox) and new.isEditable())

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
        if self.tray is not None:
            self._retranslate_tray()
        QTimer.singleShot(0, self.rebuild_settings)

    def rebuild_settings(self) -> None:
        for attr, opener in (("settings", self.open_settings), ("chat", self.open_chat)):
            win = getattr(self, attr)
            if win is not None:
                was_visible = win.win.isVisible()
                win.win.close()
                win.win.deleteLater()
                setattr(self, attr, None)
                if was_visible:
                    opener()

    # -- tray -----------------------------------------------------------
    def _build_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = self.tray = QSystemTrayIcon(self.icon)
        tray.setToolTip("Kursor")
        menu = self.menu = QMenu()
        self._act_visible = QAction(menu, checkable=True)
        self._act_visible.toggled.connect(lambda on: self.set_visible(on))
        menu.addAction(self._act_visible)
        self._profiles_menu = menu.addMenu("")
        self._act_chat = menu.addAction("", self.open_chat)
        self._act_settings = menu.addAction("", self.open_settings)
        menu.addSeparator()
        self._act_quit = menu.addAction("", self.quit)
        self._retranslate_tray()
        menu.aboutToShow.connect(self._refresh_menu)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray)
        tray.show()

    def _retranslate_tray(self) -> None:
        self._act_visible.setText(_("Mostra mirino"))
        self._profiles_menu.setTitle(_("Profilo"))
        self._act_chat.setText(_("Assistente…"))
        self._act_settings.setText(_("Impostazioni…"))
        self._act_quit.setText(_("Esci"))

    def _refresh_menu(self) -> None:
        self._act_visible.blockSignals(True)
        self._act_visible.setChecked(self.store.visible)
        self._act_visible.blockSignals(False)
        self._profiles_menu.clear()
        for name in self.store.names():
            act = self._profiles_menu.addAction(name)
            act.setCheckable(True)
            act.setChecked(name == self.store.active)
            act.triggered.connect(lambda _c=False, n=name: self.switch_profile(n))

    def _on_tray(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.open_settings()
