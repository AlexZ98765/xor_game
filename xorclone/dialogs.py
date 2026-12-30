"""Modal message boxes and confirmations styled to match the application.

Standard ``QMessageBox`` static helpers squeeze their buttons to the lower
right corner and show English "Yes/No" labels.  These helpers build the box
manually: Russian captions, kind-based button styles and a centred button row.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialogButtonBox, QMessageBox, QPushButton, QWidget

from . import theme

DIALOG_STYLE = (
    f"QMessageBox {{ background-color: {theme.PANEL_2}; }}"
    f"QMessageBox QLabel {{ color: {theme.TEXT}; font-size: 13px; font-weight: 600;"
    " background: transparent; }"
    "QDialogButtonBox { qproperty-centerButtons: true; }"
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
               default_key: str | None = None) -> str | None:
    """Ask a question with several custom buttons.

    ``choices`` is a list of ``(label, key, kind)`` tuples.  Returns the key
    of the clicked button, or ``None`` if the dialog was closed without a
    choice (e.g. via the window close button or Escape).
    """
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(text)
    button_keys: dict[QPushButton, str] = {}
    default_button = None
    for label, key, kind in choices:
        btn = box.addButton(label, QMessageBox.ButtonRole.ActionRole)
        btn.setProperty("kind", kind)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        button_keys[btn] = key
        if default_key is not None and key == default_key:
            default_button = btn
    if default_button is not None:
        box.setDefaultButton(default_button)
    _prepare(box)
    box.exec()
    return button_keys.get(box.clickedButton())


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
