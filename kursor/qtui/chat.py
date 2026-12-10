"""Chat window of the built-in assistant (Qt)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, QTimer, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton, QScrollArea, QVBoxLayout,
    QWidget,
)

from .. import assistant
from ..i18n import _

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def avatar(size: int) -> QLabel:
    lab = QLabel()
    lab.setPixmap(QPixmap(str(ASSETS / "assistant.png")).scaled(
        size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    lab.setFixedSize(size, size)
    return lab


class _Strip(QScrollArea):
    """Row of suggestion chips: the mouse wheel scrolls it sideways."""

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt API)
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - (event.angleDelta().y() or event.angleDelta().x()))
        event.accept()


class ChatWindow:
    def __init__(self, app) -> None:
        self.app = app
        self.assistant = assistant.Assistant(app, app.post)
        self.widgets: dict[str, QWidget] = {}
        self._busy = False
        self._typing: QWidget | None = None

        win = self.win = QMainWindow()
        win.setWindowTitle(_("Assistente Kursor"))
        win.setWindowIcon(QIcon(str(ASSETS / "assistant.png")))
        win.setStyleSheet(app._qss)
        win.resize(460, 640)
        root = QWidget()
        win.setCentralWidget(root)
        lay = QVBoxLayout(root)

        head = QHBoxLayout()
        head.addWidget(avatar(48))
        self.title = QLabel()
        head.addWidget(self.title, 1)
        lay.addLayout(head)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        holder = QWidget()
        self.log = QVBoxLayout(holder)
        self.log.addStretch(1)
        self.scroll.setWidget(holder)
        lay.addWidget(self.scroll, 1)

        chips = QWidget()
        cl = QHBoxLayout(chips)
        cl.setContentsMargins(0, 0, 0, 0)
        for text in assistant.suggestions():
            b = QPushButton(text)
            b.setObjectName("chip")
            b.clicked.connect(lambda _c=False, t=text: self.send(t))
            cl.addWidget(b)
        strip = _Strip()
        strip.setWidget(chips)
        strip.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        strip.setWidgetResizable(True)
        strip.setFrameShape(QFrame.NoFrame)
        strip.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        strip.setFixedHeight(44)  # one row, scrolls sideways
        lay.addWidget(strip)

        bottom = QHBoxLayout()
        self.entry = QLineEdit()
        self.entry.setPlaceholderText(_("Scrivi qui… (es. «fai il mirino rosso»)"))
        self.entry.returnPressed.connect(lambda: self.send(self.entry.text()))
        self.send_btn = QPushButton(_("Invia"))
        self.send_btn.clicked.connect(lambda: self.send(self.entry.text()))
        bottom.addWidget(self.entry, 1)
        bottom.addWidget(self.send_btn)
        lay.addLayout(bottom)
        self.widgets.update(entry=self.entry, send=self.send_btn)

        self._refresh_title()
        self._bubble(assistant.greeting(), user=False)

    # -- helpers --------------------------------------------------------
    def _refresh_title(self) -> None:
        mode = (_("Modalità: Claude (online)") if self.assistant.mode() == "claude"
                else _("Modalità: locale (offline)"))
        self.title.setText("<span style='font-size:16pt'><b>%s</b></span><br>%s" % (_("Assistente"), mode))

    def present(self) -> None:
        self._refresh_title()
        self.win.show()
        self.win.raise_()
        self.win.activateWindow()
        self.entry.setFocus()

    def _bubble(self, text: str, user: bool, actions: list[str] | None = None) -> QWidget:
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        box = QFrame()
        box.setObjectName("bubbleUser" if user else "bubbleBot")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(12, 8, 12, 8)
        labels = [QLabel(text)]
        for act in actions or []:
            note = QLabel("✓ " + act)
            note.setObjectName("note")
            labels.append(note)
        for lab in labels:
            lab.setWordWrap(True)
            bl.addWidget(lab)
        if user:
            rl.addStretch(1)
            rl.addWidget(box)
        else:
            who = avatar(32)
            rl.addWidget(who, 0, Qt.AlignTop)
            rl.addWidget(box)
            rl.addStretch(1)
        self.log.insertWidget(self.log.count() - 1, row)
        for lab in labels:
            self._fit(lab)
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(
            self.scroll.verticalScrollBar().maximum()))
        return row

    @staticmethod
    def _fit(label: QLabel, max_width: int = 300) -> None:
        """Word-wrapped labels inside an HBox report the wrong height: give them
        the size their wrapped text needs."""
        label.ensurePolished()
        rect = label.fontMetrics().boundingRect(QRect(0, 0, max_width, 100000), Qt.TextWordWrap,
                                                label.text())
        label.setFixedSize(rect.width() + 6, rect.height() + 4)

    # -- conversation -----------------------------------------------------
    def send(self, text: str) -> None:
        text = text.strip()
        if not text or self._busy:
            return
        self.entry.clear()
        self._bubble(text, user=True)
        self._busy = True
        self.send_btn.setEnabled(False)
        self._typing = self._bubble("…", user=False)
        self.assistant.send(text, self._deliver)

    def _deliver(self, reply: assistant.Reply) -> None:
        if self._typing is not None:
            self._typing.setParent(None)
            self._typing.deleteLater()
            self._typing = None
        self._busy = False
        self.send_btn.setEnabled(True)
        head, acts = assistant.split_reply(reply)
        self._bubble(head, user=False, actions=acts)
        self.entry.setFocus()
