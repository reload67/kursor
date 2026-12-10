"""App options: look (theme, accent, font), global shortcuts, assistant."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from .. import themes  # noqa: E402
from ..config import ACTION_LABELS, AI_MODES, HOTKEY_ACTIONS, THEMES  # noqa: E402
from ..i18n import _  # noqa: E402
from . import style  # noqa: E402
from .shortcuts import ShortcutRow  # noqa: E402



def _grid() -> Gtk.Grid:
    g = Gtk.Grid(column_spacing=12, row_spacing=8)
    for side in ("start", "end", "top", "bottom"):
        getattr(g, f"set_margin_{side}")(12)
    return g


def _row(g: Gtk.Grid, r: int, text: str, w: Gtk.Widget) -> None:
    lbl = Gtk.Label(label=text, xalign=0)
    lbl.set_size_request(150, -1)
    g.attach(lbl, 0, r, 1, 1)
    w.set_hexpand(True)
    g.attach(w, 1, r, 1, 1)


def _rgba(hex_color: str) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.parse(hex_color)
    return c


class OptionsDialog:
    def __init__(self, app, parent: Gtk.Window) -> None:
        self.app = app
        self.widgets: dict[str, Gtk.Widget] = {}
        self._loading = True
        dlg = self.dlg = Gtk.Dialog(title=_("Aspetto e opzioni"), transient_for=parent, modal=False)
        style.mark(dlg)
        dlg.set_default_size(560, 460)
        dlg.add_button(_("Chiudi"), Gtk.ResponseType.CLOSE)
        dlg.connect("response", lambda d, _r: d.destroy())
        nb = Gtk.Notebook()
        nb.append_page(self._look_page(), Gtk.Label(label=_("Aspetto")))
        nb.append_page(self._shortcuts_page(), Gtk.Label(label=_("Scorciatoie")))
        nb.append_page(self._assistant_page(), Gtk.Label(label=_("Assistente")))
        dlg.get_content_area().pack_start(nb, True, True, 0)
        self.notebook = nb
        self._loading = False

    def show(self) -> None:
        self.dlg.show_all()

    # -- look -------------------------------------------------------------
    def _look_page(self) -> Gtk.Widget:
        ui, g = self.app.store.ui, _grid()
        theme = Gtk.ComboBoxText()
        for t in THEMES:
            theme.append(t, _(themes.THEME_LABELS[t]) if t == "system" else themes.THEME_LABELS[t])
        theme.set_active_id(ui["theme"])
        theme.connect("changed", lambda w: self._ui(theme=w.get_active_id()))
        _row(g, 0, _("Tema"), theme)

        accent_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        accent = Gtk.ColorButton()
        accent.set_use_alpha(False)
        accent.set_rgba(_rgba(ui["accent"] or themes.PALETTES.get(ui["theme"], themes.PALETTES["aurora"])["g1"]))
        accent.connect("color-set", lambda w: self._ui(accent="#%02x%02x%02x" % tuple(
            round(v * 255) for v in (w.get_rgba().red, w.get_rgba().green, w.get_rgba().blue))))
        reset = Gtk.Button(label=_("Predefinito"))
        reset.connect("clicked", lambda *_a: self._ui(accent=""))
        accent_row.pack_start(accent, True, True, 0)
        accent_row.pack_start(reset, False, False, 0)
        _row(g, 1, _("Colore accento"), accent_row)

        font = Gtk.ComboBoxText.new_with_entry()
        font.append("", _("(predefinito)"))
        for fam in style.font_families():
            font.append(fam, fam)
        font.set_active_id(ui["font"] if ui["font"] else "")
        font.connect("changed", lambda w: self._font(w))
        _row(g, 2, _("Carattere"), font)
        size = Gtk.SpinButton.new_with_range(8, 20, 1)
        size.set_value(ui["font_size"])
        size.connect("value-changed", lambda w: self._ui(font_size=int(w.get_value())))
        _row(g, 3, _("Dimensione testo"), size)
        radius = Gtk.SpinButton.new_with_range(0, 20, 1)
        radius.set_value(ui["radius"])
        radius.connect("value-changed", lambda w: self._ui(radius=int(w.get_value())))
        _row(g, 4, _("Angoli arrotondati"), radius)
        for k, w in (("theme", theme), ("accent", accent), ("accent_reset", reset),
                     ("font", font), ("font_size", size), ("radius", radius)):
            self.widgets[k] = w
        return g

    def _font(self, combo: Gtk.ComboBoxText) -> None:
        name = combo.get_active_id()
        if name is None:               # typed by hand
            name = (combo.get_active_text() or "").strip()
        self._ui(font=name)

    def _ui(self, **kw) -> None:
        if not self._loading:
            self.app.set_ui(**kw)

    # -- shortcuts -------------------------------------------------------
    def _shortcuts_page(self) -> Gtk.Widget:
        g = _grid()
        enabled = Gtk.Switch(halign=Gtk.Align.START)
        enabled.set_active(self.app.store.hotkeys_enabled)
        enabled.connect("notify::active", lambda w, _p: self._set_enabled(w.get_active()))
        self.widgets["hotkeys_enabled"] = enabled
        _row(g, 0, _("Scorciatoie attive"), enabled)
        self.msg = Gtk.Label(xalign=0, wrap=True)
        self.msg.get_style_context().add_class("note")
        r = 1
        head_k, head_p = Gtk.Label(label=_("Tastiera"), xalign=0), Gtk.Label(label=_("Controller"), xalign=0)
        g.attach(head_k, 1, r, 1, 1)
        g.attach(head_p, 2, r, 1, 1)
        for action in HOTKEY_ACTIONS:
            r += 1
            lbl = Gtk.Label(label=_(ACTION_LABELS[action]), xalign=0)
            lbl.set_size_request(150, -1)
            g.attach(lbl, 0, r, 1, 1)
            for col, kind in ((1, "key"), (2, "pad")):
                row = ShortcutRow(
                    self.app, kind,
                    get=lambda a=action, k=kind: self.app.store.hotkeys[a][k],
                    put=lambda combo, a=action, k=kind: self._put(a, k, combo),
                    owner=lambda combo, a=action, k=kind: self.app.store.hotkey_owner_global(k, combo, a),
                    say=self.msg.set_text)
                row.set_hexpand(True)
                g.attach(row, col, r, 1, 1)
                self.widgets[f"{action}_{kind}"] = row
        note = Gtk.Label(xalign=0, wrap=True)
        note.set_markup("<small>%s</small>" % _(
            "Le scorciatoie di un mirino si impostano nella finestra principale (riga «Tasto» e «Controller»). "
            "Kursor legge i tasti solo per confrontarli con le tue scorciatoie: non li salva né li invia."))
        r += 1
        g.attach(note, 0, r, 3, 1)
        r += 1
        self.status = Gtk.Label(xalign=0, wrap=True)
        self.status.set_text(self.app.hotkey_status())
        g.attach(self.status, 0, r, 3, 1)
        r += 1
        g.attach(self.msg, 0, r, 3, 1)
        return g

    def _put(self, action: str, kind: str, combo: str) -> None:
        self.app.store.hotkeys[action][kind] = combo
        self.app.hotkeys_changed()

    def _set_enabled(self, on: bool) -> None:
        if not self._loading:
            self.app.store.hotkeys_enabled = on
            self.app.hotkeys_changed()

    # -- assistant ---------------------------------------------------------
    def _assistant_page(self) -> Gtk.Widget:
        ai, g = self.app.store.ai, _grid()
        mode = Gtk.ComboBoxText()
        mode.append("local", _("Locale (offline, regole integrate)"))
        mode.append("claude", _("Claude (online, serve una chiave API)"))
        mode.set_active_id(ai["mode"])
        mode.connect("changed", lambda w: self._ai(mode=w.get_active_id()))
        _row(g, 0, _("Modalità"), mode)
        key = Gtk.Entry(visibility=False, placeholder_text="sk-ant-…")
        key.set_text(ai["api_key"])
        key.connect("changed", lambda w: self._ai(api_key=w.get_text().strip()))
        _row(g, 1, _("Chiave API"), key)
        model = Gtk.Entry()
        model.set_text(ai["model"])
        model.connect("changed", lambda w: self._ai(model=w.get_text().strip()))
        _row(g, 2, _("Modello"), model)
        note = Gtk.Label(xalign=0, wrap=True)
        note.set_markup("<small>%s</small>" % _(
            "In modalità Claude il testo che scrivi e le impostazioni del mirino attuale vengono inviati "
            "all'API di Anthropic. La chiave resta nel tuo config.json (oppure usa la variabile "
            "ANTHROPIC_API_KEY). In modalità Locale non esce nulla dal computer."))
        g.attach(note, 0, 3, 2, 1)
        for k, w in (("ai_mode", mode), ("ai_key", key), ("ai_model", model)):
            self.widgets[k] = w
        return g

    def _ai(self, **kw) -> None:
        if not self._loading:
            self.app.set_ai(**kw)
