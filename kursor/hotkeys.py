"""Global shortcuts: keyboard keys and controller buttons that switch crosshair.

`Dispatcher` is pure logic (testable, no OS access). The backends feed it:
  * EvdevBackend  - Linux, reads /dev/input (works on Wayland; needs the `input` group)
  * PynputBackend - Windows, macOS, X11
  * PygameBackend - controllers on Windows/macOS (SDL)
Kursor only compares what it reads with your shortcuts: key presses are never
stored, logged or sent anywhere."""

from __future__ import annotations

import os
import sys
import threading
import time
from typing import Callable

from . import keys
from .i18n import _

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")  # no banner on import

Trigger = Callable[[str, str], None]   # (action, argument)


class Dispatcher:
    def __init__(self, trigger: Trigger, is_blocked: Callable[[], bool] = lambda: False,
                 is_typing: Callable[[], bool] | None = None) -> None:
        self.trigger = trigger
        self.is_blocked = is_blocked  # aim: True while a Kursor window has focus
        # keys and buttons: True only while typing in a Kursor text field or recording
        # a shortcut, so a crosshair's key also works with the Kursor window in front
        self.is_typing = is_typing or is_blocked
        self.enabled = True
        self._keys: dict[str, tuple[str, str]] = {}
        self._pads: dict[frozenset, tuple[str, str]] = {}
        self._mods: set[str] = set()
        self._down: set[str] = set()
        self._pad_down: set[str] = set()
        self._pad_peak: set[str] = set()
        self._capture: tuple[str, Callable[[str], None]] | None = None
        self._aim: tuple[bool, str] = (False, "")   # (right mouse button, controller button)
        self._aim_held: set[str] = set()
        self._lock = threading.Lock()

    # -- configuration ----------------------------------------------------
    def set_bindings(self, bindings: list[tuple[str, str, str, str]], enabled: bool) -> None:
        keys_map: dict[str, tuple[str, str]] = {}
        pads_map: dict[frozenset, tuple[str, str]] = {}
        for kind, combo, action, arg in bindings:
            if kind == "key":
                keys_map.setdefault(combo, (action, arg))
            else:
                pads_map.setdefault(frozenset(combo.split("+")), (action, arg))
        with self._lock:
            self._keys, self._pads, self.enabled = keys_map, pads_map, enabled

    def set_aim(self, mouse: bool, pad: str, enabled: bool) -> None:
        """Which inputs count as "aiming" (held = aim). Disabled: nothing does."""
        with self._lock:
            self._aim = (mouse, pad) if enabled else (False, "")
            release = bool(self._aim_held) and not enabled
            if release:
                self._aim_held.clear()
        if release:
            self.trigger("aim", "0")

    def wants_mouse(self) -> bool:
        with self._lock:
            return self._aim[0]

    def aim_event(self, source: str, down: bool) -> None:
        """source: "mouse" (right button) or "pad" (the chosen controller button).
        Fires ("aim", "1") when aiming starts and ("aim", "0") when it ends."""
        with self._lock:
            mouse, pad = self._aim
            wanted = (source == "mouse" and mouse) or (source == "pad" and bool(pad))
            active = self.enabled
            held = self._aim_held
            if down:
                if not wanted or not active or source in held:
                    return
            elif source not in held:
                return
        if down:
            if self.is_blocked():   # e.g. right-click erasing in the pixel editor
                return
            with self._lock:
                start = not held
                held.add(source)
            if start:
                self.trigger("aim", "1")
        else:
            with self._lock:
                held.discard(source)
                end = not held
            if end:
                self.trigger("aim", "0")

    def capture(self, kind: str, callback: Callable[[str], None]) -> None:
        """The next key combo (kind "key") or controller combo ("pad") goes to
        `callback` instead of triggering anything. Called from the backend thread."""
        with self._lock:
            self._capture = (kind, callback)
            self._pad_peak = set()

    def cancel_capture(self) -> None:
        with self._lock:
            self._capture = None

    # -- events from the backends ----------------------------------------
    def key_event(self, raw_name: str, down: bool) -> None:
        mod = keys.modifier_of(raw_name)
        if mod:
            (self._mods.add if down else self._mods.discard)(mod)
            return
        key = keys.canonical_key(raw_name)
        if not key:
            return
        if not down:
            self._down.discard(key)
            return
        if key in self._down:
            return  # auto-repeat of a held key
        self._down.add(key)
        combo = "+".join([m for m in keys.MODIFIERS if m in self._mods] + [key])
        with self._lock:
            cap = self._capture
            if cap and cap[0] == "key":
                self._capture = None
            hit = self._keys.get(combo)
            active = self.enabled
        if cap and cap[0] == "key":
            cap[1](combo)
        elif hit and active and not self.is_typing():
            self.trigger(*hit)

    def pad_event(self, name: str, down: bool) -> None:
        if name not in keys.PAD_BUTTONS:
            return
        with self._lock:
            aim_pad = self._aim[1]
            capturing = self._capture is not None and self._capture[0] == "pad"
        if name == aim_pad and not capturing:
            self.aim_event("pad", down)
        if down:
            if name in self._pad_down:
                return
            self._pad_down.add(name)
            with self._lock:
                capturing = self._capture is not None and self._capture[0] == "pad"
                if capturing:
                    self._pad_peak |= self._pad_down
                hit = self._pads.get(frozenset(self._pad_down))
                active = self.enabled
            if not capturing and hit and active and not self.is_typing():
                self.trigger(*hit)
            return
        self._pad_down.discard(name)
        if not self._pad_down:
            with self._lock:
                cap = self._capture
                peak = self._pad_peak
                if cap and cap[0] == "pad" and peak:
                    self._capture = None
                    self._pad_peak = set()
                else:
                    cap = None
            if cap:  # the whole combo has been released: that is the choice
                cap[1](keys.normalize_pad("+".join(sorted(peak, key=keys.PAD_BUTTONS.index)[:keys.MAX_PAD_COMBO])))


# =============================================================================
# Backends
# =============================================================================
class _ThreadBackend:
    name = ""

    def __init__(self, dispatcher: Dispatcher, status: Callable[[str], None]) -> None:
        self.d = dispatcher
        self.status = status
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.works = False

    def start(self) -> None:
        self._thread = threading.Thread(target=self._guard, name=f"kursor-{self.name}", daemon=True)
        self._thread.start()

    def _guard(self) -> None:
        try:
            self._run()
        except Exception as exc:  # a broken input stack must never kill the app
            self.status(_("kursor: scorciatoie ({name}) non attive: {err}").format(name=self.name, err=exc))

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:  # pragma: no cover - overridden
        raise NotImplementedError


class EvdevBackend(_ThreadBackend):
    """Keyboards and gamepads straight from /dev/input (read only, no grab)."""
    name = "evdev"
    ABS_HAT = {"ABS_HAT0X": ("dpad_left", "dpad_right"), "ABS_HAT0Y": ("dpad_up", "dpad_down")}

    @staticmethod
    def importable() -> bool:
        try:
            import evdev  # noqa: F401
            return True
        except ImportError:
            return False

    def _classify(self, dev, ecodes) -> str:
        caps = dev.capabilities().get(ecodes.EV_KEY, [])
        if ecodes.BTN_SOUTH in caps:
            return "pad"
        if ecodes.KEY_A in caps and ecodes.KEY_ENTER in caps:
            return "keyboard"
        if ecodes.BTN_RIGHT in caps and ecodes.BTN_LEFT in caps:
            return "mouse"  # only the right button is looked at (for "aim")
        return ""

    def _run(self) -> None:
        import selectors
        import evdev
        from evdev import ecodes

        sel = selectors.DefaultSelector()
        opened: dict[str, object] = {}
        denied = False
        hat_state: dict[tuple[int, str], int] = {}
        last_scan = 0.0
        while not self._stop.is_set():
            if time.monotonic() - last_scan > 3.0:  # hot-plug: look for new devices
                last_scan = time.monotonic()
                for path in evdev.list_devices():
                    if path in opened:
                        continue
                    try:
                        dev = evdev.InputDevice(path)
                    except PermissionError:
                        denied = True
                        continue
                    except OSError:
                        continue
                    kind = self._classify(dev, ecodes)
                    if not kind or (kind == "mouse" and not self.d.wants_mouse()):
                        dev.close()  # mice are only read while "aim" uses the right button
                        continue
                    dev._kursor_kind = kind
                    opened[path] = dev
                    sel.register(dev, selectors.EVENT_READ)
                    self.works = True
                if not self.d.wants_mouse():
                    for path, dev in list(opened.items()):
                        if dev._kursor_kind == "mouse":
                            sel.unregister(dev)
                            del opened[path]
                            dev.close()
                if denied and not opened:
                    self.status(_("kursor: nessun permesso su /dev/input. Aggiungi il tuo utente al gruppo 'input' (sudo usermod -aG input $USER) e riaccedi."))
                    denied = False
            if not opened:
                time.sleep(1.0)
                continue
            for key, _mask in sel.select(timeout=0.5):
                dev = key.fileobj
                try:
                    for ev in dev.read():
                        self._handle(dev, ev, ecodes, hat_state)
                except OSError:  # unplugged
                    sel.unregister(dev)
                    opened.pop(dev.path, None)
                    try:
                        dev.close()
                    except OSError:
                        pass
        for dev in opened.values():
            try:
                dev.close()
            except OSError:
                pass

    def _handle(self, dev, ev, ecodes, hat_state) -> None:
        if ev.type == ecodes.EV_KEY and ev.code == ecodes.BTN_RIGHT:
            if ev.value in (0, 1):
                self.d.aim_event("mouse", ev.value == 1)
            return
        if ev.type == ecodes.EV_KEY:
            names = ecodes.bytype[ecodes.EV_KEY].get(ev.code) or ecodes.BTN.get(ev.code) or ""
            names = names if isinstance(names, list) else [names]
            for n in names:
                if n in keys.EVDEV_PAD:
                    self.d.pad_event(keys.EVDEV_PAD[n], ev.value != 0)
                    return
            if names and dev._kursor_kind == "keyboard":
                self.d.key_event(names[0], ev.value != 0)
        elif ev.type == ecodes.EV_ABS and dev._kursor_kind == "pad":
            self.handle_abs(dev, ecodes.ABS.get(ev.code, ""), ev.value, hat_state,
                            lambda code: dev.absinfo(code).max)

    def handle_abs(self, dev, name: str, value: int, hat_state, absmax) -> None:
        """D-pad (hat) and analog triggers -> button events."""
        if name in self.ABS_HAT:
            neg, pos = self.ABS_HAT[name]
            prev = hat_state.get((id(dev), name), 0)
            if prev != value:
                if prev:
                    self.d.pad_event(neg if prev < 0 else pos, False)
                if value:
                    self.d.pad_event(neg if value < 0 else pos, True)
                hat_state[(id(dev), name)] = value
        elif name in ("ABS_Z", "ABS_RZ"):
            button = "lt" if name == "ABS_Z" else "rt"
            top = absmax(2 if name == "ABS_Z" else 5) or 255
            held = hat_state.get((id(dev), name), 0)
            if value > top * 0.55 and not held:
                hat_state[(id(dev), name)] = 1
                self.d.pad_event(button, True)
            elif value < top * 0.35 and held:
                hat_state[(id(dev), name)] = 0
                self.d.pad_event(button, False)


class PynputBackend(_ThreadBackend):
    """Keyboard (and the right mouse button, for "aim") on Windows, macOS and
    X11 (on macOS it needs the Input Monitoring / Accessibility permission)."""
    name = "pynput"

    @staticmethod
    def importable() -> bool:
        try:
            from pynput import keyboard  # noqa: F401
            return True
        except Exception:  # not installed, or no display
            return False

    def _run(self) -> None:
        from pynput import keyboard

        def raw(listener, key) -> str:
            k = listener.canonical(key)
            name = getattr(k, "name", None)
            return name or (getattr(k, "char", None) or "")

        listener = keyboard.Listener(
            on_press=lambda k: self.d.key_event(raw(listener, k), True),
            on_release=lambda k: self.d.key_event(raw(listener, k), False))
        listener.start()
        clicks = None
        try:
            from pynput import mouse

            def on_click(_x, _y, button, pressed):
                if button == mouse.Button.right:
                    self.d.aim_event("mouse", pressed)

            clicks = mouse.Listener(on_click=on_click)
            clicks.start()
        except Exception:  # no mouse support here: aiming with the mouse is just off
            clicks = None
        self.works = True
        while not self._stop.is_set():
            time.sleep(0.3)
        listener.stop()
        if clicks is not None:
            clicks.stop()


class PygameBackend(_ThreadBackend):
    """Controllers through SDL (cross-platform). Uses the SDL game-controller
    layer so an Xbox, PlayStation or Switch pad gives the same button names."""
    name = "pygame"

    @staticmethod
    def importable() -> bool:
        try:
            import pygame  # noqa: F401
            return True
        except Exception:
            return False

    def _run(self) -> None:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame
        from pygame._sdl2 import controller

        pygame.display.init()
        controller.init()
        self.works = True
        pads: dict[int, object] = {}
        trig_down = {4: False, 5: False}
        for i in range(controller.get_count()):
            if controller.is_controller(i):
                pads[i] = controller.Controller(i)
        while not self._stop.is_set():
            for e in pygame.event.get():
                self.handle(e, pygame, controller, pads, trig_down)
            time.sleep(0.01)
        controller.quit()
        pygame.display.quit()

    def handle(self, e, pygame, controller, pads, trig_down) -> None:
        if e.type == pygame.CONTROLLERDEVICEADDED:
            if controller.is_controller(e.device_index):
                pads[e.device_index] = controller.Controller(e.device_index)
        elif e.type in (pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERBUTTONUP):
            name = keys.SDL_PAD.get(e.button)
            if name:
                self.d.pad_event(name, e.type == pygame.CONTROLLERBUTTONDOWN)
        elif e.type == pygame.CONTROLLERAXISMOTION and e.axis in trig_down:
            button = "lt" if e.axis == 4 else "rt"
            if e.value > 18000 and not trig_down[e.axis]:
                trig_down[e.axis] = True
                self.d.pad_event(button, True)
            elif e.value < 11000 and trig_down[e.axis]:
                trig_down[e.axis] = False
                self.d.pad_event(button, False)


class Hotkeys:
    """Owns the dispatcher and picks the backends that fit this system.
    `post(fn)` runs fn on the UI thread."""

    def __init__(self, handler: Trigger, post: Callable[[Callable], None],
                 is_blocked: Callable[[], bool] = lambda: False,
                 status: Callable[[str], None] | None = None,
                 is_typing: Callable[[], bool] | None = None) -> None:
        self.post = post
        self._status = status or (lambda msg: print(msg, file=sys.stderr))
        self.messages: list[str] = []
        self.dispatcher = Dispatcher(lambda action, arg: post(lambda: handler(action, arg)),
                                     is_blocked, is_typing)
        self.backends: list[_ThreadBackend] = []

    def _say(self, msg: str) -> None:
        if msg not in self.messages:
            self.messages.append(msg)
            self._status(msg)

    def start(self) -> None:
        d, say = self.dispatcher, self._say
        chosen: list[_ThreadBackend] = []
        if sys.platform.startswith("linux") and EvdevBackend.importable():
            chosen.append(EvdevBackend(d, say))   # keyboards + pads, works on Wayland
        else:
            if PynputBackend.importable():
                chosen.append(PynputBackend(d, say))
            else:
                say(_("kursor: tastiera globale non disponibile (installa 'pynput'"
                      " o, su Linux, 'python-evdev')."))
            if PygameBackend.importable():
                chosen.append(PygameBackend(d, say))
            else:
                say(_("kursor: controller non disponibile (installa 'pygame'"
                      " o, su Linux, 'python-evdev')."))
        for backend in chosen:
            backend.start()
        self.backends = chosen

    def update(self, store) -> None:
        self.dispatcher.set_bindings(store.bindings(), store.hotkeys_enabled)
        aim = store.aim
        self.dispatcher.set_aim(aim["mouse"], aim["pad"],
                                aim["mode"] != "off" and store.hotkeys_enabled)

    def capture_pad(self, callback: Callable[[str], None]) -> None:
        self.dispatcher.capture("pad", lambda combo: self.post(lambda: callback(combo)))

    def cancel_capture(self) -> None:
        self.dispatcher.cancel_capture()

    def stop(self) -> None:
        for b in self.backends:
            b.stop()
