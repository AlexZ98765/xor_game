"""Application entry point and main window wiring."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QStackedWidget

from . import dialogs
from .audio import SoundEngine
from .editor import EditorPage
from .game import GamePage
from .help import HelpPage
from .icon import make_app_icon
from .levelkit import MapFileError, load_map_file, renumber, validate_level
from .maps import MapImageError, hard_levels as load_hard_levels, load_levels
from .menu import LevelSelectPage, MenuPage
from .storage import SaveData
from .theme import apply_theme


class MainWindow(QMainWindow):
    def __init__(self, levels=None, save: SaveData | None = None,
                 audio: SoundEngine | None = None,
                 custom_levels=None, custom_index: int = 0,
                 hard_levels=None):
        super().__init__()
        self.setWindowTitle("XOR — современный ремейк")
        self.setWindowIcon(make_app_icon())
        self.resize(1340, 900)
        self.setMinimumSize(1340, 900)

        self.builtin_levels = list(levels if levels is not None else load_levels())
        self.hard_levels = (dict(hard_levels) if hard_levels is not None
                            else load_hard_levels())
        self.levels = self.builtin_levels
        self.custom_mode = False
        self._custom_set: list | None = None
        self.save = save if save is not None else SaveData()
        self.save.set_level_versions(
            {lv.number: lv.version for lv in self.builtin_levels},
            {number: lv.version for number, lv in self.hard_levels.items()},
        )
        self.audio = audio if audio is not None else SoundEngine(
            enabled=bool(self.save.settings.get("sound", True))
        )
        self._help_back = "menu"
        self._last_open_dir: str | None = None

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.menu = MenuPage(self.save, self.audio,
                             hard_levels=self.hard_levels)
        self.levels_page = LevelSelectPage(
            self.builtin_levels, self.save, self.audio,
            hard_levels=self.hard_levels)
        self.game = GamePage(self.builtin_levels, self.save, self.audio)
        self.game.set_hard_levels(self.hard_levels)
        self.help_page = HelpPage(self.audio, save=self.save)
        self.editor = EditorPage(self.audio, save=self.save)
        # The generator screen (generator_ui.GeneratorPage) is intentionally
        # not connected to the main window right now: map generation remains
        # available as lab/CLI code only.
        for page in (self.menu, self.levels_page, self.game, self.help_page,
                     self.editor):
            self.stack.addWidget(page)

        self.menu.play_requested.connect(self._continue_game)
        self.menu.levels_requested.connect(lambda: self._show_levels(False))
        self.menu.help_requested.connect(lambda: self._show_help("menu"))
        self.menu.editor_requested.connect(self._show_editor)
        self.menu.open_requested.connect(self._open_maps_from_menu)
        self.menu.quit_requested.connect(self.close)

        self.levels_page.back_requested.connect(self._show_menu)
        self.levels_page.level_chosen.connect(self._on_level_chosen)

        self.game.levels_requested.connect(self._on_game_levels)
        self.game.menu_requested.connect(self._show_menu)
        self.game.help_requested.connect(lambda: self._show_help("game"))
        self.game.editor_requested.connect(self._return_to_editor)

        self.help_page.back_requested.connect(self._help_back_action)

        self.editor.back_requested.connect(self._show_menu)
        self.editor.play_requested.connect(self._play_editor_levels)

        if custom_levels:
            self._play_custom_levels(custom_levels, custom_index)
        else:
            self._show_menu()

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------
    def _active_editor_has_unsaved_changes(self) -> bool:
        page = self.stack.currentWidget()
        if page is self.editor:
            return bool(self.editor.dirty)
        in_game = page is self.game or (
            page is self.help_page and self._help_back == "game"
        )
        if in_game and self.game.from_editor:
            return bool(self.editor.dirty or self.game._edited_level_numbers)
        return False

    def closeEvent(self, event):
        if self._active_editor_has_unsaved_changes():
            if not self.editor.confirm_discard_changes(
                    self, closing_app=True, force=True):
                event.ignore()
                return
        # Editor undo/redo history is session-only and never survives closing
        # the application (nor is it written into the encrypted save file).
        self.editor.clear_undo_history()
        self.game._stop_autorepeat()
        super().closeEvent(event)

    def _show_menu(self) -> None:
        self.menu.refresh()
        self.stack.setCurrentWidget(self.menu)

    def _show_levels(self, custom: bool | None = None) -> None:
        """Show level select: the built-in 15 levels or the active custom pack."""
        want_custom = bool(custom) and bool(self._custom_set)
        if want_custom:
            self.custom_mode = True
            self.levels = self._custom_set
            self.levels_page.set_levels(self._custom_set, custom=True)
        else:
            self.custom_mode = False
            self.levels = self.builtin_levels
            self.levels_page.set_levels(self.builtin_levels, custom=False)
        self.levels_page.refresh()
        self.stack.setCurrentWidget(self.levels_page)

    def _on_game_levels(self) -> None:
        self._show_levels(self.custom_mode)

    def _show_help(self, origin: str) -> None:
        self._help_back = origin
        self.help_page.set_back_text("‹  К игре" if origin == "game" else "‹  В меню")
        self.help_page.refresh_visibility()
        self.stack.setCurrentWidget(self.help_page)

    def _show_editor(self) -> None:
        self.editor.audio.play("click")
        self.editor.refresh_visibility()
        self.stack.setCurrentWidget(self.editor)

    def _open_maps_from_menu(self) -> None:
        """Pick a saved user map pack from the main menu and start playing it."""
        start_dir = (self._last_open_dir
                     or getattr(self.editor, "_last_dir", str(Path.cwd())))
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть карты XOR", start_dir,
            "Карты XOR (*.json *.xormap *.py *.txt *.map);;Все файлы (*)",
        )
        if not path:
            return
        folder = str(Path(path).parent)
        self._last_open_dir = folder
        self.editor._last_dir = folder
        try:
            levels = load_map_file(path)
        except MapFileError as exc:
            dialogs.show_warning(self, "Не удалось открыть карты", str(exc))
            return
        # Same custom-map flow as an editor launch (the overlay menus keep the
        # "Вернуться в редактор" button), but the game header hides that
        # button.  On success the same pack is loaded into the editor so the
        # return path lands on the maps that are being played.
        if not self._play_custom_levels(levels, 0, from_editor=False, editor_return=True):
            return
        self.editor.set_pack(levels, 0, source=Path(path).name,
                             file_path=path)

    def _return_to_editor(self, payload=None) -> None:
        """Return to the editor after playing a map launched from it."""
        self._show_editor()
        if payload:
            self.editor.apply_game_layouts(payload.get("changes", ()))
        self.editor._refresh_validation()
        self.editor.setFocus()

    def _help_back_action(self) -> None:
        if self._help_back == "game" and self.game.state is not None:
            self.stack.setCurrentWidget(self.game)
            self.game.setFocus()
            if not self.game.overlay.isVisible() and self.game.state.status == "playing":
                self.game._show_pause()
        else:
            self._show_menu()

    def _use_builtin_levels(self) -> None:
        if self.custom_mode or self.game.custom or self.levels is not self.builtin_levels:
            self.custom_mode = False
            self.levels = self.builtin_levels
            self.game.set_levels(self.builtin_levels, custom=False)
            if self._custom_set is None:
                self.levels_page.set_levels(self.builtin_levels, custom=False)

    def _continue_game(self) -> None:
        self._start_level(self.save.start_level(), hard=False)

    def _on_level_chosen(self, number: int, hard: bool = False) -> None:
        if self.custom_mode:
            if not self.levels:
                return
            n = max(1, min(len(self.levels), int(number)))
            self.game.start_level(n)
            self.stack.setCurrentWidget(self.game)
            self.game.setFocus()
        else:
            if not hard and not self.save.is_unlocked(number):
                return
            self._start_level(number, hard=hard)

    def _start_level(self, number: int, hard: bool = False) -> None:
        self._use_builtin_levels()
        if not self.levels:
            return
        number = max(1, min(len(self.levels), int(number)))
        if not hard and not self.save.is_unlocked(number):
            return
        self.game.start_level(number, hard=hard)
        self.stack.setCurrentWidget(self.game)
        self.game.setFocus()

    def _play_editor_levels(self, levels, index: int = 0) -> bool:
        """Launch a map pack from the editor (adds a return-to-editor path)."""
        return self._play_custom_levels(levels, index, from_editor=True)

    def _play_custom_levels(self, levels, index: int = 0,
                            from_editor: bool = False,
                            editor_return: bool | None = None) -> bool:
        """Launch a custom/generated map pack (validated before start)."""
        pack = renumber([lv for lv in levels])
        if not pack:
            return False
        for i, lv in enumerate(pack):
            v = validate_level(lv, check_gravity=True)
            if not v.ok:
                dialogs.show_warning(
                    self, "Карта не готова",
                    f"Карта {i + 1} «{lv.title}»:\n" + "\n".join(v.errors[:5]),
                )
                return False
        try:
            start = max(0, min(len(pack) - 1, int(index)))
        except (TypeError, ValueError):
            start = 0
        self._custom_set = pack
        self.levels = pack
        self.custom_mode = True
        self.game.set_levels(pack, custom=True, from_editor=from_editor,
                             editor_return=editor_return)
        self.levels_page.set_levels(pack, custom=True)
        self.game.start_level(start + 1)
        self.stack.setCurrentWidget(self.game)
        self.game.setFocus()
        return True


def _extract_option(args: list[str], name: str) -> str | None:
    """Remove ``name value`` (or a bare ``name``) from ``args``."""
    if name in args:
        idx = args.index(name)
        if idx + 1 < len(args):
            value = args[idx + 1]
            del args[idx:idx + 2]
            return value
        args.pop(idx)
    return None


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    map_path = _extract_option(args, "--map")
    custom_path = _extract_option(args, "--custom")

    app = QApplication(args)
    app.setApplicationName("XOR Clone")
    app.setApplicationDisplayName("XOR — современный ремейк")
    app.setOrganizationName("XORClone")
    app.setWindowIcon(make_app_icon())
    apply_theme(app)

    try:
        # By default the levels come from the embedded dictionary
        # (xorclone/level_data.py), so no XOR.png is needed next to the EXE.
        # "--map path" parses a map sheet directly instead.
        levels = load_levels(map_path)
    except MapImageError as exc:
        dialogs.show_error(
            None, "XOR — не удалось загрузить карты",
            f"{exc}\n\nБез параметра --map уровни берутся из встроенного словаря. "
            f"Чтобы разобрать другой лист карт: python main.py --map путь\\к\\XOR.png",
        )
        return 1
    except Exception as exc:  # pragma: no cover - defensive
        dialogs.show_error(None, "XOR — ошибка запуска", str(exc))
        return 1

    custom_levels = None
    if custom_path:
        try:
            custom_levels = load_map_file(custom_path)
        except MapFileError as exc:
            dialogs.show_error(
                None, "XOR — не удалось открыть набор карт",
                f"{exc}\n\nПоддерживаются JSON-наборы, Python-модули с LEVEL_MAPS "
                f"и текстовые карты 32×32.",
            )
            return 1
        for i, lv in enumerate(custom_levels):
            v = validate_level(lv, check_gravity=True)
            if not v.ok:
                dialogs.show_error(
                    None, "XOR — карта не готова",
                    f"Карта {i + 1} «{lv.title}» ({Path(custom_path).name}):\n"
                    + "\n".join(v.errors[:5]),
                )
                return 1
        custom_levels = renumber(custom_levels)

    window = MainWindow(levels=levels, custom_levels=custom_levels, custom_index=0)
    window.show()
    return app.exec()
