"""Frosted-glass dialog card shown above the game page (pause / win / fail)."""

from __future__ import annotations

from typing import Callable, Iterable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme

NO_PEN = Qt.PenStyle.NoPen


class _Card(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("overlayCard")

    def paintEvent(self, event):  # noqa: N802 - Qt API
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        path = QPainterPath()
        path.addRoundedRect(r, 26, 26)
        p.setPen(NO_PEN)
        p.setBrush(QColor(4, 7, 15, 150))
        p.drawRoundedRect(QRectF(self.rect()), 30, 30)
        # dark glass body
        grad = QLinearGradient(0.0, r.top(), 0.0, r.bottom())
        grad.setColorAt(0.0, QColor("#131d35"))
        grad.setColorAt(1.0, QColor("#0a1020"))
        p.setBrush(grad)
        p.setPen(QPen(QColor(110, 150, 240, 90), 1.3))
        p.drawPath(path)
        # accent strip along the top edge
        strip = QLinearGradient(r.left() + 40, 0.0, r.right() - 40, 0.0)
        strip.setColorAt(0.0, QColor(62, 230, 255, 0))
        strip.setColorAt(0.5, QColor(62, 230, 255, 210))
        strip.setColorAt(1.0, QColor(143, 123, 255, 0))
        p.setPen(QPen(strip, 2.6))
        p.drawLine(r.left() + 46, r.top() + 1.0, r.right() - 46, r.top() + 1.0)
        p.end()


class Overlay(QWidget):
    """Modal-looking overlay filling its parent widget."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = ""
        self._on_escape: Callable[[], None] | None = None
        self.setVisible(False)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.card = _Card()
        self.card.setMaximumWidth(720)
        self.card.setMinimumWidth(400)
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding,
                                QSizePolicy.Policy.Preferred)
        row.addWidget(self.card, 8)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(46, 36, 46, 34)
        lay.setSpacing(10)

        self.title = QLabel()
        self.title.setObjectName("ovTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.title.setWordWrap(True)
        self.subtitle = QLabel()
        self.subtitle.setObjectName("ovSub")
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.subtitle.setWordWrap(True)
        self.body = QLabel()
        self.body.setObjectName("ovBody")
        self.body.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.body.setWordWrap(True)
        self.body.setTextFormat(Qt.TextFormat.RichText)
        self.body.setMaximumWidth(600)

        lay.addWidget(self.title)
        lay.addWidget(self.subtitle)
        body_row = QHBoxLayout()
        body_row.addStretch(1)
        body_row.addWidget(self.body, 8)
        body_row.addStretch(1)
        lay.addSpacing(2)
        lay.addLayout(body_row)
        lay.addSpacing(14)

        self._btn_box = QVBoxLayout()
        self._btn_box.setSpacing(10)
        lay.addLayout(self._btn_box)
        self.buttons: list[QPushButton] = []

        self.card.setStyleSheet(
            f"""
            #ovTitle {{ color: {theme.TEXT}; font-size: 30px; font-weight: 800; }}
            #ovSub {{ color: {theme.CYAN}; font-size: 14px; font-weight: 700; letter-spacing: 1.5px; }}
            #ovBody {{ color: {theme.MUTED}; font-size: 14px; }}
            """
        )

    # ------------------------------------------------------------------
    def present(self, title: str, subtitle: str = "", body: str = "",
                buttons: Iterable[tuple] = (), mode: str = "info",
                on_escape: Callable[[], None] | None = None,
                accent: str | None = None) -> None:
        self.mode = mode
        self._on_escape = on_escape
        self.title.setText(title)
        self.subtitle.setText(subtitle)
        self.subtitle.setVisible(bool(subtitle))
        self.body.setText(body)
        self.body.setVisible(bool(body))
        if accent:
            self.subtitle.setStyleSheet(f"color: {accent};")
        else:
            self.subtitle.setStyleSheet("")

        while self._btn_box.count():
            item = self._btn_box.takeAt(0)
            sub = item.layout()
            if sub is not None:
                while sub.count():
                    child = sub.takeAt(0)
                    w = child.widget()
                    if w is not None:
                        w.hide()
                        w.setParent(None)
                        w.deleteLater()
                sub.deleteLater()
            else:
                w = item.widget()
                if w is not None:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()

        self.buttons = []
        for spec in buttons:
            label, kind, callback = spec[0], spec[1], spec[2]
            enabled = spec[3] if len(spec) > 3 else True

            def make_handler(cb=callback):
                def handler(_checked=False):
                    if cb is not None:
                        cb()
                return handler

            btn = QPushButton(label)
            btn.setProperty("kind", kind)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(48)
            btn.setMinimumWidth(330)
            btn.setEnabled(enabled)
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            btn.clicked.connect(make_handler())
            self.buttons.append(btn)
            holder = QHBoxLayout()
            holder.addStretch(1)
            holder.addWidget(btn, 6)
            holder.addStretch(1)
            self._btn_box.addLayout(holder)

        if self.card.layout() is not None:
            self.card.layout().activate()
        self.card.updateGeometry()
        if self.layout() is not None:
            self.layout().activate()
        self.show()
        self.raise_()
        # Put keyboard focus on the primary action so Enter activates it.
        target = next(
            (b for b in self.buttons
             if b.isEnabled() and b.property("kind") == "primary"),
            None,
        )
        if target is None:
            target = next((b for b in self.buttons if b.isEnabled()), None)
        if target is not None:
            target.setFocus(Qt.FocusReason.OtherFocusReason)

    def place(self, width: int, height: int) -> None:
        self.setGeometry(0, 0, width, height)

    # ------------------------------------------------------------------
    def paintEvent(self, event):  # noqa: N802 - Qt API
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(4, 7, 15, 176))
        p.end()
