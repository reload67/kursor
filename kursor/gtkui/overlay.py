"""The click-through overlay window (wlr-layer-shell, OVERLAY layer)."""

from __future__ import annotations

import os
import sys

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell  # noqa: E402
except (ValueError, ImportError):
    GtkLayerShell = None

from .. import hypr  # noqa: E402
from ..config import Crosshair  # noqa: E402
from ..i18n import _  # noqa: E402
from ..render import draw, extent  # noqa: E402

NAMESPACE = "kursor"


def layer_shell_available() -> bool:
    if GtkLayerShell is None:
        return False
    try:
        return bool(GtkLayerShell.is_supported())
    except AttributeError:
        return True


def resolve_monitor(display: Gdk.Display, name: str):
    """Map a stored monitor name to a Gdk.Monitor (None = let compositor pick,
    which on Hyprland is the focused monitor)."""
    if not name or name == "auto":
        return None
    if name.startswith("gdk:"):
        try:
            idx = int(name[4:])
        except ValueError:
            return None
        return display.get_monitor(idx) if 0 <= idx < display.get_n_monitors() else None
    for m in hypr.monitors():
        if m["name"] != name:
            continue
        for i in range(display.get_n_monitors()):
            mon = display.get_monitor(i)
            geo = mon.get_geometry()
            if (geo.x, geo.y) == (m["x"], m["y"]):
                return mon
    return None


def _is_wayland_display(display: Gdk.Display) -> bool:
    return "Wayland" in type(display).__name__ or "Wayland" in display.__gtype__.name


def maybe_reexec_on_xwayland() -> None:
    """Compositors without layer-shell (GNOME/Mutter) cannot keep a Wayland
    window above everything. Their XWayland can, so restart under X11."""
    display = Gdk.Display.get_default()
    if (display is None or not _is_wayland_display(display) or layer_shell_available()
            or os.environ.get("KURSOR_REEXEC") or os.environ.get("GDK_BACKEND")
            or not os.environ.get("DISPLAY")):
        return
    env = dict(os.environ, GDK_BACKEND="x11", KURSOR_REEXEC="1")
    argv = list(getattr(sys, "orig_argv", [sys.executable] + sys.argv))
    print(_("kursor: questo compositor non ha layer-shell, riavvio su XWayland."), file=sys.stderr)
    os.execvpe(argv[0], argv, env)


class Overlay:
    def __init__(self) -> None:
        maybe_reexec_on_xwayland()
        self.win: Gtk.Window | None = None
        self.area: Gtk.DrawingArea | None = None
        self.ch = Crosshair()
        self.visible = True
        self._monitor_name: str | None = None
        self.layer_shell = layer_shell_available()
        if not self.layer_shell:
            print(_("kursor: layer-shell non disponibile, uso una finestra X11 sempre in primo piano."),
                  file=sys.stderr)

    # -- public ------------------------------------------------------
    def apply(self, ch: Crosshair, visible: bool) -> None:
        self.ch = ch
        self.visible = visible
        if not visible:
            if self.win is not None:
                self.win.hide()
            return
        if self.win is not None and ch.monitor != self._monitor_name:
            self._destroy()
        if self.win is None:
            self._build()
        self._resize()
        assert self.win is not None and self.area is not None
        self.area.queue_draw()
        if not self.win.get_visible():
            self.win.show_all()
        self._place_x11()

    def destroy(self) -> None:
        self._destroy()

    # -- internals ----------------------------------------------------
    def _destroy(self) -> None:
        if self.win is not None:
            self.win.destroy()
        self.win = None
        self.area = None

    def _build(self) -> None:
        self._monitor_name = self.ch.monitor
        win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, title=NAMESPACE)
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_accept_focus(False)
        win.set_focus_on_click(False)
        win.set_app_paintable(True)
        visual = win.get_screen().get_rgba_visual()
        if visual is not None:
            win.set_visual(visual)
        area = Gtk.DrawingArea()
        area.connect("draw", self._on_draw)
        win.add(area)
        # Empty input region: every click/hover goes to the window below.
        win.input_shape_combine_region(cairo.Region())

        if self.layer_shell:
            GtkLayerShell.init_for_window(win)
            GtkLayerShell.set_namespace(win, NAMESPACE)
            GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_exclusive_zone(win, -1)
            if hasattr(GtkLayerShell, "set_keyboard_mode"):
                GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
            monitor = resolve_monitor(win.get_display(), self.ch.monitor)
            if monitor is not None:
                GtkLayerShell.set_monitor(win, monitor)
            # No anchors: the compositor centres the surface on the monitor.
        else:
            win.set_type_hint(Gdk.WindowTypeHint.DOCK)
            win.set_keep_above(True)
            win.set_skip_taskbar_hint(True)
            win.set_skip_pager_hint(True)
            win.stick()
            if not win.get_screen().is_composited():
                print(_("kursor: manca un compositor (picom, xcompmgr, KWin, Mutter…): lo sfondo del mirino potrebbe non essere trasparente."),
                      file=sys.stderr)
        self.win, self.area = win, area

    def _place_x11(self) -> None:
        """Without layer-shell the window manager does not centre us: put the
        window on the chosen monitor (or the one under the pointer) ourselves."""
        if self.layer_shell or self.win is None:
            return
        display = self.win.get_display()
        monitor = resolve_monitor(display, self.ch.monitor)
        if monitor is None:
            pointer = display.get_default_seat().get_pointer()
            _screen, px, py = pointer.get_position()
            monitor = display.get_monitor_at_point(px, py) or display.get_primary_monitor()
        if monitor is None:
            return
        geo = monitor.get_geometry()
        w, h = self._surface_size()
        self.win.move(geo.x + geo.width // 2 - w // 2, geo.y + geo.height // 2 - h // 2)

    def _surface_size(self) -> tuple[int, int]:
        e = extent(self.ch)
        # Even dimensions so the centre lies exactly on a pixel boundary.
        return 2 * (e + abs(self.ch.offset_x)), 2 * (e + abs(self.ch.offset_y))

    def _resize(self) -> None:
        assert self.win is not None and self.area is not None
        w, h = self._surface_size()
        self.area.set_size_request(w, h)
        self.win.resize(w, h)

    def _on_draw(self, widget: Gtk.DrawingArea, ctx: cairo.Context) -> bool:
        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.set_source_rgba(0, 0, 0, 0)
        ctx.paint()
        ctx.set_operator(cairo.OPERATOR_OVER)
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        draw(ctx, self.ch, w // 2 + self.ch.offset_x, h // 2 + self.ch.offset_y)
        return False
