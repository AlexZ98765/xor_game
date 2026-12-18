"""Application entry point and main window wiring."""

from __future__ import annotations

import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QStackedWidget

from . import tiles
from .audio import SoundEngine
from .game import GamePage
from .help import HelpPage
from .maps import DEFAULT_IMAGE, LEVEL_COUNT, MapImageError, extract_levels
from .menu import LevelSelectPage, MenuPage
from .storage import SaveData
from .theme import apply_theme


def make_app_icon() -> QIcon:
    """Small painted shield icon so the app has a proper window/taskbar icon."""
    icon = QIcon()
    for size in (32, 64, 128):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.scale(size / 64.0, size / 64.0)
        bg = QLinearGradient(0.0, 0.0, 64.0, 64.0)
        bg.setColorAt(0.0, QColor("#17254a"))
        bg.setColorAt(1.0, QColor("#0a1022"))
        path = QPainterPath()
        path.addRoundedRect(QRectF(2.0, 2.0, 60.0, 60.0), 15.0, 15.0)
        p.setPen(QColor(90, 140, 240, 110))
        p.setBrush(bg)
        p.drawPath(path)
        p.translate(8.0, 8.0)
        p.scale(2.0, 2.0)
        tiles.draw_shield(p, 0, active=True, t=0.0)
        p.end()
        icon.addPixmap(pm)
    return icon


class MainWindow(QMainWindow):
    def __init__(self, levels=None, save: SaveData | None = None,
                 audio: SoundEngine | None = None):
        super().__init__()
        self.setWindowTitle("XOR — современный ремейк")
        self.setWindowIcon(make_app_icon())
        self.resize(1340, 900)
        self.setMinimumSize(1180, 840)

        self.levels = levels if levels is not None else extract_levels()
        self.save = save if save is not None else SaveData()
        self.audio = audio if audio is not None else SoundEngine(
            enabled=bool(self.save.settings.get("sound", True))
        )
        self._help_back = "menu"

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.menu = MenuPage(self.save, self.audio)
        self.levels_page = LevelSelectPage(self.levels, self.save, self.audio)
        self.game = GamePage(self.levels, self.save, self.audio)
        self.help_page = HelpPage(self.audio)
        for page in (self.menu, self.levels_page, self.game, self.help_page):
            self.stack.addWidget(page)

        self.menu.play_requested.connect(self._continue_game)
        self.menu.levels_requested.connect(self._show_levels)
        self.menu.help_requested.connect(lambda: self._show_help("menu"))
        self.menu.quit_requested.connect(self.close)

        self.levels_page.back_requested.connect(self._show_menu)
        self.levels_page.level_chosen.connect(self._start_level)

        self.game.levels_requested.connect(self._show_levels)
        self.game.menu_requested.connect(self._show_menu)
        self.game.help_requested.connect(lambda: self._show_help("game"))

        self.help_page.back_requested.connect(self._help_back_action)

        self._show_menu()

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------
    def _show_menu(self) -> None:
        self.menu.refresh()
        self.stack.setCurrentWidget(self.menu)

    def _show_levels(self) -> None:
        self.levels_page.refresh()
        self.stack.setCurrentWidget(self.levels_page)

    def _show_help(self, origin: str) -> None:
        self._help_back = origin
        self.help_page.set_back_text("‹  К игре" if origin == "game" else "‹  В меню")
        self.stack.setCurrentWidget(self.help_page)

    def _help_back_action(self) -> None:
        if self._help_back == "game" and self.game.state is not None:
            self.stack.setCurrentWidget(self.game)
            self.game.setFocus()
            if not self.game.overlay.isVisible() and self.game.state.status == "playing":
                self.game._show_pause()
        else:
            self._show_menu()

    def _continue_game(self) -> None:
        self._start_level(self.save.start_level())

    def _start_level(self, number: int) -> None:
        number = max(1, min(LEVEL_COUNT, int(number)))
        self.game.start_level(number)
        self.stack.setCurrentWidget(self.game)
        self.game.setFocus()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    map_path = DEFAULT_IMAGE
    if "--map" in args:
        idx = args.index("--map")
        if idx + 1 < len(args):
            map_path = args[idx + 1]
            del args[idx:idx + 2]

    app = QApplication(args)
    app.setApplicationName("XOR Clone")
    app.setApplicationDisplayName("XOR — современный ремейк")
    app.setOrganizationName("XORClone")
    app.setWindowIcon(make_app_icon())
    apply_theme(app)

    try:
        levels = extract_levels(map_path)
    except MapImageError as exc:
        QMessageBox.critical(
            None, "XOR — не удалось загрузить карты",
            f"{exc}\n\nПоложите файл XOR.png (4500×2468) в папку проекта "
            f"или укажите путь: python main.py --map путь\\к\\XOR.png",
        )
        return 1
    except Exception as exc:  # pragma: no cover - defensive
        QMessageBox.critical(None, "XOR — ошибка запуска", str(exc))
        return 1

    window = MainWindow(levels=levels)
    window.show()
    return app.exec()
