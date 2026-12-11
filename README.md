<p align="center"><img src="kursor/assets/kursor-256.png" width="128" alt="Kursor"></p>

# Kursor

**Italiano** · [English](README.en.md)

Mirino (crosshair) personalizzato sempre in primo piano, con **libreria di mirini**:
scegli, crea, modifica, condividi e salva i tuoi. Il mirino è un overlay *click-through*:
i click passano alla finestra sotto, quindi non ruba mai il mouse né la tastiera.

La finestra è divisa come un'app da gaming: **barra in alto** (mirino attivo, anteprima,
interruttore acceso/spento), **barra laterale** con le pagine e il contenuto al centro.

* **Mirini** – la libreria a schede con anteprima: clic per usarlo, doppio clic per
  modificarlo, ★ per i preferiti, ricerca per nome, filtro *Tutti / ★ Preferiti*.
  Nuovo / duplica / rinomina / elimina; 8 preset inclusi; si salva da solo.
* **Designer** – tela grande al centro (griglia scura con guide) e pannello proprietà a
  destra: **Forme** (croce con 4 linee, punto, cerchio, contorno, colore, opacità),
  **Pixel art** (disegni pixel per pixel, specchio, gomma) o **Immagine** (un tuo PNG).
* **Condividi** – ogni mirino diventa un **codice** (`KURSOR-…`) da incollare su Discord
  o dove vuoi; *Importa codice* lo aggiunge alla libreria. Puoi anche **esportare un PNG**.
* **Mira** – tenendo premuto il **tasto destro** del mouse (o un pulsante del controller,
  es. `LT`) il mirino si **nasconde** oppure passa a **un altro mirino** (es. punto rosso
  per lo zoom), e torna com'era quando lasci.
* **Scorciatoie** – una pagina sola, a tabella: azioni globali, un **tasto per ogni
  mirino** (es. `1`, `L`, `Ctrl+F5`) e i **pulsanti del controller** (es. `LB + A`,
  pad Xbox/PlayStation/Switch e simili).
* **Impostazioni** – categorie *Aspetto* (6 temi: **Ember** – scuro con accento arancione,
  predefinito – Aurora, Midnight, Light, Bubblegum, Forest, o il tema di sistema; colore
  accento, font, dimensione, angoli), *Posizione e monitor* (spostamento a frecce ◀ ▶ ▲ ▼,
  ripristina, applica a tutti i mirini), *Assistente*, *Generale* (lingua, versione).
* **Assistente integrato** – il pulsante *Assistente* (con la mascotte) apre una chat:
  scrivi «fai il mirino ciano e più grande», «premi L per questo mirino», «tema arancione»,
  «condividi»… e lo fa. Vedi sotto cosa è davvero.
* **Lingue: italiano e inglese** (*Impostazioni → Generale → Lingua*). *Automatica* segue
  la lingua del sistema. Anche i mirini di esempio cambiano nome con la lingua (es.
  «Punto rosso» ↔ «Red dot», copie comprese); i nomi che scrivi tu restano come sono.

| Sistema | Interfaccia | Stato test |
|---|---|---|
| Linux – Hyprland, Sway, river, KDE/Wayland (layer-shell) | GTK3 + gtk-layer-shell | testato su Sway headless; Hyprland è lo stesso protocollo |
| Linux – X11 (qualsiasi WM, con compositor per la trasparenza) | GTK3 | testato su Xvfb (centratura al pixel) |
| Linux – GNOME/Wayland | GTK3 via XWayland (riavvio automatico) | **non testato** |
| Windows 10/11 | Qt (PySide6) + icona nella tray | **non testato su Windows** (Qt provato headless su Linux) |
| macOS 12+ | Qt (PySide6) + icona nella barra menu | **non testato su macOS** (idem) |

> Onestà: ho potuto provare solo Linux. Il codice specifico di Windows/macOS
> (click-through nativo, livello finestra, scorciatoie globali) è scritto con le
> API documentate ma non l'ho mai eseguito su quei sistemi. Se qualcosa non va,
> segnalami l'errore esatto.

## Scorciatoie (tasti e controller)

* Tutto nella pagina **Scorciatoie**: *Registra* e premi il tasto o il pulsante; ✕ cancella.
  Lo stesso tasto non può essere dato a due mirini (te lo dice). I tasti assegnati
  compaiono anche come etichette sulle schede della libreria.
* **Globali** (mostra/nascondi, successivo, precedente, impostazioni): predefinite
  `Ctrl+Alt+K` / `N` / `P` / `S`; si disattivano tutte con un interruttore.
* **Mira** (sezione *Mira*): *Quando miri* → spento / nascondi il mirino / mostra un altro
  mirino; scegli il mirino di mira, se usare il tasto destro del mouse e quale pulsante
  del controller (predefinito `LT`). Su Linux il mouse viene aperto **solo** se la mira è
  attiva, e si legge solo il tasto destro.
* Le scorciatoie funzionano anche con la finestra di Kursor davanti; sono ignorate solo mentre
  scrivi in un campo di testo (ricerca, nome, chiave) o mentre stai registrando un tasto.
* **Come funziona** – *Linux*: legge `/dev/input` con **python-evdev** (funziona anche su
  Wayland, dove le app non possono prenotare tasti globali). Serve far parte del gruppo
  `input`: `sudo usermod -aG input $USER` e poi riaccedi. *Windows/macOS*: `pynput` per la
  tastiera e `pygame` per i controller (macOS chiede il permesso *Monitoraggio input*).
* **Privacy**: Kursor guarda i tasti solo per confrontarli con le tue scorciatoie; non li
  salva, non li registra, non li invia da nessuna parte. Il permesso sul gruppo `input`
  è ampio (qualunque programma con quel gruppo potrebbe leggere i tasti): se non ti fidi,
  non dare il permesso e usa i `bind` del compositor (vedi Hyprland sotto).

## L'assistente

Due modalità (*Impostazioni → Assistente*):

* **Locale** (predefinita): non è un modello linguistico, sono **regole** che capiscono
  italiano e inglese. Non esce nulla dal computer. Cambia colore/spessore/lunghezza/opacità,
  attiva o toglie linee, punto, cerchio, contorno, crea/duplica/rinomina/cambia mirino,
  assegna tasti e pulsanti del controller, cambia tema, font e lingua, e risponde a domande
  frequenti («come uso il controller?»). Se non capisce, te lo dice.
* **Claude** (facoltativa, online): con **la tua** chiave API Anthropic (nel config oppure
  variabile `ANTHROPIC_API_KEY`) capisce richieste più libere. Vengono inviati ad Anthropic
  **solo** il testo che scrivi e le impostazioni del mirino attuale (mai la chiave nel
  testo, mai pixel o percorsi di file). Se la rete o la chiave non funzionano, torna
  alle regole locali. *Questa modalità non l'ho potuta provare con l'API reale* (nessuna
  chiave/rete qui): è testata solo con risposte simulate.

In entrambe l'assistente può solo cambiare impostazioni di Kursor (ogni valore è
controllato): **non elimina nulla, non esegue comandi, non legge file**. Per eliminare un
mirino usa il pulsante *Elimina* nella libreria.

## Linux

### Installazione

```bash
./install.sh --deps     # installa le dipendenze di sistema (chiede sudo) e Kursor
```

oppure a mano — dipendenze per distro:

| Distro | Comando |
|---|---|
| Arch / CachyOS / Manjaro | `sudo pacman -S --needed python-gobject gtk3 gtk-layer-shell` |
| Debian / Ubuntu / Mint | `sudo apt install python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1` |
| Fedora | `sudo dnf install python3-gobject python3-cairo gtk3 gtk-layer-shell` |
| openSUSE | `sudo zypper install python3-gobject python3-gobject-cairo python3-cairo typelib-1_0-Gtk-3_0 typelib-1_0-GtkLayerShell-0_1` |
| Void | `sudo xbps-install -S python3-gobject gtk+3 gtk-layer-shell` |
| Alpine | `sudo apk add py3-gobject3 py3-cairo gtk+3.0 gtk-layer-shell` |

**Scorciatoie** (tasti/controller): aggiungi anche `python-evdev` (Arch `python-evdev`, Debian/Ubuntu/Fedora/openSUSE/Void `python3-evdev`, Alpine `py3-evdev`; `./install.sh --deps` lo include) e il gruppo `input` (vedi *Scorciatoie*).

`gtk-layer-shell` è facoltativo: serve per l'overlay su Wayland (Hyprland, Sway, KDE…).
Senza, Kursor usa una finestra X11 sempre in primo piano (X11, XWayland, GNOME).

Poi:

```bash
./install.sh            # collega ~/.local/bin/kursor, icone e voce nel menu
kursor                  # apre le impostazioni (e avvia il mirino)
```

Disinstallare: `./install.sh --uninstall`.

### Aggiornare

Se hai installato con `git clone`, basta un comando (scarica l'ultima versione, aggiorna
icone/menu e riavvia Kursor se era acceso; le tue impostazioni restano):

```bash
kursor update
```

### Hyprland (e altri compositor Wayland)

Su Wayland un'app non può catturare tasti globali: li gestisce il compositor,
che chiama `kursor`. Esempi pronti in `hyprland-example.lua` (config Lua, Hyprland
0.55+) e `hyprland-example.conf` (config classica). Comandi:

```
kursor run          avvia il mirino in background (da mettere nell'autostart)
kursor toggle       mostra / nascondi
kursor next | prev  profilo successivo / precedente
kursor profile NOME attiva un profilo      kursor list   elenca i profili
kursor settings     apre l'app             kursor quit   chiude tutto
kursor share [NOME] stampa il codice di condivisione del mirino
kursor import CODICE aggiunge un mirino da un codice
```

Funziona allo stesso modo su Sway (`bindsym $mod+F8 exec kursor toggle`), river, ecc.

### Altri note Linux

* **Scala frazionaria** (es. 1.5x su Hyprland): GTK3 non la supporta nativamente,
  quindi i mirini pixel-art possono risultare un po' sfocati. Con scala 1x o 2x sono nitidi.
* **X11 senza compositor** (niente picom/xcompmgr): lo sfondo del mirino può
  non essere trasparente. Avvia un compositor.
* Forzare l'interfaccia: `KURSOR_BACKEND=gtk` oppure `KURSOR_BACKEND=qt`
  (la versione Qt funziona anche su Linux: `pip install PySide6`).

## Windows

Serve Python 3.10+ da python.org.

```powershell
pip install PySide6-Essentials pynput pygame
python -m kursor              # dalla cartella del progetto
```

Resta in esecuzione nella **tray** (clic sull'icona = impostazioni, clic destro = menu).
Scorciatoie globali predefinite (richiedono `pynput`, e `pygame` per i controller):

| Tasti | Azione |
|---|---|
| `Ctrl+Alt+K` | mostra / nascondi |
| `Ctrl+Alt+N` / `Ctrl+Alt+P` | profilo successivo / precedente |
| `Ctrl+Alt+S` | impostazioni |

Cambiale (e aggiungi i controller) nella pagina *Scorciatoie*. Il vecchio file
`hotkeys.json` non viene più letto.

I giochi devono girare in **finestra senza bordi** (borderless): un overlay non può
stare sopra il "fullscreen esclusivo". Alcuni giochi con anti-cheat possono non
gradire overlay di terze parti: usa Kursor a tuo rischio nei giochi competitivi.

## macOS

```bash
pip3 install PySide6-Essentials pynput pygame
python3 -m kursor
```

Icona nella barra dei menu. Per le scorciatoie globali macOS chiede il permesso
*Monitoraggio input* / *Accessibilità* per Terminale (o per l'app).

## App pronta (Windows / macOS)

Il repository contiene la ricetta PyInstaller (`packaging/kursor.spec`) e un workflow
GitHub Actions (`.github/workflows/build.yml`) che costruisce `Kursor-windows.zip` e
`Kursor-macos.zip`. In locale:

```bash
pip install PySide6-Essentials pynput pygame pyinstaller
pyinstaller packaging/kursor.spec
```

L'app macOS non è firmata: al primo avvio tasto destro → Apri.
(La build PyInstaller l'ho verificata solo su Linux.)

## File e dati

* Profili: `~/.config/kursor/config.json` (Windows `%APPDATA%\kursor`, macOS
  `~/Library/Application Support/kursor`). Se vieni da *Chaos Crosshair*, i profili
  vengono copiati automaticamente al primo avvio. Un file corrotto viene messo da parte come `config.json.bad`.
* Il comando vecchio `chaos-crosshair` resta come alias di `kursor`.

## Sviluppo

```bash
python -m unittest discover -s tests     # 149 test (la parte Qt gira con QT_QPA_PLATFORM=offscreen)
```

Struttura: `kursor/config.py`, `geometry.py`, `ipc.py`, `keys.py`, `hotkeys.py`, `themes.py`, `assistant.py`, `appcore.py` (neutri) · `kursor/gtkui/` (Linux) ·
`kursor/qtui/` (Windows/macOS).
