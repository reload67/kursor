"""Command line entry point: `kursor [command]`."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import i18n, ipc
from .i18n import _

CLIENT_COMMANDS = ("toggle", "show", "hide", "next", "prev", "list", "status",
                   "reload", "chat", "share", "import", "quit")

HELP = """\
comandi:
  run               avvia il mirino in background (da usare in exec-once)
  settings          apre la finestra delle impostazioni (avvia il programma se serve)
  toggle|show|hide  mostra/nasconde il mirino
  next|prev         profilo successivo / precedente
  profile NOME      attiva il profilo NOME
  list              elenca i profili
  status            stato corrente (JSON)
  reload            rilegge config.json
  chat              apre l'assistente
  share [NOME]      stampa il codice di condivisione del mirino
  import CODICE     aggiunge il mirino di un codice di condivisione
  update            scarica l'ultima versione (git) e riavvia
  quit              chiude il programma
senza comando: apre le impostazioni (avviando il programma se non è attivo)
"""


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    config_arg = raw[raw.index("--config") + 1] if "--config" in raw[:-1] else None
    i18n.init_from_config(Path(config_arg) if config_arg else None)
    parser = argparse.ArgumentParser(prog="kursor", epilog=_(HELP),
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     description=_("Mirino personalizzato per Hyprland."))
    parser.add_argument("command", nargs="?", default="")
    parser.add_argument("arg", nargs="*", help=_("argomento del comando (es. nome profilo)"))
    parser.add_argument("--config", help=_("percorso alternativo di config.json (solo run)"))
    args = parser.parse_args(argv)
    cmd = args.command
    arg = " ".join(args.arg)

    if cmd == "update":
        from .update import run_update
        return run_update()
    if cmd == "run":
        return _run(show_settings=False, config=args.config)
    if cmd in ("", "settings"):
        reply = ipc.send("settings")
        if reply is not None:
            print(reply)
            return 0 if not reply.startswith("error") else 1
        return _run(show_settings=True, config=args.config)
    if cmd in CLIENT_COMMANDS or cmd == "profile":
        if cmd == "profile" and not arg:
            parser.error(_("profile richiede il nome del profilo"))
        if cmd == "import" and not arg:
            parser.error(_("import richiede un codice di condivisione"))
        reply = ipc.send(f"{cmd} {arg}".strip())
        if reply is None:
            print(_("kursor non è in esecuzione (avvialo con: kursor run)"),
                  file=sys.stderr)
            return 1
        print(reply)
        return 1 if reply.startswith("error") else 0
    parser.error(_("comando sconosciuto: {cmd}").format(cmd=cmd))
    return 2


def pick_backend() -> str:
    """gtk on Linux (layer-shell on Wayland), qt on Windows and macOS."""
    forced = os.environ.get("KURSOR_BACKEND", "").lower()
    if forced in ("gtk", "qt"):
        return forced
    return "qt" if sys.platform in ("win32", "darwin") else "gtk"


DEPS_HELP = {
    "gtk": ("Dipendenze GTK mancanti ({err}).\n"
            "Arch/CachyOS: sudo pacman -S python-gobject gtk3 gtk-layer-shell\n"
            "Debian/Ubuntu: sudo apt install python3-gi python3-gi-cairo python3-cairo "
            "gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1\n"
            "Fedora: sudo dnf install python3-gobject gtk3 gtk-layer-shell\n"
            "(altre distro: vedi README)"),
    "qt": "Dipendenze Qt mancanti ({err}).\nInstalla con: pip install PySide6",
}


def _run(show_settings: bool, config: str | None) -> int:
    backend = pick_backend()
    for attempt in (backend, "qt" if backend == "gtk" else "gtk"):
        try:
            if attempt == "gtk":
                from .gtkui.app import App
            else:
                from .qtui.app import App
        except (ImportError, ValueError) as exc:
            if attempt == backend and not os.environ.get("KURSOR_BACKEND"):
                last = (attempt, exc)
                if sys.platform in ("win32", "darwin"):
                    break  # no useful second choice
                continue  # Linux: try the other toolkit before giving up
            last = (attempt, exc)
            break
        return App(show_settings=show_settings, config_path=config).run()
    print(_(DEPS_HELP[backend]).format(err=last[1]), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
