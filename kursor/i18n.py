"""Tiny translation layer. The source language is Italian: `_("testo")` returns
the text itself in Italian, or its English version from `EN` below.

The language is stored in config.json ("auto", "it" or "en"). "auto" follows
the operating system language and falls back to English."""

from __future__ import annotations

import json
import locale
import os
import sys

LANGUAGES = {"it": "Italiano", "en": "English"}
CHOICES = ("auto", "it", "en")
_lang = "it"


def system_language() -> str:
    """'it' if the OS UI language is Italian, otherwise 'en'."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        value = os.environ.get(var, "")
        if value and value not in ("C", "POSIX"):
            return "it" if value.lower().startswith("it") else "en"
    try:
        if sys.platform == "win32":
            import ctypes
            return "it" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x10 else "en"
        if sys.platform == "darwin":
            import subprocess
            out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"],
                                 capture_output=True, text=True, timeout=2).stdout
            first = next((ln.strip(' ",()') for ln in out.splitlines() if ln.strip(' ,()')), "")
            return "it" if first.lower().startswith("it") else "en"
        loc = locale.getlocale()[0] or ""
        return "it" if loc.lower().startswith("it") else "en"
    except Exception:
        return "en"


def resolve(choice: str) -> str:
    return choice if choice in LANGUAGES else system_language()


def set_language(choice: str) -> str:
    """Select the active language ('auto', 'it' or 'en'); returns the code."""
    global _lang
    _lang = resolve(choice)
    return _lang


def current() -> str:
    return _lang


def init_from_config(path=None) -> str:
    """Pick the language stored in config.json (used by the plain CLI)."""
    from .config import config_path
    choice = "auto"
    try:
        data = json.loads((path or config_path()).read_text(encoding="utf-8"))
        choice = data.get("language", "it")  # old files had no key: they were Italian
    except (OSError, ValueError, AttributeError):
        pass
    return set_language(choice if isinstance(choice, str) else "auto")


def _(text: str) -> str:
    return EN.get(text, text) if _lang == "en" else text


# Italian source text -> English. Keep placeholders ({name}) identical.
EN: dict[str, str] = {
    # --- command line ----------------------------------------------------
    "comandi:\n"
    "  run               avvia il mirino in background (da usare in exec-once)\n"
    "  settings          apre la finestra delle impostazioni (avvia il programma se serve)\n"
    "  toggle|show|hide  mostra/nasconde il mirino\n"
    "  next|prev         profilo successivo / precedente\n"
    "  profile NOME      attiva il profilo NOME\n"
    "  list              elenca i profili\n"
    "  status            stato corrente (JSON)\n"
    "  reload            rilegge config.json\n"
    "  chat              apre l'assistente\n"
    "  share [NOME]      stampa il codice di condivisione del mirino\n"
    "  import CODICE     aggiunge il mirino di un codice di condivisione\n"
    "  update            scarica l'ultima versione (git) e riavvia\n"
    "  quit              chiude il programma\n"
    "senza comando: apre le impostazioni (avviando il programma se non è attivo)\n":
    "commands:\n"
    "  run               start the crosshair in the background (use it in autostart)\n"
    "  settings          open the settings window (starts the program if needed)\n"
    "  toggle|show|hide  show/hide the crosshair\n"
    "  next|prev         next / previous profile\n"
    "  profile NAME      switch to profile NAME\n"
    "  list              list the profiles\n"
    "  status            current state (JSON)\n"
    "  reload            re-read config.json\n"
    "  chat              open the assistant\n"
    "  share [NAME]      print the share code of the crosshair\n"
    "  import CODE       add the crosshair of a share code\n"
    "  update            download the latest version (git) and restart\n"
    "  quit              quit the program\n"
    "no command: open the settings (starting the program if it is not running)\n",
    "Mirino personalizzato per Hyprland.": "Custom crosshair overlay.",
    "argomento del comando (es. nome profilo)": "command argument (e.g. profile name)",
    "percorso alternativo di config.json (solo run)": "alternative path of config.json (run only)",
    "comando sconosciuto: {cmd}": "unknown command: {cmd}",
    "profile richiede il nome del profilo": "profile needs the profile name",
    "kursor non è in esecuzione (avvialo con: kursor run)":
        "kursor is not running (start it with: kursor run)",
    "Dipendenze GTK mancanti ({err}).\n"
    "Arch/CachyOS: sudo pacman -S python-gobject gtk3 gtk-layer-shell\n"
    "Debian/Ubuntu: sudo apt install python3-gi python3-gi-cairo python3-cairo "
    "gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1\n"
    "Fedora: sudo dnf install python3-gobject gtk3 gtk-layer-shell\n"
    "(altre distro: vedi README)":
    "Missing GTK dependencies ({err}).\n"
    "Arch/CachyOS: sudo pacman -S python-gobject gtk3 gtk-layer-shell\n"
    "Debian/Ubuntu: sudo apt install python3-gi python3-gi-cairo python3-cairo "
    "gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1\n"
    "Fedora: sudo dnf install python3-gobject gtk3 gtk-layer-shell\n"
    "(other distros: see README)",
    "Dipendenze Qt mancanti ({err}).\nInstalla con: pip install PySide6":
        "Missing Qt dependencies ({err}).\nInstall with: pip install PySide6",
    # --- daemon replies / messages ---------------------------------------
    "visibile": "visible",
    "nascosto": "hidden",
    "error: profilo '{name}' inesistente": "error: no such profile '{name}'",
    "error: comando sconosciuto '{cmd}'": "error: unknown command '{cmd}'",
    "kursor è già in esecuzione.": "kursor is already running.",
    "kursor: impossibile salvare la configurazione: {err}": "kursor: cannot save the configuration: {err}",
    "kursor: questo compositor non ha layer-shell, riavvio su XWayland.":
        "kursor: this compositor has no layer-shell, restarting on XWayland.",
    "kursor: layer-shell non disponibile, uso una finestra X11 sempre in primo piano.":
        "kursor: layer-shell not available, using an always-on-top X11 window.",
    "kursor: manca un compositor (picom, xcompmgr, KWin, Mutter…): lo sfondo del mirino potrebbe non essere trasparente.":
        "kursor: no compositor running (picom, xcompmgr, KWin, Mutter…): the crosshair background may not be transparent.",
    "kursor: impostazioni native della finestra non applicate: {err}":
        "kursor: native window settings not applied: {err}",
    # --- profiles / presets ----------------------------------------------
    "Profilo": "Profile",
    "{name} (copia)": "{name} (copy)",
    "Classico verde": "Classic green",
    "Punto rosso": "Red dot",
    "Croce + punto": "Cross + dot",
    "Cerchio": "Circle",
    "T (senza linea alta)": "T (no top line)",
    "Ciano minimale": "Minimal cyan",
    "Pixel rombo": "Pixel diamond",
    "Pixel chevron": "Pixel chevron",
    # --- settings window --------------------------------------------------
    "Nuovo…": "New…",
    "Duplica": "Duplicate",
    "Rinomina…": "Rename…",
    "Elimina": "Delete",
    "Chiudi il programma": "Quit the program",
    "Lingua": "Language",
    "Automatica (sistema)": "Automatic (system)",
    "Annulla": "Cancel",
    "OK": "OK",
    "Crea": "Create",
    "Apri": "Open",
    "Nome": "Name",
    "Tipo": "Type",
    "Il mio mirino": "My crosshair",
    "Nuovo mirino": "New crosshair",
    "Rinomina mirino": "Rename crosshair",
    "Forme (croce, punto, cerchio)": "Shapes (cross, dot, circle)",
    "Pixel art, partendo dal mirino attuale": "Pixel art, starting from the current crosshair",
    "Pixel art, tela vuota": "Pixel art, empty canvas",
    "Da un'immagine PNG…": "From a PNG image…",
    "Scegli un'immagine": "Choose an image",
    "Immagini": "Images",
    "Creato «{name}».": "Created “{name}”.",
    "Rinominato in «{name}».": "Renamed to “{name}”.",
    "Eliminare «{name}»?": "Delete “{name}”?",
    "Eliminato «{name}».": "Deleted “{name}”.",
    "Aggiunti {n} preset.": "Added {n} presets.",
    "Hai già tutti i preset.": "You already have all the presets.",
    "Opacità": "Opacity",
    "Monitor": "Monitor",
    "Monitor {i}": "Monitor {i}",
    "Automatico (monitor attivo)": "Automatic (active monitor)",
    "Automatico (monitor sotto il mouse)": "Automatic (monitor under the mouse)",
    "{name} (non collegato)": "{name} (not connected)",
    "Forme": "Shapes",
    "Pixel art": "Pixel art",
    "Immagine": "Image",
    "Linee": "Lines",
    "Attive": "Enabled",
    "Attivo": "Enabled",
    "Direzioni": "Directions",
    "Su": "Up",
    "Giù": "Down",
    "Sx": "Left",
    "Dx": "Right",
    "Lunghezza": "Length",
    "Spessore": "Thickness",
    "Distanza dal centro": "Gap from centre",
    "Punto centrale": "Centre dot",
    "Dimensione": "Size",
    "Rotondo": "Round",
    "Raggio": "Radius",
    "Colore e contorno": "Colour and outline",
    "Colore": "Colour",
    "Contorno": "Outline",
    "Colore contorno": "Outline colour",
    "Spessore contorno": "Outline thickness",
    "Scegli un colore": "Choose a colour",
    "Sinistro <b>disegna</b> · destro <b>cancella</b> · il quadrato giallo è il punto di mira":
        "Left <b>paints</b> · right <b>erases</b> · the yellow square is the aiming point",
    "Pennello": "Brush",
    "Gomma": "Eraser",
    "Specchio orizzontale (sx ↔ dx)": "Mirror horizontally (left ↔ right)",
    "Specchio verticale (su ↔ giù)": "Mirror vertically (up ↔ down)",
    "Tela": "Canvas",
    "Dimensione (dispari)": "Size (odd)",
    "Ingrandimento": "Magnification",
    "Pulisci tutto": "Clear all",
    "Importa dalla tab Forme": "Import from the Shapes tab",
    "Importa dalla tab Immagine": "Import from the Image tab",
    "Scegli prima un file nella tab Immagine.": "Choose a file in the Image tab first.",
    "Importato nella tela.": "Imported into the canvas.",
    "Immagine personalizzata": "Custom image",
    "File": "File",
    "Scala": "Scale",
    "Scegli…": "Choose…",
    "Rimuovi": "Remove",
    "(nessuno)": "(none)",
    "Meglio un PNG con sfondo trasparente. Con scale intere (1, 2, 3…) i pixel restano nitidi.":
        "A PNG with a transparent background works best. With whole scales (1, 2, 3…) pixels stay sharp.",
    # --- tray -------------------------------------------------------------
    "Mostra mirino": "Show crosshair",
    "Impostazioni…": "Settings…",
    "Esci": "Quit",
    # --- shortcuts, look, assistant (added with themes / hotkeys / chat) ---
    "kursor: tastiera globale non disponibile (installa 'pynput' o, su Linux, 'python-evdev').":
        "kursor: global keyboard not available (install 'pynput' or, on Linux, 'python-evdev').",
    "kursor: controller non disponibile (installa 'pygame' o, su Linux, 'python-evdev').":
        "kursor: game controller not available (install 'pygame' or, on Linux, 'python-evdev').",
    "kursor: nessun permesso su /dev/input. Aggiungi il tuo utente al gruppo 'input' (sudo usermod -aG input $USER) e riaccedi.":
        "kursor: no permission on /dev/input. Add your user to the 'input' group (sudo usermod -aG input $USER) and log in again.",
    "kursor: scorciatoie ({name}) non attive: {err}": "kursor: shortcuts ({name}) not active: {err}",
    "nessuno": "none",
    "Sistema di ascolto: {names}.": "Listening via: {names}.",
    "Mostra / nascondi": "Show / hide",
    "Mirino successivo": "Next crosshair",
    "Mirino precedente": "Previous crosshair",
    "Apri le impostazioni": "Open settings",
    "Sistema (tema nativo)": "System (native theme)",
    "colore": "colour", "colore del contorno": "outline colour", "spessore": "thickness",
    "lunghezza": "length", "distanza dal centro": "distance from centre",
    "dimensione del punto": "dot size", "raggio del cerchio": "circle radius",
    "spessore del cerchio": "circle thickness", "spessore del contorno": "outline thickness",
    "opacità": "opacity", "offset X": "offset X", "offset Y": "offset Y",
    "linee": "lines", "linea in alto": "top line", "linea in basso": "bottom line",
    "linea a sinistra": "left line", "linea a destra": "right line", "punto centrale": "centre dot",
    "punto rotondo": "round dot", "cerchio": "circle", "contorno": "outline",
    # window / chat
    "Assistente…": "Assistant…",
    "Assistente": "Assistant",
    "Assistente Kursor": "Kursor assistant",
    "Invia": "Send",
    "Scrivi qui… (es. «fai il mirino rosso»)": "Type here… (e.g. “make the crosshair red”)",
    "Modalità: Claude (online)": "Mode: Claude (online)",
    "Modalità: locale (offline)": "Mode: local (offline)",
    "Tasto": "Key",
    "Controller": "Controller",
    "Registra": "Record",
    "Cancella": "Clear",
    "Premi un tasto… (Esc annulla)": "Press a key… (Esc cancels)",
    "Premi i pulsanti del controller…": "Press the controller buttons…",
    "{combo} è già usato da {who}.": "{combo} is already used by {who}.",
    "un'azione globale": "a global action",
    # options dialog
    "Chiudi": "Close",
    "Aspetto": "Look",
    "Scorciatoie": "Shortcuts",
    "Tema": "Theme",
    "Colore accento": "Accent colour",
    "Predefinito": "Default",
    "(predefinito)": "(default)",
    "Carattere": "Font",
    "Dimensione testo": "Text size",
    "Angoli arrotondati": "Rounded corners",
    "Scorciatoie attive": "Shortcuts enabled",
    "Tastiera": "Keyboard",
    "Locale (offline, regole integrate)": "Local (offline, built-in rules)",
    "Claude (online, serve una chiave API)": "Claude (online, needs an API key)",
    "Modalità": "Mode",
    "Chiave API": "API key",
    "Modello": "Model",
    "In modalità Claude il testo che scrivi e le impostazioni del mirino attuale vengono inviati all'API di Anthropic. La chiave resta nel tuo config.json (oppure usa la variabile ANTHROPIC_API_KEY). In modalità Locale non esce nulla dal computer.":
        "In Claude mode the text you type and the current crosshair settings are sent to Anthropic's API. The key stays in your config.json (or use the ANTHROPIC_API_KEY variable). In Local mode nothing leaves your computer.",
    # assistant
    "Ciao, sono Kursor! Scrivimi cosa vuoi e lo faccio: cambiare il mirino, assegnare un tasto o un pulsante del controller, scegliere tema e font. Prova uno dei suggerimenti qui sotto.":
        "Hi, I'm Kursor! Tell me what you want and I'll do it: change the crosshair, assign a key or a controller button, pick a theme and font. Try one of the suggestions below.",
    "Fai il mirino ciano e più grande": "Make the crosshair cyan and bigger",
    "Premi 1 per questo mirino": "Press 1 for this crosshair",
    "Con il controller premi LB per questo mirino": "With the controller, press LB for this crosshair",
    "Tema rosa": "Pink theme",
    "Crea un mirino chiamato Sniper": "Create a crosshair called Sniper",
    "Aiuto": "Help",
    "Azione non supportata.": "Unsupported action.",
    "Colore accento cambiato.": "Accent colour changed.",
    "Fatto.": "Done.",
    "Fatto!": "Done!",
    "Lingua cambiata.": "Language changed.",
    "Mirino visibile.": "Crosshair visible.",
    "Mirino nascosto.": "Crosshair hidden.",
    "Tema sconosciuto.": "Unknown theme.",
    "Colore non valido.": "Invalid colour.",
    "Non trovo quel carattere.": "I can't find that font.",
    "Lingua non supportata.": "Unsupported language.",
    "«{name}» non si può cambiare da qui.": "“{name}” can't be changed from here.",
    "Valore non valido per «{name}».": "Invalid value for “{name}”.",
    "Non trovo il mirino «{name}».": "I can't find the crosshair “{name}”.",
    "Ora usi «{name}».": "You're now using “{name}”.",
    "Non riconosco quel tasto.": "I don't recognise that key.",
    "Non riconosco quel pulsante.": "I don't recognise that button.",
    "«{name}» ora si attiva con {combo}.": "“{name}” is now activated with {combo}.",
    "Scorciatoia di «{name}» rimossa.": "Shortcut of “{name}” removed.",
    "Tema: {name}.": "Theme: {name}.",
    "Carattere: {name}.": "Font: {name}.",
    "Non trovo il carattere «{name}» tra quelli installati.": "I can't find the font “{name}” among the installed ones.",
    "(tutte le misure ×{factor})": "(all sizes ×{factor})",
    "{field} → {value}": "{field} → {value}",
    "Quale tasto? Per esempio: «premi 1 per questo mirino» o «assegna ctrl+L».":
        "Which key? For example: “press 1 for this crosshair” or “assign ctrl+L”.",
    "Quale pulsante del controller? Per esempio: A, B, X, Y, LB, RB, LT, RT, Start o «LB + A».":
        "Which controller button? For example: A, B, X, Y, LB, RB, LT, RT, Start or “LB + A”.",
    "Scrivimi cosa vuoi fare: per esempio «fai il mirino rosso» o «premi 1 per questo mirino».":
        "Tell me what you want to do: for example “make the crosshair red” or “press 1 for this crosshair”.",
    "Per sicurezza non elimino i mirini da qui: usa il pulsante «Elimina» nella libreria.":
        "For safety I don't delete crosshairs from here: use the “Delete” button in the library.",
    "Per disegnare vai nella scheda «Pixel art» (tasto sinistro disegna, destro cancella).":
        "To draw, go to the “Pixel art” tab (left button draws, right button erases).",
    "Errore dell'API ({code}): controlla la chiave e il modello.": "API error ({code}): check the key and the model.",
    "Non riesco a contattare Claude ({err}).": "I can't reach Claude ({err}).",
    "Ciao! Posso modificare il mirino attuale («fai il mirino rosso e più grande», «togli la linea in alto», «opacità 70%»), creare profili («crea un mirino chiamato Sniper»), assegnare tasti («premi 1 per questo mirino», «con il controller premi LB»), cambiare tema e font («tema rosa», «font Fira Sans») e la lingua. Chiedimi pure come si fa qualcosa!":
        "Hi! I can edit the current crosshair (“make the crosshair red and bigger”, “remove the top line”, “opacity 70%”), create profiles (“create a crosshair called Sniper”), assign keys (“press 1 for this crosshair”, “with the controller press LB”), change the theme and font (“pink theme”, “font Fira Sans”) and the language. Ask me how to do anything!",
    "Non ho capito, ma posso provare con altre parole. Esempi: «fai il mirino ciano», «spessore 3», «aggiungi un punto tondo», «premi L per questo mirino», «tema scuro». Scrivi «aiuto» per l'elenco completo.":
        "I didn't get that, but I can try other words. Examples: “make the crosshair cyan”, “thickness 3”, “add a round dot”, “press L for this crosshair”, “dark theme”. Type “help” for the full list.",
    "Pixel art: scheda «Pixel art». Tasto sinistro disegna, destro cancella, gli specchi aiutano a farlo simmetrico. «Importa dalla tab Forme» parte dal mirino attuale.":
        "Pixel art: “Pixel art” tab. Left button draws, right button erases, the mirrors keep it symmetrical. “Import from the Shapes tab” starts from the current crosshair.",
    "Immagine: scheda «Immagine», scegli un PNG (meglio con sfondo trasparente). Scale intere (1, 2, 3…) tengono i pixel nitidi.":
        "Image: “Image” tab, pick a PNG (ideally with a transparent background). Whole scales (1, 2, 3…) keep pixels sharp.",
    "Su Hyprland/Wayland puoi usare le scorciatoie di Kursor (leggono /dev/input, gruppo «input») oppure i bind del compositor: guarda hyprland-example.lua nel pacchetto.":
        "On Hyprland/Wayland you can use Kursor's shortcuts (they read /dev/input, “input” group) or the compositor's own binds: see hyprland-example.lua in the package.",
    "Su Windows e macOS Kursor resta nella tray/barra dei menu. I giochi devono essere in finestra senza bordi.":
        "On Windows and macOS Kursor lives in the tray / menu bar. Games must run in borderless windowed mode.",
    "Controller: pagina «Scorciatoie» (barra a sinistra), colonna «Controller»: premi «Registra» e poi i pulsanti (anche combinazioni come LB + A). Su Linux serve python-evdev e far parte del gruppo «input»; su Windows/macOS serve pygame. Oppure scrivimi: «con il controller premi LB per questo mirino».":
        "Controller: “Shortcuts” page (left bar), “Controller” column: press “Record” and then the buttons (combinations like LB + A work too). On Linux you need python-evdev and membership of the “input” group; on Windows/macOS you need pygame. Or just tell me: “with the controller press LB for this crosshair”.",
    "Scorciatoie: nella pagina «Scorciatoie» (barra a sinistra) ogni mirino ha il suo tasto (es. 1 o L): premi «Registra» e poi il tasto. Lì trovi anche quelle globali (mostra/nascondi, successivo…) e «Mira». Oppure scrivimi «premi 1 per questo mirino».":
        "Shortcuts: on the “Shortcuts” page (left bar) every crosshair has its own key (e.g. 1 or L): press “Record” and then the key. The global ones (show/hide, next…) and “Aim” are there too. Or tell me “press 1 for this crosshair”.",
    "Aspetto: «Impostazioni» → «Aspetto» → temi (Ember, Aurora, Midnight, Light, Bubblegum, Forest), colore accento, carattere e dimensione. Puoi anche scrivermi «tema rosa» o «font Fira Sans».":
        "Look: “Settings” → “Look” → themes (Ember, Aurora, Midnight, Light, Bubblegum, Forest), accent colour, font and size. You can also tell me “pink theme” or “font Fira Sans”.",
    "Sono l'assistente di Kursor: ti aiuto a creare e modificare mirini, assegnare tasti e cambiare l'aspetto dell'app. In modalità «Claude» (Impostazioni → Assistente) capisco anche richieste più libere.":
        "I'm Kursor's assistant: I help you create and edit crosshairs, assign keys and change the app's look. In “Claude” mode (Settings → Assistant) I also understand more free-form requests.",
    # --- main window (3.2) -----------------------------------------------
    "Importato «{name}».":
        "Imported “{name}”.",
    "import richiede un codice di condivisione":
        "import needs a share code",
    "Condividere: nella libreria o nel Designer premi «Condividi…» per copiare il codice del mirino (inizia con KURSOR-) o esportarlo in PNG. Chi lo riceve usa «Importa codice…». Da terminale: kursor share e kursor import CODICE.":
        "Sharing: in the library or the Designer press “Share…” to copy the crosshair's code (it starts with KURSOR-) or export it as a PNG. Whoever gets it uses “Import code…”. From a terminal: kursor share and kursor import CODE.",
    "Mira: pagina «Scorciatoie» → «Mira». Mentre tieni premuto il tasto destro del mouse (o un pulsante del controller, es. LT) Kursor può nascondere il mirino o mostrarne un altro, utile con i mirini dei fucili di precisione.":
        "Aim: “Shortcuts” page → “Aim”. While you hold the right mouse button (or a controller button, e.g. LT) Kursor can hide the crosshair or show another one, handy with sniper scopes.",
    "Un mirino fatto con un'immagine non si può condividere con un codice: trasformalo prima in pixel art (tab Pixel art → «Importa dalla tab Immagine»).":
        "A crosshair made from an image can't be shared as a code: turn it into pixel art first (Pixel art tab → “Import from the Image tab”).",
    "Codice non valido o incompleto.":
        "Invalid or incomplete code.",
    "Mirino importato":
        "Imported crosshair",
    "Questo non è un codice Kursor (deve iniziare con {prefix}).":
        "This is not a Kursor code (it must start with {prefix}).",
    "Preferito":
        "Favourite",
    "Mirino attivo":
        "Active crosshair",
    "Mirino acceso":
        "Crosshair on",
    "Mostra o nascondi il mirino sullo schermo":
        "Show or hide the crosshair on screen",
    "Chiudi il programma (il mirino sparisce)":
        "Quit the program (the crosshair disappears)",
    "I tuoi mirini":
        "Your crosshairs",
    "Cerca tra i tuoi mirini…":
        "Search your crosshairs…",
    "Nessun mirino trovato.":
        "No crosshair found.",
    "Modifica nel Designer":
        "Edit in the Designer",
    "Esporta PNG…":
        "Export PNG…",
    "Codice copiato negli appunti.":
        "Code copied to the clipboard.",
    "Importa un mirino":
        "Import a crosshair",
    "Importa":
        "Import",
    "Esporta come PNG":
        "Export as PNG",
    "Generale":
        "General",
    "Posizione e monitor…":
        "Position & monitor…",
    "Mirini":
        "Crosshairs",
    "Designer":
        "Designer",
    "Impostazioni":
        "Settings",
    "Importa codice…":
        "Import code…",
    "Condividi…":
        "Share…",
    "Tutti":
        "All",
    "★ Preferiti":
        "★ Favourites",
    "Codice di condivisione: chi lo riceve lo incolla con «Importa codice…». Contiene solo il disegno, non i tuoi tasti né la posizione.":
        "Share code: whoever gets it pastes it with “Import code…”. It only holds the design, not your keys or the position.",
    "Copia codice":
        "Copy code",
    "Incolla qui il codice di condivisione (inizia con KURSOR-).":
        "Paste the share code here (it starts with KURSOR-).",
    "Mirino spento":
        "Crosshair off",
    "Condividi «{name}»":
        "Share “{name}”",
    "Immagine salvata in {path}.":
        "Image saved to {path}.",
    "Esportazione non riuscita: {err}":
        "Export failed: {err}",
    "{n} mirini · clic per usarlo, doppio clic per modificarlo":
        "{n} crosshairs · click to use one, double-click to edit it",
    "Mostra, nascondi o cambia mirino con un tasto della tastiera o un pulsante del controller. Kursor legge i tasti solo per confrontarli con le tue scorciatoie: non li salva né li invia.":
        "Show, hide or switch crosshair with a keyboard key or a controller button. Kursor reads keys only to compare them with your shortcuts: it never stores or sends them.",
    "Spegnile per disattivare tutto in un colpo.":
        "Turn them off to disable everything at once.",
    "Azioni":
        "Actions",
    "Mira":
        "Aim",
    "Quando miri":
        "When you aim",
    "Mentre tieni premuto il tasto destro del mouse (o il pulsante del controller scelto qui sotto).":
        "While you hold the right mouse button (or the controller button chosen below).",
    "Mirino mentre miri":
        "Crosshair while aiming",
    "Usato con «Mostra un altro mirino», per esempio un mirino da cecchino.":
        "Used with “Show another crosshair”, e.g. a sniper crosshair.",
    "Tasto destro del mouse":
        "Right mouse button",
    "Su Linux serve il gruppo «input», come per la tastiera.":
        "On Linux it needs the “input” group, like the keyboard.",
    "Pulsante del controller":
        "Controller button",
    "Di solito LT, il grilletto per mirare.":
        "Usually LT, the aiming trigger.",
    "Tema, colori e carattere delle finestre di Kursor.":
        "Theme, colours and font of Kursor's windows.",
    "Ember è scuro con accento arancione.":
        "Ember is dark with an orange accent.",
    "Pulsanti, selezione e dettagli.":
        "Buttons, selection and details.",
    "Posizione e monitor":
        "Position & monitor",
    "Su quale schermo appare il mirino.":
        "Which screen the crosshair appears on.",
    "Applica a tutti":
        "Apply to all",
    "Tutti i mirini":
        "All crosshairs",
    "Copia posizione e monitor di questo mirino su tutti gli altri.":
        "Copy this crosshair's position and monitor to all the others.",
    "Apri l'assistente":
        "Open the assistant",
    "Ripristina":
        "Restore",
    "Mirini di esempio":
        "Example crosshairs",
    "Rimette i preset che hai cancellato.":
        "Brings back the presets you deleted.",
    "Versione":
        "Version",
    "Per aggiornare scrivi «kursor update» nel terminale.":
        "To update, type “kursor update” in a terminal.",
    "Chiudi Kursor":
        "Quit Kursor",
    "Il mirino sparisce finché non riavvii Kursor.":
        "The crosshair disappears until you start Kursor again.",
    "Azione":
        "Action",
    "Non fare niente":
        "Do nothing",
    "Nascondi il mirino":
        "Hide the crosshair",
    "Mostra un altro mirino":
        "Show another crosshair",
    "Mirino":
        "Crosshair",
    "Posizione X":
        "Position X",
    "Spostamento orizzontale dal centro, in pixel.":
        "Horizontal offset from the centre, in pixels.",
    "Posizione Y":
        "Position Y",
    "Spostamento verticale dal centro, in pixel.":
        "Vertical offset from the centre, in pixels.",
    "Al centro":
        "Back to centre",
    "Posizione copiata su {n} mirini.":
        "Position copied to {n} crosshairs.",
    "Categorie":
        "Categories",
    "Valgono per il mirino attivo: «{name}».":
        "These apply to the active crosshair: “{name}”.",
    "Salva":
        "Save",
    # --- update ---------------------------------------------------------------
    "Questa copia di Kursor non è stata installata con git, quindi non si può aggiornare da sola.\n"
    "Installa dal repository con: git clone <indirizzo-del-repo> ~/kursor && cd ~/kursor && ./install.sh --deps":
        "This copy of Kursor was not installed with git, so it can't update itself.\n"
        "Install from the repository with: git clone <repo-address> ~/kursor && cd ~/kursor && ./install.sh --deps",
    "Impossibile eseguire git: {err}": "Cannot run git: {err}",
    "Aggiornamento non riuscito: {err}": "Update failed: {err}",
    "Kursor è già aggiornato.": "Kursor is already up to date.",
    "Aggiornato. Novità:": "Updated. What's new:",
    "Nota: l'installer ha segnalato un problema (probabilmente mancano dipendenze). Esegui: ./install.sh --deps":
        "Note: the installer reported a problem (probably missing dependencies). Run: ./install.sh --deps",
    "Kursor è stato riavviato con la nuova versione.": "Kursor was restarted with the new version.",
    "Avvia Kursor per usare la nuova versione.": "Start Kursor to use the new version.",
}
