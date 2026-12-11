"""Main window (Qt), laid out like the GTK one: a top bar (active crosshair and
the on/off switch), a sidebar with the pages Crosshairs / Designer / Shortcuts
/ Settings, and the page itself. Every change is applied live and auto-saved."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QSlider, QSpinBox, QStackedWidget, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from .. import keys
from ..config import LIMITS, MODES, Crosshair
from ..i18n import _
from .options import OptionPagesMixin
from .overlay import screen_label
from .pixeleditor import PixelEditor
from .render import draw_fitted, rasterize, save_png
from .shortcuts import ShortcutRow

ASSETS = Path(__file__).resolve().parent.parent / "assets"
CARD_W, CARD_H = 150, 96
PAGES = ("library", "designer", "shortcuts", "settings")


def _swatch(color: str) -> QIcon:
    pm = QPixmap(18, 18)
    pm.fill(QColor(color))
    return QIcon(pm)


def _named(widget: QWidget, name: str) -> QWidget:
    widget.setObjectName(name)
    widget.setAttribute(Qt.WA_StyledBackground, True)
    return widget


def wrapped(text: str, width: int = 490) -> QLabel:
    """A word-wrapped label tall enough for its text (Qt dialogs otherwise clip it)."""
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    rect = lbl.fontMetrics().boundingRect(0, 0, width, 10000, Qt.TextWordWrap, text)
    lbl.setMinimumHeight(rect.height() + 10)
    return lbl


def safe_filename(name: str) -> str:
    return re.sub(r"[^\w\- ]+", "", name).strip() or "kursor"


class ColorButton(QPushButton):
    """Button showing a colour swatch; click opens the colour dialog."""

    def __init__(self, on_pick) -> None:
        super().__init__()
        self.color = "#ffffff"
        self.on_pick = on_pick
        self.clicked.connect(self._choose)
        self.set_color(self.color)

    def set_color(self, color: str) -> None:
        self.color = color
        self.setIcon(_swatch(color))
        self.setText(color)

    def _choose(self) -> None:
        picked = QColorDialog.getColor(QColor(self.color), self.window(), _("Scegli un colore"))
        if picked.isValid():
            self.set_color(picked.name())
            self.on_pick(self.color)


class Canvas(QWidget):
    """The designer's big preview: dark canvas, faint grid, centre guides."""

    def __init__(self, get_ch) -> None:
        super().__init__()
        self.get_ch = get_ch
        self.setMinimumSize(280, 280)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def paintEvent(self, _e) -> None:  # noqa: N802 (Qt API)
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(19, 19, 22))
        p.setPen(QColor(255, 255, 255, 9))
        for x in range(w // 2 % 24, w, 24):
            p.drawLine(x, 0, x, h)
        for y in range(h // 2 % 24, h, 24):
            p.drawLine(0, y, w, y)
        p.setPen(QColor(255, 255, 255, 30))
        p.drawLine(w // 2, 0, w // 2, h)
        p.drawLine(0, h // 2, w, h // 2)
        zoom = draw_fitted(p, self.get_ch(), w, h, margin=60, max_zoom=10)
        label = f"zoom {zoom:g}x"
        fm = p.fontMetrics()
        p.fillRect(10, h - fm.height() - 18, fm.horizontalAdvance(label) + 12, fm.height() + 6,
                   QColor(0, 0, 0, 165))
        p.setPen(Qt.white)
        p.drawText(16, h - 18, label)
        p.end()


class MiniPreview(QWidget):
    def __init__(self, app) -> None:
        super().__init__()
        self.app = app
        self.setFixedSize(34, 34)

    def paintEvent(self, _e) -> None:  # noqa: N802 (Qt API)
        p = QPainter(self)
        p.fillRect(0, 0, self.width(), self.height(), QColor(20, 20, 23))
        ch, visible = self.app.shown()
        if visible:
            draw_fitted(p, ch, self.width(), self.height(), margin=6, max_zoom=2)
        p.end()


class Thumb(QWidget):
    def __init__(self, get_ch) -> None:
        super().__init__()
        self.get_ch = get_ch
        self.setFixedSize(CARD_W, CARD_H)

    def paintEvent(self, _e) -> None:  # noqa: N802 (Qt API)
        ch = self.get_ch()
        if ch is not None:
            p = QPainter(self)
            draw_fitted(p, ch, self.width(), self.height(), margin=16, max_zoom=4)
            p.end()


class Card(QFrame):
    """One crosshair in the library: star, shortcut badges, preview, name."""
    activated = Signal(str)
    opened = Signal(str)
    starred = Signal(str)

    def __init__(self, store, name: str) -> None:
        super().__init__()
        self.store, self.name = store, name
        self.setObjectName("card")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(name)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self.star = QToolButton()
        self.star.setObjectName("star")
        self.star.setCheckable(True)
        self.star.setToolTip(_("Preferito"))
        self.star.clicked.connect(lambda: self.starred.emit(self.name))
        top.addWidget(self.star)
        top.addStretch(1)
        self.badges = QHBoxLayout()
        self.badges.setSpacing(4)
        top.addLayout(self.badges)
        lay.addLayout(top)
        self.thumb = Thumb(lambda: self.store.profiles.get(self.name))
        lay.addWidget(self.thumb, 0, Qt.AlignHCenter)
        self.label = QLabel(name)
        self.label.setObjectName("namePill")
        self.label.setAlignment(Qt.AlignCenter)
        fm = self.label.fontMetrics()
        self.label.setText(fm.elidedText(name, Qt.ElideRight, CARD_W - 20))
        lay.addWidget(self.label, 0, Qt.AlignHCenter)

    def refresh(self, active: bool) -> None:
        ch = self.store.profiles.get(self.name)
        if ch is None:
            return
        self.star.setChecked(ch.favorite)
        self.star.setText("★" if ch.favorite else "☆")
        while self.badges.count():
            item = self.badges.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for combo, pretty in ((ch.hotkey, keys.pretty_combo), (ch.pad_button, keys.pretty_pad)):
            if combo:
                badge = QLabel(pretty(combo))
                badge.setObjectName("kbd")
                self.badges.addWidget(badge)
        if self.property("active") != active:
            self.setProperty("active", active)
            self.style().unpolish(self)
            self.style().polish(self)
        self.thumb.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802 (Qt API)
        if e.button() == Qt.LeftButton:
            self.activated.emit(self.name)

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802 (Qt API)
        if e.button() == Qt.LeftButton:
            self.opened.emit(self.name)


class CardGrid(QScrollArea):
    """Cards in as many columns as fit, re-flowed when the window resizes."""

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.inner = QWidget()
        self.grid = QGridLayout(self.inner)
        self.grid.setSpacing(12)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.setWidget(self.inner)
        self.cards: list[Card] = []
        self._cols = 0

    def set_cards(self, cards: list[Card]) -> None:
        for card in self.cards:
            card.setParent(None)
            card.deleteLater()
        self.cards = cards
        self._cols = 0
        self.relayout()

    def relayout(self, force: bool = False) -> None:
        cols = max(1, (self.viewport().width() + 12) // (CARD_W + 16 + 12))
        if cols == self._cols and not force:
            return
        self._cols = cols
        while self.grid.count():
            self.grid.takeAt(0)
        i = 0
        for card in self.cards:
            if card.isHidden() and card.property("filtered"):
                continue
            self.grid.addWidget(card, i // cols, i % cols)
            i += 1

    def resizeEvent(self, e) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(e)
        self.relayout()


class SettingsWindow(OptionPagesMixin):
    def __init__(self, app) -> None:
        self.app = app
        self._loading = True  # no widget signal may write while we build
        self._refreshers: list = []
        self.widgets: dict[str, QWidget] = {}  # field name -> its input widget
        self._cards: dict[str, Card] = {}
        self._fav_only = False

        win = self.win = QMainWindow()
        win.setWindowTitle("Kursor")
        win.setWindowIcon(QIcon(str(ASSETS / "kursor.png")))
        win.setStyleSheet(app._qss)
        win.resize(1120, 660)
        root = _named(QWidget(), "kursorRoot")
        rl = QVBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addWidget(self._build_topbar())
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self._build_sidebar())
        content = QVBoxLayout()
        self.stack = QStackedWidget()
        self._pages = {}
        for page, builder in (("library", self._build_library), ("designer", self._build_designer),
                              ("shortcuts", self._build_shortcuts_page),
                              ("settings", self._build_settings_page)):
            widget = builder()
            self._pages[page] = widget
            self.stack.addWidget(widget)
        content.addWidget(self.stack, 1)
        self.status = QLabel("")
        self.status.setObjectName("note")
        self.status.setWordWrap(True)
        self.status.setContentsMargins(16, 0, 16, 6)
        content.addWidget(self.status)
        body.addLayout(content, 1)
        rl.addLayout(body, 1)
        win.setCentralWidget(root)
        self.reload()
        self.show_page(getattr(app, "settings_page", "library"))

    # -- window ---------------------------------------------------------
    def present(self) -> None:
        self.win.show()
        self.win.raise_()
        self.win.activateWindow()

    @property
    def ch(self) -> Crosshair:
        return self.app.current()

    def _say(self, text: str) -> None:
        self.status.setText(text)

    def show_page(self, page: str) -> None:
        if page not in PAGES:
            page = "library"
        self.app.settings_page = page
        self.stack.setCurrentWidget(self._pages[page])
        self.widgets[f"nav_{page}"].setChecked(True)

    # =====================================================================
    # Top bar and sidebar
    # =====================================================================
    def _build_topbar(self) -> QWidget:
        bar = _named(QWidget(), "topbar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 8, 12, 8)
        logo = QLabel()
        logo.setPixmap(QPixmap(str(ASSETS / "kursor.png")).scaled(
            30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lay.addWidget(logo)
        title = QLabel("Kursor")
        title.setObjectName("titleBig")
        lay.addWidget(title)
        lay.addStretch(1)
        combo = QComboBox()
        combo.setToolTip(_("Mirino attivo"))
        combo.currentIndexChanged.connect(lambda _i: self._on_top_profile(combo.currentData()))
        self.widgets["top_profile"] = combo
        lay.addWidget(combo)
        self.mini_preview = MiniPreview(self.app)
        lay.addWidget(self.mini_preview)
        self.visible_box = QCheckBox(_("Mirino acceso"))
        self.visible_box.setToolTip(_("Mostra o nascondi il mirino sullo schermo"))
        self.visible_box.toggled.connect(self._on_visible_toggled)
        self.widgets["visible"] = self.visible_box
        lay.addWidget(self.visible_box)
        return bar

    def _build_sidebar(self) -> QWidget:
        side = _named(QWidget(), "sidebar")
        side.setFixedWidth(184)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(8, 10, 8, 10)
        lay.setSpacing(2)
        group = QButtonGroup(side)
        group.setExclusive(True)
        self._nav_group = group
        for page, label in (("library", _("Mirini")), ("designer", _("Designer")),
                            ("shortcuts", _("Scorciatoie")), ("settings", _("Impostazioni"))):
            btn = QPushButton(label)
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _c=False, p=page: self.show_page(p))
            group.addButton(btn)
            self.widgets[f"nav_{page}"] = btn
            lay.addWidget(btn)
        lay.addStretch(1)
        chat = QPushButton(QIcon(str(ASSETS / "assistant-64.png")), " " + _("Assistente"))
        chat.setObjectName("nav")
        chat.setIconSize(QSize(20, 20))
        chat.clicked.connect(lambda *_a: self.app.open_chat())
        self.widgets["chat"] = chat
        lay.addWidget(chat)
        quit_btn = QPushButton(_("Esci"))
        quit_btn.setObjectName("nav")
        quit_btn.setToolTip(_("Chiudi il programma (il mirino sparisce)"))
        quit_btn.clicked.connect(lambda *_: self.app.quit())
        self.widgets["quit"] = quit_btn
        lay.addWidget(quit_btn)
        return side

    def _on_top_profile(self, name) -> None:
        if not self._loading and name and name != self.app.store.active:
            self.app.switch_profile(name)

    # =====================================================================
    # Library page
    # =====================================================================
    def _build_library(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 16, 16, 8)
        lay.setSpacing(12)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        t = QLabel(_("I tuoi mirini"))
        t.setObjectName("pageTitle")
        titles.addWidget(t)
        self.count_label = QLabel()
        self.count_label.setObjectName("note")
        titles.addWidget(self.count_label)
        head.addLayout(titles, 1)
        for key, label, handler, accent in (
                ("import_code", _("Importa codice…"), self._on_import, False),
                ("share", _("Condividi…"), self._on_share, False),
                ("new", _("Nuovo…"), self._on_new, True)):
            b = QPushButton(("+ " if accent else "") + label)
            if accent:
                b.setObjectName("accent")
            b.clicked.connect(handler)
            self.widgets[key] = b
            head.addWidget(b)
        lay.addLayout(head)

        filters = QHBoxLayout()
        search = QLineEdit()
        search.setPlaceholderText(_("Cerca tra i tuoi mirini…"))
        search.setClearButtonEnabled(True)
        search.textChanged.connect(lambda _t: self._apply_filter())
        self.widgets["search"] = search
        filters.addWidget(search, 1)
        group = QButtonGroup(page)
        for key, label, fav in (("filter_all", _("Tutti"), False), ("filter_fav", _("★ Preferiti"), True)):
            b = QPushButton(label)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, f=fav: self._set_filter(f))
            group.addButton(b)
            self.widgets[key] = b
            filters.addWidget(b)
        self.widgets["filter_all"].setChecked(True)
        lay.addLayout(filters)

        self.grid = CardGrid()
        lay.addWidget(self.grid, 1)
        self.empty_label = QLabel(_("Nessun mirino trovato."))
        self.empty_label.setObjectName("note")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.hide()
        lay.addWidget(self.empty_label)

        actions = QHBoxLayout()
        for key, label, handler in (("dup", _("Duplica"), self._on_dup),
                                    ("rename", _("Rinomina…"), self._on_rename),
                                    ("delete", _("Elimina"), self._on_delete)):
            b = QPushButton(label)
            b.clicked.connect(handler)
            self.widgets[key] = b
            actions.addWidget(b)
        actions.addStretch(1)
        edit = QPushButton(_("Modifica nel Designer"))
        edit.setObjectName("accent")
        edit.clicked.connect(lambda *_a: self.show_page("designer"))
        self.widgets["edit"] = edit
        actions.addWidget(edit)
        lay.addLayout(actions)
        return page

    def _set_filter(self, fav: bool) -> None:
        self._fav_only = fav
        self.widgets["filter_fav" if fav else "filter_all"].setChecked(True)
        self._apply_filter()

    def _matches(self, name: str) -> bool:
        ch = self.app.store.profiles.get(name)
        if ch is None or (self._fav_only and not ch.favorite):
            return False
        query = self.widgets["search"].text().strip().lower()
        return not query or query in name.lower()

    def _apply_filter(self) -> None:
        shown = 0
        for name, card in self._cards.items():
            ok = self._matches(name)
            card.setProperty("filtered", not ok)
            card.setVisible(ok)
            shown += ok
        self.empty_label.setVisible(shown == 0)
        self.grid.relayout(force=True)

    def _rebuild_library(self) -> None:
        cards = []
        self._cards = {}
        for name in self.app.store.names():
            card = Card(self.app.store, name)
            card.activated.connect(self._on_card)
            card.opened.connect(self._on_card_open)
            card.starred.connect(self._on_star)
            self._cards[name] = card
            cards.append(card)
        self.grid.set_cards(cards)

    def _refresh_card(self, name: str) -> None:
        card = self._cards.get(name)
        if card is not None:
            card.refresh(name == self.app.store.active)

    def _on_card(self, name: str) -> None:
        if not self._loading:
            self.app.switch_profile(name)  # calls reload()

    def _on_card_open(self, name: str) -> None:
        self.app.switch_profile(name)
        self.show_page("designer")

    def _on_star(self, name: str) -> None:
        self.app.toggle_favorite(name)
        self._refresh_card(name)
        self._apply_filter()

    def _after_library_change(self) -> None:
        self.app.refresh()
        self.app.schedule_save()
        self.reload()

    # -- library actions --------------------------------------------------
    def _ask_new(self) -> tuple[str, str] | None:
        """Returns (name, kind) or None."""
        dlg = QDialog(self.win)
        dlg.setWindowTitle(_("Nuovo mirino"))
        dlg.setStyleSheet(self.app._qss)
        form = QFormLayout(dlg)
        name = QLineEdit(_("Il mio mirino"))
        kinds = QComboBox()
        for kid, label in (("shapes", _("Forme (croce, punto, cerchio)")),
                           ("pixels_from_shapes", _("Pixel art, partendo dal mirino attuale")),
                           ("pixels", _("Pixel art, tela vuota")),
                           ("image", _("Da un'immagine PNG…"))):
            kinds.addItem(label, kid)
        form.addRow(_("Nome"), name)
        form.addRow(_("Tipo"), kinds)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        if dlg.exec() != QDialog.Accepted:
            return None
        return name.text().strip() or _("Nuovo mirino"), kinds.currentData()

    def _choose_image(self) -> str | None:
        path, _flt = QFileDialog.getOpenFileName(self.win, _("Scegli un'immagine"), "",
                                                 _("Immagini") + " (*.png *.jpg *.jpeg *.webp)")
        return path or None

    def _on_new(self, *_a) -> None:
        asked = self._ask_new()
        if asked is None:
            return
        name, kind = asked
        if kind == "pixels_from_shapes":
            ch = self.ch.copy()
            ch.mode = "pixels"
            ch.pixel_size, ch.pixels = rasterize(self.ch, "shapes")
        elif kind == "pixels":
            ch = Crosshair(mode="pixels", color=self.ch.color)
        elif kind == "image":
            path = self._choose_image()
            if not path:
                return
            ch = Crosshair(mode="image", image_path=path)
        else:
            ch = Crosshair()
        ch.monitor = self.ch.monitor
        ch.offset_x, ch.offset_y = self.ch.offset_x, self.ch.offset_y
        ch.favorite = False
        final = self.app.store.add(name, ch)
        self._say(_("Creato «{name}».").format(name=final))
        self._after_library_change()
        self.show_page("designer")

    def _on_dup(self, *_a) -> None:
        final = self.app.store.add(_("{name} (copia)").format(name=self.app.store.active), self.ch)
        self._say(_("Creato «{name}».").format(name=final))
        self._after_library_change()

    def _on_rename(self, *_a) -> None:
        old = self.app.store.active
        name, ok = QInputDialog.getText(self.win, _("Rinomina mirino"), _("Nome"), text=old)
        name = name.strip()
        if not ok or not name:
            return
        final = self.app.store.rename(old, name)
        self._say(_("Rinominato in «{name}».").format(name=final))
        self._after_library_change()

    def _on_delete(self, *_a) -> None:
        name = self.app.store.active
        answer = QMessageBox.question(self.win, _("Elimina"), _("Eliminare «{name}»?").format(name=name))
        if answer == QMessageBox.Yes:
            self.app.store.delete(name)
            self._say(_("Eliminato «{name}».").format(name=name))
            self._after_library_change()

    def _on_restore(self, *_a) -> None:
        n = self.app.store.add_missing_presets()
        self._say(_("Aggiunti {n} preset.").format(n=n) if n else _("Hai già tutti i preset."))
        self._after_library_change()

    # -- share / import / export --------------------------------------------
    def _on_share(self, *_a) -> None:
        from ..share import ShareError

        name = self.app.store.active
        dlg = self._share_dlg = QDialog(self.win)
        dlg.setWindowTitle(_("Condividi «{name}»").format(name=name))
        dlg.setStyleSheet(self.app._qss)
        dlg.setMinimumWidth(520)
        lay = QVBoxLayout(dlg)
        try:
            code = self.app.share_code(name)
        except ShareError as exc:
            code = ""
            lay.addWidget(wrapped(str(exc)))
        if code:
            lay.addWidget(wrapped(_("Codice di condivisione: chi lo riceve lo incolla con «Importa codice…». "
                                    "Contiene solo il disegno, non i tuoi tasti né la posizione.")))
            field = QLineEdit(code)
            field.setReadOnly(True)
            self.widgets["share_code"] = field
            lay.addWidget(field)
        row = QHBoxLayout()
        if code:
            copy = QPushButton(_("Copia codice"))
            copy.setObjectName("accent")
            copy.clicked.connect(lambda: (self._copy(code), dlg.close()))
            row.addWidget(copy)
        png = QPushButton(_("Esporta PNG…"))
        png.clicked.connect(lambda: (dlg.close(), self._on_export()))
        row.addWidget(png)
        row.addStretch(1)
        close = QPushButton(_("Chiudi"))
        close.clicked.connect(dlg.close)
        row.addWidget(close)
        lay.addLayout(row)
        dlg.show()

    def _copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self._say(_("Codice copiato negli appunti."))

    def import_text(self, code: str) -> str | None:
        """Import a share code; returns an error message, or None if it worked."""
        from ..share import ShareError

        try:
            name = self.app.import_code(code)
        except ShareError as exc:
            return str(exc)
        self._say(_("Importato «{name}».").format(name=name))
        return None

    def _on_import(self, *_a) -> None:
        dlg = QDialog(self.win)
        dlg.setWindowTitle(_("Importa un mirino"))
        dlg.setStyleSheet(self.app._qss)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(_("Incolla qui il codice di condivisione (inizia con KURSOR-).")))
        text = QPlainTextEdit()
        text.setMinimumSize(460, 90)
        clip = QGuiApplication.clipboard().text().strip()
        if clip.upper().startswith("KURSOR-"):
            text.setPlainText(clip)
        lay.addWidget(text)
        error = QLabel()
        error.setWordWrap(True)
        lay.addWidget(error)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        ok = buttons.addButton(_("Importa"), QDialogButtonBox.AcceptRole)
        ok.setObjectName("accent")
        buttons.rejected.connect(dlg.reject)

        def attempt() -> None:
            problem = self.import_text(text.toPlainText())
            if problem is None:
                dlg.accept()
            else:
                error.setText(problem)

        ok.clicked.connect(attempt)
        lay.addWidget(buttons)
        dlg.exec()

    def export_png(self, path: str) -> None:
        if not path.lower().endswith(".png"):
            path += ".png"
        if save_png(self.ch, path):
            self._say(_("Immagine salvata in {path}.").format(path=path))
        else:
            self._say(_("Esportazione non riuscita: {err}").format(err=path))

    def _on_export(self, *_a) -> None:
        path, _flt = QFileDialog.getSaveFileName(
            self.win, _("Esporta come PNG"), safe_filename(self.app.store.active) + ".png", "PNG (*.png)")
        if path:
            self.export_png(path)

    # =====================================================================
    # Designer page
    # =====================================================================
    def _build_designer(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        center = QVBoxLayout()
        center.setContentsMargins(12, 10, 12, 10)
        bar = QHBoxLayout()
        self.designer_name = QLabel()
        self.designer_name.setObjectName("pageTitle")
        bar.addWidget(self.designer_name, 1)
        for key, label, handler in (("designer_rename", _("Rinomina…"), self._on_rename),
                                    ("designer_share", _("Condividi…"), self._on_share),
                                    ("export_png", _("Esporta PNG…"), self._on_export)):
            b = QPushButton(label)
            b.clicked.connect(handler)
            self.widgets[key] = b
            bar.addWidget(b)
        center.addLayout(bar)
        self.canvas = QStackedWidget()
        self.preview = Canvas(lambda: self.ch)
        self.canvas.addWidget(self.preview)
        pix = QWidget()
        pl = QVBoxLayout(pix)
        self.pixel_editor = PixelEditor(lambda: self.ch, self._edited)
        self.widgets["pixel_editor"] = self.pixel_editor
        pl.addWidget(self.pixel_editor, 1)
        hint = QLabel(_("Sinistro <b>disegna</b> · destro <b>cancella</b> · il quadrato giallo è il punto di mira"))
        hint.setObjectName("note")
        hint.setAlignment(Qt.AlignCenter)
        pl.addWidget(hint)
        self.canvas.addWidget(pix)
        center.addWidget(self.canvas, 1)
        lay.addLayout(center, 1)

        scroll = _named(QScrollArea(), "inspector")
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(390)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        side = QVBoxLayout(inner)
        side.setContentsMargins(12, 12, 12, 12)
        scroll.setWidget(inner)
        lay.addWidget(scroll)

        g = self._section(side, _("Generale"))
        g.addRow(_("Opacità"), self._scale("opacity"))
        g.addRow(_("Tasto"), self._shortcut("key"))
        g.addRow(_("Controller"), self._shortcut("pad"))
        pos = QPushButton(_("Posizione e monitor…"))
        pos.clicked.connect(lambda *_a: self.open_settings_category("position"))
        self.widgets["goto_position"] = pos
        g.addRow(pos)

        nb = self.notebook = QTabWidget()
        self.widgets["notebook"] = nb
        nb.addTab(self._build_shapes_page(), _("Forme"))
        nb.addTab(self._build_pixels_page(), _("Pixel art"))
        nb.addTab(self._build_image_page(), _("Immagine"))
        nb.currentChanged.connect(self._on_page)
        side.addWidget(nb)
        side.addStretch(1)
        return page

    def _on_page(self, num: int) -> None:
        self._set("mode", MODES[num])
        self._sync_mode_views(MODES[num])

    def _sync_mode_views(self, mode: str | None = None) -> None:
        mode = mode or self.ch.mode
        self.canvas.setCurrentIndex(1 if mode == "pixels" else 0)

    def _build_shapes_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        g = self._section(lay, _("Linee"))
        g.addRow(_("Attive"), self._check("arms", ""))
        dirs = QHBoxLayout()
        for field, label in (("arm_top", _("Su")), ("arm_bottom", _("Giù")),
                             ("arm_left", _("Sx")), ("arm_right", _("Dx"))):
            dirs.addWidget(self._check(field, label))
        g.addRow(_("Direzioni"), dirs)
        g.addRow(_("Lunghezza"), self._spin("arm_length"))
        g.addRow(_("Spessore"), self._spin("arm_thickness"))
        g.addRow(_("Distanza dal centro"), self._spin("arm_gap"))

        g = self._section(lay, _("Punto centrale"))
        g.addRow(_("Attivo"), self._check("dot", ""))
        g.addRow(_("Dimensione"), self._spin("dot_size"))
        g.addRow(_("Rotondo"), self._check("dot_round", ""))

        g = self._section(lay, _("Cerchio"))
        g.addRow(_("Attivo"), self._check("circle", ""))
        g.addRow(_("Raggio"), self._spin("circle_radius"))
        g.addRow(_("Spessore"), self._spin("circle_thickness"))

        g = self._section(lay, _("Colore e contorno"))
        g.addRow(_("Colore"), self._color("color"))
        g.addRow(_("Contorno"), self._check("outline", ""))
        g.addRow(_("Colore contorno"), self._color("outline_color"))
        g.addRow(_("Spessore contorno"), self._spin("outline_thickness"))
        lay.addStretch(1)
        return page

    def _build_pixels_page(self) -> QWidget:
        page = QWidget()
        side = QVBoxLayout(page)
        g = self._section(side, _("Pennello"))
        brush = ColorButton(lambda c: setattr(self.pixel_editor, "color", c))
        brush.set_color(self.pixel_editor.color)
        eraser = QPushButton(_("Gomma"))
        eraser.setCheckable(True)
        eraser.toggled.connect(lambda on: setattr(self.pixel_editor, "erase", on))
        row = QHBoxLayout()
        row.addWidget(brush, 1)
        row.addWidget(eraser)
        self.widgets["brush_color"], self.widgets["eraser"] = brush, eraser
        g.addRow(_("Colore"), row)
        mh = QCheckBox(_("Specchio orizzontale (sx ↔ dx)"))
        mh.setChecked(True)
        mh.toggled.connect(lambda on: setattr(self.pixel_editor, "mirror_h", on))
        mv = QCheckBox(_("Specchio verticale (su ↔ giù)"))
        mv.setChecked(True)
        mv.toggled.connect(lambda on: setattr(self.pixel_editor, "mirror_v", on))
        self.widgets["mirror_h"], self.widgets["mirror_v"] = mh, mv
        g.addRow(mh)
        g.addRow(mv)

        g = self._section(side, _("Tela"))
        size = QSpinBox()
        size.setRange(*(int(v) for v in LIMITS["pixel_size"]))
        size.setSingleStep(2)
        size.valueChanged.connect(self._on_pixel_size)
        self._refreshers.append(lambda ch: size.setValue(ch.pixel_size))
        self.widgets["pixel_size"] = size
        g.addRow(_("Dimensione (dispari)"), size)
        g.addRow(_("Ingrandimento"), self._spin("image_scale", lo=1, hi=8, key="pixel_scale"))
        clear = QPushButton(_("Pulisci tutto"))
        clear.clicked.connect(lambda *_: self.pixel_editor.clear())
        from_shapes = QPushButton(_("Importa dalla tab Forme"))
        from_shapes.clicked.connect(lambda *_: self._import_pixels("shapes"))
        from_image = QPushButton(_("Importa dalla tab Immagine"))
        from_image.clicked.connect(lambda *_: self._import_pixels("image"))
        self.widgets["pixel_clear"] = clear
        self.widgets["import_shapes"], self.widgets["import_image"] = from_shapes, from_image
        g.addRow(clear)
        g.addRow(from_shapes)
        g.addRow(from_image)
        side.addStretch(1)
        return page

    def _build_image_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        g = self._section(lay, _("Immagine personalizzata"))
        g.addRow(_("File"), self._image_chooser())
        g.addRow(_("Scala"), self._spin("image_scale", step=0.05, digits=2))
        note = QLabel(_("Meglio un PNG con sfondo trasparente. Con scale intere (1, 2, 3…) i pixel restano nitidi."))
        note.setObjectName("note")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return page

    def _on_pixel_size(self, value: int) -> None:
        if self._loading:
            return
        if value % 2 == 0:  # the canvas always needs a centre cell
            value = min(65, value + 1)
            self._loading = True
            self.widgets["pixel_size"].setValue(value)
            self._loading = False
        self._set("pixel_size", value)

    def _import_pixels(self, source: str) -> None:
        ch = self.ch
        if source == "image" and not ch.image_path:
            self._say(_("Scegli prima un file nella tab Immagine."))
            return
        ch.pixel_size, ch.pixels = rasterize(ch, source)
        self._edited()
        self.reload()
        self._say(_("Importato nella tela."))

    def _shortcut(self, kind: str) -> ShortcutRow:
        field = "hotkey" if kind == "key" else "pad_button"

        def put(combo: str) -> None:
            setattr(self.ch, field, combo)
            self.app.changed()  # refreshes the listener and saves
            self._refresh_card(self.app.store.active)
            self._refresh_profile_shortcuts()

        row = ShortcutRow(self.app, kind, lambda: getattr(self.ch, field), put,
                          lambda c: self.app.store.hotkey_owner(kind, c, ignore=self.app.store.active),
                          say=self._say)
        self._refreshers.append(lambda ch: row.refresh())
        self.widgets[field] = row
        return row

    # -- widget factories -------------------------------------------------
    @staticmethod
    def _section(parent, title: str) -> QFormLayout:
        head = QLabel(title.upper())
        head.setObjectName("sectionTitle")
        parent.addWidget(head)
        box = _named(QFrame(), "settingCard")
        form = QFormLayout(box)
        form.setContentsMargins(10, 10, 10, 10)
        parent.addWidget(box)
        return form

    def _set(self, field: str, value) -> None:
        if self._loading:
            return
        setattr(self.ch, field, value)
        self._edited()

    def _edited(self) -> None:
        """The active crosshair changed: push it to the overlay and the views."""
        self.app.changed()
        self.preview.update()
        self.mini_preview.update()
        self.pixel_editor.update()
        card = self._cards.get(self.app.store.active)
        if card is not None:
            card.thumb.update()

    def _check(self, field: str, label: str) -> QCheckBox:
        cb = QCheckBox(label)
        cb.toggled.connect(lambda on: self._set(field, on))
        self._refreshers.append(lambda ch: cb.setChecked(getattr(ch, field)))
        self.widgets[field] = cb
        return cb

    def _spin(self, field: str, step: float = 1, digits: int = 0, lo: float | None = None,
              hi: float | None = None, key: str | None = None) -> QWidget:
        low, high = LIMITS[field]
        low, high = (low if lo is None else lo), (high if hi is None else hi)
        is_float = isinstance(getattr(Crosshair(), field), float)
        if is_float:
            sp = QDoubleSpinBox()
            sp.setDecimals(digits)
            sp.setSingleStep(step)
        else:
            sp = QSpinBox()
            sp.setSingleStep(int(step))
            low, high = int(low), int(high)
        sp.setRange(low, high)
        sp.valueChanged.connect(lambda v: self._set(field, float(v) if is_float else int(v)))
        self._refreshers.append(lambda ch: sp.setValue(getattr(ch, field)))
        self.widgets[key or field] = sp
        return sp

    def _scale(self, field: str) -> QWidget:
        lo, hi = LIMITS[field]
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        sl = QSlider(Qt.Horizontal)
        sl.setRange(round(lo * 100), round(hi * 100))
        label = QLabel()
        label.setMinimumWidth(36)

        def changed(v: int) -> None:
            label.setText(f"{v / 100:.2f}")
            self._set(field, v / 100)

        sl.valueChanged.connect(changed)
        self._refreshers.append(lambda ch: sl.setValue(round(getattr(ch, field) * 100)))
        lay.addWidget(sl, 1)
        lay.addWidget(label)
        self.widgets[field] = sl
        return row

    def _color(self, field: str) -> ColorButton:
        cb = ColorButton(lambda c: self._set(field, c))
        self._refreshers.append(lambda ch: cb.set_color(getattr(ch, field)))
        self.widgets[field] = cb
        return cb

    def _image_chooser(self) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        pick = QPushButton(_("Scegli…"))
        label = QLabel(_("(nessuno)"))
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        clear = QPushButton(_("Rimuovi"))

        def picked(*_a) -> None:
            path = self._choose_image()
            if path:
                self._set("image_path", path)
                label.setText(Path(path).name)

        def cleared(*_a) -> None:
            self._set("image_path", "")
            self.reload()

        pick.clicked.connect(picked)
        clear.clicked.connect(cleared)
        self._refreshers.append(lambda ch: label.setText(Path(ch.image_path).name
                                                         if ch.image_path else _("(nessuno)")))
        self.widgets["image_path"], self.widgets["image_clear"] = pick, clear
        lay.addWidget(pick)
        lay.addWidget(label, 1)
        lay.addWidget(clear)
        return row

    def _monitor_combo(self) -> QComboBox:
        combo = QComboBox()
        self.monitor_combo = combo
        combo.addItem(_("Automatico (monitor sotto il mouse)"), "auto")
        known = {"auto"}
        for i, screen in enumerate(QGuiApplication.screens()):
            combo.addItem(screen_label(i, screen), screen.name())
            known.add(screen.name())

        combo.currentIndexChanged.connect(
            lambda _i: self._set("monitor", combo.currentData()) if combo.currentData() else None)

        def refresh(ch):
            if ch.monitor not in known:
                combo.addItem(_("{name} (non collegato)").format(name=ch.monitor), ch.monitor)
                known.add(ch.monitor)
            combo.setCurrentIndex(combo.findData(ch.monitor))

        self._refreshers.append(refresh)
        self.widgets["monitor"] = combo
        return combo

    # -- state sync -------------------------------------------------------
    def _on_visible_toggled(self, on: bool) -> None:
        self.visible_box.setText(_("Mirino acceso") if on else _("Mirino spento"))
        if not self._loading and on != self.app.store.visible:
            self.app.set_visible(on)
        self.mini_preview.update()

    def sync_visible(self) -> None:
        self._loading = True
        self.visible_box.setChecked(self.app.store.visible)
        self._loading = False
        self.mini_preview.update()

    def _fill_profile_combos(self) -> None:
        for combo in (self.widgets["top_profile"], self.widgets["aim_profile"]):
            combo.clear()
            for name in self.app.store.names():
                combo.addItem(name, name)

    def reload(self) -> None:
        """Push the active crosshair's values into every widget."""
        self._loading = True
        try:
            if list(self._cards) != self.app.store.names():
                self._rebuild_library()
                self._rebuild_profile_shortcuts()
                self._fill_profile_combos()
            for name in self._cards:
                self._refresh_card(name)
            self._apply_filter()
            n = len(self.app.store.profiles)
            self.count_label.setText(_("{n} mirini · clic per usarlo, doppio clic per modificarlo").format(n=n))
            top = self.widgets["top_profile"]
            top.setCurrentIndex(top.findData(self.app.store.active))
            self.visible_box.setChecked(self.app.store.visible)
            self.visible_box.setText(_("Mirino acceso") if self.app.store.visible else _("Mirino spento"))
            self.designer_name.setText(self.app.store.active)
            ch = self.ch
            for refresh in self._refreshers:
                refresh(ch)
            self.notebook.setCurrentIndex(MODES.index(ch.mode))
            self._sync_mode_views(ch.mode)
            self._refresh_profile_shortcuts()
        finally:
            self._loading = False
        self.preview.update()
        self.mini_preview.update()
        self.pixel_editor.update()
