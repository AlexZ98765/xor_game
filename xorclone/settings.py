"""Settings dialog with tabs."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QTabWidget, QWidget,
    QLabel, QSlider, QGridLayout, QPushButton, QScrollArea,
    QCheckBox, QRadioButton, QButtonGroup, QGroupBox
)

from . import theme
from .audio import VOLUMES, SoundEngine
from .storage import SaveData

class SettingsDialog(QDialog):
    def __init__(self, save: SaveData, audio: SoundEngine, parent=None):
        super().__init__(parent)
        self.save = save
        self.audio = audio
        self.setWindowTitle("Настройки")
        self.setModal(True)
        self.resize(560, 680)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {theme.BG};
                color: {theme.TEXT};
            }}
            QTabWidget::pane {{
                border: 1px solid {theme.BORDER};
                border-radius: 8px;
                background-color: {theme.PANEL};
            }}
            QTabBar::tab {{
                background-color: {theme.PANEL};
                color: {theme.MUTED};
                padding: 10px 20px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                margin-right: 2px;
                font-weight: 600;
            }}
            QTabBar::tab:selected {{
                background-color: {theme.BG};
                color: {theme.CYAN};
            }}
            QSlider::groove:horizontal {{
                border: 1px solid {theme.BORDER};
                height: 6px;
                background: {theme.PANEL};
                border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                background: {theme.CYAN};
                border: 1px solid {theme.CYAN};
                width: 16px;
                margin: -6px 0;
                border-radius: 8px;
            }}
            QSlider::sub-page:horizontal {{
                background: {theme.CYAN};
                border-radius: 3px;
            }}
            QGroupBox {{
                font-weight: 600;
                border: 1px solid {theme.BORDER};
                border-radius: 6px;
                margin-top: 12px;
                padding-top: 16px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
                color: {theme.CYAN};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        tabs = QTabWidget()
        tabs.addTab(self._create_sound_tab(), "Звук")
        tabs.addTab(self._create_system_tab(), "Система")
        layout.addWidget(tabs)

        btn_close = QPushButton("Закрыть")
        btn_close.setProperty("kind", "primary")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

    def _create_sound_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(20)

        game_sounds = {
            "move": ("Перемещение", 3), "blocked": ("Препятствие", 14),
            "swap": ("Смена щита", 72), "collect": ("Сбор маски", 83),
            "map": ("Сбор фрагмента карты", 83), "explode": ("Взрыв", 100),
            "death": ("Уничтожение щита", 86), "toggle": ("Переключение стен", 72),
            "teleport": ("Телепорт", 79), "win": ("Победа", 90),
            "fail": ("Поражение", 79), "slide": ("Скольжение", 7),
            "impact": ("Столкновение", 9), "sizzle": ("Разрушение поля", 3),
        }
        ui_sounds = {
            "click": ("Общий интерфейс", 55), "undo": ("Отмена хода (Z)", 55),
            "menu_click": ("Клики в меню", 55),
        }

        volumes = self.save.settings.get("volumes", {})
        content_layout.addWidget(self._create_group("Внутриигровые звуки", game_sounds, volumes))
        content_layout.addWidget(self._create_group("Интерфейс и меню", ui_sounds, volumes))

        scroll.setWidget(content)
        layout.addWidget(scroll)

        btn_reset = QPushButton("Сбросить громкость по умолчанию")
        btn_reset.setProperty("kind", "ghost")
        btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)

        def reset_volumes():
            all_sounds = {**game_sounds, **ui_sounds}
            for k in all_sounds.keys():
                self.save.set_volume(k, 1.0)
                self.audio.set_volume(k, 1.0)
            for group in content.findChildren(QGridLayout):
                for row in range(group.rowCount()):
                    slider_item = group.itemAtPosition(row, 1)
                    lbl_item = group.itemAtPosition(row, 2)
                    if slider_item and lbl_item:
                        slider = slider_item.widget()
                        lbl = lbl_item.widget()
                        if slider and lbl:
                            slider.setValue(100)
                            lbl.setText("100%")
        btn_reset.clicked.connect(reset_volumes)
        layout.addWidget(btn_reset, alignment=Qt.AlignmentFlag.AlignLeft)
        return widget

    def _create_group(self, title: str, sounds: dict, volumes: dict) -> QWidget:
        group = QWidget()
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(0, 0, 0, 0)
        group_layout.setSpacing(12)

        header = QLabel(title)
        header.setStyleSheet(f"color: {theme.CYAN}; font-size: 15px; font-weight: 700; letter-spacing: 0.5px; padding: 8px 0; border-bottom: 1px solid {theme.BORDER};")
        group_layout.addWidget(header)

        grid = QGridLayout()
        grid.setContentsMargins(0, 8, 0, 0)
        grid.setVerticalSpacing(14)
        grid.setHorizontalSpacing(16)

        for row, (key, (display_name, default_percent)) in enumerate(sounds.items()):
            label = QLabel(display_name)
            label.setStyleSheet(f"color: {theme.TEXT}; font-size: 14px; font-weight: 500;")

            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, 200)
            current_percent = int(volumes.get(key, 1.0) * 100)
            slider.setValue(current_percent)

            val_label = QLabel(f"{current_percent}%")
            val_label.setStyleSheet(f"color: {theme.CYAN}; font-size: 14px; font-weight: bold; min-width: 45px;")
            val_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            def make_handler(k, lbl):
                def on_value_changed(val):
                    lbl.setText(f"{val}%")
                    self.save.set_volume(k, val / 100.0)
                    self.audio.set_volume(k, val / 100.0)
                return on_value_changed

            slider.valueChanged.connect(make_handler(key, val_label))
            grid.addWidget(label, row, 0)
            grid.addWidget(slider, row, 1)
            grid.addWidget(val_label, row, 2)

        grid.setColumnStretch(1, 1)
        group_layout.addLayout(grid)
        return group

    def _create_system_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        self.chk_cache = QCheckBox("Кэшировать тайлы (увеличивает производительность)")
        self.chk_cache.setStyleSheet(f"color: {theme.TEXT}; font-size: 15px; font-weight: 600;")
        self.chk_cache.setChecked(self.save.settings.get("cache_tiles", False))
        layout.addWidget(self.chk_cache)

        self.quality_group = QGroupBox("Режим кэширования")
        self.quality_layout = QVBoxLayout(self.quality_group)
        self.quality_layout.setSpacing(12)

        self.quality_btn_group = QButtonGroup(self)

        self.radio_high = QRadioButton("Высокое качество (без потери визуала, умеренный прирост скорости)")
        self.radio_high.setStyleSheet(f"color: {theme.TEXT}; font-size: 14px;")
        self.radio_high.setChecked(self.save.settings.get("cache_quality", "high") == "high")

        self.radio_low = QRadioButton("Низкое качество (максимальная скорость, возможно лёгкое размытие)")
        self.radio_low.setStyleSheet(f"color: {theme.TEXT}; font-size: 14px;")
        self.radio_low.setChecked(self.save.settings.get("cache_quality", "high") == "low")

        self.quality_btn_group.addButton(self.radio_high)
        self.quality_btn_group.addButton(self.radio_low)

        self.quality_layout.addWidget(self.radio_high)
        self.quality_layout.addWidget(self.radio_low)
        layout.addWidget(self.quality_group)

        def toggle_quality(enabled: bool):
            self.quality_group.setEnabled(enabled)
            self.save.set_cache_settings(enabled, "high" if self.radio_high.isChecked() else "low")
            if hasattr(self.parent(), "notify_cache_settings_changed"):
                self.parent().notify_cache_settings_changed()

        self.chk_cache.toggled.connect(toggle_quality)
        self.radio_high.toggled.connect(lambda: self.save.set_cache_settings(self.chk_cache.isChecked(), "high"))
        self.radio_low.toggled.connect(lambda: self.save.set_cache_settings(self.chk_cache.isChecked(), "low"))

        toggle_quality(self.chk_cache.isChecked())
        layout.addStretch(1)

        info = QLabel("Изменения вступают в силу немедленно. Если игра начала тормозить, попробуйте отключить кэш или сменить режим качества.")
        info.setWordWrap(True)
        info.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-style: italic;")
        layout.addWidget(info)

        return widget