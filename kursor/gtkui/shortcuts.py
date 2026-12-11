"""A row that records a keyboard shortcut or a controller combo."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from .. import keys  # noqa: E402
from ..i18n import _  # noqa: E402

_MODS = ((Gdk.ModifierType.CONTROL_MASK, "ctrl"), (Gdk.ModifierType.MOD1_MASK, "alt"),
         (Gdk.ModifierType.SHIFT_MASK, "shift"), (Gdk.ModifierType.SUPER_MASK, "super"))


def combo_from_event(event) -> str:
    """Canonical combo for a GTK key event ("" for a lone modifier / unknown)."""
    keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
    ok, keyval, *_rest = keymap.translate_keyboard_state(event.hardware_keycode,
                                                         Gdk.ModifierType(0), 0)
    name = Gdk.keyval_name(keyval if ok and keyval else event.keyval) or ""
    if keys.modifier_of(name):
        return ""
    key = keys.canonical_key(name)
    if not key:
        return ""
    mods = [m for mask, m in _MODS if event.state & mask]
    return keys.normalize_combo("+".join(mods + [key]))


class ShortcutRow(Gtk.Box):
    """[ current shortcut ] [Registra] [✕]. `get()` returns the stored combo,
    `put(combo)` stores a new one ("" clears it). `owner(combo)` tells who already
    uses it. `capture_pad(cb)` asks the backend for the next controller combo."""

    def __init__(self, app, kind: str, get, put, owner, say=None) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.app, self.kind, self.get, self.put, self.owner = app, kind, get, put, owner
        self.say = say or (lambda text: None)
        self._handler = 0
        self._top = None
        self.label = Gtk.Label(xalign=0)
        self.label.set_hexpand(True)
        self.record = Gtk.Button(label=_("Registra"))
        self.clear = Gtk.Button(label="✕")
        self.clear.set_tooltip_text(_("Cancella"))
        self.record.connect("clicked", self._start)
        self.connect("destroy", self._on_destroy)
        self.clear.connect("clicked", self._clear)
        for w in (self.label, self.record, self.clear):
            self.pack_start(w, w is self.label, w is self.label, 0)
        self.refresh()

    def _on_destroy(self, *_a) -> None:
        if self.kind == "key" and self._handler > 0:
            self.app.recording_key = False

    def _pretty(self, combo: str) -> str:
        shown = keys.pretty_combo(combo) if self.kind == "key" else keys.pretty_pad(combo)
        return shown or _("(nessuno)")

    def refresh(self) -> None:
        self.label.set_text(self._pretty(self.get()))

    # -- recording --------------------------------------------------------
    def _start(self, _btn) -> None:
        if self._handler:
            return self._stop()
        self.record.set_label(_("Premi un tasto… (Esc annulla)") if self.kind == "key"
                              else _("Premi i pulsanti del controller…"))
        if self.kind == "key":
            self._top = self.get_toplevel()
            self._handler = self._top.connect("key-press-event", self._on_key)
            self.app.recording_key = True  # the key being recorded must not switch crosshair
        else:
            self._handler = -1
            self.app.hotkeys.capture_pad(self._got)

    def _stop(self) -> None:
        if self.kind == "key" and self._top is not None and self._handler > 0:
            self._top.disconnect(self._handler)
            self.app.recording_key = False
        elif self.kind == "pad":
            self.app.hotkeys.cancel_capture()
        self._handler, self._top = 0, None
        self.record.set_label(_("Registra"))

    def _on_key(self, _w, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self._stop()
            return True
        combo = combo_from_event(event)
        if combo:
            self._got(combo)
        return True  # swallow the key while recording

    def _got(self, combo: str) -> None:
        self._stop()
        who = self.owner(combo)
        if who:
            name = _("un'azione globale") if who.startswith("@") else f"«{who}»"
            self.say(_("{combo} è già usato da {who}.").format(
                combo=self._pretty(combo), who=name))
        else:
            self.put(combo)
            self.say("")
        self.refresh()

    def _clear(self, _btn) -> None:
        self._stop()
        self.put("")
        self.refresh()
