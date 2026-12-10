"""App options (Qt): look (theme, accent, font), global shortcuts, assistant."""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QFontComboBox, QFormLayout, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from .. import themes
from ..config import ACTION_LABELS, HOTKEY_ACTIONS, THEMES
from ..i18n import _
from .shortcuts import ShortcutRow


class OptionsDialog:
    def __init__(self, app, parent: QWidget) -> None:
        self.app = app
        self.widgets: dict[str, QWidget] = {}
        self._loading = True
        dlg = self.dlg = QDialog(parent)
        dlg.setWindowTitle(_("Aspetto e opzioni"))
        dlg.setStyleSheet(app._qss)
        dlg.resize(580, 460)
        lay = QVBoxLayout(dlg)
        tabs = self.tabs = QTabWidget()
        tabs.addTab(self._look_page(), _("Aspetto"))
        tabs.addTab(self._shortcuts_page(), _("Scorciatoie"))
        tabs.addTab(self._assistant_page(), _("Assistente"))
        lay.addWidget(tabs)
        close = QPushButton(_("Chiudi"))
        close.clicked.connect(dlg.close)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        self._loading = False

    def show(self) -> None:
        self.dlg.show()

    # -- look -------------------------------------------------------------
    def _look_page(self) -> QWidget:
        ui = self.app.store.ui
        page = QWidget()
        form = QFormLayout(page)
        theme = QComboBox()
        for t in THEMES:
            theme.addItem(_(themes.THEME_LABELS[t]) if t == "system" else themes.THEME_LABELS[t], t)
        theme.setCurrentIndex(theme.findData(ui["theme"]))
        theme.currentIndexChanged.connect(lambda _i: self._ui(theme=theme.currentData()))
        form.addRow(_("Tema"), theme)

        accent_row = QWidget()
        al = QHBoxLayout(accent_row)
        al.setContentsMargins(0, 0, 0, 0)
        accent = QPushButton(ui["accent"] or themes.PALETTES.get(ui["theme"], themes.PALETTES["aurora"])["g1"])
        reset = QPushButton(_("Predefinito"))

        def pick() -> None:
            c = QColorDialog.getColor(QColor(accent.text()), self.dlg, _("Scegli un colore"))
            if c.isValid():
                accent.setText(c.name())
                self._ui(accent=c.name())

        accent.clicked.connect(pick)
        reset.clicked.connect(lambda: self._ui(accent=""))
        al.addWidget(accent, 1)
        al.addWidget(reset)
        form.addRow(_("Colore accento"), accent_row)

        font = QFontComboBox()
        font.setEditable(True)
        font.insertItem(0, _("(predefinito)"))
        font.setCurrentIndex(0)
        if ui["font"]:
            font.setCurrentText(ui["font"])

        def font_changed(_i=0) -> None:
            self._ui(font="" if font.currentIndex() == 0 and font.currentText() == _("(predefinito)")
                     else font.currentText().strip())

        font.activated.connect(font_changed)
        font.lineEdit().editingFinished.connect(font_changed)
        form.addRow(_("Carattere"), font)
        size = QSpinBox()
        size.setRange(8, 20)
        size.setValue(ui["font_size"])
        size.valueChanged.connect(lambda v: self._ui(font_size=v))
        form.addRow(_("Dimensione testo"), size)
        radius = QSpinBox()
        radius.setRange(0, 20)
        radius.setValue(ui["radius"])
        radius.valueChanged.connect(lambda v: self._ui(radius=v))
        form.addRow(_("Angoli arrotondati"), radius)
        for k, w in (("theme", theme), ("accent", accent), ("accent_reset", reset),
                     ("font", font), ("font_size", size), ("radius", radius)):
            self.widgets[k] = w
        return page

    def _ui(self, **kw) -> None:
        if not self._loading:
            self.app.set_ui(**kw)
            self.dlg.setStyleSheet(self.app._qss)

    # -- shortcuts -------------------------------------------------------
    def _shortcuts_page(self) -> QWidget:
        page = QWidget()
        g = QGridLayout(page)
        enabled = QCheckBox(_("Scorciatoie attive"))
        enabled.setChecked(self.app.store.hotkeys_enabled)
        enabled.toggled.connect(self._set_enabled)
        self.widgets["hotkeys_enabled"] = enabled
        g.addWidget(enabled, 0, 0, 1, 3)
        g.addWidget(QLabel(_("Tastiera")), 1, 1)
        g.addWidget(QLabel(_("Controller")), 1, 2)
        self.msg = QLabel()
        self.msg.setObjectName("note")
        self.msg.setWordWrap(True)
        r = 1
        for action in HOTKEY_ACTIONS:
            r += 1
            g.addWidget(QLabel(_(ACTION_LABELS[action])), r, 0)
            for col, kind in ((1, "key"), (2, "pad")):
                row = ShortcutRow(
                    self.app, kind,
                    get=lambda a=action, k=kind: self.app.store.hotkeys[a][k],
                    put=lambda combo, a=action, k=kind: self._put(a, k, combo),
                    owner=lambda combo, a=action, k=kind: self.app.store.hotkey_owner_global(k, combo, a),
                    say=self.msg.setText)
                g.addWidget(row, r, col)
                self.widgets[f"{action}_{kind}"] = row
        note = QLabel(_(
            "Le scorciatoie di un mirino si impostano nella finestra principale (riga «Tasto» e «Controller»). "
            "Kursor legge i tasti solo per confrontarli con le tue scorciatoie: non li salva né li invia."))
        note.setObjectName("note")
        note.setWordWrap(True)
        self.status = QLabel(self.app.hotkey_status())
        self.status.setWordWrap(True)
        g.addWidget(note, r + 1, 0, 1, 3)
        g.addWidget(self.status, r + 2, 0, 1, 3)
        g.addWidget(self.msg, r + 3, 0, 1, 3)
        g.setRowStretch(r + 4, 1)
        return page

    def _put(self, action: str, kind: str, combo: str) -> None:
        self.app.store.hotkeys[action][kind] = combo
        self.app.hotkeys_changed()

    def _set_enabled(self, on: bool) -> None:
        if not self._loading:
            self.app.store.hotkeys_enabled = on
            self.app.hotkeys_changed()

    # -- assistant ---------------------------------------------------------
    def _assistant_page(self) -> QWidget:
        ai = self.app.store.ai
        page = QWidget()
        form = QFormLayout(page)
        mode = QComboBox()
        mode.addItem(_("Locale (offline, regole integrate)"), "local")
        mode.addItem(_("Claude (online, serve una chiave API)"), "claude")
        mode.setCurrentIndex(mode.findData(ai["mode"]))
        mode.currentIndexChanged.connect(lambda _i: self._ai(mode=mode.currentData()))
        form.addRow(_("Modalità"), mode)
        key = QLineEdit(ai["api_key"])
        key.setEchoMode(QLineEdit.Password)
        key.setPlaceholderText("sk-ant-…")
        key.textChanged.connect(lambda t: self._ai(api_key=t.strip()))
        form.addRow(_("Chiave API"), key)
        model = QLineEdit(ai["model"])
        model.textChanged.connect(lambda t: self._ai(model=t.strip()))
        form.addRow(_("Modello"), model)
        note = QLabel(_(
            "In modalità Claude il testo che scrivi e le impostazioni del mirino attuale vengono inviati "
            "all'API di Anthropic. La chiave resta nel tuo config.json (oppure usa la variabile "
            "ANTHROPIC_API_KEY). In modalità Locale non esce nulla dal computer."))
        note.setObjectName("note")
        note.setWordWrap(True)
        form.addRow(note)
        for k, w in (("ai_mode", mode), ("ai_key", key), ("ai_model", model)):
            self.widgets[k] = w
        return page

    def _ai(self, **kw) -> None:
        if not self._loading:
            self.app.set_ai(**kw)
