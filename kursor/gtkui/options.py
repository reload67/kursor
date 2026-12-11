"""The "Shortcuts" and "Settings" pages of the main window (GTK). Mixed into
SettingsWindow, which provides app, widgets, _refreshers, _say, _set, _spin…"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk, Pango  # noqa: E402

from .. import __version__, keys, themes  # noqa: E402
from ..config import ACTION_LABELS, HOTKEY_ACTIONS, THEMES  # noqa: E402
from ..i18n import _  # noqa: E402
from . import style  # noqa: E402
from .shortcuts import ShortcutRow  # noqa: E402

CATEGORIES = ("look", "position", "assistant", "general")


def _cls(widget: Gtk.Widget, *names: str) -> Gtk.Widget:
    for n in names:
        widget.get_style_context().add_class(n)
    return widget


def _rgba(hex_color: str) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.parse(hex_color)
    return c


def _page_box(title: str, subtitle: str = "") -> tuple[Gtk.ScrolledWindow, Gtk.Box]:
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    box.set_border_width(18)
    scroll.add(box)
    box.pack_start(_cls(Gtk.Label(label=title, xalign=0), "page-title"), False, False, 0)
    if subtitle:
        box.pack_start(_cls(Gtk.Label(label=subtitle, xalign=0, wrap=True), "note"), False, False, 0)
    return scroll, box


def _card(parent: Gtk.Box, title: str = "") -> Gtk.Box:
    if title:
        parent.pack_start(_cls(Gtk.Label(label=title.upper(), xalign=0), "section-title"),
                          False, False, 6)
    card = _cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "setting-card")
    parent.pack_start(card, False, False, 0)
    return card


def _setting(card: Gtk.Box, name: str, desc: str, control: Gtk.Widget) -> Gtk.Widget:
    """One row of a settings card: name and description left, control right."""
    if card.get_children():
        card.pack_start(Gtk.Separator(), False, False, 0)
    row = Gtk.Box(spacing=16)
    row.set_border_width(10)
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
    text.pack_start(_cls(Gtk.Label(label=name, xalign=0), "setting-name"), False, False, 0)
    if desc:
        text.pack_start(_cls(Gtk.Label(label=desc, xalign=0, wrap=True, max_width_chars=50),
                             "note"), False, False, 0)
    row.pack_start(text, True, True, 0)
    control.set_valign(Gtk.Align.CENTER)
    row.pack_end(control, False, False, 0)
    card.pack_start(row, False, False, 0)
    return row


class OptionPagesMixin:
    # =====================================================================
    # Shortcuts page
    # =====================================================================
    def _build_shortcuts_page(self) -> Gtk.Widget:
        scroll, box = _page_box(_("Scorciatoie"), _(
            "Mostra, nascondi o cambia mirino con un tasto della tastiera o un pulsante del controller. "
            "Kursor legge i tasti solo per confrontarli con le tue scorciatoie: non li salva né li invia."))
        card = _card(box)
        enabled = Gtk.Switch()
        enabled.connect("notify::active", lambda w, _p: self._set_hotkeys_enabled(w.get_active()))
        self._refreshers.append(lambda ch: enabled.set_active(self.app.store.hotkeys_enabled))
        self.widgets["hotkeys_enabled"] = enabled
        _setting(card, _("Scorciatoie attive"), _("Spegnile per disattivare tutto in un colpo."), enabled)

        card = _card(box, _("Azioni"))
        grid = Gtk.Grid(column_spacing=14, row_spacing=8)
        grid.set_border_width(12)
        card.pack_start(grid, False, False, 0)
        for col, text in ((0, _("Azione")), (1, _("Tastiera")), (2, _("Controller"))):
            grid.attach(_cls(Gtk.Label(label=text.upper(), xalign=0), "section-title"), col, 0, 1, 1)
        for r, action in enumerate(HOTKEY_ACTIONS, start=1):
            lbl = Gtk.Label(label=_(ACTION_LABELS[action]), xalign=0)
            lbl.set_size_request(170, -1)
            grid.attach(lbl, 0, r, 1, 1)
            for col, kind in ((1, "key"), (2, "pad")):
                row = ShortcutRow(
                    self.app, kind,
                    get=lambda a=action, k=kind: self.app.store.hotkeys[a][k],
                    put=lambda combo, a=action, k=kind: self._put_global(a, k, combo),
                    owner=lambda combo, a=action, k=kind: self.app.store.hotkey_owner_global(k, combo, a),
                    say=self._say)
                row.set_hexpand(True)
                grid.attach(row, col, r, 1, 1)
                self._refreshers.append(lambda ch, row=row: row.refresh())
                self.widgets[f"{action}_{kind}"] = row

        card = _card(box, _("Mira"))
        aim_mode = Gtk.ComboBoxText()
        for mode, label in (("off", _("Non fare niente")), ("hide", _("Nascondi il mirino")),
                            ("swap", _("Mostra un altro mirino"))):
            aim_mode.append(mode, label)
        aim_mode.connect("changed", lambda w: self._set_aim(mode=w.get_active_id()))
        self.widgets["aim_mode"] = aim_mode
        _setting(card, _("Quando miri"), _(
            "Mentre tieni premuto il tasto destro del mouse (o il pulsante del controller scelto qui sotto)."),
            aim_mode)
        aim_profile = Gtk.ComboBoxText()
        aim_profile.connect("changed", lambda w: self._set_aim(profile=w.get_active_id() or ""))
        self.widgets["aim_profile"] = aim_profile
        _setting(card, _("Mirino mentre miri"), _("Usato con «Mostra un altro mirino», per esempio un mirino da cecchino."),
                 aim_profile)
        aim_mouse = Gtk.Switch()
        aim_mouse.connect("notify::active", lambda w, _p: self._set_aim(mouse=w.get_active()))
        self.widgets["aim_mouse"] = aim_mouse
        _setting(card, _("Tasto destro del mouse"), _("Su Linux serve il gruppo «input», come per la tastiera."),
                 aim_mouse)
        aim_pad = Gtk.ComboBoxText()
        aim_pad.append("", _("(nessuno)"))
        for button in keys.PAD_BUTTONS:
            aim_pad.append(button, keys.pretty_pad(button))
        aim_pad.connect("changed", lambda w: self._set_aim(pad=w.get_active_id() or ""))
        self.widgets["aim_pad"] = aim_pad
        _setting(card, _("Pulsante del controller"), _("Di solito LT, il grilletto per mirare."), aim_pad)

        def refresh_aim(_ch):
            aim = self.app.store.aim
            aim_mode.set_active_id(aim["mode"])
            if aim["profile"] in self.app.store.profiles:
                aim_profile.set_active_id(aim["profile"])
            else:
                aim_profile.set_active(-1)
            aim_mouse.set_active(aim["mouse"])
            aim_pad.set_active_id(aim["pad"])
            aim_profile.set_sensitive(aim["mode"] == "swap")

        self._refreshers.append(refresh_aim)

        card = _card(box, _("Mirini"))
        self.profile_grid = Gtk.Grid(column_spacing=14, row_spacing=8)
        self.profile_grid.set_border_width(12)
        card.pack_start(self.profile_grid, False, False, 0)
        self._profile_rows: list[ShortcutRow] = []

        self.hotkey_status_label = _cls(Gtk.Label(xalign=0, wrap=True), "note")
        box.pack_start(self.hotkey_status_label, False, False, 4)
        self._refreshers.append(lambda ch: self.hotkey_status_label.set_text(self.app.hotkey_status()))
        return scroll

    def _rebuild_profile_shortcuts(self) -> None:
        grid = self.profile_grid
        for child in grid.get_children():
            grid.remove(child)
        self._profile_rows = []
        for col, text in ((0, _("Mirino")), (1, _("Tastiera")), (2, _("Controller"))):
            grid.attach(_cls(Gtk.Label(label=text.upper(), xalign=0), "section-title"), col, 0, 1, 1)
        for r, name in enumerate(self.app.store.names(), start=1):
            lbl = Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=22)
            lbl.set_size_request(170, -1)
            grid.attach(lbl, 0, r, 1, 1)
            for col, kind in ((1, "key"), (2, "pad")):
                field = "hotkey" if kind == "key" else "pad_button"
                row = ShortcutRow(
                    self.app, kind,
                    get=lambda n=name, f=field: getattr(self.app.store.profiles[n], f)
                    if n in self.app.store.profiles else "",
                    put=lambda combo, n=name, f=field: self._put_profile(n, f, combo),
                    owner=lambda combo, n=name, k=kind: self.app.store.hotkey_owner(k, combo, ignore=n),
                    say=self._say)
                row.set_hexpand(True)
                grid.attach(row, col, r, 1, 1)
                self._profile_rows.append(row)
                self.widgets[f"{kind}:{name}"] = row
        grid.show_all()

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
        from ..config import clean_aim

        self.app.store.aim = clean_aim({**self.app.store.aim, **changes})
        self.widgets["aim_profile"].set_sensitive(self.app.store.aim["mode"] == "swap")
        self.app.hotkeys_changed()

    # =====================================================================
    # Settings page: categories on the left, options on the right
    # =====================================================================
    def _build_settings_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        nav = _cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2), "subnav")
        nav.set_border_width(12)
        nav.set_size_request(200, -1)
        nav.pack_start(_cls(Gtk.Label(label=_("Categorie").upper(), xalign=0), "section-title"),
                       False, False, 6)
        self.settings_stack = Gtk.Stack()
        self._subnav: dict[str, Gtk.ToggleButton] = {}
        for cat, label, icon, builder in (
                ("look", _("Aspetto"), "applications-graphics-symbolic", self._look_page),
                ("position", _("Posizione e monitor"), "video-display-symbolic", self._position_page),
                ("assistant", _("Assistente"), "dialog-information-symbolic", self._assistant_page),
                ("general", _("Generale"), "preferences-other-symbolic", self._general_page)):
            btn = self._nav_button(label, icon)
            btn.connect("toggled", self._on_subnav, cat)
            self._subnav[cat] = btn
            self.widgets[f"cat_{cat}"] = btn
            nav.pack_start(btn, False, False, 0)
            self.settings_stack.add_named(builder(), cat)
        page.pack_start(nav, False, False, 0)
        page.pack_start(self.settings_stack, True, True, 0)
        self._show_category(getattr(self.app, "settings_category", "look"))
        return page

    def _show_category(self, cat: str) -> None:
        cat = cat if cat in CATEGORIES else "look"
        self.app.settings_category = cat
        self.settings_stack.set_visible_child_name(cat)
        self._loading_nav = True
        for name, btn in self._subnav.items():
            btn.set_active(name == cat)
        self._loading_nav = False

    def open_settings_category(self, cat: str) -> None:
        self._show_category(cat)
        self.show_page("settings")

    def _on_subnav(self, btn: Gtk.ToggleButton, cat: str) -> None:
        if self._loading_nav:
            return
        if btn.get_active():
            self._show_category(cat)
        elif self.settings_stack.get_visible_child_name() == cat:
            self._loading_nav = True
            btn.set_active(True)
            self._loading_nav = False

    # -- look -------------------------------------------------------------
    def _look_page(self) -> Gtk.Widget:
        scroll, box = _page_box(_("Aspetto"), _("Tema, colori e carattere delle finestre di Kursor."))
        ui, card = self.app.store.ui, _card(box)
        theme = Gtk.ComboBoxText()
        for t in THEMES:
            theme.append(t, _(themes.THEME_LABELS[t]) if t == "system" else themes.THEME_LABELS[t])
        theme.set_active_id(ui["theme"])
        theme.connect("changed", lambda w: self._ui(theme=w.get_active_id()))
        _setting(card, _("Tema"), _("Ember è scuro con accento arancione."), theme)

        accent_row = Gtk.Box(spacing=6)
        accent = Gtk.ColorButton()
        accent.set_use_alpha(False)
        accent.set_rgba(_rgba(ui["accent"] or themes.PALETTES.get(ui["theme"], themes.PALETTES["ember"])["g1"]))
        accent.connect("color-set", lambda w: self._ui(accent="#%02x%02x%02x" % tuple(
            round(v * 255) for v in (w.get_rgba().red, w.get_rgba().green, w.get_rgba().blue))))
        reset = Gtk.Button(label=_("Predefinito"))
        reset.connect("clicked", lambda *_a: self._ui(accent=""))
        accent_row.pack_start(accent, False, False, 0)
        accent_row.pack_start(reset, False, False, 0)
        _setting(card, _("Colore accento"), _("Pulsanti, selezione e dettagli."), accent_row)

        font = Gtk.ComboBoxText.new_with_entry()
        font.append("", _("(predefinito)"))
        for fam in style.font_families():
            font.append(fam, fam)
        font.set_active_id(ui["font"] if ui["font"] else "")
        font.connect("changed", lambda w: self._font(w))
        font.set_size_request(220, -1)
        _setting(card, _("Carattere"), "", font)
        size = Gtk.SpinButton.new_with_range(8, 20, 1)
        size.set_value(ui["font_size"])
        size.connect("value-changed", lambda w: self._ui(font_size=int(w.get_value())))
        _setting(card, _("Dimensione testo"), "", size)
        radius = Gtk.SpinButton.new_with_range(0, 20, 1)
        radius.set_value(ui["radius"])
        radius.connect("value-changed", lambda w: self._ui(radius=int(w.get_value())))
        _setting(card, _("Angoli arrotondati"), "", radius)
        for k, w in (("theme", theme), ("accent", accent), ("accent_reset", reset),
                     ("font", font), ("font_size", size), ("radius", radius)):
            self.widgets[k] = w
        return scroll

    def _font(self, combo: Gtk.ComboBoxText) -> None:
        name = combo.get_active_id()
        if name is None:               # typed by hand
            name = (combo.get_active_text() or "").strip()
        self._ui(font=name)

    def _ui(self, **kw) -> None:
        if not self._loading:
            self.app.set_ui(**kw)

    # -- position ------------------------------------------------------------
    def _position_page(self) -> Gtk.Widget:
        scroll, box = _page_box(_("Posizione e monitor"))
        self.position_note = _cls(Gtk.Label(xalign=0, wrap=True), "note")
        box.pack_start(self.position_note, False, False, 0)
        self._refreshers.append(lambda ch: self.position_note.set_text(
            _("Valgono per il mirino attivo: «{name}».").format(name=self.app.store.active)))
        card = _card(box)
        for field, name, desc, minus, plus in (
                ("offset_x", _("Posizione X"), _("Spostamento orizzontale dal centro, in pixel."), "◀", "▶"),
                ("offset_y", _("Posizione Y"), _("Spostamento verticale dal centro, in pixel."), "▲", "▼")):
            spin = self._spin(field)
            spin.set_hexpand(False)
            spin.set_width_chars(6)
            row = Gtk.Box(spacing=4)
            for text, step in ((minus, Gtk.SpinType.STEP_BACKWARD), (None, None),
                               (plus, Gtk.SpinType.STEP_FORWARD)):
                if text is None:
                    row.pack_start(spin, False, False, 0)
                    continue
                b = Gtk.Button(label=text)
                b.connect("clicked", lambda _b, s=spin, st=step: s.spin(st, 1))
                row.pack_start(b, False, False, 0)
            reset = Gtk.Button(label="↺")
            reset.set_tooltip_text(_("Al centro"))
            reset.connect("clicked", lambda _b, s=spin: s.set_value(0))
            row.pack_start(reset, False, False, 0)
            self.widgets[f"{field}_reset"] = reset
            _setting(card, name, desc, row)
        monitor = self._monitor_combo()
        monitor.set_size_request(240, -1)
        _setting(card, _("Monitor"), _("Su quale schermo appare il mirino."), monitor)
        apply_all = Gtk.Button(label=_("Applica a tutti"))
        apply_all.connect("clicked", self._on_apply_all)
        self.widgets["apply_all"] = apply_all
        _setting(card, _("Tutti i mirini"), _("Copia posizione e monitor di questo mirino su tutti gli altri."),
                 apply_all)
        return scroll

    def _on_apply_all(self, _btn) -> None:
        n = self.app.store.apply_position_to_all()
        self.app.changed()
        self._say(_("Posizione copiata su {n} mirini.").format(n=n))

    # -- assistant ---------------------------------------------------------
    def _assistant_page(self) -> Gtk.Widget:
        scroll, box = _page_box(_("Assistente"), _(
            "In modalità Claude il testo che scrivi e le impostazioni del mirino attuale vengono inviati "
            "all'API di Anthropic. La chiave resta nel tuo config.json (oppure usa la variabile "
            "ANTHROPIC_API_KEY). In modalità Locale non esce nulla dal computer."))
        ai, card = self.app.store.ai, _card(box)
        mode = Gtk.ComboBoxText()
        mode.append("local", _("Locale (offline, regole integrate)"))
        mode.append("claude", _("Claude (online, serve una chiave API)"))
        mode.set_active_id(ai["mode"])
        mode.connect("changed", lambda w: self._ai(mode=w.get_active_id()))
        _setting(card, _("Modalità"), "", mode)
        key = Gtk.Entry(visibility=False, placeholder_text="sk-ant-…")
        key.set_text(ai["api_key"])
        key.set_width_chars(28)
        key.connect("changed", lambda w: self._ai(api_key=w.get_text().strip()))
        _setting(card, _("Chiave API"), "", key)
        model = Gtk.Entry()
        model.set_text(ai["model"])
        model.set_width_chars(28)
        model.connect("changed", lambda w: self._ai(model=w.get_text().strip()))
        _setting(card, _("Modello"), "", model)
        open_chat = _cls(Gtk.Button(label=_("Apri l'assistente")), "accent")
        open_chat.connect("clicked", lambda *_a: self.app.open_chat())
        box.pack_start(open_chat, False, False, 6)
        open_chat.set_halign(Gtk.Align.START)
        for k, w in (("ai_mode", mode), ("ai_key", key), ("ai_model", model)):
            self.widgets[k] = w
        return scroll

    def _ai(self, **kw) -> None:
        if not self._loading:
            self.app.set_ai(**kw)

    # -- general -----------------------------------------------------------
    def _general_page(self) -> Gtk.Widget:
        scroll, box = _page_box(_("Generale"))
        card = _card(box)
        lang = Gtk.ComboBoxText()
        for code, label in (("auto", _("Automatica (sistema)")), ("it", "Italiano"), ("en", "English")):
            lang.append(code, label)
        lang.connect("changed", self._on_language)
        self._refreshers.append(lambda ch: lang.set_active_id(self.app.store.language))
        self.widgets["language"] = lang
        _setting(card, _("Lingua"), "", lang)
        restore = Gtk.Button(label=_("Ripristina"))
        restore.connect("clicked", self._on_restore)
        self.widgets["restore"] = restore
        _setting(card, _("Mirini di esempio"), _("Rimette i preset che hai cancellato."), restore)
        version = _cls(Gtk.Label(label=f"Kursor {__version__}"), "kbd")
        _setting(card, _("Versione"), _("Per aggiornare scrivi «kursor update» nel terminale."), version)
        quit_btn = Gtk.Button(label=_("Chiudi il programma"))
        quit_btn.connect("clicked", lambda *_: self.app.quit())
        self.widgets["quit_app"] = quit_btn
        _setting(card, _("Chiudi Kursor"), _("Il mirino sparisce finché non riavvii Kursor."), quit_btn)
        return scroll

    def _on_language(self, combo) -> None:
        choice = combo.get_active_id()
        if not self._loading and choice and choice != self.app.store.language:
            self.app.set_language(choice)
