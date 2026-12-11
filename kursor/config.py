"""Crosshair model, built-in presets and on-disk profile store (no GTK needed)."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field, fields, asdict
from pathlib import Path
from typing import Any

from . import i18n, keys
from .i18n import _

APP_NAME = "kursor"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

# (min, max) for every numeric field; values outside are clamped on load.
LIMITS: dict[str, tuple[float, float]] = {
    "opacity": (0.05, 1.0),
    "arm_length": (0, 300),
    "arm_thickness": (1, 40),
    "arm_gap": (0, 200),
    "dot_size": (1, 80),
    "circle_radius": (1, 300),
    "circle_thickness": (1, 40),
    "outline_thickness": (0, 10),
    "image_scale": (0.05, 8.0),
    "pixel_size": (3, 65),
    "offset_x": (-2000, 2000),
    "offset_y": (-2000, 2000),
}


MODES = ("shapes", "pixels", "image")
_PIXEL_KEY = re.compile(r"^-?\d{1,2},-?\d{1,2}$")
MAX_PIXEL_HALF = 32  # pixel_size max is 65 -> coordinates -32..32


@dataclass
class Crosshair:
    mode: str = "shapes"  # which of the three looks is active
    color: str = "#00ff66"
    opacity: float = 1.0
    # arms (the classic "+" lines)
    arms: bool = True
    arm_top: bool = True
    arm_bottom: bool = True
    arm_left: bool = True
    arm_right: bool = True
    arm_length: int = 8
    arm_thickness: int = 2
    arm_gap: int = 4
    # center dot
    dot: bool = False
    dot_size: int = 3
    dot_round: bool = False
    # ring
    circle: bool = False
    circle_radius: int = 14
    circle_thickness: int = 2
    # outline around every shape
    outline: bool = True
    outline_color: str = "#000000"
    outline_thickness: int = 1
    # pixel art: "dx,dy" (relative to the centre cell) -> "#rrggbb"
    pixel_size: int = 21
    pixels: dict = field(default_factory=dict)
    # custom image
    image_path: str = ""
    image_scale: float = 1.0  # used by both the image and pixel modes
    # placement
    offset_x: int = 0
    offset_y: int = 0
    monitor: str = "auto"
    # shortcuts that switch to this crosshair ("" = none)
    hotkey: str = ""       # keyboard, e.g. "1" or "ctrl+shift+l"
    pad_button: str = ""   # controller, e.g. "lb+a"
    favorite: bool = False  # starred in the library

    @classmethod
    def from_dict(cls, data: Any) -> "Crosshair":
        """Build a valid Crosshair from untrusted data: unknown keys are
        ignored, wrong types fall back to defaults, numbers are clamped."""
        ch = cls()
        if not isinstance(data, dict):
            return ch
        for f in fields(cls):
            if f.name not in data:
                continue
            value = data[f.name]
            if f.name == "pixels":
                ch.pixels = _clean_pixels(value)
                continue
            if f.name == "mode":
                if value in MODES:
                    ch.mode = value
                continue
            default = f.default
            if isinstance(default, bool):
                if isinstance(value, bool):
                    setattr(ch, f.name, value)
            elif isinstance(default, int):
                num = _to_number(value)
                if num is not None:
                    setattr(ch, f.name, int(round(_clamp(f.name, num))))
            elif isinstance(default, float):
                num = _to_number(value)
                if num is not None:
                    setattr(ch, f.name, float(_clamp(f.name, num)))
            elif f.name.endswith("color"):
                if isinstance(value, str) and _HEX.match(value):
                    setattr(ch, f.name, value.lower())
            elif f.name == "hotkey":
                ch.hotkey = keys.normalize_combo(value)
            elif f.name == "pad_button":
                ch.pad_button = keys.normalize_pad(value)
            elif isinstance(value, str):
                setattr(ch, f.name, value)
        if ch.pixel_size % 2 == 0:  # the canvas needs a centre cell
            ch.pixel_size = min(65, ch.pixel_size + 1)
        if "mode" not in data and data.get("use_image") is True:
            ch.mode = "image"  # configs written before pixel art existed
        return ch

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def copy(self) -> "Crosshair":
        return Crosshair(**asdict(self))


def _clean_pixels(value: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    if not isinstance(value, dict):
        return out
    for key, color in value.items():
        if not (isinstance(key, str) and _PIXEL_KEY.match(key)
                and isinstance(color, str) and _HEX.match(color)):
            continue
        dx, dy = (int(v) for v in key.split(","))
        if abs(dx) <= MAX_PIXEL_HALF and abs(dy) <= MAX_PIXEL_HALF:
            out[f"{dx},{dy}"] = color.lower()
    return out


def _to_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _clamp(name: str, num: float) -> float:
    lo, hi = LIMITS.get(name, (-math.inf, math.inf))
    return max(lo, min(hi, num))


def _cells(coords, color: str) -> dict[str, str]:
    return {f"{x},{y}": color for x, y in coords}


def _diamond(r: int):
    return [(x, y) for x in range(-r, r + 1) for y in range(-r, r + 1)
            if abs(x) + abs(y) == r]


def _chevron(n: int):
    return [(side * k, k) for k in range(n + 1) for side in (-1, 1)]


# Built-in profiles, seeded on first run. Only differences from defaults.
BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "Classico verde": {},
    "Punto rosso": {"arms": False, "dot": True, "dot_size": 4, "dot_round": True,
                    "color": "#ff2a2a"},
    "Croce + punto": {"color": "#ffffff", "arm_length": 6, "arm_gap": 5,
                      "dot": True, "dot_size": 2},
    "Cerchio": {"arms": False, "circle": True, "circle_radius": 14, "color": "#ffffff",
                "dot": True, "dot_size": 2, "dot_round": True},
    "T (senza linea alta)": {"arm_top": False, "color": "#ffee00", "arm_length": 10,
                             "arm_gap": 3},
    "Ciano minimale": {"color": "#00e5ff", "arm_length": 4, "arm_gap": 2,
                       "arm_thickness": 1, "outline": False},
    "Pixel rombo": {"mode": "pixels", "pixel_size": 21,
                    "pixels": {**_cells(_diamond(6), "#ffffff"), "0,0": "#ff2a2a"}},
    "Pixel chevron": {"mode": "pixels", "pixel_size": 21,
                      "pixels": _cells(_chevron(5), "#00e5ff")},
}


def _base_dir() -> Path:
    """Per-user config root of the current OS."""
    home = Path.home()
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    if sys.platform == "darwin":
        return home / "Library" / "Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")


def config_dir() -> Path:
    return _base_dir() / APP_NAME


def config_path() -> Path:
    """Path of config.json. Profiles made with the app's old name
    (chaos-crosshair) are copied over the first time."""
    path = config_dir() / "config.json"
    legacy = _base_dir() / "chaos-crosshair" / "config.json"
    if not path.exists() and legacy.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(legacy, path)
        except OSError:
            pass
    return path


# --- app-wide settings (not per crosshair) ---------------------------------
THEMES = ("ember", "aurora", "midnight", "light", "bubblegum", "forest", "system")
HOTKEY_ACTIONS = ("toggle", "next", "prev", "settings")
ACTION_LABELS = {"toggle": "Mostra / nascondi", "next": "Mirino successivo",
                 "prev": "Mirino precedente", "settings": "Apri le impostazioni"}
DEFAULT_HOTKEYS = {"toggle": "ctrl+alt+k", "next": "ctrl+alt+n", "prev": "ctrl+alt+p",
                   "settings": "ctrl+alt+s"}
DEFAULT_UI = {"theme": "ember", "accent": "", "font": "", "font_size": 10, "radius": 10}
DEFAULT_AI = {"mode": "local", "api_key": "", "model": "claude-haiku-5-5"}
AI_MODES = ("local", "claude")
# "Aim": while the right mouse button (or a controller button) is held, the
# crosshair is hidden ("hide") or another one is shown ("swap").
AIM_MODES = ("off", "hide", "swap")
DEFAULT_AIM = {"mode": "off", "profile": "", "mouse": True, "pad": "lt"}


def clean_aim(data: Any) -> dict[str, Any]:
    out = dict(DEFAULT_AIM)
    if isinstance(data, dict):
        if data.get("mode") in AIM_MODES:
            out["mode"] = data["mode"]
        if isinstance(data.get("profile"), str) and len(data["profile"]) <= 200:
            out["profile"] = data["profile"]
        if isinstance(data.get("mouse"), bool):
            out["mouse"] = data["mouse"]
        if "pad" in data:
            pad = data["pad"]
            out["pad"] = pad if isinstance(pad, str) and pad in keys.PAD_BUTTONS else ""
    return out


def clean_ui(data: Any) -> dict[str, Any]:
    out = dict(DEFAULT_UI)
    if not isinstance(data, dict):
        return out
    if data.get("theme") in THEMES:
        out["theme"] = data["theme"]
    if isinstance(data.get("accent"), str) and (data["accent"] == "" or _HEX.match(data["accent"])):
        out["accent"] = data["accent"].lower()
    if isinstance(data.get("font"), str) and len(data["font"]) <= 80:
        out["font"] = data["font"].strip()
    for key, lo, hi in (("font_size", 8, 20), ("radius", 0, 20)):
        num = _to_number(data.get(key))
        if num is not None:
            out[key] = int(min(max(round(num), lo), hi))
    return out


def clean_ai(data: Any) -> dict[str, str]:
    out = dict(DEFAULT_AI)
    if isinstance(data, dict):
        if data.get("mode") in AI_MODES:
            out["mode"] = data["mode"]
        for key, limit in (("api_key", 300), ("model", 80)):
            value = data.get(key)
            if isinstance(value, str) and len(value) <= limit:
                out[key] = value.strip() or DEFAULT_AI[key]
        if isinstance(data.get("api_key"), str) and not data["api_key"].strip():
            out["api_key"] = ""
    return out


def clean_hotkeys(data: Any) -> dict[str, dict[str, str]]:
    """{"toggle": {"key": "ctrl+alt+k", "pad": ""}, ...} for every action."""
    out = {a: {"key": DEFAULT_HOTKEYS.get(a, ""), "pad": ""} for a in HOTKEY_ACTIONS}
    if isinstance(data, dict):
        for action in HOTKEY_ACTIONS:
            entry = data.get(action)
            if isinstance(entry, dict):
                out[action] = {"key": keys.normalize_combo(entry.get("key")),
                               "pad": keys.normalize_pad(entry.get("pad"))}
    return out


class Store:
    """Named crosshair profiles + active profile + overlay visibility, plus the
    app-wide settings (language, look, shortcuts, assistant)."""

    VERSION = 1

    def __init__(self, path: str | os.PathLike | None = None):
        self.path = Path(path) if path else config_path()
        self.profiles: dict[str, Crosshair] = {}
        self.active: str = ""
        self.visible: bool = True
        self.language: str = "auto"  # "auto" | "it" | "en"
        self.ui: dict[str, Any] = clean_ui(None)
        self.ai: dict[str, str] = clean_ai(None)
        self.hotkeys: dict[str, dict[str, str]] = clean_hotkeys(None)
        self.hotkeys_enabled: bool = True
        self.aim: dict[str, Any] = clean_aim(None)

    # -- persistence -------------------------------------------------
    @classmethod
    def load(cls, path: str | os.PathLike | None = None) -> "Store":
        store = cls(path)
        data: Any = None
        try:
            data = json.loads(store.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            # Unreadable/corrupt: keep a copy so the user can recover it.
            try:
                store.path.replace(store.path.with_suffix(".json.bad"))
            except OSError:
                pass
        if isinstance(data, dict):
            raw = data.get("profiles")
            if isinstance(raw, dict):
                for name, value in raw.items():
                    if isinstance(name, str) and name.strip():
                        store.profiles[name] = Crosshair.from_dict(value)
            if isinstance(data.get("visible"), bool):
                store.visible = data["visible"]
            if isinstance(data.get("active"), str):
                store.active = data["active"]
            store.ui = clean_ui(data.get("ui"))
            store.ai = clean_ai(data.get("ai"))
            store.hotkeys = clean_hotkeys(data.get("hotkeys"))
            if isinstance(data.get("hotkeys_enabled"), bool):
                store.hotkeys_enabled = data["hotkeys_enabled"]
            store.aim = clean_aim(data.get("aim"))
            lang = data.get("language", "it")  # files from before translations were Italian
            store.language = lang if lang in i18n.CHOICES else "auto"
        i18n.set_language(store.language)
        if not store.profiles:
            store._seed()
        store.localize_names()
        if store.active not in store.profiles:
            store.active = next(iter(store.profiles))
        return store

    def _seed(self) -> None:
        for name, overrides in BUILTIN_PRESETS.items():
            self.profiles[_(name)] = Crosshair.from_dict(overrides)
        self.active = next(iter(self.profiles))

    def save(self) -> None:
        payload = {
            "version": self.VERSION,
            "active": self.active,
            "visible": self.visible,
            "language": self.language,
            "ui": self.ui,
            "ai": self.ai,
            "hotkeys": self.hotkeys,
            "hotkeys_enabled": self.hotkeys_enabled,
            "aim": self.aim,
            "profiles": {n: c.to_dict() for n, c in self.profiles.items()},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".config-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- profile operations -------------------------------------------
    def names(self) -> list[str]:
        return list(self.profiles)

    def import_profile(self, name: str, ch: Crosshair, activate: bool = True) -> str:
        """Add a crosshair that came from outside (share code); returns its name."""
        previous = self.active
        final = self.add(name, ch)
        self.profiles[final].favorite = False
        if not activate:
            self.active = previous
        return final

    def apply_position_to_all(self) -> int:
        """Copy the active crosshair's position and monitor to every crosshair."""
        cur = self.current()
        for ch in self.profiles.values():
            ch.offset_x, ch.offset_y, ch.monitor = cur.offset_x, cur.offset_y, cur.monitor
        return len(self.profiles)

    def current(self) -> Crosshair:
        return self.profiles[self.active]

    def set_active(self, name: str) -> bool:
        if name not in self.profiles:
            name = self.localized_name(name)  # "kursor profile 'Red dot'" with Italian names
        if name in self.profiles:
            self.active = name
            return True
        return False

    def cycle(self, step: int) -> str:
        names = self.names()
        self.active = names[(names.index(self.active) + step) % len(names)]
        return self.active

    def unique_name(self, base: str) -> str:
        base = base.strip() or _("Profilo")
        if base not in self.profiles:
            return base
        n = 2
        while f"{base} {n}" in self.profiles:
            n += 1
        return f"{base} {n}"

    def add(self, name: str, ch: Crosshair) -> str:
        name = self.unique_name(name)
        self.profiles[name] = ch.copy()
        self.profiles[name].hotkey = self.profiles[name].pad_button = ""  # a shortcut has one owner
        self.active = name
        return name

    def rename(self, old: str, new: str) -> str:
        """Rename keeping the order; returns the name actually used."""
        new = new.strip()
        if not new or new == old or old not in self.profiles:
            return old
        if new in self.profiles:
            new = self.unique_name(new)
        self.profiles = {(new if n == old else n): c for n, c in self.profiles.items()}
        if self.active == old:
            self.active = new
        if self.aim["profile"] == old:
            self.aim["profile"] = new
        return new

    def add_missing_presets(self) -> int:
        added = 0
        for name, overrides in BUILTIN_PRESETS.items():
            names = {name, i18n.EN.get(name, name)}  # present in either language
            if not names & set(self.profiles):
                self.profiles[_(name)] = Crosshair.from_dict(overrides)
                added += 1
        return added

    def bindings(self) -> list[tuple[str, str, str, str]]:
        """Every active shortcut as (kind, combo, action, argument): kind is
        "key" or "pad"; action "profile" (argument = name) or a global action."""
        out: list[tuple[str, str, str, str]] = []
        for name, ch in self.profiles.items():
            if ch.hotkey:
                out.append(("key", ch.hotkey, "profile", name))
            if ch.pad_button:
                out.append(("pad", ch.pad_button, "profile", name))
        for action, entry in self.hotkeys.items():
            if entry["key"]:
                out.append(("key", entry["key"], action, ""))
            if entry["pad"]:
                out.append(("pad", entry["pad"], action, ""))
        return out

    def hotkey_owner(self, kind: str, combo: str, ignore: str = "") -> str:
        """Who already uses this shortcut ("" if free): a profile name or action."""
        for k, c, action, arg in self.bindings():
            if k == kind and c == combo and not (action == "profile" and arg == ignore):
                return arg if action == "profile" else f"@{action}"
        return ""

    def hotkey_owner_global(self, kind: str, combo: str, action: str) -> str:
        """Like hotkey_owner, but ignoring the global action `action` itself."""
        for k, c, act, arg in self.bindings():
            if k == kind and c == combo and not (act == action and act != "profile"):
                return arg if act == "profile" else f"@{act}"
        return ""

    def set_language(self, choice: str) -> None:
        self.language = choice if choice in i18n.CHOICES else "auto"
        i18n.set_language(self.language)
        self.localize_names()

    # The example crosshairs (and their copies, e.g. "Punto rosso (copia) 2") are
    # named in the app's language and follow it; a name you typed yourself never changes.
    _COPY = {"it": " (copia)", "en": " (copy)"}

    @staticmethod
    def _split_name(name: str) -> tuple[str, str, bool, str] | None:
        """(preset key in Italian, language of `name`, is a copy, number suffix)."""
        m = re.fullmatch(r"(.*?)( \(copia\)| \(copy\))?( \d+)?", name)
        if not m:
            return None
        base, copy, num = m.group(1), m.group(2) or "", m.group(3) or ""
        for key in BUILTIN_PRESETS:
            for lang, text in (("it", key), ("en", i18n.EN.get(key, key))):
                if base == text and (not copy or copy == Store._COPY[lang]):
                    return key, lang, bool(copy), num
        return None

    def localized_name(self, name: str) -> str:
        """`name` in the current language if it is an example crosshair's name."""
        parts = self._split_name(name)
        if parts is None:
            return name
        key, _lang, copy, num = parts
        return _(key) + (self._COPY[i18n.current()] if copy else "") + num

    def localize_names(self) -> int:
        """Rename the example crosshairs to the current language; returns how many."""
        changed = 0
        for name in self.names():
            target = self.localized_name(name)
            if target != name and target not in self.profiles:
                self.rename(name, target)
                changed += 1
        return changed

    def delete(self, name: str) -> None:
        if name not in self.profiles:
            return
        names = self.names()
        idx = names.index(name)
        del self.profiles[name]
        if self.aim["profile"] == name:
            self.aim["profile"] = ""
        if not self.profiles:
            self._seed()
        elif self.active == name:
            remaining = self.names()
            self.active = remaining[min(idx, len(remaining) - 1)]
