#!/usr/bin/env bash
# Kursor installer for Linux (any distro). No root needed for the install itself.
#   ./install.sh              install (links the launcher, icons and menu entry)
#   ./install.sh --deps       also install system dependencies (asks for sudo)
#   ./install.sh --uninstall  remove what the installer created
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="${PYTHON:-python3}"
BIN="${XDG_BIN_HOME:-$HOME/.local/bin}"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS="$DATA/applications"
ICONS="$DATA/icons/hicolor"
SIZES=(16 32 48 64 128 256 512)

# Messages follow the system language: Italian if it, English otherwise.
case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in it*) L=it ;; *) L=en ;; esac
say() { if [[ $L == it ]]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi; }

if [[ "$(uname -s)" != "Linux" ]]; then
    say "Questo script è solo per Linux. Su Windows/macOS vedi README (pip install PySide6)." "This script is for Linux only. On Windows/macOS see the README (pip install PySide6)." >&2
    exit 1
fi

# --- uninstall ---------------------------------------------------------------
if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f "$BIN/kursor" "$BIN/chaos-crosshair" "$APPS/kursor.desktop" "$APPS/chaos-crosshair.desktop"
    for s in "${SIZES[@]}"; do rm -f "$ICONS/${s}x${s}/apps/kursor.png"; done
    command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$ICONS" 2>/dev/null || true
    say "Rimosso. La configurazione in ~/.config/kursor è rimasta." "Removed. Your settings in ~/.config/kursor were kept."
    exit 0
fi

# --- dependencies ------------------------------------------------------------
# Required: PyGObject + GTK3 + pycairo.  Optional: gtk-layer-shell (Wayland
# overlay; without it Kursor falls back to an X11 window / XWayland) and
# python-evdev (global key / game-controller shortcuts on Linux).
deps_for() {
    if   command -v pacman  >/dev/null; then echo "pacman:python-gobject gtk3 gtk-layer-shell python-evdev"
    elif command -v apt-get >/dev/null; then
        echo "apt:python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1 python3-evdev"
    elif command -v dnf     >/dev/null; then echo "dnf:python3-gobject python3-cairo gtk3 gtk-layer-shell python3-evdev"
    elif command -v zypper  >/dev/null; then
        echo "zypper:python3-gobject python3-gobject-cairo python3-cairo typelib-1_0-Gtk-3_0 typelib-1_0-GtkLayerShell-0_1 python3-evdev"
    elif command -v xbps-install >/dev/null; then echo "xbps:python3-gobject gtk+3 gtk-layer-shell python3-evdev"
    elif command -v apk     >/dev/null; then echo "apk:py3-gobject3 py3-cairo gtk+3.0 gtk-layer-shell py3-evdev"
    else echo "unknown:"
    fi
}

install_cmd() {   # $1 = "manager:packages"
    local mgr="${1%%:*}" pkgs="${1#*:}"
    case "$mgr" in
        pacman) echo "sudo pacman -S --needed $pkgs" ;;
        apt)    echo "sudo apt install $pkgs" ;;
        dnf)    echo "sudo dnf install $pkgs" ;;
        zypper) echo "sudo zypper install $pkgs" ;;
        xbps)   echo "sudo xbps-install -S $pkgs" ;;
        apk)    echo "sudo apk add $pkgs" ;;
        *)      echo "" ;;
    esac
}

have_gtk() {
    "$PYTHON" - <<'PY' 2>/dev/null
import gi, cairo
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
PY
}

have_evdev() { "$PYTHON" -c "import evdev" 2>/dev/null; }

have_layer_shell() {
    "$PYTHON" - <<'PY' 2>/dev/null
import gi
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import GtkLayerShell
PY
}

SPEC="$(deps_for)"
CMD="$(install_cmd "$SPEC")"

if [[ "${1:-}" == "--deps" ]]; then
    if [[ -z "$CMD" ]]; then
        say "Gestore pacchetti non riconosciuto: installa PyGObject, GTK3, pycairo e (consigliato) gtk-layer-shell." "Package manager not recognised: install PyGObject, GTK3, pycairo and (recommended) gtk-layer-shell." >&2
        exit 1
    fi
    say "Eseguo: $CMD" "Running: $CMD"
    eval "$CMD"
fi

if ! have_gtk; then
    {
        say "Mancano PyGObject / GTK3 / pycairo per $PYTHON. Installali con:" "PyGObject / GTK3 / pycairo are missing for $PYTHON. Install them with:"
        echo
        if [[ -n "$CMD" ]]; then echo "    $CMD"; else say "    (vedi README per la tua distro)" "    (see the README for your distro)"; fi
        echo
        say "oppure rilancia: ./install.sh --deps" "or run again: ./install.sh --deps"
        say "(In alternativa, senza GTK: pip install PySide6 e KURSOR_BACKEND=qt.)" "(Or, without GTK: pip install PySide6 and KURSOR_BACKEND=qt.)"
    } >&2
    exit 1
fi
if ! have_layer_shell; then
    say "Nota: gtk-layer-shell non trovato. Su Hyprland/Sway/KDE Wayland serve per un overlay
      sopra le finestre; su X11 e GNOME funziona lo stesso (finestra X11)." "Note: gtk-layer-shell not found. On Hyprland/Sway/KDE Wayland it is needed for an overlay
      above windows; on X11 and GNOME it still works (X11 window)."
    [[ -n "$CMD" ]] && say "      Installalo con: $CMD" "      Install it with: $CMD"
fi

if ! have_evdev; then
    say "Nota: python-evdev non trovato: senza, i tasti e i pulsanti del controller assegnati ai mirini
      non funzionano. Installalo con: $CMD" "Note: python-evdev not found: without it, the keys/controller buttons assigned to crosshairs do not work.
      Install it with: $CMD"
elif ! id -nG 2>/dev/null | tr ' ' '\n' | grep -qx input; then
    say "Nota: per le scorciatoie (tastiera e controller) il tuo utente deve far parte del gruppo 'input':
        sudo usermod -aG input \$USER     (poi esci e rientra nella sessione)
      Kursor legge /dev/input solo per confrontare i tasti con le tue scorciatoie: non registra né invia nulla." "Note: for shortcuts (keyboard and controller) your user must be in the 'input' group:
        sudo usermod -aG input \$USER     (then log out and back in)
      Kursor reads /dev/input only to compare key presses with your shortcuts: it records and sends nothing."
fi

# --- install -----------------------------------------------------------------
mkdir -p "$BIN" "$APPS"
chmod +x "$SRC/bin/kursor" "$SRC/bin/chaos-crosshair"
ln -sf "$SRC/bin/kursor" "$BIN/kursor"
# Old name: keeps existing keybinds (exec, chaos-crosshair toggle) working.
ln -sf "$SRC/bin/chaos-crosshair" "$BIN/chaos-crosshair"
rm -f "$APPS/chaos-crosshair.desktop"

for s in "${SIZES[@]}"; do
    mkdir -p "$ICONS/${s}x${s}/apps"
    cp "$SRC/kursor/assets/kursor-$s.png" "$ICONS/${s}x${s}/apps/kursor.png"
done
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$ICONS" 2>/dev/null || true

cat > "$APPS/kursor.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Kursor
GenericName=Crosshair overlay
Comment=Mirino personalizzato con libreria e editor
Exec=$SRC/bin/kursor settings
Icon=kursor
Categories=Game;Utility;
Keywords=crosshair;mirino;aim;overlay;
Terminal=false
StartupWMClass=kursor
DESKTOP
command -v update-desktop-database >/dev/null && update-desktop-database -q "$APPS" 2>/dev/null || true

say "Installato: $BIN/kursor" "Installed: $BIN/kursor"
case ":$PATH:" in
    *":$BIN:"*) ;;
    *) say "Attenzione: $BIN non è nel PATH." "Warning: $BIN is not in your PATH." ;;
esac
say "Avvio:    kursor            (apre le impostazioni e avvia il mirino)" "Start:    kursor            (opens the settings and starts the crosshair)"
say "Hyprland: aggiungi le righe di hyprland-example.lua (o .conf) alla tua config." "Hyprland: add the lines from hyprland-example.lua (or .conf) to your config."
say "Aggiornamento da 'Chaos Crosshair'? I tuoi profili vengono copiati al primo avvio." "Upgrading from 'Chaos Crosshair'? Your profiles are copied on first run."
