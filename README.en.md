<p align="center"><img src="kursor/assets/kursor-256.png" width="128" alt="Kursor"></p>

# Kursor

[Italiano](README.md) · **English**

An always-on-top custom crosshair with a **crosshair library**: pick, create, edit, share
and save your own. The crosshair is a *click-through* overlay: clicks go to the window
underneath, so it never steals the mouse or the keyboard.

The window is laid out like a gaming app: a **top bar** (active crosshair, preview,
on/off switch), a **sidebar** with the pages, and the content in the middle.

* **Crosshairs** – the card library with previews: click to use one, double-click to
  edit it, ★ for favourites, search by name, *All / ★ Favourites* filter.
  New / duplicate / rename / delete; 8 built-in presets; auto-saved.
* **Designer** – a big canvas in the middle (dark grid with guides) and a properties panel
  on the right: **Shapes** (cross with 4 lines, dot, circle, outline, colour, opacity),
  **Pixel art** (paint pixel by pixel, mirror, eraser) or **Image** (your own PNG).
* **Share** – every crosshair becomes a **code** (`KURSOR-…`) you can paste on Discord or
  anywhere; *Import code* adds it to the library. You can also **export a PNG**.
* **Aim** – while you hold the **right mouse button** (or a controller button, e.g. `LT`)
  the crosshair **hides** or switches to **another crosshair** (e.g. a red dot for scopes),
  and goes back when you let go.
* **Shortcuts** – one page, as a table: global actions, **one key per crosshair**
  (e.g. `1`, `L`, `Ctrl+F5`) and **controller buttons** (e.g. `LB + A`,
  Xbox/PlayStation/Switch-style pads).
* **Settings** – categories *Look* (6 themes: **Ember** – dark with an orange accent, the
  default – Aurora, Midnight, Light, Bubblegum, Forest, or the system theme; accent colour,
  font, size, corners), *Position & monitor* (◀ ▶ ▲ ▼ arrows, reset, apply to all
  crosshairs), *Assistant*, *General* (language, version).
* **Built-in assistant** – the *Assistant* button (with the mascot) opens a chat:
  write “make the crosshair cyan and bigger”, “press L for this crosshair”, “orange theme”,
  “share”… and it does it. See below for what it really is.
* **Languages: Italian and English** (*Settings → General → Language*). *Automatic* follows
  the system language. The example crosshairs are renamed with the language too (e.g.
  “Red dot” ↔ “Punto rosso”, copies included); names you type yourself never change.

| System | UI | Test status |
|---|---|---|
| Linux – Hyprland, Sway, river, KDE/Wayland (layer-shell) | GTK3 + gtk-layer-shell | tested on headless Sway; Hyprland uses the same protocol |
| Linux – X11 (any WM, with a compositor for transparency) | GTK3 | tested on Xvfb (pixel-exact centring) |
| Linux – GNOME/Wayland | GTK3 via XWayland (automatic restart) | **not tested** |
| Windows 10/11 | Qt (PySide6) + tray icon | **not tested on Windows** (Qt exercised headless on Linux) |
| macOS 12+ | Qt (PySide6) + menu-bar icon | **not tested on macOS** (same) |

> Honest note: only Linux could be tried. The Windows/macOS-specific code (native
> click-through, window level, global hotkeys) uses the documented APIs but has never
> been run on those systems. If something fails, report the exact error.

## Shortcuts (keys and controller)

* Everything is on the **Shortcuts** page: *Record* and press the key or button; ✕ clears.
  The same key can't be given to two crosshairs (it tells you). Assigned keys also show
  up as tags on the library cards.
* **Global** (show/hide, next, previous, settings): defaults `Ctrl+Alt+K` / `N` / `P` / `S`;
  one switch turns them all off.
* **Aim** (*Aim* section): *When you aim* → off / hide the crosshair / show another
  crosshair; pick the aiming crosshair, whether to use the right mouse button and which
  controller button (default `LT`). On Linux the mouse is opened **only** while aiming is
  on, and only its right button is read.
* Shortcuts also work with the Kursor window in front; they are ignored only while you type
  in a text field (search, name, key) or while you are recording a shortcut.
* **How it works** – *Linux*: reads `/dev/input` through **python-evdev** (works on Wayland
  too, where apps can't grab global keys). You must be in the `input` group:
  `sudo usermod -aG input $USER`, then log in again. *Windows/macOS*: `pynput` for the
  keyboard and `pygame` for controllers (macOS asks for *Input Monitoring*).
* **Privacy**: Kursor looks at key presses only to compare them with your shortcuts; it
  doesn't store, log or send them anywhere. Note that the `input` group is a broad
  permission (any program with that group could read keys): if you don't want that, skip
  it and use your compositor's own binds (see Hyprland below).

## The assistant

Two modes (*Settings → Assistant*):

* **Local** (default): not a language model, it is a set of **rules** that understand
  Italian and English. Nothing leaves your computer. It changes colour/thickness/length/
  opacity, turns lines, dot, circle, outline on or off, creates/duplicates/renames/switches
  crosshairs, assigns keys and controller buttons, changes theme, font and language, and
  answers common questions (“how do I use the controller?”). If it doesn't understand, it says so.
* **Claude** (optional, online): with **your own** Anthropic API key (in the config or the
  `ANTHROPIC_API_KEY` variable) it understands freer requests. Only the text you type and
  the current crosshair settings are sent to Anthropic (never the key inside the text,
  never pixels or file paths). If the network or key fail, it falls back to the local rules.
  *I could not try this mode against the real API* (no key/network here): it is tested
  with simulated replies only.

In both modes the assistant can only change Kursor settings (every value is validated):
**it never deletes anything, runs commands or reads files**. To delete a crosshair use the
*Delete* button in the library.

## Linux

```bash
./install.sh --deps     # installs the system dependencies (asks for sudo) and Kursor
```

or by hand — dependencies per distro:

| Distro | Command |
|---|---|
| Arch / CachyOS / Manjaro | `sudo pacman -S --needed python-gobject gtk3 gtk-layer-shell` |
| Debian / Ubuntu / Mint | `sudo apt install python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1` |
| Fedora | `sudo dnf install python3-gobject python3-cairo gtk3 gtk-layer-shell` |
| openSUSE | `sudo zypper install python3-gobject python3-gobject-cairo python3-cairo typelib-1_0-Gtk-3_0 typelib-1_0-GtkLayerShell-0_1` |
| Void | `sudo xbps-install -S python3-gobject gtk+3 gtk-layer-shell` |
| Alpine | `sudo apk add py3-gobject3 py3-cairo gtk+3.0 gtk-layer-shell` |

**Shortcuts** (keys/controller): also add `python-evdev` (Arch `python-evdev`, Debian/Ubuntu/Fedora/openSUSE/Void `python3-evdev`, Alpine `py3-evdev`; `./install.sh --deps` includes it) and the `input` group (see *Shortcuts*).

`gtk-layer-shell` is optional: it gives the overlay on Wayland (Hyprland, Sway, KDE…).
Without it Kursor uses an always-on-top X11 window (X11, XWayland, GNOME).

Then:

```bash
./install.sh            # links ~/.local/bin/kursor, icons and the menu entry
kursor                  # opens the settings (and starts the crosshair)
```

Uninstall: `./install.sh --uninstall`.

### Updating

If you installed with `git clone`, one command is enough (downloads the latest version,
refreshes icons/menu and restarts Kursor if it was running; your settings are kept):

```bash
kursor update
```

### Hyprland (and other Wayland compositors)

On Wayland an app cannot grab global keys: the compositor handles them and calls
`kursor`. Ready-made examples are in `hyprland-example.lua` (Lua config, Hyprland 0.55+)
and `hyprland-example.conf` (classic config). Commands:

```
kursor run           start the crosshair in the background (put it in autostart)
kursor toggle        show / hide
kursor next | prev   next / previous profile
kursor profile NAME  switch profile        kursor list   list profiles
kursor settings      open the app          kursor quit   quit everything
kursor share [NAME]  print the crosshair's share code
kursor import CODE   add a crosshair from a code
```

Works the same on Sway (`bindsym $mod+F8 exec kursor toggle`), river, etc.

### Other Linux notes

* **Fractional scale** (e.g. 1.5x on Hyprland): GTK3 has no native support, so pixel-art
  crosshairs may look slightly soft. At 1x or 2x they are sharp.
* **X11 without a compositor** (no picom/xcompmgr): the crosshair background may not
  be transparent. Start a compositor.
* Force the UI: `KURSOR_BACKEND=gtk` or `KURSOR_BACKEND=qt` (the Qt version also runs on Linux: `pip install PySide6`).

## Windows

Needs Python 3.10+ from python.org.

```powershell
pip install PySide6-Essentials pynput pygame
python -m kursor              # from the project folder
```

It stays in the **tray** (click the icon = settings, right-click = menu). Default global
hotkeys (need `pynput`, plus `pygame` for controllers):

| Keys | Action |
|---|---|
| `Ctrl+Alt+K` | show / hide |
| `Ctrl+Alt+N` / `Ctrl+Alt+P` | next / previous profile |
| `Ctrl+Alt+S` | settings |

Change them (and add controller buttons) on the *Shortcuts* page. The old
`hotkeys.json` is no longer read.

Games must run in **borderless windowed** mode: an overlay cannot sit above "exclusive
fullscreen". Some games with anti-cheat may dislike third-party overlays: use Kursor
at your own risk in competitive games.

## macOS

```bash
pip3 install PySide6-Essentials pynput pygame
python3 -m kursor
```

Menu-bar icon. For global hotkeys macOS asks for the *Input Monitoring* /
*Accessibility* permission for Terminal (or for the app).

## Ready-made app (Windows / macOS)

The repository has the PyInstaller recipe (`packaging/kursor.spec`) and a GitHub Actions
workflow (`.github/workflows/build.yml`) that builds `Kursor-windows.zip` and
`Kursor-macos.zip`. Locally:

```bash
pip install PySide6-Essentials pynput pygame pyinstaller
pyinstaller packaging/kursor.spec
```

The macOS app is unsigned: first launch → right-click → Open.
(I only verified the PyInstaller build on Linux.)

## Files and data

* Profiles: `~/.config/kursor/config.json` (Windows `%APPDATA%\kursor`, macOS
  `~/Library/Application Support/kursor`). Coming from *Chaos Crosshair*, profiles are
  copied automatically on first run. A corrupt file is kept aside as `config.json.bad`.
* The old `chaos-crosshair` command remains as an alias for `kursor`.

## Development

```bash
python -m unittest discover -s tests     # 149 tests (the Qt part runs with QT_QPA_PLATFORM=offscreen)
```

Layout: `kursor/config.py`, `geometry.py`, `ipc.py`, `i18n.py`, `keys.py`, `hotkeys.py`, `themes.py`, `assistant.py`, `appcore.py` (neutral) · `kursor/gtkui/` (Linux) ·
`kursor/qtui/` (Windows/macOS). Translations live in `kursor/i18n.py` (`EN` table); a test
fails if a text marked with `_()` has no English entry.
