"""Main window: crosshair library on the left, editor on the right. Every
change is applied live to the overlay and auto-saved."""

from __future__ import annotations

from pathlib import Path

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from .. import hypr  # noqa: E402
from ..i18n import _
from ..config import LIMITS, MODES, Crosshair  # noqa: E402
from . import style  # noqa: E402
from .pixeleditor import PixelEditor  # noqa: E402
from .shortcuts import ShortcutRow  # noqa: E402
from ..render import draw, extent, rasterize  # noqa: E402

PREVIEW = 160
THUMB = 76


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


def paint_checker(ctx: cairo.Context, w: int, h: int, tile: int = 12) -> None:
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            shade = 0.22 if (x // tile + y // tile) % 2 == 0 else 0.30
            ctx.set_source_rgb(shade, shade, shade)
            ctx.rectangle(x, y, tile, tile)
            ctx.fill()


def draw_fitted(ctx: cairo.Context, ch: Crosshair, w: int, h: int, margin: int,
                max_zoom: int) -> int:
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


class SettingsWindow:
    def __init__(self, app) -> None:
        self.app = app
        self._loading = True  # no widget signal may write while we build
        self._refreshers: list = []
        self.widgets: dict[str, Gtk.Widget] = {}  # field name -> its input widget
        self._thumbs: dict[str, Gtk.DrawingArea] = {}
        self._children: dict[str, Gtk.FlowBoxChild] = {}

        win = self.win = Gtk.Window(title="Kursor")
        style.mark(win)
        win.set_default_size(1100, 650)  # fits a 1280x720 logical screen
        win.connect("delete-event", self._on_close)
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        win.add(paned)
        paned.pack1(self._build_library(), False, False)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(self._build_editor())
        paned.pack2(scroller, True, False)
        paned.set_position(350)
        self.reload()

    # -- window ---------------------------------------------------------
    def present(self) -> None:
        self.win.show_all()
        self.win.present()

    def _on_close(self, *_args) -> bool:
        self.win.hide()
        return True  # keep the instance, the daemon keeps running

    @property
    def ch(self) -> Crosshair:
        return self.app.current()

    # =====================================================================
    # Library (left)
    # =====================================================================
    def _build_library(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        _margins(box, 12)
        box.set_size_request(340, -1)
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        try:
            from gi.repository import GdkPixbuf
            logo = GdkPixbuf.Pixbuf.new_from_file_at_size(
                str(Path(__file__).resolve().parent.parent / "assets" / "kursor.png"), 44, 44)
            head.pack_start(Gtk.Image.new_from_pixbuf(logo), False, False, 0)
        except Exception:
            pass
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        title = Gtk.Label(label="Kursor", xalign=0)
        title.get_style_context().add_class("title-big")
        sub = Gtk.Label(label=_("libreria mirini"), xalign=0)
        sub.get_style_context().add_class("note")
        names.pack_start(title, False, False, 0)
        names.pack_start(sub, False, False, 0)
        head.pack_start(names, True, True, 0)
        box.pack_start(head, False, False, 0)

        self.flow = Gtk.FlowBox()
        self.flow.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.flow.set_homogeneous(True)
        self.flow.set_min_children_per_line(2)
        self.flow.set_max_children_per_line(4)
        self.flow.set_activate_on_single_click(True)
        self.flow.set_row_spacing(6)
        self.flow.set_column_spacing(6)
        self.flow.connect("child-activated", self._on_child_activated)
        lib_scroll = Gtk.ScrolledWindow()
        lib_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        lib_scroll.add(self.flow)
        box.pack_start(lib_scroll, True, True, 0)

        grid = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)
        buttons = (("new", _("Nuovo…"), self._on_new, 0, 0), ("dup", _("Duplica"), self._on_dup, 1, 0),
                   ("rename", _("Rinomina…"), self._on_rename, 0, 1),
                   ("delete", _("Elimina"), self._on_delete, 1, 1))
        for key, label, handler, col, row in buttons:
            b = Gtk.Button(label=label)
            b.connect("clicked", handler)
            self.widgets[key] = b
            grid.attach(b, col, row, 1, 1)
        restore = Gtk.Button(label=_("Ripristina preset mancanti"))
        restore.connect("clicked", self._on_restore)
        self.widgets["restore"] = restore
        grid.attach(restore, 0, 2, 2, 1)
        box.pack_start(grid, False, False, 0)

        self.status = Gtk.Label(xalign=0)
        self.status.set_line_wrap(True)
        box.pack_start(self.status, False, False, 0)

        vis_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vis_row.pack_start(Gtk.Label(label=_("Mostra mirino sullo schermo"), xalign=0),
                           True, True, 0)
        self.visible_switch = Gtk.Switch()
        self.visible_switch.connect("notify::active", self._on_visible_toggled)
        vis_row.pack_end(self.visible_switch, False, False, 0)
        box.pack_start(vis_row, False, False, 0)
        lang_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lang_row.pack_start(Gtk.Label(label=_("Lingua"), xalign=0), True, True, 0)
        lang = Gtk.ComboBoxText()
        for code, label in (("auto", _("Automatica (sistema)")), ("it", "Italiano"),
                            ("en", "English")):
            lang.append(code, label)
        lang.connect("changed", self._on_language)
        self._refreshers.append(lambda ch: lang.set_active_id(self.app.store.language))
        self.widgets["language"] = lang
        lang_row.pack_end(lang, False, False, 0)
        box.pack_start(lang_row, False, False, 0)
        extras = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, homogeneous=True)
        look = Gtk.Button(label=_("Aspetto e opzioni…"))
        look.connect("clicked", self._on_options)
        chat = Gtk.Button()
        chat_box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        from .chat import avatar
        chat_box.pack_start(avatar(22), False, False, 0)
        chat_box.pack_start(Gtk.Label(label=_("Assistente")), False, False, 0)
        chat.add(chat_box)
        chat.connect("clicked", lambda *_a: self.app.open_chat())
        self.widgets["options"], self.widgets["chat"] = look, chat
        extras.pack_start(look, True, True, 0)
        extras.pack_start(chat, True, True, 0)
        box.pack_start(extras, False, False, 0)
        quit_btn = Gtk.Button(label=_("Chiudi il programma"))
        quit_btn.connect("clicked", lambda *_: self.app.quit())
        box.pack_start(quit_btn, False, False, 0)
        return box

    def _rebuild_library(self) -> None:
        for child in self.flow.get_children():
            self.flow.remove(child)
        self._thumbs.clear()
        self._children.clear()
        for name in self.app.store.names():
            item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            da = Gtk.DrawingArea()
            da.set_size_request(THUMB, THUMB)
            da.connect("draw", self._on_thumb_draw, name)
            label = Gtk.Label(label=name, ellipsize=Pango.EllipsizeMode.END, max_width_chars=10)
            item.pack_start(da, False, False, 0)
            item.pack_start(label, False, False, 0)
            child = Gtk.FlowBoxChild()
            child.add(item)
            child.set_tooltip_text(name)
            child.profile_name = name
            self.flow.add(child)
            self._thumbs[name] = da
            self._children[name] = child
        self.flow.show_all()

    def _on_thumb_draw(self, widget: Gtk.DrawingArea, ctx: cairo.Context, name: str) -> bool:
        ch = self.app.store.profiles.get(name)
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        ctx.set_source_rgb(0.15, 0.15, 0.15)
        ctx.paint()
        if ch is not None:
            draw_fitted(ctx, ch, w, h, margin=8, max_zoom=4)
        return False

    def _select_active(self) -> None:
        child = self._children.get(self.app.store.active)
        if child is not None:
            self.flow.select_child(child)

    def _on_child_activated(self, _flow, child) -> None:
        if not self._loading:
            self.app.switch_profile(child.profile_name)  # calls reload()

    def _say(self, text: str) -> None:
        self.status.set_text(text)

    def _after_library_change(self) -> None:
        self.app.refresh()
        self.app.schedule_save()
        self.reload()

    # -- library actions --------------------------------------------------
    def _ask_name(self, title: str, default: str) -> str | None:
        dlg = Gtk.Dialog(title=title, transient_for=self.win, modal=True)
        dlg.add_buttons(_("Annulla"), Gtk.ResponseType.CANCEL, _("OK"), Gtk.ResponseType.OK)
        dlg.set_default_response(Gtk.ResponseType.OK)
        entry = Gtk.Entry(text=default, activates_default=True)
        area = dlg.get_content_area()
        area.set_spacing(8)
        _margins(area, 10)
        area.add(entry)
        dlg.show_all()
        result = entry.get_text().strip() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        return result or None

    def _ask_new(self) -> tuple[str, str] | None:
        """Returns (name, kind) or None."""
        dlg = Gtk.Dialog(title=_("Nuovo mirino"), transient_for=self.win, modal=True)
        dlg.add_buttons(_("Annulla"), Gtk.ResponseType.CANCEL, _("Crea"), Gtk.ResponseType.OK)
        dlg.set_default_response(Gtk.ResponseType.OK)
        entry = Gtk.Entry(text=_("Il mio mirino"), activates_default=True)
        kinds = Gtk.ComboBoxText()
        for kid, label in (("shapes", _("Forme (croce, punto, cerchio)")),
                           ("pixels_from_shapes", _("Pixel art, partendo dal mirino attuale")),
                           ("pixels", _("Pixel art, tela vuota")),
                           ("image", _("Da un'immagine PNG…"))):
            kinds.append(kid, label)
        kinds.set_active(0)
        area = dlg.get_content_area()
        area.set_spacing(8)
        _margins(area, 10)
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
        final = self.app.store.add(name, ch)
        self._say(_("Creato «{name}».").format(name=final))
        self._after_library_change()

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

    # =====================================================================
    # Editor (right)
    # =====================================================================
    def _build_editor(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        _margins(box, 12)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        frame = Gtk.Frame(label=_("Anteprima"))
        self.preview = Gtk.DrawingArea()
        self.preview.set_size_request(PREVIEW, PREVIEW)
        self.preview.connect("draw", self._on_preview_draw)
        frame.add(self.preview)
        top.pack_start(frame, False, False, 0)

        g = self._section(top, _("Generale (vale per tutti i tipi)"))
        g.set_hexpand(True)
        self._row(g, 0, _("Opacità"), self._scale("opacity"))
        self._row(g, 1, _("Offset X"), self._spin("offset_x"))
        self._row(g, 2, _("Offset Y"), self._spin("offset_y"))
        self._row(g, 3, _("Monitor"), self._monitor_combo())
        self._row(g, 4, _("Tasto"), self._shortcut("key"))
        self._row(g, 5, _("Controller"), self._shortcut("pad"))
        box.pack_start(top, False, False, 0)

        nb = self.notebook = Gtk.Notebook()
        self.widgets["notebook"] = nb
        nb.append_page(self._build_shapes_page(), Gtk.Label(label=_("Forme")))
        nb.append_page(self._build_pixels_page(), Gtk.Label(label=_("Pixel art")))
        nb.append_page(self._build_image_page(), Gtk.Label(label=_("Immagine")))
        nb.connect("switch-page", self._on_page)
        box.pack_start(nb, True, True, 0)
        return box

    def _on_page(self, _nb, _page, num: int) -> None:
        self._set("mode", MODES[num])

    # -- pages ------------------------------------------------------------
    def _page(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        _margins(page, 10)
        return page

    def _build_shapes_page(self) -> Gtk.Widget:
        page = self._page()
        cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        cols.pack_start(left, True, True, 0)
        cols.pack_start(right, True, True, 0)
        page.pack_start(cols, False, False, 0)

        g = self._section(left, _("Linee"))
        self._row(g, 0, _("Attive"), self._switch("arms"))
        dirs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for field, label in (("arm_top", _("Su")), ("arm_bottom", _("Giù")),
                             ("arm_left", _("Sx")), ("arm_right", _("Dx"))):
            dirs.pack_start(self._check(field, label), False, False, 0)
        self._row(g, 1, _("Direzioni"), dirs)
        self._row(g, 2, _("Lunghezza"), self._spin("arm_length"))
        self._row(g, 3, _("Spessore"), self._spin("arm_thickness"))
        self._row(g, 4, _("Distanza dal centro"), self._spin("arm_gap"))

        g = self._section(left, _("Punto centrale"))
        self._row(g, 0, _("Attivo"), self._switch("dot"))
        self._row(g, 1, _("Dimensione"), self._spin("dot_size"))
        self._row(g, 2, _("Rotondo"), self._switch("dot_round"))

        g = self._section(right, _("Cerchio"))
        self._row(g, 0, _("Attivo"), self._switch("circle"))
        self._row(g, 1, _("Raggio"), self._spin("circle_radius"))
        self._row(g, 2, _("Spessore"), self._spin("circle_thickness"))

        g = self._section(right, _("Colore e contorno"))
        self._row(g, 0, _("Colore"), self._color("color"))
        self._row(g, 1, _("Contorno"), self._switch("outline"))
        self._row(g, 2, _("Colore contorno"), self._color("outline_color"))
        self._row(g, 3, _("Spessore contorno"), self._spin("outline_thickness"))
        return page

    def _build_pixels_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        _margins(page, 10)
        self.pixel_editor = PixelEditor(lambda: self.ch, self._edited)
        self.widgets["pixel_editor"] = self.pixel_editor
        page.pack_start(self.pixel_editor, True, True, 0)

        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hint = Gtk.Label(xalign=0, wrap=True)
        hint.set_markup("<small>%s</small>" % _("Sinistro <b>disegna</b> · destro <b>cancella</b> · il quadrato giallo è il punto di mira"))
        side.pack_start(hint, False, False, 0)

        g = self._section(side, _("Pennello"))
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

        g = self._section(side, _("Tela"))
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
        page.pack_start(side, False, False, 0)
        return page

    def _build_image_page(self) -> Gtk.Widget:
        page = self._page()
        g = self._section(page, _("Immagine personalizzata"))
        self._row(g, 0, _("File"), self._image_chooser())
        self._row(g, 1, _("Scala"), self._spin("image_scale", step=0.05, digits=2))
        note = Gtk.Label(xalign=0, wrap=True)
        note.set_markup("<small>%s</small>" % _("Meglio un PNG con sfondo trasparente. Con scale intere (1, 2, 3…) i pixel restano nitidi."))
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

    # -- shortcuts / options -------------------------------------------------
    def _shortcut(self, kind: str) -> ShortcutRow:
        field = "hotkey" if kind == "key" else "pad_button"

        def put(combo: str) -> None:
            setattr(self.ch, field, combo)
            self.app.changed()  # refreshes the listener and saves

        row = ShortcutRow(self.app, kind, lambda: getattr(self.ch, field), put,
                          lambda c: self.app.store.hotkey_owner(kind, c, ignore=self.app.store.active),
                          say=self._say)
        self._refreshers.append(lambda ch: row.refresh())
        self.widgets["hotkey" if kind == "key" else "pad_button"] = row
        return row

    def _on_options(self, _btn) -> None:
        from .options import OptionsDialog

        OptionsDialog(self.app, self.win).show()

    # -- widget factories -------------------------------------------------
    def _section(self, parent: Gtk.Box, title: str) -> Gtk.Grid:
        frame = Gtk.Frame(label=title)
        grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        _margins(grid, 8)
        frame.add(grid)
        parent.pack_start(frame, False, False, 0)
        return grid

    @staticmethod
    def _row(grid: Gtk.Grid, row: int, label: str, widget: Gtk.Widget) -> None:
        lbl = Gtk.Label(label=label, xalign=0)
        lbl.set_size_request(130, -1)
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
        thumb = self._thumbs.get(self.app.store.active)
        if thumb is not None:
            thumb.queue_draw()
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
    def _on_language(self, combo) -> None:
        choice = combo.get_active_id()
        if not self._loading and choice and choice != self.app.store.language:
            self.app.set_language(choice)

    def _on_visible_toggled(self, sw, _p) -> None:
        if not self._loading and sw.get_active() != self.app.store.visible:
            self.app.set_visible(sw.get_active())

    def sync_visible(self) -> None:
        self._loading = True
        self.visible_switch.set_active(self.app.store.visible)
        self._loading = False

    def reload(self) -> None:
        """Push the active crosshair's values into every widget."""
        self._loading = True
        try:
            if list(self._children) != self.app.store.names():
                self._rebuild_library()
            self._select_active()
            self.visible_switch.set_active(self.app.store.visible)
            ch = self.ch
            for refresh in self._refreshers:
                refresh(ch)
            self.notebook.set_current_page(MODES.index(ch.mode))
        finally:
            self._loading = False
        self.preview.queue_draw()
        self.pixel_editor.queue_draw()
        for thumb in self._thumbs.values():
            thumb.queue_draw()

    # -- preview ----------------------------------------------------------
    def _on_preview_draw(self, widget: Gtk.DrawingArea, ctx: cairo.Context) -> bool:
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        paint_checker(ctx, w, h)
        zoom = draw_fitted(ctx, self.ch, w, h, margin=16, max_zoom=8)
        label = f"zoom {zoom:g}x"
        ctx.set_font_size(11)
        ext = ctx.text_extents(label)
        ctx.set_source_rgba(0, 0, 0, 0.65)
        ctx.rectangle(0, h - ext.height - 10, ext.width + 14, ext.height + 10)
        ctx.fill()
        ctx.set_source_rgb(1, 1, 1)
        ctx.move_to(7, h - 6)
        ctx.show_text(label)
        return False
