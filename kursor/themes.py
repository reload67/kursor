"""Colour themes and fonts for the app windows. Toolkit-neutral palettes; the
GTK backend turns them into CSS and the Qt backend into a Qt style sheet."""

from __future__ import annotations

import colorsys
from typing import Any

# name -> palette. g1/g2: the two ends of the accent gradient.
PALETTES: dict[str, dict[str, str]] = {
    "ember": dict(dark="1", bg="#121214", panel="#18181b", card="#222226", input="#1a1a1d",
                  text="#ececef", muted="#9b9ba3", border="#2d2d32", g1="#ff8a1f", g2="#ff5a1f",
                  on_accent="#1b0f03"),
    "aurora": dict(dark="1", bg="#0e1420", panel="#161e30", card="#1d2740", input="#101727",
                   text="#e9eefc", muted="#8b98b8", border="#2a3552", g1="#7fe3d6", g2="#b18cf0",
                   on_accent="#0b1020"),
    "midnight": dict(dark="1", bg="#121214", panel="#1b1b20", card="#26262d", input="#151518",
                     text="#ececf1", muted="#9a9aa8", border="#35353f", g1="#5b9dff", g2="#8e7bff",
                     on_accent="#ffffff"),
    "light": dict(dark="", bg="#f4f5fa", panel="#ffffff", card="#eceef7", input="#ffffff",
                  text="#1d2233", muted="#6b7390", border="#d3d8e8", g1="#6b7bff", g2="#a56bff",
                  on_accent="#ffffff"),
    "bubblegum": dict(dark="", bg="#fff1f7", panel="#ffffff", card="#ffe1ee", input="#ffffff",
                      text="#4a2540", muted="#9a6a8a", border="#f5c4da", g1="#ff8fc7", g2="#b48cff",
                      on_accent="#ffffff"),
    "forest": dict(dark="1", bg="#0d1713", panel="#13211b", card="#1a2d25", input="#0f1b16",
                   text="#e3f4ea", muted="#86a898", border="#254036", g1="#5be39a", g2="#9be15d",
                   on_accent="#07130d"),
}
THEME_LABELS = {"ember": "Ember", "aurora": "Aurora", "midnight": "Midnight", "light": "Light",
                "bubblegum": "Bubblegum", "forest": "Forest", "system": "Sistema (tema nativo)"}


def _hex_to_rgb(c: str) -> tuple[float, float, float]:
    return int(c[1:3], 16) / 255, int(c[3:5], 16) / 255, int(c[5:7], 16) / 255


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    return "#%02x%02x%02x" % tuple(round(max(0, min(1, v)) * 255) for v in (r, g, b))


def accent_pair(base: str) -> tuple[str, str]:
    """Gradient ends derived from one accent colour (hue shifted for the 2nd)."""
    h, l, s = colorsys.rgb_to_hls(*_hex_to_rgb(base))
    other = colorsys.hls_to_rgb((h + 0.12) % 1.0, min(0.75, l + 0.05), s)
    return base, _rgb_to_hex(*other)


def readable_on(color: str) -> str:
    r, g, b = _hex_to_rgb(color)
    return "#0b1020" if 0.299 * r + 0.587 * g + 0.114 * b > 0.6 else "#ffffff"


def palette(ui: dict[str, Any]) -> dict[str, str] | None:
    """Resolved palette for the stored UI settings; None for the system theme."""
    if ui.get("theme") not in PALETTES:
        return None
    pal = dict(PALETTES[ui["theme"]])
    if ui.get("accent"):
        pal["g1"], pal["g2"] = accent_pair(ui["accent"])
        pal["on_accent"] = readable_on(pal["g1"])
    pal["radius"] = str(int(ui.get("radius", 10)))
    return pal


def _quoted(font: str) -> str:
    return '"%s"' % font.replace('"', "").replace("\\", "")


# =============================================================================
# GTK 3 CSS. Rules are scoped to ".kursor" (our windows) so the transparent
# crosshair overlay is never touched; popup menus are styled globally.
# =============================================================================
def gtk_css(ui: dict[str, Any]) -> str:
    pal = palette(ui)
    out: list[str] = []
    font = ui.get("font", "")
    size = int(ui.get("font_size", 10))
    if font or size != 10:
        fam = f"font-family: {_quoted(font)};" if font else ""
        out.append(f".kursor, .kursor * {{ {fam} font-size: {size}pt; }}")
        out.append(f"menu, menuitem, tooltip, popover {{ {fam} font-size: {size}pt; }}")
    # layout rules that also apply to the native ("system") theme
    out.append(f"""
.kursor .title-big {{ font-size: 150%; font-weight: 800; }}
.kursor .page-title {{ font-size: 140%; font-weight: 800; }}
.kursor .section-title {{ font-weight: 700; font-size: 85%; }}
.kursor .setting-name {{ font-weight: 600; }}
.kursor .kbd {{ font-size: 85%; padding: 1px 6px; border-radius: 5px;
    border: 1px solid rgba(128, 128, 128, 0.45); }}
.kursor button.nav {{ padding: 8px 12px; }}
.kursor button.nav label {{ font-weight: 600; }}
.kursor button.star {{ padding: 0 4px; min-height: 0; min-width: 0; }}
.kursor .cards flowboxchild {{ padding: 6px; border-radius: {int(ui.get("radius", 10)) + 2}px; }}
""")
    if pal is None:
        return "\n".join(out)
    r = int(pal["radius"])
    g = f"linear-gradient(135deg, {pal['g1']}, {pal['g2']})"
    out.append(f"""
.kursor {{ background-color: {pal['bg']}; color: {pal['text']}; }}
.kursor label {{ color: {pal['text']}; }}
.kursor .dim-label, .kursor frame > label {{ color: {pal['muted']}; }}
.kursor frame > border {{ border: 1px solid {pal['border']}; border-radius: {r}px;
    background-color: {pal['panel']}; }}
.kursor scrolledwindow, .kursor viewport, .kursor box {{ background-color: transparent; }}
.kursor button {{ background-image: none; background-color: {pal['card']}; color: {pal['text']};
    border: 1px solid {pal['border']}; border-radius: {r}px; padding: 5px 12px; box-shadow: none;
    text-shadow: none; }}
.kursor button:hover {{ border-color: {pal['g1']}; }}
.kursor button:active, .kursor button:checked {{ background-image: {g}; color: {pal['on_accent']};
    border-color: transparent; }}
.kursor button:disabled {{ opacity: 0.5; }}
.kursor button label {{ color: inherit; }}
.kursor entry, .kursor spinbutton, .kursor textview, .kursor textview text {{
    background-color: {pal['input']}; color: {pal['text']}; border-radius: {r}px;
    border: 1px solid {pal['border']}; box-shadow: none; }}
.kursor spinbutton button {{ border-radius: 0; border-width: 0 0 0 1px; padding: 2px 6px; }}
.kursor entry:focus, .kursor spinbutton:focus {{ border-color: {pal['g1']}; }}
.kursor combobox button.combo {{ padding: 4px 10px; }}
.kursor notebook > header {{ background-color: {pal['panel']}; border-color: {pal['border']}; }}
.kursor notebook > header > tabs > tab {{ color: {pal['muted']}; padding: 6px 16px;
    border-radius: {r}px {r}px 0 0; background-color: transparent; }}
.kursor notebook > header > tabs > tab:checked {{ color: {pal['text']}; background-image: none;
    box-shadow: inset 0 -3px {pal['g1']}; }}
.kursor notebook > stack {{ background-color: {pal['panel']}; }}
.kursor scale trough {{ background-color: {pal['card']}; border-radius: 99px; min-height: 6px; }}
.kursor scale highlight {{ background-image: {g}; border-radius: 99px; }}
.kursor scale slider {{ background-color: {pal['text']}; border: 2px solid {pal['g1']};
    border-radius: 99px; min-width: 16px; min-height: 16px; }}
.kursor switch {{ background-color: {pal['card']}; border: 1px solid {pal['border']};
    border-radius: 99px; color: {pal['text']}; }}
.kursor switch:checked {{ background-image: {g}; border-color: transparent; }}
.kursor switch slider {{ background-color: {pal['text']}; border-radius: 99px; }}
.kursor check {{ background-color: {pal['input']}; border: 1px solid {pal['border']};
    border-radius: {max(2, r // 3)}px; color: {pal['on_accent']}; }}
.kursor check:checked {{ background-image: {g}; border-color: transparent; }}
.kursor flowboxchild {{ border-radius: {r}px; padding: 3px; }}
.kursor flowboxchild:hover {{ background-color: {pal['card']}; }}
.kursor flowboxchild:selected {{ background-image: {g}; color: {pal['on_accent']}; }}
.kursor flowboxchild:selected label {{ color: {pal['on_accent']}; }}
.kursor scrollbar slider {{ background-color: {pal['border']}; border-radius: 99px; min-width: 8px;
    min-height: 8px; }}
.kursor scrollbar {{ background-color: transparent; border: none; }}
.kursor paned > separator {{ background-color: {pal['border']}; min-width: 1px; }}
.kursor .bubble-user {{ background-image: {g}; color: {pal['on_accent']}; border-radius: {r + 6}px;
    padding: 8px 12px; }}
.kursor .bubble-user label {{ color: {pal['on_accent']}; }}
.kursor .bubble-bot {{ background-color: {pal['card']}; border: 1px solid {pal['border']};
    border-radius: {r + 6}px; padding: 8px 12px; }}
.kursor .chip {{ border-radius: 99px; padding: 3px 12px; background-color: {pal['card']}; }}
.kursor .note {{ color: {pal['muted']}; font-size: 90%; }}
.kursor .topbar {{ background-color: {pal['panel']}; border-bottom: 1px solid {pal['border']}; }}
.kursor .sidebar {{ background-color: {pal['panel']}; border-right: 1px solid {pal['border']}; }}
.kursor .inspector {{ background-color: {pal['panel']}; border-left: 1px solid {pal['border']}; }}
.kursor .subnav {{ border-right: 1px solid {pal['border']}; }}
.kursor .toolbar {{ border-bottom: 1px solid {pal['border']}; }}
.kursor button.nav {{ background-color: transparent; background-image: none; border: none;
    border-radius: {r}px; box-shadow: none; color: {pal['muted']}; }}
.kursor button.nav label {{ color: {pal['muted']}; }}
.kursor button.nav:hover {{ background-color: {pal['card']}; }}
.kursor button.nav:checked {{ background-image: none; background-color: {pal['card']};
    box-shadow: inset 3px 0 {pal['g1']}; color: {pal['g1']}; }}
.kursor .subnav button.nav:checked {{ box-shadow: inset 0 0 0 1px {pal['g1']}; }}
.kursor button.nav:checked label {{ color: {pal['text']}; }}
.kursor .section-title {{ color: {pal['muted']}; }}
.kursor .setting-card {{ background-color: {pal['panel']}; border: 1px solid {pal['border']};
    border-radius: {r}px; }}
.kursor .setting-card separator {{ background-color: {pal['border']}; min-height: 1px; }}
.kursor .cards flowboxchild {{ background-color: {pal['card']}; border: 1px solid {pal['border']}; }}
.kursor .cards flowboxchild:hover {{ background-color: {pal['card']}; border-color: {pal['muted']}; }}
.kursor .cards flowboxchild:selected {{ background-image: none; background-color: {pal['card']};
    border: 2px solid {pal['g1']}; }}
.kursor .cards flowboxchild:selected label {{ color: {pal['text']}; }}
.kursor .name-pill {{ background-color: {pal['input']}; border-radius: {r}px; padding: 3px 10px; }}
.kursor .kbd {{ background-color: {pal['input']}; border-color: {pal['border']}; color: {pal['muted']}; }}
.kursor button.star {{ background-color: transparent; background-image: none; border: none;
    box-shadow: none; }}
.kursor button.star label {{ color: {pal['muted']}; }}
.kursor button.star.on label {{ color: {pal['g1']}; }}
.kursor button.accent {{ background-image: {g}; border-color: transparent; }}
.kursor button.accent label {{ color: {pal['on_accent']}; }}
menu, .popup, popover, popover.background {{ background-color: {pal['panel']};
    color: {pal['text']}; border: 1px solid {pal['border']}; border-radius: {r}px; }}
menuitem:hover, modelbutton:hover {{ background-color: {pal['card']}; }}
menuitem label, modelbutton label {{ color: {pal['text']}; }}
tooltip, tooltip.background {{ background-color: {pal['card']}; color: {pal['text']};
    border-radius: {r}px; }}
tooltip label {{ color: {pal['text']}; }}
""")
    return "\n".join(out)


# =============================================================================
# Qt style sheet (applied to our windows only)
# =============================================================================
def qt_qss(ui: dict[str, Any]) -> str:
    pal = palette(ui)
    font = ui.get("font", "")
    size = int(ui.get("font_size", 10))
    fam = f"font-family: {_quoted(font)};" if font else ""
    base = f"* {{ {fam} font-size: {size}pt; }}" if (font or size != 10) else ""
    base += """
QLabel#pageTitle { font-size: 16pt; font-weight: 800; }
QLabel#titleBig { font-size: 15pt; font-weight: 800; }
QLabel#sectionTitle { font-weight: bold; }
QLabel#settingName { font-weight: 600; }
QToolButton#star { font-size: 13pt; }
"""
    if pal is None:
        return base
    r = int(pal["radius"])
    g = (f"qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {pal['g1']},stop:1 {pal['g2']})")
    return base + f"""
QMainWindow, QDialog, QWidget#kursorRoot {{ background: {pal['bg']}; }}
QWidget {{ color: {pal['text']}; }}
QWidget#kursorRoot, QSplitter, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{
    background: transparent; }}
QLabel {{ background: transparent; }}
QGroupBox {{ background: {pal['panel']}; border: 1px solid {pal['border']};
    border-radius: {r}px; margin-top: 14px; padding: 12px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px;
    color: {pal['muted']}; background: transparent; }}
QPushButton {{ background: {pal['card']}; color: {pal['text']}; border: 1px solid {pal['border']};
    border-radius: {r}px; padding: 6px 14px; }}
QPushButton:hover {{ border-color: {pal['g1']}; }}
QPushButton:pressed, QPushButton:checked {{ background: {g}; color: {pal['on_accent']};
    border-color: transparent; }}
QPushButton:disabled {{ color: {pal['muted']}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit, QPlainTextEdit, QTextBrowser {{
    background: {pal['input']}; color: {pal['text']}; border: 1px solid {pal['border']};
    border-radius: {r}px; padding: 4px 8px; selection-background-color: {pal['g2']};
    selection-color: {pal['on_accent']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {pal['g1']}; }}
QComboBox QAbstractItemView, QMenu {{ background: {pal['panel']}; color: {pal['text']};
    border: 1px solid {pal['border']}; selection-background-color: {pal['g2']};
    selection-color: {pal['on_accent']}; }}
QMenu::item {{ padding: 6px 18px; }}
QTabWidget::pane {{ border: 1px solid {pal['border']}; border-radius: {r}px;
    background: {pal['panel']}; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {pal['muted']}; padding: 7px 18px;
    border-top-left-radius: {r}px; border-top-right-radius: {r}px; }}
QTabBar::tab:selected {{ color: {pal['text']}; border-bottom: 3px solid {pal['g1']}; }}
QListWidget {{ background: {pal['panel']}; border: 1px solid {pal['border']};
    border-radius: {r}px; padding: 4px; outline: 0; }}
QListWidget::item {{ border-radius: {r}px; padding: 4px; color: {pal['text']}; }}
QListWidget::item:hover {{ background: {pal['card']}; }}
QListWidget::item:selected {{ background: {g}; color: {pal['on_accent']}; }}
QSlider::groove:horizontal {{ height: 6px; background: {pal['card']}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {g}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {pal['text']}; border: 2px solid {pal['g1']};
    width: 14px; margin: -6px 0; border-radius: 9px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: {max(2, r // 3)}px;
    border: 1px solid {pal['border']}; background: {pal['input']}; }}
QCheckBox::indicator:checked {{ background: {g}; border-color: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {pal['border']}; border-radius: 5px; min-height: 24px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {pal['border']}; border-radius: 5px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QToolTip {{ background: {pal['card']}; color: {pal['text']}; border: 1px solid {pal['border']}; }}
QFrame#bubbleBot {{ background: {pal['card']}; border: 1px solid {pal['border']};
    border-radius: {r + 6}px; }}
QFrame#bubbleUser {{ background: {g}; border-radius: {r + 6}px; }}
QFrame#bubbleBot QLabel, QFrame#bubbleUser QLabel {{ background: transparent; border: none; }}
QFrame#bubbleUser QLabel {{ color: {pal['on_accent']}; }}
QLabel#note {{ color: {pal['muted']}; }}
QPushButton#chip {{ border-radius: 12px; padding: 3px 12px; }}
QWidget#topbar {{ background: {pal['panel']}; border-bottom: 1px solid {pal['border']}; }}
QWidget#sidebar {{ background: {pal['panel']}; border-right: 1px solid {pal['border']}; }}
QWidget#inspector {{ background: {pal['panel']}; border-left: 1px solid {pal['border']}; }}
QWidget#subnav {{ border-right: 1px solid {pal['border']}; }}
QPushButton#nav, QPushButton#subnavButton {{ background: transparent; border: 1px solid transparent;
    text-align: left; padding: 9px 14px; color: {pal['muted']}; font-weight: 600; }}
QPushButton#nav:hover, QPushButton#subnavButton:hover {{ background: {pal['card']}; }}
QPushButton#nav:checked {{ background: {pal['card']}; color: {pal['text']};
    border-left: 3px solid {pal['g1']}; }}
QPushButton#subnavButton:checked {{ background: {pal['card']}; color: {pal['text']};
    border: 1px solid {pal['g1']}; }}
QLabel#sectionTitle {{ color: {pal['muted']}; font-weight: bold; }}
QFrame#settingCard {{ background: {pal['panel']}; border: 1px solid {pal['border']};
    border-radius: {r}px; }}
QFrame#card {{ background: {pal['card']}; border: 1px solid {pal['border']}; border-radius: {r + 2}px; }}
QFrame#card:hover {{ border-color: {pal['muted']}; }}
QFrame#card[active="true"] {{ border: 2px solid {pal['g1']}; }}
QLabel#namePill {{ background: {pal['input']}; border-radius: {r}px; padding: 3px 10px; }}
QLabel#kbd {{ background: {pal['input']}; border: 1px solid {pal['border']}; border-radius: 5px;
    padding: 1px 6px; color: {pal['muted']}; }}
QToolButton#star {{ background: transparent; border: none; color: {pal['muted']}; }}
QToolButton#star:checked {{ color: {pal['g1']}; }}
QPushButton#accent {{ background: {g}; color: {pal['on_accent']}; border-color: transparent; }}
"""
