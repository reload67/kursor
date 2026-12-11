"""Main window, laid out like a game companion app: a top bar (active crosshair
and the on/off switch), a sidebar with the pages Crosshairs / Designer /
Shortcuts / Settings, and the page itself. Every change is applied live to the
overlay and auto-saved."""

from __future__ import annotations

import re
from pathlib import Path

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gtk, Pango  # noqa: E402

from .. import hypr, keys  # noqa: E402
from ..config import LIMITS, MODES, Crosshair  # noqa: E402
from ..i18n import _  # noqa: E402
from ..render import draw, extent, rasterize, save_png  # noqa: E402
from . import style  # noqa: E402
from .options import OptionPagesMixin  # noqa: E402
from .pixeleditor import PixelEditor  # noqa: E402
from .shortcuts import ShortcutRow  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets"
CARD_W, CARD_H = 150, 96
PAGES = ("library", "designer", "shortcuts", "settings")


def _rgba(hex_color: str) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.parse(hex_color)
    return c


def _hex(c: Gdk.RGBA) -> str:
    return "#%02x%02x%02x" % tuple(round(max(0.0, min(1.0, v)) * 255)
                                   for v in (c.red, c.green, c.blue))


def _margins(widget: Gtk.Widget, n: int) -> None:
    for side in ("start", "end", "top", "bottom"):
        getattr(widget, f"set_margin_{side}")(n)


def _cls(widget: Gtk.Widget, *names: str) -> Gtk.Widget:
    ctx = widget.get_style_context()
    for n in names:
        ctx.add_class(n)
    return widget


def _icon(name: str) -> Gtk.Image:
    return Gtk.Image.new_from_icon_name(name, Gtk.IconSize.MENU)


def paint_checker(ctx: cairo.Context, w: int, h: int, tile: int = 12) -> None:
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            shade = 0.22 if (x // tile + y // tile) % 2 == 0 else 0.30
            ctx.set_source_rgb(shade, shade, shade)
            ctx.rectangle(x, y, tile, tile)
            ctx.fill()


def draw_fitted(ctx: cairo.Context, ch: Crosshair, w: int, h: int, margin: int,
                max_zoom: int) -> float:
    """Draw the crosshair centred and as large as fits. Returns the zoom."""
    avail = min(w, h) - margin
    size = 2 * extent(ch)
    zoom = avail / size if size > avail else max(1, min(max_zoom, int(avail // size)))
    ctx.save()  # not identity_matrix(): that would drop GTK's widget offset
    ctx.translate(w // 2, h // 2)
    ctx.scale(zoom, zoom)
    draw(ctx, ch, 0, 0)
    ctx.restore()
    return zoom


def safe_filename(name: str) -> str:
    return re.sub(r"[^\w\- ]+", "", name).strip() or "kursor"


class SettingsWindow(OptionPagesMixin):
    def __init__(self, app) -> None:
        self.app = app
        self._loading = True  # no widget signal may write while we build
        self._refreshers: list = []
        self.widgets: dict[str, Gtk.Widget] = {}  # field name -> its input widget
        self._cards: dict[str, dict] = {}
        self._nav: dict[str, Gtk.ToggleButton] = {}
        self._fav_only = False

        win = self.win = Gtk.Window(title="Kursor")
        style.mark(win)
        win.set_default_size(1120, 660)  # fits a 1280x720 logical screen
        win.connect("delete-event", self._on_close)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        win.add(root)
        root.pack_start(self._build_topbar(), False, False, 0)
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        root.pack_start(body, True, True, 0)
        body.pack_start(self._build_sidebar(), False, False, 0)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.pack_start(content, True, True, 0)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        self.stack.add_named(self._build_library(), "library")
        self.stack.add_named(self._build_designer(), "designer")
        self.stack.add_named(self._build_shortcuts_page(), "shortcuts")
        self.stack.add_named(self._build_settings_page(), "settings")
        content.pack_start(self.stack, True, True, 0)
        self.status = _cls(Gtk.Label(xalign=0, wrap=True), "note")
        self.status.set_margin_start(16)
        self.status.set_margin_end(16)
        self.status.set_margin_bottom(6)
        content.pack_start(self.status, False, False, 0)
        self.reload()
        style.guard_wheel(self.win)
        app.watch_typing(self.win)
        self.show_page(getattr(app, "settings_page", "library"))

    # -- window ---------------------------------------------------------
    def present(self) -> None:
        self.win.show_all()
        # Gtk.Stack ignores hidden children, so re-apply the page after show_all
        self.show_page(self.app.settings_page)
        self._show_category(self.app.settings_category)
        self._sync_mode_views()
        self.win.present()

    def _on_close(self, *_args) -> bool:
        self.win.hide()
        return True  # keep the instance, the daemon keeps running

    @property
    def ch(self) -> Crosshair:
        return self.app.current()

    def _say(self, text: str) -> None:
        self.status.set_text(text)

    def show_page(self, page: str) -> None:
        if page not in PAGES:
            page = "library"
        self.app.settings_page = page
        self.stack.set_visible_child_name(page)
        self._loading_nav = True
        for name, btn in self._nav.items():
            btn.set_active(name == page)
        self._loading_nav = False

    # =====================================================================
    # Top bar and sidebar
    # =====================================================================
    def _build_topbar(self) -> Gtk.Widget:
        bar = _cls(Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10), "topbar")
        bar.set_border_width(8)
        try:
            from gi.repository import GdkPixbuf
            logo = GdkPixbuf.Pixbuf.new_from_file_at_size(str(ASSETS / "kursor.png"), 30, 30)
            bar.pack_start(Gtk.Image.new_from_pixbuf(logo), False, False, 4)
        except Exception:
            pass
        bar.pack_start(_cls(Gtk.Label(label="Kursor"), "title-big"), False, False, 0)

        visible = Gtk.Switch(valign=Gtk.Align.CENTER)
        visible.set_tooltip_text(_("Mostra o nascondi il mirino sullo schermo"))
        visible.connect("notify::active", self._on_visible_toggled)
        self.visible_switch = self.widgets["visible"] = visible
        bar.pack_end(visible, False, False, 4)
        self.visible_label = Gtk.Label()
        bar.pack_end(self.visible_label, False, False, 0)

        mini = Gtk.DrawingArea()
        mini.set_size_request(34, 34)
        mini.connect("draw", self._on_mini_draw)
        self.mini_preview = mini
        bar.pack_end(mini, False, False, 6)
        combo = Gtk.ComboBoxText(valign=Gtk.Align.CENTER)
        combo.set_tooltip_text(_("Mirino attivo"))
        combo.connect("changed", self._on_top_profile)
        self.widgets["top_profile"] = combo
        bar.pack_end(combo, False, False, 0)
        return bar

    def _build_sidebar(self) -> Gtk.Widget:
        side = _cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2), "sidebar")
        side.set_border_width(8)
        side.set_size_request(184, -1)
        self._loading_nav = False
        for page, label, icon in (("library", _("Mirini"), "view-grid-symbolic"),
                                  ("designer", _("Designer"), "applications-graphics-symbolic"),
                                  ("shortcuts", _("Scorciatoie"), "input-keyboard-symbolic"),
                                  ("settings", _("Impostazioni"), "emblem-system-symbolic")):
            btn = self._nav_button(label, icon)
            btn.connect("toggled", self._on_nav, page)
            self._nav[page] = btn
            self.widgets[f"nav_{page}"] = btn
            side.pack_start(btn, False, False, 0)

        quit_btn = _cls(Gtk.Button(relief=Gtk.ReliefStyle.NONE), "nav")
        quit_btn.add(self._nav_content(_("Esci"), "application-exit-symbolic"))
        quit_btn.set_tooltip_text(_("Chiudi il programma (il mirino sparisce)"))
        quit_btn.connect("clicked", lambda *_: self.app.quit())
        self.widgets["quit"] = quit_btn
        side.pack_end(quit_btn, False, False, 0)
        chat = _cls(Gtk.Button(relief=Gtk.ReliefStyle.NONE), "nav")
        box = Gtk.Box(spacing=10)
        from .chat import avatar
        box.pack_start(avatar(20), False, False, 0)
        box.pack_start(Gtk.Label(label=_("Assistente"), xalign=0), False, False, 0)
        chat.add(box)
        chat.connect("clicked", lambda *_a: self.app.open_chat())
        self.widgets["chat"] = chat
        side.pack_end(chat, False, False, 0)
        return side

    @staticmethod
    def _nav_content(label: str, icon: str) -> Gtk.Box:
        box = Gtk.Box(spacing=10)
        box.pack_start(_icon(icon), False, False, 0)
        box.pack_start(Gtk.Label(label=label, xalign=0), False, False, 0)
        return box

    def _nav_button(self, label: str, icon: str) -> Gtk.ToggleButton:
        btn = _cls(Gtk.ToggleButton(relief=Gtk.ReliefStyle.NONE), "nav")
        btn.add(self._nav_content(label, icon))
        return btn

    def _on_nav(self, btn: Gtk.ToggleButton, page: str) -> None:
        if self._loading_nav:
            return
        if btn.get_active():
            self.show_page(page)
        elif self.stack.get_visible_child_name() == page:
            self._loading_nav = True
            btn.set_active(True)   # a click on the current page keeps it selected
            self._loading_nav = False

    def _on_top_profile(self, combo) -> None:
        name = combo.get_active_id()
        if not self._loading and name and name != self.app.store.active:
            self.app.switch_profile(name)

    def _on_mini_draw(self, widget, ctx) -> bool:
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        ctx.set_source_rgb(0.08, 0.08, 0.09)
        ctx.rectangle(0, 0, w, h)
        ctx.fill()
        ch, visible = self.app.shown()
        if visible:
            draw_fitted(ctx, ch, w, h, margin=6, max_zoom=2)
        return False

    # =====================================================================
    # Library page
    # =====================================================================
    def _build_library(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_border_width(16)
        head = Gtk.Box(spacing=8)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        titles.pack_start(_cls(Gtk.Label(label=_("I tuoi mirini"), xalign=0), "page-title"),
                          False, False, 0)
        self.count_label = _cls(Gtk.Label(xalign=0), "note")
        titles.pack_start(self.count_label, False, False, 0)
        head.pack_start(titles, True, True, 0)
        for key, label, icon, handler, accent in (
                ("import_code", _("Importa codice…"), "document-open-symbolic", self._on_import, False),
                ("share", _("Condividi…"), "send-to-symbolic", self._on_share, False),
                ("new", _("Nuovo…"), "list-add-symbolic", self._on_new, True)):
            b = Gtk.Button()
            inner = Gtk.Box(spacing=6)
            inner.pack_start(_icon(icon), False, False, 0)
            inner.pack_start(Gtk.Label(label=label), False, False, 0)
            b.add(inner)
            if accent:
                _cls(b, "accent")
            b.connect("clicked", handler)
            self.widgets[key] = b
            head.pack_start(b, False, False, 0)
        page.pack_start(head, False, False, 0)

        filters = Gtk.Box(spacing=8)
        search = Gtk.SearchEntry(placeholder_text=_("Cerca tra i tuoi mirini…"))
        search.connect("search-changed", lambda *_a: (self.flow.invalidate_filter(), self._update_empty()))
        self.widgets["search"] = search
        filters.pack_start(search, True, True, 0)
        for key, label, fav in (("filter_all", _("Tutti"), False), ("filter_fav", _("★ Preferiti"), True)):
            b = _cls(Gtk.ToggleButton(label=label), "chip")
            b.connect("toggled", self._on_filter, fav)
            self.widgets[key] = b
            filters.pack_start(b, False, False, 0)
        self._filter_lock = True
        self.widgets["filter_all"].set_active(True)
        self._filter_lock = False
        page.pack_start(filters, False, False, 0)

        self.flow = _cls(Gtk.FlowBox(), "cards")
        self.flow.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.flow.set_homogeneous(True)
        self.flow.set_valign(Gtk.Align.START)
        self.flow.set_min_children_per_line(2)
        self.flow.set_max_children_per_line(10)
        self.flow.set_activate_on_single_click(True)
        self.flow.set_row_spacing(12)
        self.flow.set_column_spacing(12)
        self.flow.set_filter_func(self._filter_card)
        self.flow.connect("child-activated", self._on_child_activated)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.flow)
        page.pack_start(scroll, True, True, 0)
        self.empty_label = _cls(Gtk.Label(label=_("Nessun mirino trovato.")), "note")
        self.empty_label.set_no_show_all(True)
        page.pack_start(self.empty_label, False, False, 0)

        actions = Gtk.Box(spacing=6)
        for key, label, handler in (("dup", _("Duplica"), self._on_dup),
                                    ("rename", _("Rinomina…"), self._on_rename),
                                    ("delete", _("Elimina"), self._on_delete)):
            b = Gtk.Button(label=label)
            b.connect("clicked", handler)
            self.widgets[key] = b
            actions.pack_start(b, False, False, 0)
        edit = _cls(Gtk.Button(label=_("Modifica nel Designer")), "accent")
        edit.connect("clicked", lambda *_a: self.show_page("designer"))
        self.widgets["edit"] = edit
        actions.pack_end(edit, False, False, 0)
        page.pack_start(actions, False, False, 0)
        return page

    def _on_filter(self, btn: Gtk.ToggleButton, fav: bool) -> None:
        if self._filter_lock:
            return
        self._filter_lock = True
        if btn.get_active():
            self._fav_only = fav
        self.widgets["filter_all"].set_active(not self._fav_only)
        self.widgets["filter_fav"].set_active(self._fav_only)
        self._filter_lock = False
        self.flow.invalidate_filter()
        self._update_empty()

    def _matches(self, name: str) -> bool:
        ch = self.app.store.profiles.get(name)
        if ch is None or (self._fav_only and not ch.favorite):
            return False
        query = self.widgets["search"].get_text().strip().lower()
        return not query or query in name.lower()

    def _filter_card(self, child) -> bool:
        return self._matches(child.profile_name)

    def _update_empty(self) -> None:
        any_shown = any(self._matches(n) for n in self.app.store.names())
        self.empty_label.set_visible(not any_shown)

    def _rebuild_library(self) -> None:
        for child in self.flow.get_children():
            self.flow.remove(child)
        self._cards.clear()
        for name in self.app.store.names():
            self._add_card(name)
        self.flow.show_all()

    def _add_card(self, name: str) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        top = Gtk.Box(spacing=4)
        star = _cls(Gtk.Button(relief=Gtk.ReliefStyle.NONE), "star")
        star.add(Gtk.Label())
        star.set_tooltip_text(_("Preferito"))
        star.connect("clicked", self._on_star, name)
        top.pack_start(star, False, False, 0)
        badges = Gtk.Box(spacing=4)
        top.pack_end(badges, False, False, 0)
        box.pack_start(top, False, False, 0)
        da = Gtk.DrawingArea()
        da.set_size_request(CARD_W, CARD_H)
        da.connect("draw", self._on_thumb_draw, name)
        box.pack_start(da, False, False, 0)
        label = _cls(Gtk.Label(label=name, ellipsize=Pango.EllipsizeMode.END, max_width_chars=16,
                               halign=Gtk.Align.CENTER), "name-pill")
        box.pack_start(label, False, False, 2)
        events = Gtk.EventBox()
        events.add(box)
        events.connect("button-press-event", self._on_card_press, name)
        child = Gtk.FlowBoxChild()
        child.add(events)
        child.set_tooltip_text(name)
        child.profile_name = name
        self.flow.add(child)
        self._cards[name] = {"child": child, "thumb": da, "star": star, "badges": badges}

    def _refresh_card(self, name: str) -> None:
        card, ch = self._cards.get(name), self.app.store.profiles.get(name)
        if card is None or ch is None:
            return
        star = card["star"]
        star.get_child().set_text("★" if ch.favorite else "☆")
        (star.get_style_context().add_class if ch.favorite
         else star.get_style_context().remove_class)("on")
        for old in card["badges"].get_children():
            card["badges"].remove(old)
        for combo, pretty in ((ch.hotkey, keys.pretty_combo), (ch.pad_button, keys.pretty_pad)):
            if combo:
                card["badges"].pack_start(_cls(Gtk.Label(label=pretty(combo)), "kbd"), False, False, 0)
        card["badges"].show_all()
        card["thumb"].queue_draw()

    def _on_star(self, _btn, name: str) -> None:
        self.app.toggle_favorite(name)
        self._refresh_card(name)
        self.flow.invalidate_filter()
        self._update_empty()

    def _on_card_press(self, _w, event, name: str) -> bool:
        if event.type == Gdk.EventType._2BUTTON_PRESS and event.button == 1:
            self.app.switch_profile(name)
            self.show_page("designer")
            return True
        return False

    def _on_thumb_draw(self, widget: Gtk.DrawingArea, ctx: cairo.Context, name: str) -> bool:
        ch = self.app.store.profiles.get(name)
        if ch is not None:
            draw_fitted(ctx, ch, widget.get_allocated_width(), widget.get_allocated_height(),
                        margin=16, max_zoom=4)
        return False

    def _select_active(self) -> None:
        card = self._cards.get(self.app.store.active)
        if card is not None:
            self.flow.select_child(card["child"])

    def _on_child_activated(self, _flow, child) -> None:
        if not self._loading:
            self.app.switch_profile(child.profile_name)  # calls reload()

    def _after_library_change(self) -> None:
        self.app.refresh()
        self.app.schedule_save()
        self.reload()

    # -- library actions --------------------------------------------------
    def _dialog(self, title: str, ok_label: str) -> Gtk.Dialog:
        dlg = Gtk.Dialog(title=title, transient_for=self.win, modal=True)
        style.mark(dlg)
        dlg.add_buttons(_("Annulla"), Gtk.ResponseType.CANCEL, ok_label, Gtk.ResponseType.OK)
        dlg.set_default_response(Gtk.ResponseType.OK)
        area = dlg.get_content_area()
        area.set_spacing(8)
        _margins(area, 12)
        return dlg

    def _ask_name(self, title: str, default: str) -> str | None:
        dlg = self._dialog(title, _("OK"))
        entry = Gtk.Entry(text=default, activates_default=True)
        dlg.get_content_area().add(entry)
        dlg.show_all()
        result = entry.get_text().strip() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        return result or None

    def _ask_new(self) -> tuple[str, str] | None:
        """Returns (name, kind) or None."""
        dlg = self._dialog(_("Nuovo mirino"), _("Crea"))
        entry = Gtk.Entry(text=_("Il mio mirino"), activates_default=True)
        kinds = Gtk.ComboBoxText()
        for kid, label in (("shapes", _("Forme (croce, punto, cerchio)")),
                           ("pixels_from_shapes", _("Pixel art, partendo dal mirino attuale")),
                           ("pixels", _("Pixel art, tela vuota")),
                           ("image", _("Da un'immagine PNG…"))):
            kinds.append(kid, label)
        kinds.set_active(0)
        area = dlg.get_content_area()
        area.add(Gtk.Label(label=_("Nome"), xalign=0))
        area.add(entry)
        area.add(Gtk.Label(label=_("Tipo"), xalign=0))
        area.add(kinds)
        dlg.show_all()
        result = None
        if dlg.run() == Gtk.ResponseType.OK:
            result = (entry.get_text().strip() or _("Nuovo mirino"), kinds.get_active_id())
        dlg.destroy()
        return result

    def _choose_image(self) -> str | None:
        dlg = Gtk.FileChooserDialog(title=_("Scegli un'immagine"), transient_for=self.win,
                                    action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons(_("Annulla"), Gtk.ResponseType.CANCEL, _("Apri"), Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name(_("Immagini"))
        for mime in ("image/png", "image/jpeg", "image/webp"):
            flt.add_mime_type(mime)
        dlg.add_filter(flt)
        path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        return path

    def _on_new(self, _btn) -> None:
        asked = self._ask_new()
        if asked is None:
            return
        name, kind = asked
        if kind == "pixels_from_shapes":
            ch = self.ch.copy()
            ch.mode = "pixels"
            ch.pixel_size, ch.pixels = rasterize(self.ch, "shapes")
        elif kind == "pixels":
            ch = Crosshair(mode="pixels", color=self.ch.color)
        elif kind == "image":
            path = self._choose_image()
            if not path:
                return
            ch = Crosshair(mode="image", image_path=path)
        else:
            ch = Crosshair()
        ch.monitor = self.ch.monitor
        ch.offset_x, ch.offset_y = self.ch.offset_x, self.ch.offset_y
        ch.favorite = False
        final = self.app.store.add(name, ch)
        self._say(_("Creato «{name}».").format(name=final))
        self._after_library_change()
        self.show_page("designer")

    def _on_dup(self, _btn) -> None:
        final = self.app.store.add(_("{name} (copia)").format(name=self.app.store.active), self.ch)
        self._say(_("Creato «{name}».").format(name=final))
        self._after_library_change()

    def _on_rename(self, _btn) -> None:
        old = self.app.store.active
        name = self._ask_name(_("Rinomina mirino"), old)
        if name is None:
            return
        final = self.app.store.rename(old, name)
        self._say(_("Rinominato in «{name}».").format(name=final))
        self._after_library_change()

    def _on_delete(self, _btn) -> None:
        name = self.app.store.active
        dlg = Gtk.MessageDialog(transient_for=self.win, modal=True,
                                message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.YES_NO,
                                text=_("Eliminare «{name}»?").format(name=name))
        ok = dlg.run() == Gtk.ResponseType.YES
        dlg.destroy()
        if ok:
            self.app.store.delete(name)
            self._say(_("Eliminato «{name}».").format(name=name))
            self._after_library_change()

    def _on_restore(self, _btn) -> None:
        n = self.app.store.add_missing_presets()
        self._say(_("Aggiunti {n} preset.").format(n=n) if n else _("Hai già tutti i preset."))
        self._after_library_change()

    # -- share / import / export --------------------------------------------
    def _on_share(self, _btn=None) -> None:
        from ..share import ShareError

        name = self.app.store.active
        dlg = Gtk.Dialog(title=_("Condividi «{name}»").format(name=name), transient_for=self.win,
                         modal=True)
        style.mark(dlg)
        dlg.set_default_size(520, -1)
        area = dlg.get_content_area()
        area.set_spacing(10)
        _margins(area, 14)
        try:
            code = self.app.share_code(name)
        except ShareError as exc:
            code = ""
            area.add(Gtk.Label(label=str(exc), xalign=0, wrap=True, max_width_chars=60))
        if code:
            area.add(Gtk.Label(label=_("Codice di condivisione: chi lo riceve lo incolla con «Importa codice…». "
                                       "Contiene solo il disegno, non i tuoi tasti né la posizione."),
                               xalign=0, wrap=True, max_width_chars=60))
            entry = Gtk.Entry(text=code, editable=False)
            self.widgets["share_code"] = entry
            area.add(entry)
        row = Gtk.Box(spacing=6)
        if code:
            copy = _cls(Gtk.Button(label=_("Copia codice")), "accent")
            copy.connect("clicked", lambda *_a: (self._copy(code), dlg.destroy()))
            row.pack_start(copy, False, False, 0)
        png = Gtk.Button(label=_("Esporta PNG…"))
        png.connect("clicked", lambda *_a: (dlg.destroy(), self._on_export()))
        row.pack_start(png, False, False, 0)
        close = Gtk.Button(label=_("Chiudi"))
        close.connect("clicked", lambda *_a: dlg.destroy())
        row.pack_end(close, False, False, 0)
        area.add(row)
        dlg.show_all()

    def _copy(self, text: str) -> None:
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clip.set_text(text, -1)
        clip.store()
        self._say(_("Codice copiato negli appunti."))

    def import_text(self, code: str) -> str | None:
        """Import a share code; returns an error message, or None if it worked."""
        from ..share import ShareError

        try:
            name = self.app.import_code(code)
        except ShareError as exc:
            return str(exc)
        self._say(_("Importato «{name}».").format(name=name))
        return None

    def _on_import(self, _btn=None) -> None:
        dlg = self._dialog(_("Importa un mirino"), _("Importa"))
        area = dlg.get_content_area()
        area.add(Gtk.Label(label=_("Incolla qui il codice di condivisione (inizia con KURSOR-)."),
                           xalign=0, wrap=True))
        view = Gtk.TextView(wrap_mode=Gtk.WrapMode.CHAR)
        view.set_size_request(460, 90)
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text() or ""
        if clip.strip().upper().startswith("KURSOR-"):
            view.get_buffer().set_text(clip.strip())
        area.add(view)
        error = Gtk.Label(xalign=0, wrap=True)
        area.add(error)
        dlg.show_all()
        while dlg.run() == Gtk.ResponseType.OK:
            buf = view.get_buffer()
            problem = self.import_text(buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False))
            if problem is None:
                break
            error.set_text(problem)
        dlg.destroy()

    def export_png(self, path: str) -> None:
        if not path.lower().endswith(".png"):
            path += ".png"
        try:
            save_png(self.ch, path)
        except (OSError, cairo.Error) as exc:
            self._say(_("Esportazione non riuscita: {err}").format(err=exc))
            return
        self._say(_("Immagine salvata in {path}.").format(path=path))

    def _on_export(self, _btn=None) -> None:
        dlg = Gtk.FileChooserDialog(title=_("Esporta come PNG"), transient_for=self.win,
                                    action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons(_("Annulla"), Gtk.ResponseType.CANCEL, _("Salva"), Gtk.ResponseType.OK)
        dlg.set_do_overwrite_confirmation(True)
        dlg.set_current_name(safe_filename(self.app.store.active) + ".png")
        path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        if path:
            self.export_png(path)

    # =====================================================================
    # Designer page: big canvas in the middle, properties on the right
    # =====================================================================
    def _build_designer(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.pack_start(center, True, True, 0)

        bar = _cls(Gtk.Box(spacing=6), "toolbar")
        bar.set_border_width(10)
        self.designer_name = _cls(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END),
                                  "page-title")
        bar.pack_start(self.designer_name, True, True, 4)
        for key, label, handler in (("designer_rename", _("Rinomina…"), self._on_rename),
                                    ("designer_share", _("Condividi…"), self._on_share),
                                    ("export_png", _("Esporta PNG…"), self._on_export)):
            b = Gtk.Button(label=label)
            b.connect("clicked", handler)
            self.widgets[key] = b
            bar.pack_start(b, False, False, 0)
        center.pack_start(bar, False, False, 0)

        self.canvas = Gtk.Stack()
        self.preview = Gtk.DrawingArea()
        self.preview.set_size_request(280, 280)
        self.preview.connect("draw", self._on_preview_draw)
        self.canvas.add_named(self.preview, "preview")
        pix = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pix.set_border_width(12)
        self.pixel_editor = PixelEditor(lambda: self.ch, self._edited)
        self.widgets["pixel_editor"] = self.pixel_editor
        pix.pack_start(self.pixel_editor, True, True, 0)
        hint = _cls(Gtk.Label(xalign=0.5, wrap=True), "note")
        hint.set_markup(_("Sinistro <b>disegna</b> · destro <b>cancella</b> · il quadrato giallo è il punto di mira"))
        pix.pack_start(hint, False, False, 0)
        self.canvas.add_named(pix, "pixels")
        center.pack_start(self.canvas, True, True, 0)

        scroll = _cls(Gtk.ScrolledWindow(), "inspector")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_size_request(390, -1)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        side.set_border_width(12)
        scroll.add(side)
        page.pack_start(scroll, False, False, 0)

        g = self._section(side, _("Generale"))
        self._row(g, 0, _("Opacità"), self._scale("opacity"))
        self._row(g, 1, _("Tasto"), self._shortcut("key"))
        self._row(g, 2, _("Controller"), self._shortcut("pad"))
        pos = Gtk.Button(label=_("Posizione e monitor…"))
        pos.connect("clicked", lambda *_a: self.open_settings_category("position"))
        self.widgets["goto_position"] = pos
        g.attach(pos, 0, 3, 2, 1)

        nb = self.notebook = Gtk.Notebook()
        self.widgets["notebook"] = nb
        nb.append_page(self._build_shapes_page(), Gtk.Label(label=_("Forme")))
        nb.append_page(self._build_pixels_page(), Gtk.Label(label=_("Pixel art")))
        nb.append_page(self._build_image_page(), Gtk.Label(label=_("Immagine")))
        nb.connect("switch-page", self._on_page)
        side.pack_start(nb, False, False, 0)
        return page

    def _on_page(self, _nb, _page, num: int) -> None:
        self._set("mode", MODES[num])
        self._sync_mode_views(MODES[num])

    def _sync_mode_views(self, mode: str | None = None) -> None:
        mode = mode or self.ch.mode
        self.canvas.set_visible_child_name("pixels" if mode == "pixels" else "preview")

    # -- property pages ------------------------------------------------------
    def _page(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        _margins(page, 8)
        return page

    def _build_shapes_page(self) -> Gtk.Widget:
        page = self._page()
        g = self._section(page, _("Linee"))
        self._row(g, 0, _("Attive"), self._switch("arms"))
        dirs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for field, label in (("arm_top", _("Su")), ("arm_bottom", _("Giù")),
                             ("arm_left", _("Sx")), ("arm_right", _("Dx"))):
            dirs.pack_start(self._check(field, label), False, False, 0)
        self._row(g, 1, _("Direzioni"), dirs)
        self._row(g, 2, _("Lunghezza"), self._spin("arm_length"))
        self._row(g, 3, _("Spessore"), self._spin("arm_thickness"))
        self._row(g, 4, _("Distanza dal centro"), self._spin("arm_gap"))

        g = self._section(page, _("Punto centrale"))
        self._row(g, 0, _("Attivo"), self._switch("dot"))
        self._row(g, 1, _("Dimensione"), self._spin("dot_size"))
        self._row(g, 2, _("Rotondo"), self._switch("dot_round"))

        g = self._section(page, _("Cerchio"))
        self._row(g, 0, _("Attivo"), self._switch("circle"))
        self._row(g, 1, _("Raggio"), self._spin("circle_radius"))
        self._row(g, 2, _("Spessore"), self._spin("circle_thickness"))

        g = self._section(page, _("Colore e contorno"))
        self._row(g, 0, _("Colore"), self._color("color"))
        self._row(g, 1, _("Contorno"), self._switch("outline"))
        self._row(g, 2, _("Colore contorno"), self._color("outline_color"))
        self._row(g, 3, _("Spessore contorno"), self._spin("outline_thickness"))
        return page

    def _build_pixels_page(self) -> Gtk.Widget:
        page = self._page()
        g = self._section(page, _("Pennello"))
        brush_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        brush = Gtk.ColorButton()
        brush.set_use_alpha(False)
        brush.set_rgba(_rgba(self.pixel_editor.color))
        brush.connect("color-set", lambda w: setattr(self.pixel_editor, "color",
                                                     _hex(w.get_rgba())))
        eraser = Gtk.ToggleButton(label=_("Gomma"))
        eraser.connect("toggled", lambda w: setattr(self.pixel_editor, "erase", w.get_active()))
        brush_row.pack_start(brush, True, True, 0)
        brush_row.pack_start(eraser, False, False, 0)
        self.widgets["brush_color"], self.widgets["eraser"] = brush, eraser
        self._row(g, 0, _("Colore"), brush_row)
        mh = Gtk.CheckButton(label=_("Specchio orizzontale (sx ↔ dx)"))
        mh.set_active(True)
        mh.connect("toggled", lambda w: setattr(self.pixel_editor, "mirror_h", w.get_active()))
        mv = Gtk.CheckButton(label=_("Specchio verticale (su ↔ giù)"))
        mv.set_active(True)
        mv.connect("toggled", lambda w: setattr(self.pixel_editor, "mirror_v", w.get_active()))
        self.widgets["mirror_h"], self.widgets["mirror_v"] = mh, mv
        g.attach(mh, 0, 1, 2, 1)
        g.attach(mv, 0, 2, 2, 1)

        g = self._section(page, _("Tela"))
        size = Gtk.SpinButton.new_with_range(*LIMITS["pixel_size"], 2)
        size.connect("value-changed", self._on_pixel_size)
        self._refreshers.append(lambda ch: size.set_value(ch.pixel_size))
        self.widgets["pixel_size"] = size
        self._row(g, 0, _("Dimensione (dispari)"), size)
        self._row(g, 1, _("Ingrandimento"), self._spin("image_scale", lo=1, hi=8, key="pixel_scale"))
        clear = Gtk.Button(label=_("Pulisci tutto"))
        clear.connect("clicked", lambda *_: self.pixel_editor.clear())
        from_shapes = Gtk.Button(label=_("Importa dalla tab Forme"))
        from_shapes.connect("clicked", lambda *_: self._import_pixels("shapes"))
        from_image = Gtk.Button(label=_("Importa dalla tab Immagine"))
        from_image.connect("clicked", lambda *_: self._import_pixels("image"))
        self.widgets["pixel_clear"] = clear
        self.widgets["import_shapes"], self.widgets["import_image"] = from_shapes, from_image
        g.attach(clear, 0, 2, 2, 1)
        g.attach(from_shapes, 0, 3, 2, 1)
        g.attach(from_image, 0, 4, 2, 1)
        return page

    def _build_image_page(self) -> Gtk.Widget:
        page = self._page()
        g = self._section(page, _("Immagine personalizzata"))
        self._row(g, 0, _("File"), self._image_chooser())
        self._row(g, 1, _("Scala"), self._spin("image_scale", step=0.05, digits=2))
        note = _cls(Gtk.Label(xalign=0, wrap=True), "note")
        note.set_text(_("Meglio un PNG con sfondo trasparente. Con scale intere (1, 2, 3…) i pixel restano nitidi."))
        page.pack_start(note, False, False, 0)
        return page

    def _on_pixel_size(self, w: Gtk.SpinButton) -> None:
        if self._loading:
            return
        v = int(w.get_value())
        if v % 2 == 0:  # the canvas always needs a centre cell
            v = min(65, v + 1)
            self._loading = True
            w.set_value(v)
            self._loading = False
        self._set("pixel_size", v)

    def _import_pixels(self, source: str) -> None:
        ch = self.ch
        if source == "image" and not ch.image_path:
            self._say(_("Scegli prima un file nella tab Immagine."))
            return
        ch.pixel_size, ch.pixels = rasterize(ch, source)
        self._edited()
        self.reload()
        self._say(_("Importato nella tela."))

    def _shortcut(self, kind: str) -> ShortcutRow:
        field = "hotkey" if kind == "key" else "pad_button"

        def put(combo: str) -> None:
            setattr(self.ch, field, combo)
            self.app.changed()  # refreshes the listener and saves
            self._refresh_card(self.app.store.active)
            self._refresh_profile_shortcuts()

        row = ShortcutRow(self.app, kind, lambda: getattr(self.ch, field), put,
                          lambda c: self.app.store.hotkey_owner(kind, c, ignore=self.app.store.active),
                          say=self._say)
        self._refreshers.append(lambda ch: row.refresh())
        self.widgets[field] = row
        return row

    # -- widget factories -------------------------------------------------
    def _section(self, parent: Gtk.Box, title: str) -> Gtk.Grid:
        parent.pack_start(_cls(Gtk.Label(label=title.upper(), xalign=0), "section-title"),
                          False, False, 4)
        card = _cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "setting-card")
        grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        grid.set_border_width(10)
        card.pack_start(grid, True, True, 0)
        parent.pack_start(card, False, False, 0)
        return grid

    @staticmethod
    def _row(grid: Gtk.Grid, row: int, label: str, widget: Gtk.Widget) -> None:
        lbl = Gtk.Label(label=label, xalign=0)
        lbl.set_size_request(120, -1)
        grid.attach(lbl, 0, row, 1, 1)
        widget.set_hexpand(True)
        grid.attach(widget, 1, row, 1, 1)

    def _set(self, field: str, value) -> None:
        if self._loading:
            return
        setattr(self.ch, field, value)
        self._edited()

    def _edited(self) -> None:
        """The active crosshair changed: push it to the overlay and the views."""
        self.app.changed()
        self.preview.queue_draw()
        self.mini_preview.queue_draw()
        card = self._cards.get(self.app.store.active)
        if card is not None:
            card["thumb"].queue_draw()
        self.pixel_editor.queue_draw()

    def _switch(self, field: str) -> Gtk.Switch:
        sw = Gtk.Switch(halign=Gtk.Align.START)
        sw.connect("notify::active", lambda w, _p: self._set(field, w.get_active()))
        self._refreshers.append(lambda ch: sw.set_active(getattr(ch, field)))
        self.widgets[field] = sw
        return sw

    def _check(self, field: str, label: str) -> Gtk.CheckButton:
        cb = Gtk.CheckButton(label=label)
        cb.connect("toggled", lambda w: self._set(field, w.get_active()))
        self._refreshers.append(lambda ch: cb.set_active(getattr(ch, field)))
        self.widgets[field] = cb
        return cb

    def _spin(self, field: str, step: float = 1, digits: int = 0, lo: float | None = None,
              hi: float | None = None, key: str | None = None) -> Gtk.SpinButton:
        low, high = LIMITS[field]
        sp = Gtk.SpinButton.new_with_range(low if lo is None else lo,
                                           high if hi is None else hi, step)
        sp.set_digits(digits)
        is_float = isinstance(getattr(Crosshair(), field), float)
        sp.connect("value-changed", lambda w: self._set(
            field, w.get_value() if is_float else int(w.get_value())))
        self._refreshers.append(lambda ch: sp.set_value(getattr(ch, field)))
        self.widgets[key or field] = sp
        return sp

    def _scale(self, field: str) -> Gtk.Scale:
        lo, hi = LIMITS[field]
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 0.05)
        sc.set_digits(2)
        sc.set_value_pos(Gtk.PositionType.RIGHT)
        sc.connect("value-changed", lambda w: self._set(field, w.get_value()))
        self._refreshers.append(lambda ch: sc.set_value(getattr(ch, field)))
        self.widgets[field] = sc
        return sc

    def _color(self, field: str) -> Gtk.ColorButton:
        cb = Gtk.ColorButton()
        cb.set_use_alpha(False)
        cb.connect("color-set", lambda w: self._set(field, _hex(w.get_rgba())))
        self._refreshers.append(lambda ch: cb.set_rgba(_rgba(getattr(ch, field))))
        self.widgets[field] = cb
        return cb

    def _image_chooser(self) -> Gtk.Widget:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        chooser = Gtk.FileChooserButton(title=_("Scegli un'immagine"),
                                        action=Gtk.FileChooserAction.OPEN)
        flt = Gtk.FileFilter()
        flt.set_name(_("Immagini"))
        for mime in ("image/png", "image/jpeg", "image/webp"):
            flt.add_mime_type(mime)
        chooser.add_filter(flt)

        def picked(w):
            path = w.get_filename()
            if path:
                self._set("image_path", path)

        chooser.connect("file-set", picked)

        def clear(_b):
            self._set("image_path", "")
            self.reload()

        clear_btn = Gtk.Button(label=_("Rimuovi"))
        clear_btn.connect("clicked", clear)

        def refresh(ch):
            if ch.image_path:
                chooser.set_filename(ch.image_path)
            else:
                chooser.unselect_all()

        self._refreshers.append(refresh)
        self.widgets["image_path"] = chooser
        self.widgets["image_clear"] = clear_btn
        row.pack_start(chooser, True, True, 0)
        row.pack_start(clear_btn, False, False, 0)
        return row

    def _monitor_combo(self) -> Gtk.ComboBoxText:
        combo = Gtk.ComboBoxText()
        self.monitor_combo = combo
        combo.append("auto", _("Automatico (monitor attivo)"))
        known = {"auto"}
        mons = hypr.monitors()
        if mons:
            for m in mons:
                combo.append(m["name"], f'{m["name"]} — {m["width"]}x{m["height"]}')
                known.add(m["name"])
        else:
            display = Gdk.Display.get_default()
            for i in range(display.get_n_monitors() if display else 0):
                geo = display.get_monitor(i).get_geometry()
                combo.append(f"gdk:{i}", f"{_('Monitor {i}').format(i=i)} — {geo.width}x{geo.height}")
                known.add(f"gdk:{i}")

        def on_changed(w):
            if w.get_active_id():
                self._set("monitor", w.get_active_id())

        combo.connect("changed", on_changed)

        def refresh(ch):
            if ch.monitor not in known:
                combo.append(ch.monitor, _("{name} (non collegato)").format(name=ch.monitor))
                known.add(ch.monitor)
            combo.set_active_id(ch.monitor)

        self._refreshers.append(refresh)
        self.widgets["monitor"] = combo
        return combo

    # -- state sync -------------------------------------------------------
    def _on_visible_toggled(self, sw, _p) -> None:
        self.visible_label.set_text(_("Mirino acceso") if sw.get_active() else _("Mirino spento"))
        if not self._loading and sw.get_active() != self.app.store.visible:
            self.app.set_visible(sw.get_active())
        self.mini_preview.queue_draw()

    def sync_visible(self) -> None:
        self._loading = True
        self.visible_switch.set_active(self.app.store.visible)
        self._loading = False
        self.mini_preview.queue_draw()

    def _fill_profile_combos(self) -> None:
        for combo in (self.widgets["top_profile"], self.widgets["aim_profile"]):
            combo.remove_all()
            for name in self.app.store.names():
                combo.append(name, name)

    def reload(self) -> None:
        """Push the active crosshair's values into every widget."""
        self._loading = True
        try:
            if list(self._cards) != self.app.store.names():
                self._rebuild_library()
                self._rebuild_profile_shortcuts()
                self._fill_profile_combos()
                style.guard_wheel(self.win)
            for name in self._cards:
                self._refresh_card(name)
            self._select_active()
            self.flow.invalidate_filter()
            self._update_empty()
            n = len(self.app.store.profiles)
            self.count_label.set_text(_("{n} mirini · clic per usarlo, doppio clic per modificarlo").format(n=n))
            self.widgets["top_profile"].set_active_id(self.app.store.active)
            self.visible_switch.set_active(self.app.store.visible)
            self.visible_label.set_text(_("Mirino acceso") if self.app.store.visible else _("Mirino spento"))
            self.designer_name.set_text(self.app.store.active)
            ch = self.ch
            for refresh in self._refreshers:
                refresh(ch)
            self.notebook.set_current_page(MODES.index(ch.mode))
            self._sync_mode_views(ch.mode)
            self._refresh_profile_shortcuts()
        finally:
            self._loading = False
        self.preview.queue_draw()
        self.mini_preview.queue_draw()
        self.pixel_editor.queue_draw()

    # -- preview ----------------------------------------------------------
    def _on_preview_draw(self, widget: Gtk.DrawingArea, ctx: cairo.Context) -> bool:
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        ctx.set_source_rgb(0.075, 0.075, 0.085)
        ctx.paint()
        ctx.set_line_width(1)
        ctx.set_source_rgba(1, 1, 1, 0.035)  # faint grid, like a design canvas
        for x in range(w // 2 % 24, w, 24):
            ctx.move_to(x + 0.5, 0)
            ctx.line_to(x + 0.5, h)
        for y in range(h // 2 % 24, h, 24):
            ctx.move_to(0, y + 0.5)
            ctx.line_to(w, y + 0.5)
        ctx.stroke()
        ctx.set_source_rgba(1, 1, 1, 0.12)  # centre guides
        ctx.move_to(w // 2 + 0.5, 0)
        ctx.line_to(w // 2 + 0.5, h)
        ctx.move_to(0, h // 2 + 0.5)
        ctx.line_to(w, h // 2 + 0.5)
        ctx.stroke()
        zoom = draw_fitted(ctx, self.ch, w, h, margin=60, max_zoom=10)
        label = f"zoom {zoom:g}x"
        ctx.set_font_size(11)
        ext = ctx.text_extents(label)
        ctx.set_source_rgba(0, 0, 0, 0.65)
        ctx.rectangle(10, h - ext.height - 20, ext.width + 14, ext.height + 10)
        ctx.fill()
        ctx.set_source_rgb(1, 1, 1)
        ctx.move_to(17, h - 16)
        ctx.show_text(label)
        return False
