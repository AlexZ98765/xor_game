# XOR — экспериментальная генерация карт (прототип)

Экран «Генератор карт» временно **убран из интерфейса**: кнопки в главном меню и
страницы генератора в `MainWindow` больше нет. Сам код генерации сохранён в проекте —
его можно запускать из командной строки и развивать дальше.

Этот файл — инструкция для экспериментов с прототипом.

## Что где лежит

| Файл | Назначение |
| --- | --- |
| `xorclone/ideas_lab.py` | Витрина прототипа: «Эстафета · Телепорт-эстафета», планировщик механизмов, `showcase_levels` / `export_showcase` и CLI. |
| `xorclone/field_gen.py` | Случайный синтез компактных полевых и кукольных контрапций (поиск + BFS + аудит развилок). |
| `xorclone/generator.py` | Прежний поисковый генератор пяти семейств комнат (`generate_level`, `generate_pack`). Остался рабочим API. |
| `xorclone/generator_ui.py` | Qt-экран генератора (`GeneratorPage`). Код сохранён, но к главному окну сейчас не подключён. |
| `xorclone/solver.py`, `xorclone/engine.py` | Точный BFS-решатель и правила игры; ими проверяется каждый кандидат. |
| `xorclone/levelkit.py` | Форматы наборов карт (`save_map_file`, `load_map_file`), валидация, законы мира. |
| `xorclone/maps.py` | Класс `Level` и встроенные уровни. |

Все наборы сохраняются в обычный JSON-формат XOR и открываются в игре параметром
`--custom`.

## Быстрый старт

Из корня проекта (нужен Python 3.10+ и установленные зависимости):

```powershell
pip install -r requirements.txt
python -m xorclone.ideas_lab --save _tmp/ideas_lab.json --seed 0
python main.py --custom _tmp/ideas_lab.json
```

Или одной командой — сохранить набор и сразу запустить игру:

```powershell
python -m xorclone.ideas_lab --launch --seed 0
```

Без `--save` при `--launch` набор сохраняется в `_tmp/ideas_lab.json`.

Поиск синтезированных комнат занимает **десятки секунд** (обычно 30–90 с для
набора по умолчанию): каждый кандидат проверяется точным BFS, законами мира и
аудитом развилок. В stderr печатается прогресс по комнатам. Повторный запуск с тем
же `seed` даёт тот же набор.

## Что попадает в набор по умолчанию

1. **«Эстафета · Телепорт-эстафета»** — всегда первая карта, не синтезируется.
   Двухзальная связка: кукла-мостик роняет рыбу на бомбу → взрыв открывает сейф с
   `T1`; во втором зале рыба затыкает шахту под `T2`, её роняют через H-поле →
   телепорт → V-полевой шлюз с рыбой, которую сталкивают в яму, затем две маски и
   выход. Контрольные метрики: 47 ходов, 11 логических действий, 6 толчков,
   3 маски.
2. **«Полевые контрапции»** — синтезируются (`--field-count`, по умолчанию 2).
   Комнаты 10×8: 3 рыбы, 2 курицы, кукла, 3 маски, 8–12 кластеров `g`/`w`-полей.
3. **«Кукольные контрапции»** — синтезируются (`--doll-count`, по умолчанию 1).
   Комнаты 9×7: 2 рыбы, 1 курица, 2 куклы, 3 маски, 3–6 полей; оптимальное решение
   обязано хотя бы раз толкнуть куклу.

Каждая синтезированная комната проходит:

- проверку `validate_rows(..., check_gravity=True)` и законов мира (рыба/H-бомба —
  опора снизу, курица/V-бомба — упор слева);
- быстрый префильтр достижимости выхода и всех масок;
- точный BFS: решение существует, минимум ходов в диапазоне 10–60;
- не меньше 8 логических действий в витрине (внутри `field_gen` по умолчанию 6);
- минимум 2 типа объектов в действиях (толчки/падения/бег), не меньше 8 развилок,
  3 ложных решений и 12 ложных веток по аудиту;
- для кукольных комнат — наличие толчка куклы (`push:d`) в оптимальном решении.

Внутри одного набора не повторяются ни точный рисунок действий, ни раскладка
комнат. Разные `seed` используют независимые производные потоки RNG для каждой
комнаты, поэтому наборы отличаются.

## Параметры CLI

```powershell
python -m xorclone.ideas_lab --help
```

| Параметр | Значение |
| --- | --- |
| `--save FILE` | Куда сохранить JSON-набор. |
| `--launch` | После сохранения запустить `main.py --custom` с этим набором. |
| `--seed N` | Зерно генерации (по умолчанию `0`). |
| `--field-count N` | Сколько полевых комнат искать (по умолчанию `2`). |
| `--doll-count N` | Сколько кукольных комнат искать (по умолчанию `1`). |
| `--legacy` | Вместо витрины экспортировать старые 7 механизмов и связки (`export_pack`). |
| `--no-examples` | Только с `--legacy`: не включать 7 отдельных механизмов. |
| `--no-combos` | Только с `--legacy`: не включать двухзальные связки. |
| `--combos N` | Только с `--legacy`: сколько связок добавить (по умолчанию 5). |
| `--max-states N` | Только с `--legacy`: лимит состояний BFS для связок (по умолчанию 150000). |

Без `--save` и `--launch` модуль просто печатает проверенные механизмы, планы
связок и несколько фактических двухзальных композиций (файлы не создаются).

Примеры экспериментов:

```powershell
# только эстафета с телепортом
python -m xorclone.ideas_lab --save _tmp/relay.json --seed 1 --field-count 0 --doll-count 0

# больше полевых комнат
python -m xorclone.ideas_lab --save _tmp/fields.json --seed 7 --field-count 4 --doll-count 0
python main.py --custom _tmp/fields.json

# только кукольные комнаты
python -m xorclone.ideas_lab --save _tmp/dolls.json --seed 3 --field-count 0 --doll-count 2

# старые механизмы и связки
python -m xorclone.ideas_lab --save _tmp/legacy.json --legacy --seed 1 --combos 5
```

Чем больше `--field-count` / `--doll-count`, тем дольше поиск. Если за отведённые
попытки комната не найдена, набор просто получится короче — в прогрессе будет
строка «не найдено».

## Запуск из Python (для экспериментов)

Витрина:

```python
from xorclone.ideas_lab import export_showcase, showcase_levels

levels = showcase_levels(seed=7, field_count=2, doll_count=1,
                         progress=print)
export_showcase("_tmp/exp.json", seed=7, field_count=2, doll_count=1)
```

Только синтез полевых комнат:

```python
from xorclone.field_gen import generate_field_contraptions
from xorclone.levelkit import save_map_file
from xorclone.maps import Level

cands = generate_field_contraptions(1, seed=123, max_tries=300, min_actions=8)
print(cands[0].moves, cands[0].logical_actions, cands[0].action_trace)
save_map_file("_tmp/one_field.json", [Level(1, "Полевая", cands[0].rows)])
```

Кукольные комнаты — аналогично:

```python
from xorclone.field_gen import generate_doll_contraptions

cands = generate_doll_contraptions(1, seed=123, max_tries=300, min_actions=8)
```

Полезные поля `SynthContraption`: `rows`, `moves`, `states`, `logical_actions`,
`action_trace`, `decisions`, `trap_decisions`, `traps`, `object_kinds`, `pushes`,
`doll_pushes`, `masks`, `index` (номер попытки). Порог `min_actions` можно менять,
но качество и время поиска сильно зависят от него.

Скрипт для многострочных экспериментов удобно положить в отдельный файл, например
`_tmp/experiment.py`, и запускать `python _tmp/experiment.py`.

## Прежний генератор пяти семейств (`generator.py`)

Он тоже остался рабочим и вызывается из Python:

```python
from xorclone.generator import generate_pack, levels_of
from xorclone.levelkit import save_map_file

pack = generate_pack(5, "mixed", seed=42)   # 5 проверенных карт
save_map_file("_tmp/gen.json", levels_of(pack))
```

```powershell
python main.py --custom _tmp/gen.json
```

Сложности: `study`, `easy`, `medium`, `hard`, `expert`, `mixed`. Семейства комнат:
`stackgate`, `doll_to_stack`, `chicken_to_stack`, `doll_to_chicken`,
`chicken_to_doll`. Одна карта: `generate_level("medium", seed=42)`. Экран
`GeneratorPage` в `xorclone/generator_ui.py` остался, но в `app.py` / `menu.py` не
подключён; при желании вернуть его в интерфейс нужно снова создать страницу и
кнопку.

## Тесты

```powershell
python -m unittest tests.test_ideas_lab
python -m unittest tests.test_generator
python -m unittest tests.test_ui
python -m unittest
```

`tests/test_ideas_lab.py` проверяет механизмы, связки и экспорт витрины (один тест
синтеза занимает около 30 с). Полный прогон удобно запускать так:

```powershell
cmd /c "python -m unittest 2>&1"
```

## Ограничения

- Это экспериментальная ветка: синтезированные комнаты пока не претендуют на
  глубину оригинальных уровней, а генератор не подключён к UI.
- Поиск небыстрый (десятки секунд), потому что каждый кандидат проверяется точным
  перебором и аудитом веток.
- Наборы карт подчиняются обычным правилам XOR: 32×32, не больше 2 телепортов
  `T`, не больше 4 фрагментов карты `t`.
