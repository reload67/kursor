"""The "Shortcuts" and "Settings" pages of the main window (Qt). Mixed into
SettingsWindow, which provides app, widgets, _refreshers, _say, _set, _spin…"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QColorDialog, QComboBox, QFontComboBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox, QStackedWidget,
    QVBoxLayout, QWidget,
)

from .. import __version__, keys, themes
from ..config import ACTION_LABELS, HOTKEY_ACTIONS, THEMES, clean_aim
from ..i18n import _
from .shortcuts import ShortcutRow

CATEGORIES = ("look", "position", "assistant", "general")


def _label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


def _page_box(title: str, subtitle: str = "") -> tuple[QScrollArea, QVBoxLayout]:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    inner = QWidget()
    box = QVBoxLayout(inner)
    box.setContentsMargins(18, 16, 18, 16)
    box.setSpacing(10)
    scroll.setWidget(inner)
    box.addWidget(_label(title, "pageTitle"))
    if subtitle:
        box.addWidget(_label(subtitle, "note", wrap=True))
    return scroll, box


def _card(parent: QVBoxLayout, title: str = "") -> QVBoxLayout:
    if title:
        parent.addWidget(_label(title.upper(), "sectionTitle"))
    card = QFrame()
    card.setObjectName("settingCard")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    parent.addWidget(card)
    return lay


def _setting(card: QVBoxLayout, name: str, desc: str, control) -> None:
    """One row of a settings card: name and description left, control right."""
    if card.count():
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: rgba(128,128,128,60);")
        card.addWidget(line)
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(12, 8, 12, 8)
    text = QVBoxLayout()
    text.setSpacing(1)
    text.addWidget(_label(name, "settingName"))
    if desc:
        text.addWidget(_label(desc, "note", wrap=True))
    lay.addLayout(text, 1)
    if isinstance(control, QWidget):
        lay.addWidget(control)
    else:
        lay.addLayout(control)
    card.addWidget(row)


class OptionPagesMixin:
    # =====================================================================
    # Shortcuts page
    # =====================================================================
    def _build_shortcuts_page(self) -> QWidget:
        scroll, box = _page_box(_("Scorciatoie"), _(
            "Mostra, nascondi o cambia mirino con un tasto della tastiera o un pulsante del controller. "
            "Kursor legge i tasti solo per confrontarli con le tue scorciatoie: non li salva né li invia."))
        card = _card(box)
        enabled = QCheckBox()
        enabled.toggled.connect(self._set_hotkeys_enabled)
        self._refreshers.append(lambda ch: enabled.setChecked(self.app.store.hotkeys_enabled))
        self.widgets["hotkeys_enabled"] = enabled
        _setting(card, _("Scorciatoie attive"), _("Spegnile per disattivare tutto in un colpo."), enabled)

        card = _card(box, _("Azioni"))
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(12, 10, 12, 10)
        card.addWidget(holder)
        for col, text in ((0, _("Azione")), (1, _("Tastiera")), (2, _("Controller"))):
            grid.addWidget(_label(text.upper(), "sectionTitle"), 0, col)
        for r, action in enumerate(HOTKEY_ACTIONS, start=1):
            grid.addWidget(QLabel(_(ACTION_LABELS[action])), r, 0)
            for col, kind in ((1, "key"), (2, "pad")):
                row = ShortcutRow(
                    self.app, kind,
                    get=lambda a=action, k=kind: self.app.store.hotkeys[a][k],
                    put=lambda combo, a=action, k=kind: self._put_global(a, k, combo),
                    owner=lambda combo, a=action, k=kind: self.app.store.hotkey_owner_global(k, combo, a),
                    say=self._say)
                grid.addWidget(row, r, col)
                self._refreshers.append(lambda ch, row=row: row.refresh())
                self.widgets[f"{action}_{kind}"] = row

        card = _card(box, _("Mira"))
        aim_mode = QComboBox()
        for mode, label in (("off", _("Non fare niente")), ("hide", _("Nascondi il mirino")),
                            ("swap", _("Mostra un altro mirino"))):
            aim_mode.addItem(label, mode)
        aim_mode.currentIndexChanged.connect(lambda _i: self._set_aim(mode=aim_mode.currentData()))
        self.widgets["aim_mode"] = aim_mode
        _setting(card, _("Quando miri"), _(
            "Mentre tieni premuto il tasto destro del mouse (o il pulsante del controller scelto qui sotto)."),
            aim_mode)
        aim_profile = QComboBox()
        aim_profile.currentIndexChanged.connect(
            lambda _i: self._set_aim(profile=aim_profile.currentData() or ""))
        self.widgets["aim_profile"] = aim_profile
        _setting(card, _("Mirino mentre miri"),
                 _("Usato con «Mostra un altro mirino», per esempio un mirino da cecchino."), aim_profile)
        aim_mouse = QCheckBox()
        aim_mouse.toggled.connect(lambda on: self._set_aim(mouse=on))
        self.widgets["aim_mouse"] = aim_mouse
        _setting(card, _("Tasto destro del mouse"), _("Su Linux serve il gruppo «input», come per la tastiera."),
                 aim_mouse)
        aim_pad = QComboBox()
        aim_pad.addItem(_("(nessuno)"), "")
        for button in keys.PAD_BUTTONS:
            aim_pad.addItem(keys.pretty_pad(button), button)
        aim_pad.currentIndexChanged.connect(lambda _i: self._set_aim(pad=aim_pad.currentData() or ""))
        self.widgets["aim_pad"] = aim_pad
        _setting(card, _("Pulsante del controller"), _("Di solito LT, il grilletto per mirare."), aim_pad)

        def refresh_aim(_ch):
            aim = self.app.store.aim
            aim_mode.setCurrentIndex(aim_mode.findData(aim["mode"]))
            aim_profile.setCurrentIndex(aim_profile.findData(aim["profile"]))
            aim_mouse.setChecked(aim["mouse"])
            aim_pad.setCurrentIndex(aim_pad.findData(aim["pad"]))
            aim_profile.setEnabled(aim["mode"] == "swap")

        self._refreshers.append(refresh_aim)

        card = _card(box, _("Mirini"))
        holder = QWidget()
        self.profile_grid = QGridLayout(holder)
        self.profile_grid.setContentsMargins(12, 10, 12, 10)
        card.addWidget(holder)
        self._profile_rows: list[ShortcutRow] = []

        self.hotkey_status_label = _label("", "note", wrap=True)
        box.addWidget(self.hotkey_status_label)
        self._refreshers.append(lambda ch: self.hotkey_status_label.setText(self.app.hotkey_status()))
        box.addStretch(1)
        return scroll

    def _rebuild_profile_shortcuts(self) -> None:
        grid = self.profile_grid
        while grid.count():
            item = grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._profile_rows = []
        for col, text in ((0, _("Mirino")), (1, _("Tastiera")), (2, _("Controller"))):
            grid.addWidget(_label(text.upper(), "sectionTitle"), 0, col)
        for r, name in enumerate(self.app.store.names(), start=1):
            lbl = QLabel(name)
            lbl.setMinimumWidth(150)
            grid.addWidget(lbl, r, 0)
            for col, kind in ((1, "key"), (2, "pad")):
                field = "hotkey" if kind == "key" else "pad_button"
                row = ShortcutRow(
                    self.app, kind,
                    get=lambda n=name, f=field: getattr(self.app.store.profiles[n], f)
                    if n in self.app.store.profiles else "",
                    put=lambda combo, n=name, f=field: self._put_profile(n, f, combo),
                    owner=lambda combo, n=name, k=kind: self.app.store.hotkey_owner(k, combo, ignore=n),
                    say=self._say)
                grid.addWidget(row, r, col)
                self._profile_rows.append(row)
                self.widgets[f"{kind}:{name}"] = row

    def _refresh_profile_shortcuts(self) -> None:
        for row in getattr(self, "_profile_rows", []):
            row.refresh()

    def _put_profile(self, name: str, field: str, combo: str) -> None:
        ch = self.app.store.profiles.get(name)
        if ch is None:
            return
        setattr(ch, field, combo)
        self.app.changed()
        self._refresh_card(name)
        if name == self.app.store.active:
            self.widgets[field].refresh()

    def _put_global(self, action: str, kind: str, combo: str) -> None:
        self.app.store.hotkeys[action][kind] = combo
        self.app.hotkeys_changed()

    def _set_hotkeys_enabled(self, on: bool) -> None:
        if not self._loading:
            self.app.store.hotkeys_enabled = on
            self.app.hotkeys_changed()

    def _set_aim(self, **changes) -> None:
        if self._loading:
            return
        self.app.store.aim = clean_aim({**self.app.store.aim, **changes})
        self.widgets["aim_profile"].setEnabled(self.app.store.aim["mode"] == "swap")
        self.app.hotkeys_changed()

    # =====================================================================
    # Settings page: categories on the left, options on the right
    # =====================================================================
    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        nav = QWidget()
        nav.setObjectName("subnav")
        nav.setAttribute(Qt.WA_StyledBackground, True)
        nav.setFixedWidth(200)
        nl = QVBoxLayout(nav)
        nl.setContentsMargins(12, 14, 12, 12)
        nl.setSpacing(2)
        nl.addWidget(_label(_("Categorie").upper(), "sectionTitle"))
        self.settings_stack = QStackedWidget()
        self._categories: dict[str, QWidget] = {}
        group = QButtonGroup(nav)
        for cat, label, builder in (("look", _("Aspetto"), self._look_page),
                                    ("position", _("Posizione e monitor"), self._position_page),
                                    ("assistant", _("Assistente"), self._assistant_page),
                                    ("general", _("Generale"), self._general_page)):
            btn = QPushButton(label)
            btn.setObjectName("subnavButton")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _c=False, c=cat: self._show_category(c))
            group.addButton(btn)
            self.widgets[f"cat_{cat}"] = btn
            nl.addWidget(btn)
            widget = builder()
            self._categories[cat] = widget
            self.settings_stack.addWidget(widget)
        nl.addStretch(1)
        lay.addWidget(nav)
        lay.addWidget(self.settings_stack, 1)
        self._show_category(getattr(self.app, "settings_category", "look"))
        return page

    def _show_category(self, cat: str) -> None:
        cat = cat if cat in CATEGORIES else "look"
        self.app.settings_category = cat
        self.settings_stack.setCurrentWidget(self._categories[cat])
        self.widgets[f"cat_{cat}"].setChecked(True)

    def open_settings_category(self, cat: str) -> None:
        self._show_category(cat)
        self.show_page("settings")

    # -- look -------------------------------------------------------------
    def _look_page(self) -> QWidget:
        scroll, box = _page_box(_("Aspetto"), _("Tema, colori e carattere delle finestre di Kursor."))
        ui, card = self.app.store.ui, _card(box)
        theme = QComboBox()
        for t in THEMES:
            theme.addItem(_(themes.THEME_LABELS[t]) if t == "system" else themes.THEME_LABELS[t], t)
        theme.setCurrentIndex(theme.findData(ui["theme"]))
        theme.currentIndexChanged.connect(lambda _i: self._ui(theme=theme.currentData()))
        _setting(card, _("Tema"), _("Ember è scuro con accento arancione."), theme)

        accent_row = QHBoxLayout()
        accent = QPushButton(ui["accent"] or themes.PALETTES.get(ui["theme"], themes.PALETTES["ember"])["g1"])
        reset = QPushButton(_("Predefinito"))

        def pick() -> None:
            c = QColorDialog.getColor(QColor(accent.text()), self.win, _("Scegli un colore"))
            if c.isValid():
                accent.setText(c.name())
                self._ui(accent=c.name())

        accent.clicked.connect(pick)
        reset.clicked.connect(lambda: self._ui(accent=""))
        accent_row.addWidget(accent)
        accent_row.addWidget(reset)
        _setting(card, _("Colore accento"), _("Pulsanti, selezione e dettagli."), accent_row)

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
        _setting(card, _("Carattere"), "", font)
        size = QSpinBox()
        size.setRange(8, 20)
        size.setValue(ui["font_size"])
        size.valueChanged.connect(lambda v: self._ui(font_size=v))
        _setting(card, _("Dimensione testo"), "", size)
        radius = QSpinBox()
        radius.setRange(0, 20)
        radius.setValue(ui["radius"])
        radius.valueChanged.connect(lambda v: self._ui(radius=v))
        _setting(card, _("Angoli arrotondati"), "", radius)
        for k, w in (("theme", theme), ("accent", accent), ("accent_reset", reset),
                     ("font", font), ("font_size", size), ("radius", radius)):
            self.widgets[k] = w
        box.addStretch(1)
        return scroll

    def _ui(self, **kw) -> None:
        if not self._loading:
            self.app.set_ui(**kw)

    # -- position ------------------------------------------------------------
    def _position_page(self) -> QWidget:
        scroll, box = _page_box(_("Posizione e monitor"))
        self.position_note = _label("", "note", wrap=True)
        box.addWidget(self.position_note)
        self._refreshers.append(lambda ch: self.position_note.setText(
            _("Valgono per il mirino attivo: «{name}».").format(name=self.app.store.active)))
        card = _card(box)
        for field, name, desc, minus, plus in (
                ("offset_x", _("Posizione X"), _("Spostamento orizzontale dal centro, in pixel."), "◀", "▶"),
                ("offset_y", _("Posizione Y"), _("Spostamento verticale dal centro, in pixel."), "▲", "▼")):
            spin = self._spin(field)
            spin.setMinimumWidth(80)
            row = QHBoxLayout()
            down, up = QPushButton(minus), QPushButton(plus)
            for b in (down, up):
                b.setFixedWidth(34)
            down.clicked.connect(lambda _c=False, s=spin: s.stepDown())
            up.clicked.connect(lambda _c=False, s=spin: s.stepUp())
            reset = QPushButton("↺")
            reset.setFixedWidth(34)
            reset.setToolTip(_("Al centro"))
            reset.clicked.connect(lambda _c=False, s=spin: s.setValue(0))
            self.widgets[f"{field}_reset"] = reset
            for w in (down, spin, up, reset):
                row.addWidget(w)
            _setting(card, name, desc, row)
        monitor = self._monitor_combo()
        _setting(card, _("Monitor"), _("Su quale schermo appare il mirino."), monitor)
        apply_all = QPushButton(_("Applica a tutti"))
        apply_all.clicked.connect(self._on_apply_all)
        self.widgets["apply_all"] = apply_all
        _setting(card, _("Tutti i mirini"), _("Copia posizione e monitor di questo mirino su tutti gli altri."),
                 apply_all)
        box.addStretch(1)
        return scroll

    def _on_apply_all(self, *_a) -> None:
        n = self.app.store.apply_position_to_all()
        self.app.changed()
        self._say(_("Posizione copiata su {n} mirini.").format(n=n))

    # -- assistant ---------------------------------------------------------
    def _assistant_page(self) -> QWidget:
        scroll, box = _page_box(_("Assistente"), _(
            "In modalità Claude il testo che scrivi e le impostazioni del mirino attuale vengono inviati "
            "all'API di Anthropic. La chiave resta nel tuo config.json (oppure usa la variabile "
            "ANTHROPIC_API_KEY). In modalità Locale non esce nulla dal computer."))
        ai, card = self.app.store.ai, _card(box)
        mode = QComboBox()
        mode.addItem(_("Locale (offline, regole integrate)"), "local")
        mode.addItem(_("Claude (online, serve una chiave API)"), "claude")
        mode.setCurrentIndex(mode.findData(ai["mode"]))
        mode.currentIndexChanged.connect(lambda _i: self._ai(mode=mode.currentData()))
        _setting(card, _("Modalità"), "", mode)
        key = QLineEdit(ai["api_key"])
        key.setEchoMode(QLineEdit.Password)
        key.setPlaceholderText("sk-ant-…")
        key.setMinimumWidth(240)
        key.textChanged.connect(lambda t: self._ai(api_key=t.strip()))
        _setting(card, _("Chiave API"), "", key)
        model = QLineEdit(ai["model"])
        model.setMinimumWidth(240)
        model.textChanged.connect(lambda t: self._ai(model=t.strip()))
        _setting(card, _("Modello"), "", model)
        open_chat = QPushButton(_("Apri l'assistente"))
        open_chat.setObjectName("accent")
        open_chat.clicked.connect(lambda *_a: self.app.open_chat())
        row = QHBoxLayout()
        row.addWidget(open_chat)
        row.addStretch(1)
        box.addLayout(row)
        for k, w in (("ai_mode", mode), ("ai_key", key), ("ai_model", model)):
            self.widgets[k] = w
        box.addStretch(1)
        return scroll

    def _ai(self, **kw) -> None:
        if not self._loading:
            self.app.set_ai(**kw)

    # -- general -----------------------------------------------------------
    def _general_page(self) -> QWidget:
        scroll, box = _page_box(_("Generale"))
        card = _card(box)
        lang = QComboBox()
        for code, label in (("auto", _("Automatica (sistema)")), ("it", "Italiano"), ("en", "English")):
            lang.addItem(label, code)
        lang.currentIndexChanged.connect(lambda _i: self._on_language(lang.currentData()))
        self._refreshers.append(lambda ch: lang.setCurrentIndex(lang.findData(self.app.store.language)))
        self.widgets["language"] = lang
        _setting(card, _("Lingua"), "", lang)
        restore = QPushButton(_("Ripristina"))
        restore.clicked.connect(self._on_restore)
        self.widgets["restore"] = restore
        _setting(card, _("Mirini di esempio"), _("Rimette i preset che hai cancellato."), restore)
        _setting(card, _("Versione"), _("Per aggiornare scrivi «kursor update» nel terminale."),
                 _label(f"Kursor {__version__}", "kbd"))
        quit_btn = QPushButton(_("Chiudi il programma"))
        quit_btn.clicked.connect(lambda *_: self.app.quit())
        self.widgets["quit_app"] = quit_btn
        _setting(card, _("Chiudi Kursor"), _("Il mirino sparisce finché non riavvii Kursor."), quit_btn)
        box.addStretch(1)
        return scroll

    def _on_language(self, choice) -> None:
        if not self._loading and choice and choice != self.app.store.language:
            self.app.set_language(choice)
