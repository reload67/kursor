"""A row that records a keyboard shortcut or a controller combo (Qt)."""

from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QWidget

from .. import keys
from ..i18n import _

# a shifted symbol arrives as its own key: map it back to the key you pressed
_SHIFTED = dict(zip('!@#$%^&*()_+{}|:"<>?~', "1234567890-=[]\\;',./`"))
_MAC = sys.platform == "darwin"


def combo_from_event(event) -> str:
    """Canonical combo for a QKeyEvent ("" for a lone modifier / unknown key)."""
    key = event.key()
    if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr,
               Qt.Key_CapsLock, Qt.Key_NumLock, Qt.Key_unknown):
        return ""
    mods = event.modifiers()
    text = event.text()
    if text in _SHIFTED:
        name = _SHIFTED[text]
    else:
        name = QKeySequence(key).toString(QKeySequence.PortableText)
    name = keys.canonical_key(name)
    if mods & Qt.KeypadModifier and name.isdigit():
        name = "kp" + name
    if not name:
        return ""
    # on macOS Qt swaps the two: ControlModifier is Cmd, MetaModifier is Ctrl
    ctrl, sup = (Qt.MetaModifier, Qt.ControlModifier) if _MAC else (Qt.ControlModifier, Qt.MetaModifier)
    parts = [m for flag, m in ((ctrl, "ctrl"), (Qt.AltModifier, "alt"),
                               (Qt.ShiftModifier, "shift"), (sup, "super")) if mods & flag]
    return keys.normalize_combo("+".join(parts + [name]))


class ShortcutRow(QWidget):
    """[ current shortcut ] [Registra] [✕]. Same contract as the GTK row."""

    def __init__(self, app, kind: str, get, put, owner, say=None) -> None:
        super().__init__()
        self.app, self.kind, self.get, self.put, self.owner = app, kind, get, put, owner
        self.say = say or (lambda text: None)
        self.recording = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel()
        self.record = QPushButton(_("Registra"))
        self.clear = QPushButton("✕")
        self.clear.setToolTip(_("Cancella"))
        self.clear.setFixedWidth(34)
        self.record.clicked.connect(self._start)
        self.clear.clicked.connect(self._clear)
        lay.addWidget(self.label, 1)
        lay.addWidget(self.record)
        lay.addWidget(self.clear)
        self.refresh()

    def _pretty(self, combo: str) -> str:
        shown = keys.pretty_combo(combo) if self.kind == "key" else keys.pretty_pad(combo)
        return shown or _("(nessuno)")

    def refresh(self) -> None:
        self.label.setText(self._pretty(self.get()))

    # -- recording --------------------------------------------------------
    def _start(self) -> None:
        if self.recording:
            return self._stop()
        self.recording = True
        if self.kind == "key":
            self.record.setText(_("Premi un tasto… (Esc annulla)"))
            QApplication.instance().installEventFilter(self)
            self.app.recording_key = True  # the key being recorded must not switch crosshair
        else:
            self.record.setText(_("Premi i pulsanti del controller…"))
            self.app.hotkeys.capture_pad(self._got)

    def _stop(self) -> None:
        if self.kind == "key":
            QApplication.instance().removeEventFilter(self)
            self.app.recording_key = False
        else:
            self.app.hotkeys.cancel_capture()
        self.recording = False
        self.record.setText(_("Registra"))

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if self.recording and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self._stop()
            else:
                combo = combo_from_event(event)
                if combo:
                    self._got(combo)
            return True  # swallow the key while recording
        return False

    def _got(self, combo: str) -> None:
        if not self.recording:
            return
        self._stop()
        who = self.owner(combo)
        if who:
            name = _("un'azione globale") if who.startswith("@") else f"«{who}»"
            self.say(_("{combo} è già usato da {who}.").format(combo=self._pretty(combo), who=name))
        else:
            self.put(combo)
            self.say("")
        self.refresh()

    def _clear(self) -> None:
        if self.recording:
            self._stop()
        self.put("")
        self.refresh()
