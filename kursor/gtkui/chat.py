"""Chat window of the built-in assistant."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib, Gtk  # noqa: E402

from .. import assistant  # noqa: E402
from ..i18n import _  # noqa: E402
from . import style  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def avatar(size: int) -> Gtk.Widget:
    try:
        pix = GdkPixbuf.Pixbuf.new_from_file_at_size(str(ASSETS / "assistant.png"), size, size)
        return Gtk.Image.new_from_pixbuf(pix)
    except GLib.Error:
        return Gtk.Label(label="🤖")


class ChatWindow:
    def __init__(self, app) -> None:
        self.app = app
        self.assistant = assistant.Assistant(app, app.post)
        self.widgets: dict[str, Gtk.Widget] = {}
        self._busy = False

        win = self.win = Gtk.Window(title=_("Assistente Kursor"))
        style.mark(win)
        app.watch_typing(win)
        win.set_default_size(460, 640)
        try:
            win.set_icon_from_file(str(ASSETS / "assistant.png"))
        except GLib.Error:
            pass
        win.connect("delete-event", lambda *_a: (win.hide(), True)[1])
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for side in ("start", "end", "top", "bottom"):
            getattr(root, f"set_margin_{side}")(12)
        win.add(root)

        head = Gtk.Box(spacing=10)
        head.pack_start(avatar(48), False, False, 0)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        title = Gtk.Label(label=_("Assistente"), xalign=0)
        title.get_style_context().add_class("title-big")
        self.mode_label = Gtk.Label(label=self._mode_text(), xalign=0)
        self.mode_label.get_style_context().add_class("note")
        names.pack_start(title, False, False, 0)
        names.pack_start(self.mode_label, False, False, 0)
        head.pack_start(names, True, True, 0)
        root.pack_start(head, False, False, 0)

        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.log = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.scroll.add(self.log)
        root.pack_start(self.scroll, True, True, 0)

        chips = Gtk.Box(spacing=6)
        for text in assistant.suggestions():
            b = Gtk.Button(label=text)
            b.get_style_context().add_class("chip")
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.connect("clicked", lambda _b, t=text: self.send(t))
            chips.pack_start(b, False, False, 0)
        strip = Gtk.ScrolledWindow()
        strip.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        strip.set_min_content_height(58)  # one row, scrolls sideways
        strip.add(chips)
        root.pack_start(strip, False, False, 0)

        row = Gtk.Box(spacing=6)
        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text(_("Scrivi qui… (es. «fai il mirino rosso»)"))
        self.entry.connect("activate", lambda *_a: self.send(self.entry.get_text()))
        self.send_btn = Gtk.Button(label=_("Invia"))
        self.send_btn.connect("clicked", lambda *_a: self.send(self.entry.get_text()))
        row.pack_start(self.entry, True, True, 0)
        row.pack_start(self.send_btn, False, False, 0)
        root.pack_start(row, False, False, 0)
        self.widgets.update(entry=self.entry, send=self.send_btn, log=self.log)

        self._bubble(assistant.greeting(), user=False)

    # -- helpers --------------------------------------------------------
    def _mode_text(self) -> str:
        return (_("Modalità: Claude (online)") if self.assistant.mode() == "claude"
                else _("Modalità: locale (offline)"))

    def present(self) -> None:
        self.mode_label.set_text(self._mode_text())
        self.win.show_all()
        self.win.present()
        self.entry.grab_focus()

    def _bubble(self, text: str, user: bool, actions: list[str] | None = None) -> Gtk.Widget:
        row = Gtk.Box(spacing=8)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        label = Gtk.Label(label=text, wrap=True, xalign=0)
        label.set_max_width_chars(34)
        box.pack_start(label, False, False, 0)
        for act in actions or []:
            note = Gtk.Label(label="✓ " + act, wrap=True, xalign=0)
            note.get_style_context().add_class("note")
            note.set_max_width_chars(38)
            box.pack_start(note, False, False, 0)
        box.get_style_context().add_class("bubble-user" if user else "bubble-bot")
        if user:
            row.pack_end(box, False, False, 0)
        else:
            who = avatar(32)
            who.set_valign(Gtk.Align.START)
            row.pack_start(who, False, False, 0)
            row.pack_start(box, False, False, 0)
        row.show_all()
        self.log.pack_start(row, False, False, 0)
        GLib.idle_add(self._to_bottom)
        return row

    def _to_bottom(self) -> bool:
        adj = self.scroll.get_vadjustment()
        adj.set_value(adj.get_upper() - adj.get_page_size())
        return False

    # -- conversation -----------------------------------------------------
    def send(self, text: str) -> None:
        text = text.strip()
        if not text or self._busy:
            return
        self.entry.set_text("")
        self._bubble(text, user=True)
        self._busy = True
        self.send_btn.set_sensitive(False)
        self._typing = self._bubble("…", user=False)
        self.assistant.send(text, self._deliver)

    def _deliver(self, reply: assistant.Reply) -> None:
        self.log.remove(self._typing)
        self._busy = False
        self.send_btn.set_sensitive(True)
        head, acts = assistant.split_reply(reply)
        self._bubble(head, user=False, actions=acts)
        self.entry.grab_focus()
