"""Единый реестр объектов карты: идентификаторы и отображаемые имена.

Это единственное место, где хранятся имена объектов.  Остальной код
ссылается на объекты по идентификатору (символу карты) и получает имя
через :func:`object_name`, поэтому переименование объекта выполняется
только здесь.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ObjectSpec:
    """Описание объекта: идентификатор (символ карты) и его имя."""

    id: str
    name: str


# Порядок совпадает с порядком объектов в палитре редактора.
OBJECTS: tuple[ObjectSpec, ...] = (
    ObjectSpec(".", "Пол (пусто)"),
    ObjectSpec("#", "Кирпичная стена"),
    ObjectSpec("!", "Сломанная стена"),
    ObjectSpec("m", "Счастливая маска"),
    ObjectSpec("x", "Маска-переключатель"),
    ObjectSpec("t", "Фрагмент карты"),
    ObjectSpec("*", "Солнышко"),
    ObjectSpec("G", "Выход"),
    ObjectSpec("g", "H-поле (голубое)"),
    ObjectSpec("w", "V-поле (зелёное)"),
    ObjectSpec("s", "Рыба"),
    ObjectSpec("c", "Курица"),
    ObjectSpec("r", "Стриж"),
    ObjectSpec("u", "Ёж"),
    ObjectSpec("b", "Бомба"),
    ObjectSpec("p", "Динамит"),
    ObjectSpec("h", "Баллон"),
    ObjectSpec("q", "Реактив"),
    ObjectSpec("e", "Петарда"),
    ObjectSpec("F", "Фейерверк"),
    ObjectSpec("d", "Кукла"),
    ObjectSpec("i", "Каменный истукан"),
    ObjectSpec("L", "Рычаг"),
    ObjectSpec("o", "Нажимная плита"),
    ObjectSpec("n", "Ворота"),
    ObjectSpec("N", "Барьер"),
    ObjectSpec(">", "Турникет вправо"),
    ObjectSpec("<", "Турникет влево"),
    ObjectSpec("^", "Турникет вверх"),
    ObjectSpec("v", "Турникет вниз"),
    ObjectSpec("z", "Чёрная дыра"),
    ObjectSpec("f", "X-поле"),
    ObjectSpec("l", "Стеклянный забор"),
    ObjectSpec("K", "Кристалл"),
    ObjectSpec("O", "Обсидиан"),
    ObjectSpec("T", "Телепорт"),
    ObjectSpec("P", "Портал"),
    ObjectSpec("A", "Квестор (A)"),
    ObjectSpec("B", "Магус (B)"),
    ObjectSpec("X", "Сюрприз (чёрный ящик)"),
)

# Редакторский оверлей: не входит в TILE_ORDER/TILE_NAMES, но имеет имя.
DENSE_FOG = ObjectSpec("~", "Густой туман")

ALL_OBJECTS: tuple[ObjectSpec, ...] = OBJECTS + (DENSE_FOG,)
OBJECT_IDS: tuple[str, ...] = tuple(obj.id for obj in OBJECTS)
OBJECT_NAMES: dict[str, str] = {obj.id: obj.name for obj in OBJECTS}
OBJECTS_BY_ID: dict[str, ObjectSpec] = {obj.id: obj for obj in ALL_OBJECTS}


def object_spec(object_id: str) -> ObjectSpec | None:
    spec = OBJECTS_BY_ID.get(object_id)
    if spec is None:
        return None
    if object_id in OBJECT_NAMES:
        return ObjectSpec(object_id, OBJECT_NAMES[object_id])
    return spec


def object_name(object_id: str, default: str | None = None) -> str:
    """Вернуть имя объекта по идентификатору."""
    if object_id in OBJECT_NAMES:
        return OBJECT_NAMES[object_id]
    if object_id == DENSE_FOG.id:
        return DENSE_FOG.name
    return object_id if default is None else default


def object_short_name(object_id: str) -> str:
    """Имя без уточнения в скобках (например, «Квестор» для ``A``)."""
    return object_name(object_id).split(" (", 1)[0].strip()


def object_choice_label(object_id: str) -> str:
    """Подпись для выпадающего списка: идентификатор и имя."""
    return f"{object_id} — {object_name(object_id)}"
