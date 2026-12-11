"""Applies the chosen theme/font to our GTK windows (CSS scoped to .kursor)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gtk, PangoCairo  # noqa: E402

from .. import themes  # noqa: E402

_provider: Gtk.CssProvider | None = None


def apply(ui: dict) -> None:
    """(Re)load the stylesheet for the stored UI settings."""
    global _provider
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    if _provider is None:
        _provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(screen, _provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_USER)
    try:
        _provider.load_from_data(themes.gtk_css(ui).encode())
    except Exception as exc:  # a bad rule must not break the app
        print(f"kursor: stile non applicato: {exc}")


def mark(widget: Gtk.Widget) -> Gtk.Widget:
    """Make a window of ours follow the theme."""
    widget.get_style_context().add_class("kursor")
    return widget


def font_families() -> list[str]:
    try:
        names = [f.get_name() for f in PangoCairo.font_map_get_default().list_families()]
    except Exception:
        names = []
    return sorted(set(names), key=str.lower)


def _block_wheel(widget: Gtk.Widget, _event) -> bool:
    """Scrolling over a slider, list or number box scrolls the page, not the value.

    A typed-in number box keeps the wheel while it has the keyboard focus."""
    if isinstance(widget, Gtk.SpinButton) and widget.has_focus():
        return False
    widget.stop_emission_by_name("scroll-event")
    return False  # not handled: the event goes on to the scrolled page


def guard_wheel(root: Gtk.Widget) -> None:
    """Stop the mouse wheel from changing values by accident (it used to change
    the theme or the crosshair while you scrolled a page)."""
    stack = [root]
    while stack:
        w = stack.pop()
        if isinstance(w, (Gtk.Scale, Gtk.ComboBox, Gtk.SpinButton)) and not getattr(w, "_kursor_wheel", False):
            w._kursor_wheel = True
            w.connect("scroll-event", _block_wheel)
        if isinstance(w, Gtk.Container):
            w.forall(stack.append)
