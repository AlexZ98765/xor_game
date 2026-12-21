"""Visual language of the XOR clone: palette, fonts and global stylesheet.

Everything is drawn programmatically (no bitmap assets besides ``XOR.png``)
so the interface stays crisp on any DPI.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
BG = "#070b16"
BG_DEEP = "#04070f"
PANEL = "#101728"
PANEL_2 = "#0c1222"
PANEL_HI = "#16203a"
BORDER = "#233154"
TEXT = "#eaf0ff"
MUTED = "#8592b3"
DIM = "#5a6685"

CYAN = "#3ee6ff"
SKY = "#4d9bff"
VIOLET = "#8f7bff"
PINK = "#ff5fc8"
GREEN = "#5dffa0"
AMBER = "#ffd166"
ORANGE = "#ff9a4d"
RED = "#ff5c7a"

ACCENT = CYAN


def qc(hex_color: str, alpha: float = 1.0) -> QColor:
    c = QColor(hex_color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def ui_font(px: int, weight: QFont.Weight = QFont.Weight.Normal,
            spacing: float = 0.0) -> QFont:
    f = QFont()
    f.setFamilies(["Segoe UI", "Inter", "SF Pro Display", "Roboto", "Arial"])
    f.setPixelSize(px)
    f.setWeight(weight)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


MONO_FONT = ["Cascadia Mono", "Consolas", "JetBrains Mono", "Menlo", "Courier New"]


def mono_font(px: int, weight: QFont.Weight = QFont.Weight.DemiBold,
              spacing: float = 0.0) -> QFont:
    f = QFont()
    f.setFamilies(MONO_FONT)
    f.setPixelSize(px)
    f.setWeight(weight)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


# ---------------------------------------------------------------------------
# Global application style
# ---------------------------------------------------------------------------
STYLESHEET = f"""
* {{
    outline: none;
}}
QWidget {{
    color: {TEXT};
    font-family: "Segoe UI", "Inter", "Roboto", "Arial";
    font-size: 14px;
}}
QToolTip {{
    background-color: {PANEL_HI};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 8px;
}}
QPushButton {{
    border: none;
    background: transparent;
}}
QPushButton[kind="primary"] {{
    color: #04121c;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {CYAN}, stop:1 {SKY});
    border-radius: 14px;
    padding: 5px 24px;
    font-size: 16px;
    font-weight: 700;
    letter-spacing: 0.6px;
}}
QPushButton[kind="primary"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7df0ff, stop:1 #74b4ff);
}}
QPushButton[kind="primary"]:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1fc6e0, stop:1 #2f7fe0);
}}
QPushButton[kind="secondary"] {{
    color: {TEXT};
    background: rgba(30, 44, 82, 0.72);
    border: 1px solid {BORDER};
    border-radius: 14px;
    padding: 5px 22px;
    font-size: 15px;
    font-weight: 600;
    letter-spacing: 0.4px;
}}
QPushButton[kind="secondary"]:hover {{
    background: rgba(44, 64, 118, 0.85);
    border-color: rgba(120, 170, 255, 0.55);
}}
QPushButton[kind="secondary"]:pressed {{
    background: rgba(24, 36, 68, 0.95);
}}
QPushButton[kind="ghost"] {{
    color: {TEXT};
    background: rgba(24, 36, 68, 0.45);
    border: 1px solid rgba(120, 150, 220, 0.22);
    border-radius: 12px;
    padding: 5px 16px;
    font-size: 14px;
    font-weight: 600;
}}
QPushButton[kind="ghost"]:hover {{
    background: rgba(44, 66, 122, 0.65);
    border-color: rgba(120, 190, 255, 0.55);
}}
QPushButton[kind="ghost"]:pressed {{
    background: rgba(22, 34, 64, 0.9);
}}
QPushButton[kind="ghost"]:disabled {{
    color: {DIM};
    background: rgba(20, 28, 48, 0.4);
    border-color: rgba(80, 100, 150, 0.15);
}}
QPushButton[kind="danger"] {{
    color: #ffdbe3;
    background: rgba(120, 32, 56, 0.55);
    border: 1px solid rgba(255, 100, 130, 0.45);
    border-radius: 12px;
    padding: 5px 16px;
    font-size: 14px;
    font-weight: 600;
}}
QPushButton[kind="danger"]:hover {{
    background: rgba(168, 44, 74, 0.72);
    border-color: rgba(255, 140, 160, 0.7);
}}
QPushButton[kind="back"] {{
    color: {TEXT};
    background: rgba(24, 36, 68, 0.55);
    border: 1px solid rgba(120, 150, 220, 0.25);
    border-radius: 12px;
    padding: 5px 14px;
    font-size: 14px;
    font-weight: 600;
}}
QPushButton[kind="back"]:hover {{
    background: rgba(44, 66, 122, 0.75);
    border-color: rgba(120, 190, 255, 0.6);
}}
QPushButton[kind="pad"] {{
    color: {TEXT};
    background: rgba(24, 36, 68, 0.75);
    border: 1px solid rgba(110, 145, 220, 0.28);
    border-radius: 14px;
    font-size: 19px;
    font-weight: 700;
}}
QPushButton[kind="pad"]:hover {{
    background: rgba(46, 74, 136, 0.9);
    border-color: rgba(80, 220, 255, 0.75);
    color: #ffffff;
}}
QPushButton[kind="pad"]:pressed {{
    background: rgba(30, 126, 160, 0.9);
    border-color: {CYAN};
}}
QPushButton[kind="pad-swap"] {{
    color: #06121e;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {CYAN}, stop:1 {VIOLET});
    border-radius: 14px;
    font-size: 13px;
    font-weight: 800;
    letter-spacing: 0.5px;
}}
QPushButton[kind="pad-swap"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8af2ff, stop:1 #b3a4ff);
}}
QPushButton[kind="link"] {{
    color: {CYAN};
    background: transparent;
    border: none;
    padding: 6px 2px;
    font-size: 13px;
    font-weight: 600;
    text-align: left;
}}
QPushButton[kind="link"]:hover {{
    color: #9bf3ff;
}}
QDialogButtonBox {{
    qproperty-centerButtons: true;
}}
QMessageBox {{
    background-color: {PANEL_2};
}}
QMessageBox QLabel {{
    color: {TEXT};
    font-size: 13px;
    font-weight: 600;
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 4px 0;
}}
QScrollBar::handle:vertical {{
    background: rgba(110, 140, 210, 0.45);
    border-radius: 5px;
    min-height: 36px;
}}
QScrollBar::handle:vertical:hover {{
    background: rgba(110, 190, 255, 0.7);
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(BG))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Base, QColor(PANEL_2))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(PANEL))
    pal.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Button, QColor(PANEL))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(CYAN))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#04121c"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(PANEL_HI))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    app.setPalette(pal)
    app.setFont(ui_font(14))
    app.setStyleSheet(STYLESHEET)
