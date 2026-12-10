"""Click-through, always-on-top overlay window (Qt: Windows, macOS, and
Linux as a fallback)."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from ..config import Crosshair
from ..i18n import _
from .render import draw, extent


def find_screen(name: str):
    """Map a stored monitor name to a QScreen; None means "the one under the
    mouse pointer"."""
    screens = QGuiApplication.screens()
    if not name or name == "auto":
        return None
    if name.startswith("gdk:"):  # profile made by the GTK backend
        try:
            return screens[int(name[4:])]
        except (ValueError, IndexError):
            return None
    for s in screens:
        if s.name() == name:
            return s
    return None


def screen_label(index: int, screen) -> str:
    g = screen.geometry()
    r = screen.devicePixelRatio()
    return f"{screen.name() or _('Monitor {i}').format(i=index)} — {round(g.width() * r)}x{round(g.height() * r)}"


class Overlay(QWidget):
    layer_shell = False

    def __init__(self) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
                         | Qt.NoDropShadowWindowHint)
        for attr in (Qt.WA_TranslucentBackground, Qt.WA_ShowWithoutActivating,
                     Qt.WA_TransparentForMouseEvents, Qt.WA_NoSystemBackground,
                     Qt.WA_MacAlwaysShowToolWindow):
            self.setAttribute(attr, True)
        self.setWindowTitle("kursor-overlay")
        self.setFocusPolicy(Qt.NoFocus)
        self.ch = Crosshair()
        self._shown_once = False

    # -- public ----------------------------------------------------------
    def apply(self, ch: Crosshair, visible: bool) -> None:
        self.ch = ch
        if not visible:
            self.hide()
            return
        self._place()
        self.update()
        if not self.isVisible():
            self.show()
        if not self._shown_once:
            self._shown_once = True
        self._native_tweaks()

    def destroy_overlay(self) -> None:
        self.hide()
        self.deleteLater()

    # -- geometry --------------------------------------------------------
    def _surface_size(self) -> tuple[int, int]:
        """Size in device pixels; even so the centre sits on a pixel edge."""
        e = extent(self.ch)
        return 2 * (e + abs(self.ch.offset_x)), 2 * (e + abs(self.ch.offset_y))

    def _place(self) -> None:
        screen = find_screen(self.ch.monitor)
        if screen is None:
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        dpr = screen.devicePixelRatio()
        w, h = self._surface_size()
        lw, lh = max(1, round(w / dpr)), max(1, round(h / dpr))
        geo = screen.geometry()
        self.setFixedSize(lw, lh)
        self.move(geo.x() + geo.width() // 2 - lw // 2, geo.y() + geo.height() // 2 - lh // 2)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        dpr = self.devicePixelRatioF()
        p.scale(1 / dpr, 1 / dpr)  # draw in device pixels: 1 px stays 1 px
        draw(p, self.ch, self.width() * dpr / 2 + self.ch.offset_x,
             self.height() * dpr / 2 + self.ch.offset_y)
        p.end()

    # -- OS specific: real click-through and "above everything" ----------
    def _native_tweaks(self) -> None:
        try:
            if sys.platform == "win32":
                _win_tweak(int(self.winId()))
            elif sys.platform == "darwin":
                _mac_tweak(int(self.winId()))
        except Exception as exc:  # never let a cosmetic tweak kill the app
            print(_("kursor: impostazioni native della finestra non applicate: {err}").format(err=exc),
                  file=sys.stderr)


def _win_tweak(hwnd: int) -> None:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    GWL_EXSTYLE = -20
    WS_EX_LAYERED, WS_EX_TRANSPARENT = 0x00080000, 0x00000020
    WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x00000080, 0x08000000
    h = wintypes.HWND(hwnd)
    style = user32.GetWindowLongW(h, GWL_EXSTYLE)
    user32.SetWindowLongW(h, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT
                          | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
    # HWND_TOPMOST, no move/size/activate
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SetWindowPos(h, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)


def _mac_tweak(nsview: int) -> None:
    import ctypes
    import ctypes.util

    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    msg = objc.objc_msgSend

    def sel(name: str):
        return objc.sel_registerName(name.encode())

    def call(obj, name: str, restype=None, argtype=None, value=None):
        if argtype is None:
            fn = ctypes.cast(msg, ctypes.CFUNCTYPE(restype or ctypes.c_void_p,
                                                   ctypes.c_void_p, ctypes.c_void_p))
            return fn(obj, sel(name))
        fn = ctypes.cast(msg, ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, argtype))
        fn(obj, sel(name), value)
        return None

    window = call(ctypes.c_void_p(nsview), "window")
    if not window:
        return
    window = ctypes.c_void_p(window)
    call(window, "setIgnoresMouseEvents:", None, ctypes.c_bool, True)
    call(window, "setHasShadow:", None, ctypes.c_bool, False)
    call(window, "setOpaque:", None, ctypes.c_bool, False)
    call(window, "setLevel:", None, ctypes.c_long, 1000)  # NSScreenSaverWindowLevel
    # canJoinAllSpaces | stationary | fullScreenAuxiliary: visible over fullscreen apps
    call(window, "setCollectionBehavior:", None, ctypes.c_ulong, 1 | 16 | 256)
