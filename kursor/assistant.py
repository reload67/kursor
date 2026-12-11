"""Kursor's built-in assistant.

Two engines share one executor:
  * local  - rules that understand Italian and English; works offline.
  * claude - optional: sends your message and the current crosshair settings to
             Anthropic's API (needs your own API key) and applies the actions
             the model returns, after validating every one of them.
The executor only changes crosshair settings, profiles, shortcuts and the look.
It cannot delete anything, run commands or read files."""

from __future__ import annotations

import json
import os
import re
import threading
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass, field, fields
from typing import Any, Callable

from . import keys, themes
from .config import (HOTKEY_ACTIONS, LIMITS, MODES, THEMES, Crosshair, clean_ui)
from .i18n import _


@dataclass
class Reply:
    text: str
    actions: list[str] = field(default_factory=list)


def norm(text: str) -> str:
    """Lower-case, accents removed (così "più" = "piu")."""
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


COLORS = {
    "rosso": "#ff2a2a", "red": "#ff2a2a", "verde": "#00ff66", "green": "#00ff66",
    "blu": "#2a6bff", "blue": "#2a6bff", "azzurro": "#00e5ff", "celeste": "#00e5ff",
    "ciano": "#00e5ff", "cyan": "#00e5ff", "turchese": "#00e5ff", "giallo": "#ffee00",
    "yellow": "#ffee00", "arancione": "#ff8a00", "arancio": "#ff8a00", "orange": "#ff8a00",
    "viola": "#a855f7", "purple": "#a855f7", "violet": "#a855f7", "rosa": "#ff7ac8",
    "pink": "#ff7ac8", "magenta": "#ff00ff", "bianco": "#ffffff", "white": "#ffffff",
    "nero": "#000000", "black": "#000000", "grigio": "#9a9a9a", "gray": "#9a9a9a",
    "grey": "#9a9a9a", "lime": "#aaff00",
}
_COLOR_RE = re.compile(r"\b(" + "|".join(sorted(COLORS, key=len, reverse=True)) + r")\b|(#[0-9a-f]{6})\b")
_OUTLINE = r"contorn\w*|bordo|bordi|outline|border"
_NUM = r"(-?\d+(?:[.,]\d+)?)"

# what to call things when answering
FIELD_NAMES = {
    "color": "colore", "outline_color": "colore del contorno", "arm_thickness": "spessore",
    "arm_length": "lunghezza", "arm_gap": "distanza dal centro", "dot_size": "dimensione del punto",
    "circle_radius": "raggio del cerchio", "circle_thickness": "spessore del cerchio",
    "outline_thickness": "spessore del contorno", "opacity": "opacità", "offset_x": "offset X",
    "offset_y": "offset Y", "arms": "linee", "arm_top": "linea in alto", "arm_bottom": "linea in basso",
    "arm_left": "linea a sinistra", "arm_right": "linea a destra", "dot": "punto centrale",
    "dot_round": "punto rotondo", "circle": "cerchio", "outline": "contorno",
}


def clause_split(t: str) -> list[str]:
    return [c for c in re.split(r"\s*(?:,|;|\be\b|\band\b|\bpoi\b|\bthen\b|\bcon\b|\bwith\b)\s*", t) if c.strip()]


# =============================================================================
# Executor: the only code that touches settings. Everything is validated.
# =============================================================================
SETTABLE = [f.name for f in fields(Crosshair)
            if f.name not in ("pixels", "image_path", "monitor", "hotkey", "pad_button")]


class Executor:
    def __init__(self, app) -> None:
        self.app = app

    @property
    def store(self):
        return self.app.store

    def set_field(self, name: str, value: Any, ch: Crosshair | None = None) -> str | None:
        """Set one field of the (current) crosshair. Returns an error text or None."""
        if name not in SETTABLE:
            return _("«{name}» non si può cambiare da qui.").format(name=name)
        ch = ch or self.store.current()
        probe = Crosshair.from_dict({**ch.to_dict(), name: value})
        new = getattr(probe, name)
        if new == getattr(ch, name) and value != new and not (isinstance(value, (int, float)) and
                                                            not isinstance(value, bool)):
            return _("Valore non valido per «{name}».").format(name=name)
        setattr(ch, name, new)
        return None

    def apply(self, action: dict[str, Any]) -> str | None:
        """Run one action dict (from the local engine or from the model).
        Returns a human readable line describing what happened."""
        op = action.get("op")
        s = self.store
        if op == "set":
            err = self.set_field(str(action.get("field")), action.get("value"))
            self.app.changed()
            return err or _("{field} → {value}").format(field=_(FIELD_NAMES.get(action["field"], action["field"])),
                                                        value=getattr(s.current(), action["field"]))
        if op == "new_profile":
            base = Crosshair() if not action.get("copy") else s.current()
            name = s.add(str(action.get("name") or _("Il mio mirino"))[:60], base)
            self.app.library_changed()
            return _("Creato «{name}».").format(name=name)
        if op == "duplicate":
            name = s.add(_("{name} (copia)").format(name=s.active), s.current())
            self.app.library_changed()
            return _("Creato «{name}».").format(name=name)
        if op == "rename":
            final = s.rename(s.active, str(action.get("name") or "")[:60])
            self.app.library_changed()
            return _("Rinominato in «{name}».").format(name=final)
        if op == "switch":
            target = find_profile(s.names(), str(action.get("name", "")))
            if target and self.app.switch_profile(target):
                return _("Ora usi «{name}».").format(name=target)
            return _("Non trovo il mirino «{name}».").format(name=action.get("name"))
        if op in ("next", "prev"):
            name = s.cycle(1 if op == "next" else -1)
            self.app.switch_profile(name)
            return _("Ora usi «{name}».").format(name=name)
        if op == "visible":
            self.app.set_visible(bool(action.get("value")))
            return _("Mirino visibile.") if action.get("value") else _("Mirino nascosto.")
        if op in ("bind_key", "bind_pad"):
            kind = "key" if op == "bind_key" else "pad"
            combo = (keys.normalize_combo if kind == "key" else keys.normalize_pad)(
                action.get("key" if kind == "key" else "button", ""))
            target = find_profile(s.names(), str(action.get("profile", ""))) or s.active
            if action.get("clear"):
                setattr(s.profiles[target], "hotkey" if kind == "key" else "pad_button", "")
                self.app.hotkeys_changed()
                return _("Scorciatoia di «{name}» rimossa.").format(name=target)
            if not combo:
                return _("Non riconosco quel tasto.") if kind == "key" else _("Non riconosco quel pulsante.")
            owner = s.hotkey_owner(kind, combo, ignore=target)
            if owner:
                who = _("un'azione globale") if owner.startswith("@") else f"«{owner}»"
                return _("{combo} è già usato da {who}.").format(
                    combo=keys.pretty_combo(combo) if kind == "key" else keys.pretty_pad(combo), who=who)
            setattr(s.profiles[target], "hotkey" if kind == "key" else "pad_button", combo)
            self.app.hotkeys_changed()
            pretty = keys.pretty_combo(combo) if kind == "key" else keys.pretty_pad(combo)
            return _("«{name}» ora si attiva con {combo}.").format(name=target, combo=pretty)
        if op == "theme":
            if action.get("value") not in THEMES:
                return _("Tema sconosciuto.")
            self.app.set_ui(theme=action["value"])
            return _("Tema: {name}.").format(name=themes.THEME_LABELS[action["value"]])
        if op == "accent":
            ui = clean_ui({"accent": action.get("value")})
            if not ui["accent"] and action.get("value"):
                return _("Colore non valido.")
            self.app.set_ui(accent=ui["accent"])
            return _("Colore accento cambiato.")
        if op == "font":
            fam = match_font(self.app.available_fonts(), str(action.get("value", "")))
            if action.get("value") and not fam:
                return _("Non trovo quel carattere.")
            self.app.set_ui(font=fam or "")
            return _("Carattere: {name}.").format(name=fam or _("(predefinito)"))
        if op in ("font_size", "radius"):
            self.app.set_ui(**{op: action.get("value")})
            return _("Fatto.")
        if op == "language":
            if action.get("value") not in ("it", "en"):
                return _("Lingua non supportata.")
            self.app.set_language(action["value"])
            return _("Lingua cambiata.")
        return _("Azione non supportata.")


def find_profile(names: list[str], text: str) -> str:
    """Profile whose name appears in `text` (longest match), accents/case ignored."""
    t = norm(text)
    best = ""
    for n in names:
        if norm(n) in t and len(n) > len(best):
            best = n
    if not best:  # a looser look: "classic" for "Classic green"
        words = set(re.findall(r"[a-z0-9]{3,}", t))
        for n in names:
            parts = set(re.findall(r"[a-z0-9]{3,}", norm(n)))
            if parts and parts <= words and len(n) > len(best):
                best = n
    return best


def match_font(families: list[str], wanted: str) -> str:
    w = wanted.strip().lower()
    if not w:
        return ""
    for f in families:
        if f.lower() == w:
            return f
    cands = [f for f in families if w in f.lower()]
    return min(cands, key=len) if cands else ""


# =============================================================================
# Local engine
# =============================================================================
class LocalEngine:
    def __init__(self, app) -> None:
        self.app = app
        self.ex = Executor(app)

    # ---- public --------------------------------------------------------
    def reply(self, original: str) -> Reply:
        t = norm(original).strip()
        done: list[str] = []
        if not t:
            return Reply(_("Scrivimi cosa vuoi fare: per esempio «fai il mirino rosso» o «premi 1 per questo mirino»."))
        self._create(original, t, done)
        self._profile_ops(original, t, done)
        self._shortcuts(t, done)
        # profile names are labels, not instructions ("usa Classico verde" is not "make it green")
        masked = t
        for n in sorted(self.app.store.names(), key=len, reverse=True):
            nn = norm(n)
            if len(nn.split()) >= 2 or _COLOR_RE.search(nn):  # "Classico verde", not "Cerchio"
                masked = masked.replace(nn, " ")
        self._appearance(masked, original, done)
        ctx: dict[str, bool] = {}
        for clause in clause_split(masked):
            ctx = self._properties(clause, done, ctx)
        self._mode(t, done)
        if done:
            return Reply(_("Fatto!") + "\n" + "\n".join("• " + d for d in done), done)
        return Reply(self._help(t))

    # ---- profiles ----------------------------------------------------------
    def _create(self, original: str, t: str, done: list[str]) -> None:
        if not re.search(r"\b(crea\w*|nuov[oa]|new|create|aggiungi un|add a)\b", t):
            return
        if not re.search(r"\b(mirino|mirini|crosshair|profilo|profile)\b", t):
            return
        m = re.search(r"(?:chiamat[oa]|nome|named|called|name)\s+[\"“'«]?([^\"”'»,.;]+)", original, re.I)
        name = m.group(1).strip() if m else _("Il mio mirino")
        copy = bool(re.search(r"\b(copia|copy|basato|based|stesso|same|attuale|current)\b", t))
        done.append(self.ex.apply({"op": "new_profile", "name": name, "copy": copy}) or "")

    def _profile_ops(self, original: str, t: str, done: list[str]) -> None:
        s = self.app.store
        if re.search(r"\b(duplica\w*|duplicate|clona|clone)\b", t):
            done.append(self.ex.apply({"op": "duplicate"}))
        m = re.search(r"\b(?:rinomina\w*|rename)\b.*?\b(?:in|to|come|as)\s+[\"“'«]?([^\"”'»,.;]+)", original, re.I)
        if m:
            done.append(self.ex.apply({"op": "rename", "name": m.group(1).strip()}))
        if re.search(r"\b(prossim[oa]|successiv[oa]|next)\b", t) and re.search(r"\b(mirino|crosshair|profil\w+|profile)\b", t):
            done.append(self.ex.apply({"op": "next"}))
        elif re.search(r"\b(precedente|previous|prev|indietro|back to)\b", t) and re.search(r"\b(mirino|crosshair|profil\w+|profile)\b", t):
            done.append(self.ex.apply({"op": "prev"}))
        elif re.search(r"\b(passa|vai|usa|attiva|metti|switch|go|use|activate|select|seleziona|scegli)\b", t) \
                and not re.search(r"\b(tasto|premi|key|press|pulsante|button|scorciatoia|shortcut|tema|theme)\b", t):
            target = find_profile(s.names(), t)
            if target:
                done.append(self.ex.apply({"op": "switch", "name": target}))
        if re.search(r"\b(nascondi|hide|spegni|disattiva il mirino|turn off the crosshair)\b", t):
            done.append(self.ex.apply({"op": "visible", "value": False}))
        elif re.search(r"\b(mostra il mirino|show the crosshair|show crosshair|accendi|riattiva il mirino|rendi visibile)\b", t):
            done.append(self.ex.apply({"op": "visible", "value": True}))
        if re.search(r"\b(elimina\w*|cancella il mirino|delete|rimuovi il mirino|remove the crosshair)\b", t) \
                and re.search(r"\b(mirino|profilo|crosshair|profile)\b", t) and not re.search(r"tasto|key|scorciatoia|shortcut|pulsante|button", t):
            done.append(_("Per sicurezza non elimino i mirini da qui: usa il pulsante «Elimina» nella libreria."))

    # ---- one clause of property edits --------------------------------------------
    def _properties(self, c: str, done: list[str], prev: dict[str, bool] | None = None) -> dict[str, bool]:
        """Edit from one clause. `prev` is what the previous clause was about
        ("togli il cerchio e il contorno": the second clause inherits the removal).
        Returns this clause's context."""
        ex = self.ex
        outline = bool(re.search(_OUTLINE, c))
        circle = bool(re.search(r"\b(cerchio|circle|ring|anello)\b", c))
        dot = bool(re.search(r"\b(punto|dot|puntino|pallino)\b", c))
        # colours (each mention: outline if an outline word is right next to it)
        for m in _COLOR_RE.finditer(c):
            hexv = COLORS.get(m.group(1) or "", m.group(2))
            before = c[max(0, m.start() - 16):m.start()]
            after = c[m.end():m.end() + 12]
            is_outline = bool(re.search(_OUTLINE, before)) or bool(re.search(_OUTLINE, after))
            if re.search(r"\b(tema|theme|accento|accent|sfondo|background)\b", c):
                continue
            done.append(ex.apply({"op": "set", "field": "outline_color" if is_outline else "color", "value": hexv}))
        # absolute numbers
        def num(pat: str):
            m = re.search(pat + r"\D{0,12}?" + _NUM, c)
            return float(m.group(m.lastindex).replace(",", ".")) if m else None
        thick = num(r"\b(spessor\w*|thick\w*)\b")
        if thick is not None:
            f = "outline_thickness" if outline else "circle_thickness" if circle else "arm_thickness"
            done.append(ex.apply({"op": "set", "field": f, "value": thick}))
        for pat, f in ((r"\b(lunghezz\w*|length|lungh\w*)\b", "arm_length"),
                       (r"\b(distanz\w*|gap|spazio|apertura)\b", "arm_gap"),
                       (r"\b(raggio|radius)\b", "circle_radius")):
            v = num(pat)
            if v is not None:
                done.append(ex.apply({"op": "set", "field": f, "value": v}))
        v = None if re.search(r"\b(testo|text|font|carattere\w*|app)\b", c) else num(r"\b(dimension\w*|grandezza|size)\b")
        if v is not None and (dot or not circle):
            done.append(ex.apply({"op": "set", "field": "dot_size", "value": v}))
        m = re.search(r"\b(opacit\w*|opacity|trasparen\w*|transparen\w*)\b\D{0,12}?" + _NUM + r"\s*(%)?", c)
        if m:
            val = float(m.group(2).replace(",", "."))
            val = val / 100 if (m.group(3) or val > 1) else val
            done.append(ex.apply({"op": "set", "field": "opacity", "value": val}))
        elif re.search(r"\b(piu trasparente|more transparent|meno visibile|fainter)\b", c):
            done.append(ex.apply({"op": "set", "field": "opacity", "value": round(self.app.store.current().opacity - 0.2, 2)}))
        elif re.search(r"\b(meno trasparente|opac[oa]|opaque|piu visibile|more visible|solid\w*)\b", c):
            done.append(ex.apply({"op": "set", "field": "opacity", "value": 1.0 if "opac" in c or "solid" in c else round(self.app.store.current().opacity + 0.2, 2)}))
        # relative sizes
        cur = self.app.store.current()
        if re.search(r"\b(piu grande|piu grandi|bigger|larger|ingrand\w*|enlarge|aument\w*|increase)\b", c):
            self._scale(1.3, done)
        elif re.search(r"\b(piu piccol\w*|smaller|riduc\w*|rimpicc\w*|shrink|diminu\w*|decrease)\b", c):
            self._scale(0.75, done)
        if re.search(r"\b(piu spess\w*|thicker)\b", c):
            done.append(ex.apply({"op": "set", "field": "arm_thickness", "value": cur.arm_thickness + 1}))
        elif re.search(r"\b(piu sottil\w*|thinner|piu fin\w*)\b", c):
            done.append(ex.apply({"op": "set", "field": "arm_thickness", "value": cur.arm_thickness - 1}))
        if re.search(r"\b(piu lung\w*|longer)\b", c):
            done.append(ex.apply({"op": "set", "field": "arm_length", "value": round(cur.arm_length * 1.3) + 1}))
        elif re.search(r"\b(piu cort\w*|shorter)\b", c):
            done.append(ex.apply({"op": "set", "field": "arm_length", "value": max(1, round(cur.arm_length * 0.75))}))
        # offset
        m = re.search(r"\b(sposta\w*|muov\w*|move|shift|nudge)\b\D{0,15}?\b(destra|right|sinistra|left|su|up|giu|down|alto|basso)\b\D{0,12}?" + _NUM, c)
        if m:
            d, n = m.group(2), int(float(m.group(3).replace(",", ".")))
            fld, sign = (("offset_x", 1) if d in ("destra", "right") else ("offset_x", -1) if d in ("sinistra", "left")
                         else ("offset_y", -1) if d in ("su", "up", "alto") else ("offset_y", 1))
            done.append(ex.apply({"op": "set", "field": fld, "value": getattr(cur, fld) + sign * n}))
        mo = re.search(r"\boffset\s*([xy])\D{0,4}" + _NUM, c)
        if mo:
            done.append(ex.apply({"op": "set", "field": f"offset_{mo.group(1)}", "value": float(mo.group(2).replace(",", "."))}))
        if re.search(r"\b(centra\w*|center|reimposta l'offset|reset offset)\b", c):
            done.append(ex.apply({"op": "set", "field": "offset_x", "value": 0}))
            done.append(ex.apply({"op": "set", "field": "offset_y", "value": 0}))
        return self._toggles(c, outline, circle, dot, done, prev or {})

    def _scale(self, factor: float, done: list[str]) -> None:
        cur = self.app.store.current()
        for f in ("arm_length", "arm_gap", "dot_size", "circle_radius"):
            old = getattr(cur, f)
            new = max(1, round(old * factor))
            if factor > 1 and new == old:
                new = old + 1
            done.append(self.ex.apply({"op": "set", "field": f, "value": new}))
        done.append(_("(tutte le misure ×{factor})").format(factor=factor))

    def _toggles(self, c: str, outline: bool, circle: bool, dot: bool, done: list[str],
                 prev: dict[str, bool]) -> dict[str, bool]:
        off = bool(re.search(r"\b(togli|rimuov\w*|disattiv\w*|senza|elimin\w*|remove|disable|hide|off|nascond\w*|without|no)\b", c))
        if not off and prev.get("off") and not re.search(r"\b(aggiung\w*|metti|attiv\w*|add|enable|show|mostra|voglio)\b", c):
            off = True
        only = bool(re.search(r"\b(solo|only|just|soltanto)\b", c))
        lines = bool(re.search(r"\b(linee|linea|lines?|croce|cross|bracci\w*|arms?)\b", c))
        if not lines and prev.get("lines") and re.search(r"\b(alto|sopra|top|upper|basso|sotto|bottom|lower|sinistra|left|destra|right)\b", c):
            lines = True
        def put(field: str, value: bool) -> None:
            done.append(self.ex.apply({"op": "set", "field": field, "value": value}))
        if dot and not re.search(r"\b(colore|color)\b", c) and not re.search(r"\b(dimension|size|grandezza)\w*\D*\d", c):
            if re.search(r"\b(tond\w*|rotond\w*|round)\b", c):
                put("dot", True); put("dot_round", True)
            elif re.search(r"\b(quadrat\w*|square)\b", c):
                put("dot", True); put("dot_round", False)
            else:
                put("dot", not off)
            if only:
                put("arms", False); put("circle", False)
        if circle and not re.search(r"\bcolore|color\b", c) and not re.search(r"\b(raggio|radius|spessor\w*|thick\w*)\b", c):
            put("circle", not off)
            if only:
                put("arms", False); put("dot", False)
        if outline and not re.search(r"\b(spessor\w*|thick\w*)\b", c) and not _COLOR_RE.search(c):
            put("outline", not off)
        dirs = {"arm_top": r"\b(alto|sopra|top|upper|su)\b", "arm_bottom": r"\b(basso|sotto|bottom|lower|giu)\b",
                "arm_left": r"\b(sinistra|left|sx)\b", "arm_right": r"\b(destra|right|dx)\b"}
        hit_dir = False
        if lines and not re.search(r"\b(sposta\w*|muov\w*|move)\b", c):
            for fld, pat in dirs.items():
                if re.search(pat, c):
                    hit_dir = True
                    put(fld, not off)
            if not hit_dir and not re.search(r"\b(spessor\w*|thick\w*|lunghezz\w*|length|distanz\w*|gap)\b", c) and \
                    not re.search(r"\b(piu|bigger|larger|smaller|more|meno)\b", c):
                put("arms", not off)
                if only:
                    put("dot", False); put("circle", False)
        return {"off": off, "lines": lines}

    def _mode(self, t: str, done: list[str]) -> None:
        if re.search(r"\b(pixel art|pixelart)\b", t) and re.search(r"\b(passa|usa|metti|switch|use|voglio|want|disegn\w*|draw)\b", t):
            done.append(self.ex.apply({"op": "set", "field": "mode", "value": "pixels"}))
            done.append(_("Per disegnare vai nella scheda «Pixel art» (tasto sinistro disegna, destro cancella)."))
        elif re.search(r"\b(usa|metti|switch to|use)\b.*\b(forme|shapes)\b", t):
            done.append(self.ex.apply({"op": "set", "field": "mode", "value": "shapes"}))

    # ---- shortcuts ---------------------------------------------------------------
    def _shortcuts(self, t: str, done: list[str]) -> None:
        s = self.app.store
        pad_ctx = re.search(r"\b(controller|joypad|gamepad|joystick|pad|ps[45]|xbox|playstation|switch pro)\b", t)
        trig = re.search(r"\b(tasto|key|premi\w*|press|scorciatoia|shortcut|hotkey|assegna\w*|bind|pulsante|button|bottone)\b", t)
        if not trig and not pad_ctx:
            return
        target = find_profile(s.names(), t) or s.active
        if re.search(r"\b(rimuov\w*|togli|cancella|remove|clear|elimina|delete)\b", t) and trig:
            kind = "pad" if pad_ctx else "key"
            done.append(self.ex.apply({"op": "bind_pad" if kind == "pad" else "bind_key", "profile": target, "clear": True}))
            return
        if pad_ctx:
            btn = self._pad_tokens(t)
            if btn:
                done.append(self.ex.apply({"op": "bind_pad", "button": btn, "profile": target}))
            elif trig:
                done.append(_("Quale pulsante del controller? Per esempio: A, B, X, Y, LB, RB, LT, RT, Start o «LB + A»."))
            return
        m = re.search(r"\b(?:tasto|key|premi\w*|press|scorciatoia|shortcut|hotkey|assegna\w*|bind)\s+(?:(?:il|the|sul|on|tasto|key|numero|number|a|al|to)\s+)*"
                      r"((?:ctrl|alt|shift|super)\s*\+\s*[a-z0-9]+(?:\s*\+\s*[a-z0-9]+)*|f\d{1,2}|[a-z0-9])(?=\s|$|[.,;!?])", t)
        if m:
            combo = re.sub(r"\s+", "", m.group(1))
            done.append(self.ex.apply({"op": "bind_key", "key": combo, "profile": target}))
        elif trig and re.search(r"\b(tasto|key|scorciatoia|shortcut|hotkey)\b", t):
            done.append(_("Quale tasto? Per esempio: «premi 1 per questo mirino» o «assegna ctrl+L»."))

    @staticmethod
    def _pad_tokens(t: str) -> str:
        alias = {"l1": "lb", "r1": "rb", "l2": "lt", "r2": "rt", "l3": "ls", "r3": "rs",
                 "select": "back", "home": "guide", "share": "back", "options": "start"}
        found: list[str] = []
        for m in re.finditer(r"\b(lb|rb|lt|rt|l[123]|r[123]|start|back|select|guide|home|options|share)\b|"
                             r"\b(?:d-?pad|croce direzionale|frecc\w+)\s+(su|giu|sinistra|destra|up|down|left|right)\b|"
                             r"\b(?:pulsante|tasto|button|bottone|premi\w*|press)\s+(?:del\s+|of\s+the\s+|on\s+the\s+)?(?:controller\s+|pad\s+|gamepad\s+)?([abxy])\b|"
                             r"\bcon\s+([abxy])\b|\b([abxy])\s+(?:del|sul|on|of)\s+(?:the\s+)?(?:controller|pad|joypad|gamepad)\b|"
                             r"\b([abxy])\b(?=\s*\+\s*(?:[abxy]|lb|rb|lt|rt)\b)|(?<=\+)\s*([abxy])\b", t):
            if m.group(1):
                found.append(alias.get(m.group(1), m.group(1)))
            elif m.group(2):
                d = {"su": "up", "giu": "down", "sinistra": "left", "destra": "right"}.get(m.group(2), m.group(2))
                found.append(f"dpad_{d}")
            else:
                found.append(next(g for g in m.groups()[2:] if g).strip())
        found = list(dict.fromkeys(found))[:keys.MAX_PAD_COMBO]
        return "+".join(found)

    # ---- look & language -------------------------------------------------------------
    def _appearance(self, t: str, original: str, done: list[str]) -> None:
        ex = self.ex
        if re.search(r"\b(tema|theme|stile|look)\b", t):
            table = [(r"\b(ember|brace|predefinit\w*|default)\b", "ember"),
                     (r"\b(aurora|viola|purple)\b", "aurora"),
                     (r"\b(midnight|scur\w*|dark|notte|night|nero|black)\b", "midnight"),
                     (r"\b(light|chiar\w*|bianc\w*|white)\b", "light"),
                     (r"\b(bubblegum|ros[ae]|pink|carin\w*|cute)\b", "bubblegum"),
                     (r"\b(forest|forest\w*|verde|green|foresta)\b", "forest"),
                     (r"\b(arancion\w*|orange)\b", "ember"),
                     (r"\b(system|sistema|nativ\w*|classic\w*)\b", "system")]
            for pat, name in table:
                if re.search(pat, t):
                    done.append(ex.apply({"op": "theme", "value": name}))
                    break
        m = re.search(r"\b(accento|accent)\b\D{0,15}?(?:" + _COLOR_RE.pattern + r")", t)
        if m:
            hexv = COLORS.get(m.group(2) or "", m.group(3))
            done.append(ex.apply({"op": "accent", "value": hexv}))
        m = re.search(r"\b(?:font|carattere|caratteri|typeface)\s+(?:a\s+|in\s+|to\s+|chiamato\s+)?([a-z][a-z0-9 ]{2,30})", norm(original))
        if m and not re.search(r"\b(dimension\w*|size|grande|piccol\w*)\b", m.group(1)):
            name = re.sub(r"\s+(?:e|and|con|with)\b.*$", "", m.group(1)).strip()
            msize = re.search(r"\s+(\d{1,2})$", name)
            if msize:
                name = name[:msize.start()].strip()
                done.append(ex.apply({"op": "font_size", "value": int(msize.group(1))}))
            fam = match_font(self.app.available_fonts(), name)
            if fam:
                done.append(ex.apply({"op": "font", "value": fam}))
            elif name and name not in ("default", "predefinito", "normale"):
                done.append(_("Non trovo il carattere «{name}» tra quelli installati.").format(name=name))
            else:
                done.append(ex.apply({"op": "font", "value": ""}))
        m = re.search(r"\b(?:testo|text|font|carattere)\b\D{0,14}?\b(\d{1,2})\s*(?:pt|punti|points)?\b", t)
        if m and not re.search(r"\b(font|carattere)\s+[a-z]{3,}", t) or (m and re.search(r"\b(dimension\w*|size)\b", t)):
            done.append(ex.apply({"op": "font_size", "value": int(m.group(1))}))
        m = re.search(r"\b(angoli|corners?|arrotond\w*|round\w*)\b\D{0,14}?(\d{1,2})\b", t)
        if m and re.search(r"\b(angoli|corners?|arrotond\w*)\b", t):
            done.append(ex.apply({"op": "radius", "value": int(m.group(2))}))
        if re.search(r"\b(lingua|language|parla|speak)\b", t) or re.search(r"\bin (inglese|english|italiano|italian)\b", t):
            if re.search(r"\b(inglese|english)\b", t):
                done.append(ex.apply({"op": "language", "value": "en"}))
            elif re.search(r"\b(italiano|italian)\b", t):
                done.append(ex.apply({"op": "language", "value": "it"}))

    # ---- help ------------------------------------------------------------------------
    def _help(self, t: str) -> str:
        topics = [
            (r"\b(condivid\w*|share|codice|code|esporta\w*|export|importa\w*|import)\b",
             _("Condividere: nella libreria o nel Designer premi «Condividi…» per copiare il codice del mirino (inizia con KURSOR-) o esportarlo in PNG. Chi lo riceve usa «Importa codice…». Da terminale: kursor share e kursor import CODICE.")),
            (r"\b(mira|miri|mirare|aim|ads|tasto destro|right click|zoom)\b",
             _("Mira: pagina «Scorciatoie» → «Mira». Mentre tieni premuto il tasto destro del mouse (o un pulsante del controller, es. LT) Kursor può nascondere il mirino o mostrarne un altro, utile con i mirini dei fucili di precisione.")),
            (r"\b(controller|joypad|gamepad|joystick|xbox|playstation|ps5|ps4)\b",
             _("Controller: pagina «Scorciatoie» (barra a sinistra), colonna «Controller»: premi «Registra» e poi i pulsanti (anche combinazioni come LB + A). Su Linux serve python-evdev e far parte del gruppo «input»; su Windows/macOS serve pygame. Oppure scrivimi: «con il controller premi LB per questo mirino».")),
            (r"\b(tasto|tasti|key|keys|scorciatoi\w*|shortcut|hotkey|premi|press)\b",
             _("Scorciatoie: nella pagina «Scorciatoie» (barra a sinistra) ogni mirino ha il suo tasto (es. 1 o L): premi «Registra» e poi il tasto. Lì trovi anche quelle globali (mostra/nascondi, successivo…) e «Mira». Oppure scrivimi «premi 1 per questo mirino».")),
            (r"\b(pixel|disegn\w*|draw|paint)\b",
             _("Pixel art: scheda «Pixel art». Tasto sinistro disegna, destro cancella, gli specchi aiutano a farlo simmetrico. «Importa dalla tab Forme» parte dal mirino attuale.")),
            (r"\b(immagine|image|png|logo)\b",
             _("Immagine: scheda «Immagine», scegli un PNG (meglio con sfondo trasparente). Scale intere (1, 2, 3…) tengono i pixel nitidi.")),
            (r"\b(tema|theme|font|carattere|colori dell'app|aspetto|look)\b",
             _("Aspetto: «Impostazioni» → «Aspetto» → temi (Ember, Aurora, Midnight, Light, Bubblegum, Forest), colore accento, carattere e dimensione. Puoi anche scrivermi «tema rosa» o «font Fira Sans».")),
            (r"\b(hyprland|sway|wayland|bind|autostart|exec)\b",
             _("Su Hyprland/Wayland puoi usare le scorciatoie di Kursor (leggono /dev/input, gruppo «input») oppure i bind del compositor: guarda hyprland-example.lua nel pacchetto.")),
            (r"\b(windows|macos|mac|tray|barra)\b",
             _("Su Windows e macOS Kursor resta nella tray/barra dei menu. I giochi devono essere in finestra senza bordi.")),
            (r"\b(chi sei|who are you|come ti chiami|your name|cosa sei)\b",
             _("Sono l'assistente di Kursor: ti aiuto a creare e modificare mirini, assegnare tasti e cambiare l'aspetto dell'app. In modalità «Claude» (Impostazioni → Assistente) capisco anche richieste più libere.")),
        ]
        for pat, answer in topics:
            if re.search(pat, t):
                return answer
        if re.search(r"\b(ciao|hello|hi|hey|salve|buongiorno|help|aiuto|cosa puoi|what can you|come funziona|how do)\b", t):
            return _("Ciao! Posso modificare il mirino attuale («fai il mirino rosso e più grande», «togli la linea in alto», «opacità 70%»), creare profili («crea un mirino chiamato Sniper»), assegnare tasti («premi 1 per questo mirino», «con il controller premi LB»), cambiare tema e font («tema rosa», «font Fira Sans») e la lingua. Chiedimi pure come si fa qualcosa!")
        return _("Non ho capito, ma posso provare con altre parole. Esempi: «fai il mirino ciano», «spessore 3», «aggiungi un punto tondo», «premi L per questo mirino», «tema scuro». Scrivi «aiuto» per l'elenco completo.")

    # kept for API symmetry with ClaudeEngine
    def state(self) -> dict:
        return {}


def split_reply(reply: Reply) -> tuple[str, list[str]]:
    """(sentence, actions) for the chat: the bullet list built into `text` is
    shown as separate ✓ lines instead."""
    head = reply.text.split("\n• ", 1)[0].strip()
    return head, list(reply.actions)


def greeting() -> str:
    return _("Ciao, sono Kursor! Scrivimi cosa vuoi e lo faccio: cambiare il mirino, assegnare un tasto o un pulsante del controller, scegliere tema e font. Prova uno dei suggerimenti qui sotto.")


def suggestions() -> list[str]:
    return [_("Fai il mirino ciano e più grande"), _("Premi 1 per questo mirino"),
            _("Con il controller premi LB per questo mirino"), _("Tema rosa"),
            _("Crea un mirino chiamato Sniper"), _("Aiuto")]


# =============================================================================
# Claude engine (optional, online)
# =============================================================================
SYSTEM = """You are Kursor's assistant inside a crosshair-overlay app. Be brief and friendly and \
answer in the user's language. You can change the app by ending your reply with ONE fenced ```json block \
containing {"actions": [...]}. Allowed actions (nothing else will run):
{"op":"set","field":F,"value":V}   F in: %(fields)s
{"op":"new_profile","name":"..","copy":false}  {"op":"duplicate"}  {"op":"rename","name":".."}
{"op":"switch","name":".."}  {"op":"next"}  {"op":"prev"}  {"op":"visible","value":true}
{"op":"bind_key","key":"ctrl+l","profile":".."}  (keys: a-z 0-9 f1-f24, optional ctrl/alt/shift/super)
{"op":"bind_pad","button":"lb+a","profile":".."}  (buttons: %(pads)s; max 3 combined)
{"op":"theme","value":"%(themes)s"}  {"op":"accent","value":"#rrggbb"}  {"op":"font","value":".."}
{"op":"font_size","value":8-20}  {"op":"radius","value":0-20}  {"op":"language","value":"it|en"}
Colours are "#rrggbb". Limits: %(limits)s. Modes: %(modes)s. You cannot delete things; if asked, \
point to the Delete button. Only include the json block when you actually change something."""


def build_system() -> str:
    return SYSTEM % {
        "fields": ", ".join(SETTABLE), "pads": ", ".join(keys.PAD_BUTTONS),
        "themes": "|".join(THEMES), "modes": ", ".join(MODES),
        "limits": ", ".join(f"{k} {int(v[0]) if float(v[0]).is_integer() else v[0]}..{int(v[1])}" for k, v in LIMITS.items()),
    }


def state_summary(app) -> str:
    s = app.store
    ch = {k: v for k, v in s.current().to_dict().items() if k not in ("pixels", "image_path")}
    return json.dumps({"profiles": s.names(), "active": s.active, "current_crosshair": ch,
                       "theme": s.ui["theme"], "language": s.language}, ensure_ascii=False)


_JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def parse_model_reply(text: str) -> tuple[str, list[dict]]:
    """(text without the json block, validated list of action dicts)."""
    actions: list[dict] = []
    m = _JSON_BLOCK.search(text)
    if m:
        try:
            data = json.loads(m.group(1))
            raw = data.get("actions", []) if isinstance(data, dict) else []
            actions = [a for a in raw if isinstance(a, dict) and isinstance(a.get("op"), str)][:12]
        except ValueError:
            actions = []
        text = (text[:m.start()] + text[m.end():]).strip()
    return text.strip(), actions


def http_post(url: str, headers: dict[str, str], body: dict, timeout: float = 40) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https URL
        return json.loads(resp.read().decode())


API_URL = "https://api.anthropic.com/v1/messages"


class ClaudeEngine:
    def __init__(self, app, post_json: Callable = http_post) -> None:
        self.app = app
        self.ex = Executor(app)
        self.post_json = post_json
        self.history: list[dict] = []

    def key(self) -> str:
        return self.app.store.ai.get("api_key") or os.environ.get("ANTHROPIC_API_KEY", "")

    def ask(self, text: str) -> str:
        """Blocking network call: run it off the UI thread."""
        messages = self.history[-8:] + [{"role": "user", "content": text}]
        body = {"model": self.app.store.ai["model"], "max_tokens": 700,
                "system": build_system() + "\nCurrent state: " + state_summary(self.app),
                "messages": messages}
        headers = {"x-api-key": self.key(), "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        data = self.post_json(API_URL, headers, body)
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")

    def finish(self, user_text: str, model_text: str) -> Reply:
        """UI thread: validate/apply the actions and build the reply."""
        text, actions = parse_model_reply(model_text)
        self.history += [{"role": "user", "content": user_text}, {"role": "assistant", "content": model_text}]
        done = [d for d in (self.ex.apply(a) for a in actions) if d]
        shown = text or _("Fatto!")
        if done:
            shown += "\n" + "\n".join("• " + d for d in done)
        return Reply(shown, done)


# =============================================================================
# Facade used by the chat windows
# =============================================================================
class Assistant:
    """`post(fn)` runs fn on the UI thread."""

    def __init__(self, app, post: Callable[[Callable], None], post_json: Callable = http_post) -> None:
        self.app = app
        self.post = post
        self.local = LocalEngine(app)
        self.claude = ClaudeEngine(app, post_json)

    def mode(self) -> str:
        ai = self.app.store.ai
        return "claude" if ai["mode"] == "claude" and self.claude.key() else "local"

    def send(self, text: str, deliver: Callable[[Reply], None]) -> None:
        """Answer `text`; `deliver(Reply)` is called on the UI thread."""
        if self.mode() == "local":
            deliver(self.local.reply(text))
            return

        def work() -> None:
            try:
                model_text = self.claude.ask(text)
                err = None
            except urllib.error.HTTPError as exc:
                model_text, err = "", (_("Errore dell'API ({code}): controlla la chiave e il modello.").format(code=exc.code))
            except Exception as exc:  # offline, timeout, bad JSON…
                model_text, err = "", _("Non riesco a contattare Claude ({err}).").format(err=exc.__class__.__name__)

            def back() -> None:
                if err:  # fall back to the offline rules so the user still gets help
                    local = self.local.reply(text)
                    deliver(Reply(err + "\n" + local.text, local.actions))
                else:
                    deliver(self.claude.finish(text, model_text))

            self.post(back)

        threading.Thread(target=work, name="kursor-ai", daemon=True).start()
