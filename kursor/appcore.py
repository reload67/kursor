"""Behaviour shared by the GTK and Qt daemons: control-socket commands,
shortcuts, look & feel settings. A backend class mixes this in and provides
`store`, `overlay`, `settings`, `hotkeys` and the toolkit hooks listed below."""

from __future__ import annotations

import json
import sys

from .config import Crosshair, Store, clean_ai, clean_ui
from .i18n import _


class CoreMixin:
    # -- hooks the backend implements ------------------------------------
    #   refresh_overlay(), schedule_save(), flush_save(), open_settings(),
    #   quit(), apply_style(), available_fonts(), rebuild_settings(),
    #   settings_focused(), post(fn)

    # -- state --------------------------------------------------------
    def current(self) -> Crosshair:
        return self.store.current()

    def shown(self) -> tuple[Crosshair, bool]:
        """What the overlay shows now: the active crosshair, unless "aim" is
        held (right mouse button / controller button) and changes it."""
        ch, visible = self.store.current(), self.store.visible
        if getattr(self, "aiming", False):
            aim = self.store.aim
            if aim["mode"] == "hide":
                visible = False
            elif aim["mode"] == "swap" and aim["profile"] in self.store.profiles:
                ch = self.store.profiles[aim["profile"]]
        return ch, visible

    def refresh(self) -> None:
        self.overlay.apply(*self.shown())
        self.hotkeys.update(self.store)

    def set_aiming(self, held: bool) -> None:
        self.aiming = held
        self.overlay.apply(*self.shown())

    def toggle_favorite(self, name: str) -> bool:
        ch = self.store.profiles.get(name)
        if ch is None:
            return False
        ch.favorite = not ch.favorite
        self.schedule_save()
        return ch.favorite

    def share_code(self, name: str | None = None) -> str:
        """Share code of a crosshair (the active one by default). Raises ShareError."""
        from .share import encode

        name = name or self.store.active
        return encode(name, self.store.profiles[name])

    def import_code(self, code: str) -> str:
        """Add the crosshair of a share code and make it active. Raises ShareError."""
        from .share import decode

        name, ch = decode(code)
        ch.monitor = self.store.current().monitor
        final = self.store.import_profile(name, ch)
        self.library_changed()
        return final

    def changed(self) -> None:
        """The active crosshair was edited: redraw now, save shortly."""
        self.refresh()
        self.schedule_save()

    def library_changed(self) -> None:
        """Profiles were added/renamed/deleted."""
        self.refresh()
        self.schedule_save()
        if self.settings is not None:
            self.settings.reload()

    def set_visible(self, visible: bool) -> None:
        self.store.visible = visible
        self.refresh()
        self.schedule_save()
        if self.settings is not None:
            self.settings.sync_visible()

    def switch_profile(self, name: str) -> bool:
        if not self.store.set_active(name):
            return False
        self.refresh()
        self.schedule_save()
        if self.settings is not None:
            self.settings.reload()
        return True

    # -- look, shortcuts, assistant --------------------------------------
    def set_ui(self, **changes) -> None:
        self.store.ui = clean_ui({**self.store.ui, **changes})
        self.apply_style()
        self.schedule_save()

    def set_ai(self, **changes) -> None:
        self.store.ai = clean_ai({**self.store.ai, **changes})
        self.schedule_save()

    def hotkeys_changed(self) -> None:
        self.hotkeys.update(self.store)
        self.schedule_save()
        if self.settings is not None:
            self.settings.reload()

    def hotkey_status(self) -> str:
        names = ", ".join(b.name for b in self.hotkeys.backends if b.works) or _("nessuno")
        extra = " ".join(self.hotkeys.messages)
        return (_("Sistema di ascolto: {names}.").format(names=names) + " " + extra).strip()

    def on_trigger(self, action: str, arg: str) -> None:
        """A shortcut (keyboard or controller) fired."""
        if action == "profile":
            self.switch_profile(arg)
        elif action == "aim":
            self.set_aiming(arg == "1")
        else:
            self.handle(action)

    # -- control socket -----------------------------------------------
    def handle(self, line: str) -> str:
        cmd, _sep, arg = line.partition(" ")
        arg = arg.strip()
        if cmd == "ping":
            return "pong"
        if cmd == "toggle":
            self.set_visible(not self.store.visible)
            return _("visibile") if self.store.visible else _("nascosto")
        if cmd == "show":
            self.set_visible(True)
            return _("visibile")
        if cmd == "hide":
            self.set_visible(False)
            return _("nascosto")
        if cmd in ("next", "prev"):
            name = self.store.cycle(1 if cmd == "next" else -1)
            self.switch_profile(name)
            return name
        if cmd == "profile":
            if self.switch_profile(arg):
                return self.store.active
            return _("error: profilo '{name}' inesistente").format(name=arg)
        if cmd == "list":
            return "\n".join(("* " if n == self.store.active else "  ") + n
                             for n in self.store.names())
        if cmd == "status":
            return json.dumps({"visible": self.store.visible, "profile": self.store.active,
                               "layer_shell": getattr(self.overlay, "layer_shell", False),
                               "backend": self.backend_name})
        if cmd == "settings":
            self.open_settings()
            return "ok"
        if cmd == "chat":
            self.open_chat()
            return "ok"
        if cmd in ("share", "import"):
            from .share import ShareError

            try:
                if cmd == "share":
                    return self.share_code(arg if arg in self.store.profiles else None)
                return _("Importato «{name}».").format(name=self.import_code(arg))
            except ShareError as exc:
                return "error: " + str(exc)
        if cmd == "reload":
            self.store = Store.load(self.store.path)
            self.apply_style()
            self.refresh()
            if self.settings is not None:
                self.settings.reload()
            return "ok"
        if cmd == "quit":
            self.quit_soon()
            return "ok"
        return _("error: comando sconosciuto '{cmd}'").format(cmd=cmd)

    def save_error(self, exc: OSError) -> None:
        print(_("kursor: impossibile salvare la configurazione: {err}").format(err=exc), file=sys.stderr)
