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
