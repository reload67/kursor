"""Tiny helper to read monitor info from Hyprland (hyprctl). Optional."""

from __future__ import annotations

import json
import shutil
import subprocess


def monitors() -> list[dict]:
    exe = shutil.which("hyprctl")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "-j", "monitors"], capture_output=True, text=True,
                             timeout=2, check=True).stdout
        data = json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    result = []
    for m in data if isinstance(data, list) else []:
        try:
            result.append({
                "name": str(m["name"]), "x": int(m["x"]), "y": int(m["y"]),
                "width": int(m["width"]), "height": int(m["height"]),
                "scale": float(m.get("scale", 1.0)), "focused": bool(m.get("focused", False)),
            })
        except (KeyError, TypeError, ValueError):
            continue
    return result
