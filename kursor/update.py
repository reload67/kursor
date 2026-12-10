"""`kursor update`: pull the latest version from the git repository Kursor was
installed from (git clone), refresh the launcher/icons and restart the daemon."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from . import ipc
from .i18n import _

ROOT = Path(__file__).resolve().parent.parent


def _git(root: Path, *args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          timeout=timeout)


def _first_line(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def restart_daemon(root: Path) -> bool:
    """Stop a running daemon and start the new code. True if one was running."""
    if ipc.send("ping") is None:
        return False
    ipc.send("quit")
    for _i in range(40):
        if ipc.send("ping") is None:
            break
        time.sleep(0.1)
    env = dict(os.environ, PYTHONPATH=str(root) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    kwargs = {"creationflags": 0x00000008 | 0x00000200} if sys.platform == "win32" \
        else {"start_new_session": True}
    subprocess.Popen([sys.executable, "-m", "kursor", "run"], cwd=str(root), env=env,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, **kwargs)
    return True


def run_update(root: Path = ROOT, restart: bool = True) -> int:
    if not (root / ".git").exists():
        print(_("Questa copia di Kursor non è stata installata con git, quindi non si può aggiornare da sola.\n"
                "Installa dal repository con: git clone <indirizzo-del-repo> ~/kursor && cd ~/kursor && ./install.sh --deps"),
              file=sys.stderr)
        return 1
    try:
        before = _git(root, "rev-parse", "HEAD").stdout.strip()
        pull = _git(root, "pull", "--ff-only")
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(_("Impossibile eseguire git: {err}").format(err=exc), file=sys.stderr)
        return 1
    if pull.returncode != 0:
        print(_("Aggiornamento non riuscito: {err}").format(err=_first_line(pull.stderr or pull.stdout)),
              file=sys.stderr)
        return 1
    after = _git(root, "rev-parse", "HEAD").stdout.strip()
    if before == after:
        print(_("Kursor è già aggiornato."))
        return 0
    log = _git(root, "log", "--format=  • %s", f"{before}..{after}").stdout.strip()
    print(_("Aggiornato. Novità:") + "\n" + log)
    if sys.platform.startswith("linux") and (root / "install.sh").exists():
        done = subprocess.run(["bash", str(root / "install.sh")], capture_output=True, text=True,
                              env=dict(os.environ, PYTHON=sys.executable))
        if done.returncode != 0:
            print(_("Nota: l'installer ha segnalato un problema (probabilmente mancano dipendenze). "
                    "Esegui: ./install.sh --deps"), file=sys.stderr)
    if restart and restart_daemon(root):
        print(_("Kursor è stato riavviato con la nuova versione."))
    else:
        print(_("Avvia Kursor per usare la nuova versione."))
    return 0
