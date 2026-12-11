"""Share codes: a crosshair as one line of text ("KURSOR-…") that anyone can
paste into Kursor. Only the design travels: shortcuts, position, monitor,
favourite flag and file paths stay on your computer."""

from __future__ import annotations

import base64
import binascii
import json
import unicodedata
import zlib

from .config import Crosshair
from .i18n import _

PREFIX = "KURSOR-"
LOCAL_FIELDS = frozenset({"hotkey", "pad_button", "favorite", "monitor", "image_path",
                          "offset_x", "offset_y"})
MAX_CODE = 20000      # characters after the prefix
MAX_JSON = 200_000    # bytes once decompressed (a 65x65 pixel canvas fits easily)
MAX_NAME = 60


class ShareError(ValueError):
    """The crosshair cannot be turned into a code, or the code is not valid."""


def encode(name: str, ch: Crosshair) -> str:
    if ch.mode == "image":
        raise ShareError(_("Un mirino fatto con un'immagine non si può condividere con un codice: "
                           "trasformalo prima in pixel art (tab Pixel art → «Importa dalla tab Immagine»)."))
    default = Crosshair().to_dict()
    data = {k: v for k, v in ch.to_dict().items() if k not in LOCAL_FIELDS and v != default[k]}
    if ch.mode != "pixels":
        data.pop("pixels", None)
    payload = json.dumps({"v": 1, "n": clean_name(name), "c": data},
                         separators=(",", ":"), ensure_ascii=False).encode()
    body = base64.urlsafe_b64encode(zlib.compress(payload, 9)).decode().rstrip("=")
    return PREFIX + body


def clean_name(name: object) -> str:
    if not isinstance(name, str):
        return ""
    text = "".join(c for c in name if unicodedata.category(c)[0] != "C")
    return " ".join(text.split())[:MAX_NAME]


def decode(code: str) -> tuple[str, Crosshair]:
    """(name, crosshair) from a share code. Raises ShareError if invalid."""
    text = "".join(str(code).split())
    if not text[:len(PREFIX)].upper() == PREFIX:
        raise ShareError(_("Questo non è un codice Kursor (deve iniziare con {prefix})."
                           ).format(prefix=PREFIX))
    body = text[len(PREFIX):]
    if not body or len(body) > MAX_CODE:
        raise ShareError(_("Codice non valido o incompleto."))
    try:
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        inflater = zlib.decompressobj()
        payload = inflater.decompress(raw, MAX_JSON)
        if inflater.unconsumed_tail:
            raise ValueError("too large")
        data = json.loads(payload.decode("utf-8"))
    except (ValueError, binascii.Error, zlib.error, UnicodeDecodeError):
        raise ShareError(_("Codice non valido o incompleto.")) from None
    if not isinstance(data, dict) or not isinstance(data.get("c"), dict):
        raise ShareError(_("Codice non valido o incompleto."))
    fields = {k: v for k, v in data["c"].items() if k not in LOCAL_FIELDS and k != "use_image"}
    if fields.get("mode") == "image":
        fields["mode"] = "shapes"
    return clean_name(data.get("n")) or _("Mirino importato"), Crosshair.from_dict(fields)
