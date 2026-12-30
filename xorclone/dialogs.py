"""Modal message boxes and confirmations styled to match the application.

Standard ``QMessageBox`` static helpers squeeze their buttons to the lower
right corner and show English "Yes/No" labels.  These helpers build the box
manually: Russian captions, kind-based button styles and a centred button row.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QRadioButton, QVBoxLayout, QWidget,
)

from . import theme

DIALOG_STYLE = (
    f"QMessageBox {{ background-color: {theme.PANEL_2}; }}"
    f"QMessageBox QLabel {{ color: {theme.TEXT}; font-size: 13px; font-weight: 600;"
    " background: transparent; }"
    "QDialogButtonBox { qproperty-centerButtons: true; }"
)

CHOICE_DIALOG_STYLE = (
    f"QDialog {{ background-color: {theme.PANEL_2}; }}"
    f"QDialog QLabel {{ color: {theme.TEXT}; font-size: 13px; font-weight: 600;"
    " background: transparent; }"
    "QRadioButton { color: #d6e7ff; font-size: 13px; font-weight: 600;"
    " spacing: 9px; padding: 5px 2px; }"
    "QRadioButton:hover { color: #ffffff; }"
    "QRadioButton::indicator { width: 15px; height: 15px; border-radius: 9px;"
    " border: 2px solid rgba(159,232,255,0.45);"
    " background: rgba(8,18,30,0.65); }"
    "QRadioButton::indicator:checked { border: 2px solid #3ee6ff;"
    " background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,"
    " stop:0 #3ee6ff, stop:0.42 #3ee6ff, stop:0.5 #0b2233, stop:1 #0b2233); }"
)


def _prepare(box: QMessageBox) -> None:
    box.setStyleSheet(DIALOG_STYLE)
    button_box = box.findChild(QDialogButtonBox)
    if button_box is not None:
        button_box.setCenterButtons(True)


def _show(parent: QWidget | None, icon: QMessageBox.Icon, title: str, text: str,
          button_text: str) -> None:
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setText(text)
    button = box.addButton(button_text, QMessageBox.ButtonRole.AcceptRole)
    button.setProperty("kind", "primary")
    box.setDefaultButton(button)
    box.setEscapeButton(button)
    _prepare(box)
    box.exec()


def show_info(parent: QWidget | None, title: str, text: str) -> None:
    _show(parent, QMessageBox.Icon.Information, title, text, "Понятно")


def show_info_async(parent: QWidget | None, title: str, text: str,
                    button_text: str = "Понятно") -> QMessageBox:
    """Separate informational window shown without blocking the event loop.

    Used for the «all 15 levels completed» unlock notice, so the win overlay
    and automated tests do not freeze inside a modal exec() loop.
    """
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Information)
    box.setWindowTitle(title)
    box.setText(text)
    button = box.addButton(button_text, QMessageBox.ButtonRole.AcceptRole)
    button.setProperty("kind", "primary")
    box.setDefaultButton(button)
    box.setEscapeButton(button)
    _prepare(box)
    box.setWindowModality(Qt.WindowModality.WindowModal)
    box.open()
    return box


def show_warning(parent: QWidget | None, title: str, text: str) -> None:
    _show(parent, QMessageBox.Icon.Warning, title, text, "Понятно")


def show_error(parent: QWidget | None, title: str, text: str) -> None:
    _show(parent, QMessageBox.Icon.Critical, title, text, "Закрыть")


def ask_choice(parent: QWidget | None, title: str, text: str,
               choices: list[tuple[str, str, str]], *,
               default_key: str | None = None,
               accept_text: str = "Продолжить") -> str | None:
    """Ask a question with radio-button choices and a single confirm button.

    ``choices`` is a list of ``(label, key, kind)`` tuples.  One radio option
    is selected (``default_key``, or the first choice when omitted) and the
    single button confirms it.  Returns the selected key, or ``None`` if the
    dialog was closed without confirming (window close button or Escape).
    """
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setModal(True)
    dialog.setStyleSheet(CHOICE_DIALOG_STYLE)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 20, 24, 18)
    layout.setSpacing(10)

    prompt = QLabel(text)
    prompt.setWordWrap(True)
    layout.addWidget(prompt)

    group = QButtonGroup(dialog)
    group.setExclusive(True)
    radios: dict[str, QRadioButton] = {}
    ordered_keys: list[str] = []
    for label, key, kind in choices:
        radio = QRadioButton(label)
        radio.setProperty("kind", kind)
        radio.setCursor(Qt.CursorShape.PointingHandCursor)
        group.addButton(radio)
        layout.addWidget(radio)
        radios[key] = radio
        ordered_keys.append(key)
    selected_key = default_key if default_key in radios else (
        ordered_keys[0] if ordered_keys else None
    )
    if selected_key is not None:
        radios[selected_key].setChecked(True)

    button_row = QHBoxLayout()
    button_row.addStretch(1)
    accept = QPushButton(accept_text)
    accept.setProperty("kind", "primary")
    accept.setCursor(Qt.CursorShape.PointingHandCursor)
    accept.setDefault(True)
    accept.setAutoDefault(True)
    accept.clicked.connect(dialog.accept)
    button_row.addWidget(accept)
    button_row.addStretch(1)
    layout.addLayout(button_row)

    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    for key, radio in radios.items():
        if radio.isChecked():
            return key
    return None


def ask_confirm(parent: QWidget | None, title: str, text: str, *,
                accept_text: str = "Да", reject_text: str = "Отмена",
                accept_kind: str = "primary") -> bool:
    """Ask a yes/no question with centred, clearly separated buttons.

    Returns ``True`` when the accepting button was clicked.  The rejecting
    button is the default and the Escape action, so an accidental Enter/Esc
    never performs the dangerous action.
    """
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(text)
    reject = box.addButton(reject_text, QMessageBox.ButtonRole.RejectRole)
    reject.setProperty("kind", "ghost")
    accept = box.addButton(accept_text, QMessageBox.ButtonRole.AcceptRole)
    accept.setProperty("kind", accept_kind)
    box.setDefaultButton(reject)
    box.setEscapeButton(reject)
    _prepare(box)
    box.exec()
    return box.clickedButton() is accept
