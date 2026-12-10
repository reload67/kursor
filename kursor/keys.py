"""Canonical names for keyboard shortcuts and controller buttons.

A keyboard combo is "ctrl+alt+k" (modifiers in the fixed order ctrl, alt,
shift, super, then one key). A controller combo is "lb+a" (1 to 3 buttons in
the fixed order below). Every backend (GTK, Qt, evdev, pynput, SDL) translates
its own names into these, so profiles are portable between systems."""

from __future__ import annotations

import re

MODIFIERS = ("ctrl", "alt", "shift", "super")

_NAMED = {
    "space", "enter", "tab", "esc", "backspace", "delete", "insert", "home", "end",
    "pageup", "pagedown", "up", "down", "left", "right", "minus", "equal", "comma",
    "period", "slash", "backslash", "semicolon", "apostrophe", "grave", "bracketleft",
    "bracketright", "kpplus", "kpminus", "kpmultiply", "kpdivide", "kpenter", "kpdot",
    "capslock", "print", "pause", "menu",
}
_KEY = re.compile(r"^([a-z0-9]|f([1-9]|1[0-9]|2[0-4])|kp[0-9])$")

PAD_BUTTONS = ("a", "b", "x", "y", "lb", "rb", "lt", "rt", "back", "start", "guide",
               "ls", "rs", "dpad_up", "dpad_down", "dpad_left", "dpad_right")
MAX_PAD_COMBO = 3

_PRETTY_PAD = {"lb": "LB", "rb": "RB", "lt": "LT", "rt": "RT", "ls": "L3", "rs": "R3",
               "dpad_up": "D-pad ↑", "dpad_down": "D-pad ↓", "dpad_left": "D-pad ←",
               "dpad_right": "D-pad →", "back": "Back", "start": "Start", "guide": "Guide"}
_PRETTY_KEY = {"pageup": "PgUp", "pagedown": "PgDn", "esc": "Esc", "kpplus": "KP +",
               "kpminus": "KP -", "kpmultiply": "KP *", "kpdivide": "KP /", "kpenter": "KP Enter",
               "kpdot": "KP ."}


def is_key(name: str) -> bool:
    return name in _NAMED or bool(_KEY.match(name))


def normalize_combo(value: object) -> str:
    """"Ctrl + Alt+K" -> "ctrl+alt+k"; anything invalid -> ""."""
    if not isinstance(value, str):
        return ""
    parts = [p.strip().lower() for p in value.split("+")]
    if value.strip().endswith("+") or not all(parts):
        return ""
    mods = {p for p in parts if p in MODIFIERS}
    keys = [p for p in parts if p not in MODIFIERS]
    if len(keys) != 1 or not is_key(keys[0]) or len(mods) != len(parts) - 1:
        return ""
    return "+".join([m for m in MODIFIERS if m in mods] + keys)


def normalize_pad(value: object) -> str:
    """"A + LB" -> "lb+a"; anything invalid -> ""."""
    if not isinstance(value, str):
        return ""
    parts = [p.strip().lower() for p in value.split("+")]
    if not parts or not all(p in PAD_BUTTONS for p in parts) or len(set(parts)) != len(parts) \
            or len(parts) > MAX_PAD_COMBO:
        return ""
    return "+".join(sorted(parts, key=PAD_BUTTONS.index))


def pretty_combo(combo: str) -> str:
    if not combo:
        return ""
    return "+".join(m.capitalize() if m != "ctrl" else "Ctrl" for m in
                    [p for p in combo.split("+") if p in MODIFIERS]
                    ) + ("+" if any(p in MODIFIERS for p in combo.split("+")) else "") + \
        _pretty_key(combo.split("+")[-1])


def _pretty_key(key: str) -> str:
    return _PRETTY_KEY.get(key) or (key.upper() if len(key) <= 3 else key.capitalize())


def pretty_pad(combo: str) -> str:
    return " + ".join(_PRETTY_PAD.get(p, p.upper()) for p in combo.split("+")) if combo else ""


# --- translators: backend name -> canonical -----------------------------
_ALIASES = {
    "escape": "esc", "return": "enter", "kp_enter": "kpenter", "prior": "pageup",
    "next": "pagedown", "page_up": "pageup", "page_down": "pagedown", "del": "delete",
    "caps_lock": "capslock", "kp_add": "kpplus", "kp_subtract": "kpminus",
    "kp_multiply": "kpmultiply", "kp_divide": "kpdivide", "kp_decimal": "kpdot",
    "kp_period": "kpdot", "kp_plus": "kpplus", "kp_minus": "kpminus", "kp_dot": "kpdot",
    "kpasterisk": "kpmultiply", "kpslash": "kpdivide", "kpcomma": "kpdot",
    "quoteright": "apostrophe", "quoteleft": "grave", "dead_grave": "grave",
    "kpequal": "equal", "scrolllock": "scroll", "sysrq": "print", "kp_equal": "equal",
    "back_space": "backspace", "ins": "insert", "spacebar": "space", "plus": "equal",
    "printscreen": "print", "print_screen": "print", "numlock": "", "scrolllock": "",
    ",": "comma", ".": "period", "-": "minus", "=": "equal", "/": "slash", "\\": "backslash",
    ";": "semicolon", "'": "apostrophe", "`": "grave", "[": "bracketleft", "]": "bracketright",
    "dead_acute": "apostrophe", "pgup": "pageup", "pgdown": "pagedown", "esc": "esc", "kp_insert": "kp0", "kp_end": "kp1", "kp_down": "kp2",
    "kp_next": "kp3", "kp_left": "kp4", "kp_begin": "kp5", "kp_right": "kp6",
    "kp_home": "kp7", "kp_up": "kp8", "kp_prior": "kp9",
}
_MOD_PREFIX = (("control", "ctrl"), ("ctrl", "ctrl"), ("alt", "alt"), ("shift", "shift"),
               ("super", "super"), ("win", "super"), ("cmd", "super"), ("meta", "super"))


def modifier_of(name: str) -> str | None:
    """Which modifier a raw key name is ("Control_L", "KEY_LEFTCTRL", "cmd_r"...)."""
    low = name.lower().replace("key_", "").replace("_", "")
    for side in ("left", "right"):
        if low.startswith(side):
            low = low[len(side):]
    for prefix, mod in _MOD_PREFIX:
        if low.startswith(prefix):
            return mod
    return None


def canonical_key(raw: str) -> str:
    """Raw key name from GTK/Qt/evdev/pynput -> canonical name, or "" if unknown."""
    low = raw.strip().lower()
    if low.startswith("key_"):
        low = low[4:]
    low = low.replace(" ", "")
    low = _ALIASES.get(low, low)
    low = _ALIASES.get(low.replace("_", ""), low)
    if low.startswith("kp_") and low[3:].isdigit():
        low = "kp" + low[3:]
    return low if is_key(low) else ""


# evdev gamepad buttons and SDL controller indexes -> canonical pad names
EVDEV_PAD = {
    "BTN_SOUTH": "a", "BTN_A": "a", "BTN_EAST": "b", "BTN_B": "b",
    "BTN_NORTH": "x", "BTN_X": "x", "BTN_WEST": "y", "BTN_Y": "y",
    "BTN_TL": "lb", "BTN_TR": "rb", "BTN_TL2": "lt", "BTN_TR2": "rt",
    "BTN_SELECT": "back", "BTN_START": "start", "BTN_MODE": "guide",
    "BTN_THUMBL": "ls", "BTN_THUMBR": "rs",
    "BTN_DPAD_UP": "dpad_up", "BTN_DPAD_DOWN": "dpad_down",
    "BTN_DPAD_LEFT": "dpad_left", "BTN_DPAD_RIGHT": "dpad_right",
}
SDL_PAD = {0: "a", 1: "b", 2: "x", 3: "y", 4: "back", 5: "guide", 6: "start", 7: "ls",
           8: "rs", 9: "lb", 10: "rb", 11: "dpad_up", 12: "dpad_down", 13: "dpad_left",
           14: "dpad_right"}
