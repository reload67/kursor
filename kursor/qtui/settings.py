"""Main window (Qt): crosshair library on the left, editor on the right. Every
change is applied live to the overlay and auto-saved."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListView,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSlider, QSpinBox,
    QSplitter, QTabWidget, QVBoxLayout, QWidget,
)

from ..i18n import _
from ..config import LIMITS, MODES, Crosshair
from .pixeleditor import PixelEditor
from .shortcuts import ShortcutRow
from .render import draw_fitted, paint_checker, rasterize
from .overlay import screen_label

PREVIEW = 160
THUMB = 76
ASSETS = Path(__file__).resolve().parent.parent / "assets"


def _swatch(color: str) -> QIcon:
    pm = QPixmap(18, 18)
    pm.fill(QColor(color))
    return QIcon(pm)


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


class Preview(QWidget):
    def __init__(self, get_ch) -> None:
        super().__init__()
        self.get_ch = get_ch
        self.setFixedSize(PREVIEW, PREVIEW)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        paint_checker(p, self.width(), self.height())
        zoom = draw_fitted(p, self.get_ch(), self.width(), self.height(), margin=16, max_zoom=8)
        label = f"zoom {zoom:g}x"
        fm = p.fontMetrics()
        p.fillRect(0, self.height() - fm.height() - 4, fm.horizontalAdvance(label) + 12,
                   fm.height() + 4, QColor(0, 0, 0, 165))
        p.setPen(Qt.white)
        p.drawText(6, self.height() - 6, label)
        p.end()


class SettingsWindow:
    def __init__(self, app) -> None:
        self.app = app
        self._loading = True  # no widget signal may write while we build
        self._refreshers: list = []
        self.widgets: dict[str, QWidget] = {}  # field name -> its input widget

        win = self.win = QMainWindow()
        win.setWindowTitle("Kursor")
        win.setWindowIcon(QIcon(str(ASSETS / "kursor.png")))
        win.setStyleSheet(app._qss)
        win.resize(1100, 650)
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._build_library())
        split.addWidget(self._build_editor())
        split.setStretchFactor(1, 1)
        split.setSizes([350, 750])
        win.setCentralWidget(split)
        self.reload()

    # -- window ---------------------------------------------------------
    def present(self) -> None:
        self.win.show()
        self.win.raise_()
        self.win.activateWindow()

    @property
    def ch(self) -> Crosshair:
        return self.app.current()

    # =====================================================================
    # Library (left)
    # =====================================================================
    def _build_library(self) -> QWidget:
        box = QWidget()
        box.setMinimumWidth(320)
        lay = QVBoxLayout(box)
        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QPixmap(str(ASSETS / "kursor.png")).scaled(
            44, 44, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        title = QLabel("<span style='font-size:20pt'><b>Kursor</b></span><br><small>%s</small>"
                       % _("libreria mirini"))
        head.addWidget(logo)
        head.addWidget(title, 1)
        lay.addLayout(head)

        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setIconSize(QSize(THUMB, THUMB))
        self.list.setGridSize(QSize(THUMB + 24, THUMB + 34))
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setWordWrap(True)
        self.list.setUniformItemSizes(True)
        self.list.itemClicked.connect(self._on_item_clicked)
        lay.addWidget(self.list, 1)

        grid = QVBoxLayout()
        row1, row2 = QHBoxLayout(), QHBoxLayout()
        for key, label, handler, row in (
                ("new", _("Nuovo…"), self._on_new, row1), ("dup", _("Duplica"), self._on_dup, row1),
                ("rename", _("Rinomina…"), self._on_rename, row2),
                ("delete", _("Elimina"), self._on_delete, row2)):
            b = QPushButton(label)
            b.clicked.connect(handler)
            self.widgets[key] = b
            row.addWidget(b)
        restore = QPushButton(_("Ripristina preset mancanti"))
        restore.clicked.connect(self._on_restore)
        self.widgets["restore"] = restore
        for item in (row1, row2):
            grid.addLayout(item)
        grid.addWidget(restore)
        lay.addLayout(grid)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        self.visible_box = QCheckBox(_("Mostra mirino sullo schermo"))
        self.visible_box.toggled.connect(self._on_visible_toggled)
        lay.addWidget(self.visible_box)
        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel(_("Lingua")), 1)
        lang = QComboBox()
        for code, label in (("auto", _("Automatica (sistema)")), ("it", "Italiano"),
                            ("en", "English")):
            lang.addItem(label, code)
        lang.currentIndexChanged.connect(lambda _i: self._on_language(lang.currentData()))
        self._refreshers.append(lambda ch: lang.setCurrentIndex(lang.findData(self.app.store.language)))
        self.widgets["language"] = lang
        lang_row.addWidget(lang)
        lay.addLayout(lang_row)
        extras = QHBoxLayout()
        look = QPushButton(_("Aspetto e opzioni…"))
        look.clicked.connect(self._on_options)
        chat = QPushButton(QIcon(str(ASSETS / "assistant-64.png")), " " + _("Assistente"))
        chat.setIconSize(QSize(22, 22))
        chat.clicked.connect(lambda *_a: self.app.open_chat())
        self.widgets["options"], self.widgets["chat"] = look, chat
        extras.addWidget(look)
        extras.addWidget(chat)
        lay.addLayout(extras)
        quit_btn = QPushButton(_("Chiudi il programma"))
        quit_btn.clicked.connect(lambda *_: self.app.quit())
        lay.addWidget(quit_btn)
        return box

    def _thumb_icon(self, ch: Crosshair) -> QIcon:
        pm = QPixmap(THUMB, THUMB)
        pm.fill(QColor(38, 38, 38))
        p = QPainter(pm)
        draw_fitted(p, ch, THUMB, THUMB, margin=8, max_zoom=4)
        p.end()
        return QIcon(pm)

    def _rebuild_library(self) -> None:
        self.list.clear()
        for name in self.app.store.names():
            item = QListWidgetItem(self._thumb_icon(self.app.store.profiles[name]), name)
            item.setData(Qt.UserRole, name)
            item.setToolTip(name)
            self.list.addItem(item)

    def _refresh_thumbs(self) -> None:
        for i in range(self.list.count()):
            item = self.list.item(i)
            ch = self.app.store.profiles.get(item.data(Qt.UserRole))
            if ch is not None:
                item.setIcon(self._thumb_icon(ch))

    def _select_active(self) -> None:
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == self.app.store.active:
                self.list.setCurrentRow(i)
                return

    def _on_item_clicked(self, item) -> None:
        if not self._loading:
            self.app.switch_profile(item.data(Qt.UserRole))  # calls reload()

    def _say(self, text: str) -> None:
        self.status.setText(text)

    def _after_library_change(self) -> None:
        self.app.refresh()
        self.app.schedule_save()
        self.reload()

    # -- library actions --------------------------------------------------
    def _ask_new(self) -> tuple[str, str] | None:
        """Returns (name, kind) or None."""
        dlg = QDialog(self.win)
        dlg.setWindowTitle(_("Nuovo mirino"))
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
        final = self.app.store.add(name, ch)
        self._say(_("Creato «{name}».").format(name=final))
        self._after_library_change()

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

    # =====================================================================
    # Editor (right)
    # =====================================================================
    def _build_editor(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        top = QHBoxLayout()
        pv_box = QGroupBox(_("Anteprima"))
        pv_lay = QVBoxLayout(pv_box)
        self.preview = Preview(lambda: self.ch)
        pv_lay.addWidget(self.preview)
        top.addWidget(pv_box)
        g = self._section(top, _("Generale (vale per tutti i tipi)"))
        g.addRow(_("Opacità"), self._scale("opacity"))
        g.addRow(_("Offset X"), self._spin("offset_x"))
        g.addRow(_("Offset Y"), self._spin("offset_y"))
        g.addRow(_("Monitor"), self._monitor_combo())
        g.addRow(_("Tasto"), self._shortcut("key"))
        g.addRow(_("Controller"), self._shortcut("pad"))
        lay.addLayout(top)

        nb = self.notebook = QTabWidget()
        self.widgets["notebook"] = nb
        nb.addTab(self._build_shapes_page(), _("Forme"))
        nb.addTab(self._build_pixels_page(), _("Pixel art"))
        nb.addTab(self._build_image_page(), _("Immagine"))
        nb.currentChanged.connect(lambda num: self._set("mode", MODES[num]))
        lay.addWidget(nb, 1)
        return box

    def _build_shapes_page(self) -> QWidget:
        page = QWidget()
        cols = QHBoxLayout(page)
        left, right = QVBoxLayout(), QVBoxLayout()
        cols.addLayout(left)
        cols.addLayout(right)

        g = self._section(left, _("Linee"))
        g.addRow(_("Attive"), self._check("arms", ""))
        dirs = QHBoxLayout()
        for field, label in (("arm_top", _("Su")), ("arm_bottom", _("Giù")),
                             ("arm_left", _("Sx")), ("arm_right", _("Dx"))):
            dirs.addWidget(self._check(field, label))
        g.addRow(_("Direzioni"), dirs)
        g.addRow(_("Lunghezza"), self._spin("arm_length"))
        g.addRow(_("Spessore"), self._spin("arm_thickness"))
        g.addRow(_("Distanza dal centro"), self._spin("arm_gap"))

        g = self._section(left, _("Punto centrale"))
        g.addRow(_("Attivo"), self._check("dot", ""))
        g.addRow(_("Dimensione"), self._spin("dot_size"))
        g.addRow(_("Rotondo"), self._check("dot_round", ""))
        left.addStretch(1)

        g = self._section(right, _("Cerchio"))
        g.addRow(_("Attivo"), self._check("circle", ""))
        g.addRow(_("Raggio"), self._spin("circle_radius"))
        g.addRow(_("Spessore"), self._spin("circle_thickness"))

        g = self._section(right, _("Colore e contorno"))
        g.addRow(_("Colore"), self._color("color"))
        g.addRow(_("Contorno"), self._check("outline", ""))
        g.addRow(_("Colore contorno"), self._color("outline_color"))
        g.addRow(_("Spessore contorno"), self._spin("outline_thickness"))
        right.addStretch(1)
        return page

    def _build_pixels_page(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        self.pixel_editor = PixelEditor(lambda: self.ch, self._edited)
        self.widgets["pixel_editor"] = self.pixel_editor
        lay.addWidget(self.pixel_editor, 1)

        side = QVBoxLayout()
        hint = QLabel("<small>%s</small>" % _("Sinistro <b>disegna</b> · destro <b>cancella</b> · il quadrato giallo è il punto di mira"))
        hint.setWordWrap(True)
        side.addWidget(hint)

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
        lay.addLayout(side)
        return page

    def _build_image_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        g = self._section(lay, _("Immagine personalizzata"))
        g.addRow(_("File"), self._image_chooser())
        g.addRow(_("Scala"), self._spin("image_scale", step=0.05, digits=2))
        note = QLabel("<small>%s</small>" % _("Meglio un PNG con sfondo trasparente. Con scale intere (1, 2, 3…) i pixel restano nitidi."))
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

    # -- shortcuts / options -------------------------------------------------
    def _shortcut(self, kind: str) -> ShortcutRow:
        field = "hotkey" if kind == "key" else "pad_button"

        def put(combo: str) -> None:
            setattr(self.ch, field, combo)
            self.app.changed()  # refreshes the listener and saves

        row = ShortcutRow(self.app, kind, lambda: getattr(self.ch, field), put,
                          lambda c: self.app.store.hotkey_owner(kind, c, ignore=self.app.store.active),
                          say=self._say)
        self._refreshers.append(lambda ch: row.refresh())
        self.widgets[field] = row
        return row

    def _on_options(self, *_a) -> None:
        from .options import OptionsDialog

        self._options = OptionsDialog(self.app, self.win)
        self._options.show()

    # -- widget factories -------------------------------------------------
    @staticmethod
    def _section(parent, title: str) -> QFormLayout:
        box = QGroupBox(title)
        form = QFormLayout(box)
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
        self.pixel_editor.update()
        item = self.list.currentItem()
        if item is not None:
            item.setIcon(self._thumb_icon(self.ch))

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
        from PySide6.QtGui import QGuiApplication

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
    def _on_language(self, choice) -> None:
        if not self._loading and choice and choice != self.app.store.language:
            self.app.set_language(choice)

    def _on_visible_toggled(self, on: bool) -> None:
        if not self._loading and on != self.app.store.visible:
            self.app.set_visible(on)

    def sync_visible(self) -> None:
        self._loading = True
        self.visible_box.setChecked(self.app.store.visible)
        self._loading = False

    def reload(self) -> None:
        """Push the active crosshair's values into every widget."""
        self._loading = True
        try:
            names = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
            if names != self.app.store.names():
                self._rebuild_library()
            else:
                self._refresh_thumbs()
            self._select_active()
            self.visible_box.setChecked(self.app.store.visible)
            ch = self.ch
            for refresh in self._refreshers:
                refresh(ch)
            self.notebook.setCurrentIndex(MODES.index(ch.mode))
        finally:
            self._loading = False
        self.preview.update()
        self.pixel_editor.update()
