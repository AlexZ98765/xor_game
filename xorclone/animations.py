"""Registry of all UI animations and the "disable animations" policy.

Every animation in the application is listed in ``ANIMATIONS`` with an
``always_on`` flag (флаг «всегда_включено»):

* ``always_on = True``  — the animation keeps running even when the user has
  enabled "Отключить анимацию" in the system settings;
* ``always_on = False`` — the animation is turned off by that setting.

Use :func:`enabled` everywhere instead of inspecting the settings directly, so
the ``always_on`` rule stays in one place.
"""

from __future__ import annotations

from typing import Any

from . import config

# Ключи стабильные; флаги always_on задаются в xorclone/config.py.
ANIMATIONS: dict[str, dict[str, Any]] = {
    "menu_backdrop": {
        "title": "Фон главного меню",
        "description": "Плавающие световые пятна и медленное движение фона меню.",
        "always_on": config.ANIMATION_ALWAYS_ON["menu_backdrop"],
    },
    "board_tiles": {
        "title": "Фоновая анимация тайлов",
        "description": (
            "Волны H-поля, покачивание ромбов V-поля, телепорты, выход, "
            "маски, рыбы, курицы, бомбы, куклы и фрагменты карты."
        ),
        "always_on": config.ANIMATION_ALWAYS_ON["board_tiles"],
    },
    "board_shield": {
        "title": "Пульсация щита",
        "description": "Мягкое свечение активного щита на игровом поле.",
        "always_on": config.ANIMATION_ALWAYS_ON["board_shield"],
    },
    "board_slide": {
        "title": "Скольжение объектов",
        "description": (
            "Плавное перемещение рыб, куриц, бомб, кукол и щита между клетками "
            "после хода."
        ),
        "always_on": config.ANIMATION_ALWAYS_ON["board_slide"],
    },
    "board_camera": {
        "title": "Переезд зума",
        "description": (
            "Плавное перемещение окна зума (8×8 и 16×16) за активным щитом "
            "на соседнюю клетку вместо рывка."
        ),
        "always_on": config.ANIMATION_ALWAYS_ON["board_camera"],
    },
    "board_explosion": {
        "title": "Взрывы",
        "description": "Ударная волна, пламя и искры при взрыве бомбы.",
        "always_on": config.ANIMATION_ALWAYS_ON["board_explosion"],
    },
    "board_effects": {
        "title": "Эффекты событий",
        "description": (
            "Вспышки сбора масок и фрагментов, лучи телепорта, кольца смерти, "
            "разрушения полей, смены щита и победы."
        ),
        "always_on": config.ANIMATION_ALWAYS_ON["board_effects"],
    },
    "win_overlay_delay": {
        "title": "Задержка окна победы",
        "description": (
            "Пауза 700 мс перед показом окна победы, чтобы успел проиграть "
            "победный эффект."
        ),
        "always_on": config.ANIMATION_ALWAYS_ON["win_overlay_delay"],
    },
}


def enabled(name: str, animations_enabled: bool) -> bool:
    """Return whether animation ``name`` should run right now.

    ``animations_enabled`` is the user's "Анимация включена" preference.
    When it is ``False`` only animations with ``always_on=True`` stay active;
    the setting never disables them.
    """
    if name not in ANIMATIONS:
        raise KeyError(f"unknown animation: {name}")
    spec = ANIMATIONS[name]
    return bool(animations_enabled) or bool(spec.get("always_on", False))


__all__ = ["ANIMATIONS", "enabled"]
