"""Help / rules page with an illustrated object legend."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme, tiles
from .audio import SoundEngine
from .maps import new_objects_visible
from .menu import paint_backdrop
from .objects import object_name, object_short_name

AMP = Qt.AlignmentFlag


def _n(ident: str) -> str:
    return object_name(ident)


def _s(ident: str) -> str:
    return object_short_name(ident)


def _low(ident: str) -> str:
    name = _s(ident)
    # return name[:1].lower() + name[1:]  # !! lower for name
    return name


LEGEND = [
    ("A", f"{_s('A')} — щит A",
     f"Стартует активным. Пока жив второй щит, гибель щита {_s('A')} не завершает игру.",
     True, True),
    ("B", f"{_s('B')} — щит B",
     "Второй щит. Смена активного щита стоит один ход и не запускает гравитацию.",
     True, True),
    ("m", _n("m"),
     "Соберите нужное количество масок чтобы завершить уровень. Взрыв может "
     "уничтожить маску — тогда уровень может стать непроходимым.", True, True),
    ("x", _n("x"),
     "Меняет вид стен: твёрдые или призрачные. Проходимость стен при этом "
     "не меняется.", True, True),
    ("G", _n("G"),
     "Открывается, когда собрано нужное количество масок. Доведите до него "
     "любой из щитов.", True, True),
    ("t", _n("t"),
     "Четыре фрагмента по очереди открывают четверти тактической миникарты "
     "в панели справа.", True, True),
    ("g", _n("g"),
     "Пропускает горизонтально движущиеся объекты и щит, блокирует "
     "вертикальные. Разрушается влетевшим объектом горизонтально.", True, True),
    ("w", _n("w"),
     "Пропускает вертикально движущиеся объекты и щит, блокирует "
     "горизонтальные. Разрушается влетевшим объектом вертикально.",
     True, True),
    ("s", _n("s"),
     f"{_n('s')} падает вниз, пока есть куда. Толкается по горизонтали; "
     "удар этим объектом убивает щит.", True, True),
    ("c", _n("c"),
     f"{_n('c')} бежит влево, пока есть куда. Толкается по вертикали; "
     "удар этим объектом убивает щит.", True, True),
    ("b", _n("b"),
     f"{_n('b')} падает вниз и взрывается влево-вправо, если её потревожить. "
     "Толкается по горизонтали.", True, True),
    ("p", _n("p"),
     f"{_n('p')} движется влево и взрывается вверх-вниз. Толкается по "
     "вертикали.", True, True),
    ("d", _n("d"),
     f"{_n('d')} скользит по прямой, пока путь свободен. Не входит в поля "
     "и не толкает другие объекты. Не повреждает другие объекты и щиты.", True, True),
    ("T", _n("T"),
     "Переносит щит на парную площадку. Работает только парой из двух "
     "площадок. Успешный перенос стоит один ход; если площадка занята или "
     "разрушена — перенос не срабатывает.", True, True),
    ("#", _n("#"),
     "Непроходимая преграда. Призрачный режим меняет только её внешний вид.",
     True, True),
    # ("!", "Треснувшая стена", "Такая же твёрдая стена, как и обычная кирпичная.", True, True),
    # ("#", "Призрачная стена (режим V)", "Так стены выглядят в призрачном режиме: контур подсказывает форму, но стена по-прежнему непроходима.", False, True),
    (".", _n("."), "Пол, по которому можно ходить. Ничего не делает.", True, True),
]

# New objects are shown in their own block of the legend ("Новые объекты").
LEGEND_NEW = [
    ("r", _n("r"),
     f"{_n('r')} взлетает вверх, пока сверху нет опоры. Толкается по "
     f"горизонтали; ломает {_n('f')} и {_n('l')}, гибнет в «{_n('z')}». "
     f"С объектом «{_n('s')}» взаимно упирается друг в друга.", True, True),
    ("u", _n("u"),
     f"{_n('u')} — надувающаяся рыба с колючками: летит вправо, пока справа "
     f"нет опоры. Толкается по вертикали; ломает {_n('f')} и {_n('l')}. "
     f"С объектом «{_n('c')}» взаимно упирается.",
     True, True),
    ("h", _n("h"),
     f"{_n('h')} взлетает вверх и взрывается влево-вправо, если её "
     f"потревожить. Толкается по горизонтали. С объектом «{_n('b')}» "
     "взаимно удерживает друг друга.", True, True),
    ("q", _n("q"),
     f"{_n('q')} летит вправо и взрывается вверх-вниз, если её потревожить. "
     f"Толкается по вертикали. С объектом «{_n('p')}» взаимно удерживает "
     "друг друга.", True, True),
    ("e", _n("e"),
     f"{_n('e')} ведёт себя как {_low('d')}: щит толкает её, и она скользит "
     "по прямой до препятствия. Взрывается только в своей клетке, уничтожая "
     f"лишь ударивший её активный объект; {_low('d')} её не активирует, а "
     "соседние клетки не задеваются.", True, True),
    ("F", _n("F"),
     f"{_n('F')} ведёт себя как {_low('d')}: щит толкает его, и он скользит "
     "по прямой. Останавливается на пассивных объектах. При столкновении с "
     "любой взрывчаткой или щитом, а также при ударе движущимся активным "
     "объектом взрывается, разрушая клетки на 1 выше, 1 ниже, 1 слева и "
     "1 справа; задетые бомбы при этом сами не взрываются, а только "
     "уничтожаются.", True, True),
    ("f", _n("f"),
     f"{_n('f')}: слабое препятствие, которое останавливает только объект "
     f"«{_n('d')}». Щит и любой движущийся или толкаемый объект ломают его "
     "и проходят сквозь него; взрыв тоже ломает.", True, True),
    ("l", _n("l"),
     f"{_n('l')}: не пускает щит, объект «{_n('d')}» и толкаемые объекты. "
     "Ломается только при самостоятельном движении активного объекта или "
     "взрывом.", True, True),
    ("K", _n("K"),
     f"{_n('K')} держит активные элементы, которые на него опираются или "
     "на него сдвинуты, как щит. Если движущийся активный объект врезается "
     f"в него, он ломается, как {_n('f')}, и пропускает объект дальше "
     f"({_low('b')} при этом не взрывается). Щит не может разбить его; "
     f"{_low('d')}, {_low('e')} и {_low('F')} останавливаются перед ним. "
     f"Взрыв рядом и удар объекта «{_n('i')}» уничтожают его.", True, True),
    ("O", _n("O"),
     f"{_n('O')} — тёмный кристалл, который ведёт себя как {_low('K')}: "
     "держит активные элементы, которые на него опираются или сдвинуты, а "
     f"щит, {_low('d')}, {_low('e')} и {_low('F')} останавливаются перед ним. "
     f"Пробить его могут только объект «{_n('i')}» и движущиеся бомбы "
     f"({_low('b')} разбивает его, проходит сквозь него и при этом не "
     "взрывается); остальные активные объекты просто упираются в него и не "
     "могут его разрушить. Взрыв рядом уничтожает его.", True, True),
    ("i", _n("i"),
     f"{_n('i')} толкается щитом в любую сторону и скользит до препятствия. "
     "Кирпичную стену он трескает, сломанную — разрушает, после чего "
     f"исчезает. {_n('f')}, стекло, {_low('K')}, {_low('O')} и силовые поля "
     "он ломает и скользит дальше; рамку карты не разрушает. При ударе о "
     f"бомбу активирует её взрыв и погибает сам.", True, True),
    ("!", _n("!"),
     f"{_n('!')}: треснувшая {_low('#')}, такая же твёрдая, как обычная. "
     f"Повторный удар объекта «{_n('i')}» разрушает её полностью.", True, True),
    ("P", _n("P"),
     f"{_n('P')} — настраиваемый {_low('T')}: пары задаются в редакторе "
     "одинаковым числовым ID, у каждой пары своя цветовая гамма. «Только "
     "вход» делает площадку входом: с неё можно перенестись к парной, но "
     "появиться на ней из парной нельзя; на парной площадке вход отметить "
     "нельзя, и её анимация выключена. Успешный перенос стоит один ход.",
     True, True),
    ("*", _n("*"),
     "Собрав его, щит снимает всю вуаль тьмы: и поле, и миникарта "
     f"открываются целиком до конца уровня. При отмене хода {_low('*')} "
     "возвращается и тьма возвращается на место.", True, True),
    ("L", _n("L"),
     f"Наступивший на {_low('L')} щит или въехавший объект переключает все "
     f"объекты «{_n('n')}»: открытые закрываются, закрытые открываются. "
     "Состояние сохраняется до следующего переключения.", True, True),
    ("o", _n("o"),
     f"Пока на {_low('o')} стоит щит или любой объект, все объекты «{_n('N')}» "
     f"открыты; как только {_low('o')} освободилась — закрываются.",
     True, True),
    ("n", _n("n"),
     f"{_n('n')} стоят на четырёх угловых опорах; открытые видны по уголкам "
     f"и пунктирной рамке. Открыты, когда включён объект «{_n('L')}»; "
     f"закрытые непроходимы. Взрыв уничтожает {_low('n')}.", True, True),
    ("N", _n("N"),
     f"Закрытый {_low('N')} — энергетическая крестовина с разрядами; "
     f"непроходим. Открыт, пока занята хотя бы одна {_low('o')}: лучи "
     "исчезают, остаются угловые столбики с искрящими разрядами. Взрыв "
     f"уничтожает {_low('N')}.", True, True),
    (">", _n(">"),
     "Пропускает только в направлении стрелки — вправо: войти с другой "
     "стороны или свернуть с него нельзя.", True, True),
    ("<", _n("<"),
     "Пропускает только в направлении стрелки — влево: войти с другой "
     "стороны или свернуть с него нельзя.", True, True),
    ("^", _n("^"),
     "Пропускает только в направлении стрелки — вверх: войти с другой "
     "стороны или свернуть с него нельзя.", True, True),
    ("v", _n("v"),
     "Пропускает только в направлении стрелки — вниз: войти с другой "
     "стороны или свернуть с него нельзя.", True, True),
    ("z", _n("z"),
     f"Щит, вошедший в клетку с объектом «{_n('z')}», погибает. Толкаемые "
     "и движущиеся объекты при входе исчезают, а объект остаётся. Вереница "
     "объектов исчезает целиком. Взрыв может уничтожить его.", True, True),
    ("X", _n("X"),
     "Чёрный ящик с белой буквой X. Если в редакторе задан счётчик масок, "
     f"{_low('G')} открывается при сборе этого количества, а при активации "
     "щитом или взрывом счётчик вырастает до полного числа масок на уровне. "
     "Если задано изменение ходов, при активации положительное число "
     "прибавляется к оставшимся ходам и лимиту, а отрицательное уменьшает "
     "оставшиеся ходы (и может сразу их исчерпать). Без настроек ничего не "
     "меняет.", True, True),
    ("~", _n("~"),
     "Полупрозрачный слой тумана, который в редакторе можно размещать "
     "поверх любого объекта. В игре выглядит и скрывает клетку как обычный "
     "туман, но рассеивается, только когда щит стоит вплотную (на соседней "
     f"клетке), а также от объекта «{_n('*')}». Отмена хода возвращает "
     "туман целиком.", True, True),
]


class TileSwatch(QWidget):
    def __init__(self, char: str, wall_vis: bool = True, exit_open: bool = True, parent=None):
        super().__init__(parent)
        self.char = char
        self.wall_vis = wall_vis
        self.exit_open = exit_open
        self.setFixedSize(50, 50)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tiles.draw_swatch(p, QRectF(1.0, 1.0, 48.0, 48.0), self.char,
                          wall_vis=self.wall_vis, exit_open=self.exit_open)
        p.end()


def _panel(title: str, body_html: str) -> QWidget:
    box = QWidget()
    box.setObjectName("helpBox")
    box.setStyleSheet(
        f"""
        #helpBox {{
            background: rgba(15, 23, 43, 0.80);
            border: 1px solid {theme.BORDER};
            border-radius: 16px;
        }}
        #helpBox QLabel {{ background: transparent; border: none; }}
        #helpBox QLabel#helpTitle {{ color: {theme.TEXT}; font-size: 16px; font-weight: 800; }}
        #helpBox QLabel#helpBody {{ color: {theme.MUTED}; font-size: 13px; }}
        """
    )
    lay = QVBoxLayout(box)
    lay.setContentsMargins(22, 16, 22, 18)
    lay.setSpacing(8)
    t = QLabel(title)
    t.setObjectName("helpTitle")
    b = QLabel(body_html)
    b.setObjectName("helpBody")
    b.setWordWrap(True)
    b.setTextFormat(Qt.TextFormat.RichText)
    b.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    lay.addWidget(t)
    lay.addWidget(b)
    return box


def _key(text: str) -> str:
    return (f"<span style='color:{theme.TEXT}; font-weight:700'>{text}</span>")


class HelpPage(QWidget):
    back_requested = Signal()

    def __init__(self, audio: SoundEngine, parent=None, save=None):
        super().__init__(parent)
        self.audio = audio
        self.save = save
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(46, 24, 46, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(16)
        self.btn_back = QPushButton("‹  Назад")
        self.btn_back.setProperty("kind", "back")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_back.clicked.connect(self._on_back)
        header.addWidget(self.btn_back)
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        title = QLabel("Как играть")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 27px; font-weight: 800; letter-spacing: 0.2px;"
        )
        sub = QLabel("Цель, управление, правила и подробная легенда объектов")
        sub.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; font-weight: 500;")
        tcol.addWidget(title)
        tcol.addWidget(sub)
        header.addLayout(tcol)
        header.addStretch(1)
        root.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("helpContent")
        content.setStyleSheet("QWidget#helpContent { background: transparent; }")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(2, 2, 12, 12)
        lay.setSpacing(14)

        lay.addWidget(_panel(
            "Цель игры",
            f"Проведите щит по лабиринту, соберите <b style='color:#ffd166'>все {_low('m')}</b> "
            f"и дойдите до <b style='color:#5dffa0'>{_low('G')}</b>. Щитов два — "
            f"{_s('A')} (А) и {_s('B')} (B): в каждый момент активен один из них, "
            f"но до {_low('G')} может дойти любой. Каждый успешный шаг, толчок, "
            f"{_low('T')} или смена щита расходует один ход из лимита "
            "<b style='color:#eaf0ff'>2000 ходов</b>. Если щит погибает, управление "
            "автоматически переходит ко второму; если погибли оба или ходы "
            "закончились, отмените ход или начните уровень заново. На каждом "
            f"уровне спрятаны 4 {_low('t')}: они открывают тактическую миникарту "
            "в боковой панели. Их не обязательно собирать, но почему бы и нет?.."
        ))
        lay.addWidget(_panel(
            "Управление",
            f"<div style='line-height:1.75'>"
            f"{_key('Стрелки')} или {_key('W A S D')} — движение активного щита<br>"
            f"{_key('Пробел')} или {_key('Tab')} — сменить активный щит (стоит 1 ход)<br>"
            f"{_key('Z')} или {_key('Backspace')} — отменить последний ход<br>"
            f"{_key('R')} — начать уровень заново<br>"
            f"{_key('X')} — переключить зум: 16×16 → 8×8 → выкл<br>"
            f"{_key('F5')} — быстрое сохранение в памяти · {_key('F9')} — загрузка<br>"
            # f"{_key('V')} — переключить вид стен: призрачные / твёрдые<br>"
            f"{_key('Esc')} — пауза и меню<br>"
            f"Также можно играть мышью: стрелки на экране, кнопка {_key('⇄')} и панель справа."
            f"</div>"
        ))
        lay.addWidget(_panel(
            "Быстрое сохранение (в памяти)",
            f"<div style='line-height:1.75'>"
            f"{_key('F5')} — сохранить текущее состояние уровня в памяти<br>"
            f"{_key('F9')} — загрузить последнее сохранение<br>"
            f"Хранится ровно одно сохранение: повторное F5 перезаписывает предыдущее. "
            f"Живёт только пока запущено приложение — после выхода оно исчезает. "
            f"В планке с информацией после сохранения видны сохранённые уровень "
            f"и количество оставшихся ходов. "
            f"Можно сохраниться на одном уровне, а F9 нажать на другом: игра сама переключится "
            f"на сохранённый уровень и восстановит его состояние. "
            f"В сохранение входят: положение обоих щитов и всех объектов, счётчики ходов и масок, "
            f"видимость стен, собранные фрагменты карты и <b style='color:{theme.TEXT}'>вся история "
            f"отмены ходов</b> — то есть после F9 работает Z, как будто вы и не прерывались."
            f"</div>"
        ))
        lay.addWidget(_panel(
            "Правила и опасности",
            f"<div style='line-height:1.65'>"
            f"• <b style='color:#eaf0ff'>Гравитация.</b> {_n('b')} и {_low('s')} падают вниз, "
            f"{_low('p')} и {_low('c')} движутся влево. Щит толкает каждый объект поперёк "
            "его движения. Толчок запускает цепную реакцию: соседние объекты тоже "
            "приходят в движение.<br>"
            f"• <b style='color:#eaf0ff'>Взрывы.</b> Потревоженная {_low('b')} взрывается и "
            "уничтожает всё на своём пути: щиты, маски, переключатели, поля и другие "
            f"объекты. {_n('b')} бьёт по горизонтали, {_low('p')} — по вертикали. "
            "Уничтоженная маска делает уровень непроходимым — вовремя отменяйте ход.<br>"
            f"• <b style='color:#eaf0ff'>Поля.</b> {_n('g')} пропускает горизонтальные "
            f"движения и блокирует вертикальные; {_low('w')} — наоборот. Влетевший "
            "объект разрушает поле.<br>"
            f"• <b style='color:#eaf0ff'>Отмена хода.</b> Возвращает и щиты, и все "
            "объекты, и видимость стен, и счётчик ходов. Отменять можно сколько угодно "
            "раз, вплоть до начала уровня."
            f"</div>"
        ))

        legend_box = QWidget()
        legend_box.setObjectName("helpBox")
        legend_box.setStyleSheet(
            f"""
            #helpBox {{
                background: rgba(15, 23, 43, 0.80);
                border: 1px solid {theme.BORDER};
                border-radius: 16px;
            }}
            #helpBox QLabel {{ background: transparent; border: none; }}
            #helpBox QLabel#helpTitle {{ color: {theme.TEXT}; font-size: 16px; font-weight: 800; }}
            #helpBox QLabel#legName {{ color: {theme.TEXT}; font-size: 13px; font-weight: 700; }}
            #helpBox QLabel#legDesc {{ color: {theme.MUTED}; font-size: 12px; }}
            """
        )
        lv = QVBoxLayout(legend_box)
        lv.setContentsMargins(22, 16, 22, 18)
        lv.setSpacing(12)
        lt = QLabel("Легенда объектов")
        lt.setObjectName("helpTitle")
        lv.addWidget(lt)
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(10)
        for idx, (char, _name, desc, wall_vis, exit_open) in enumerate(LEGEND):
            name = object_name(char)
            row_w = QWidget()
            hb = QHBoxLayout(row_w)
            hb.setContentsMargins(0, 0, 0, 0)
            hb.setSpacing(12)
            sw = TileSwatch(char, wall_vis=wall_vis, exit_open=exit_open)
            hb.addWidget(sw, 0, AMP.AlignTop)
            tv = QVBoxLayout()
            tv.setContentsMargins(0, 2, 0, 0)
            tv.setSpacing(2)
            nl = QLabel(name)
            nl.setObjectName("legName")
            nl.setWordWrap(True)
            dl = QLabel(desc)
            dl.setObjectName("legDesc")
            dl.setWordWrap(True)
            dl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            tv.addWidget(nl)
            tv.addWidget(dl)
            hb.addLayout(tv, 1)
            row = idx // 2
            col = idx % 2
            grid.addWidget(row_w, row, col)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        lv.addLayout(grid)
        lay.addWidget(legend_box)

        # Extra rules that mention the new objects are hidden until unlocked.
        self.rules_extra = _panel(
            "Новые объекты: правила",
            f"<div style='line-height:1.65'>"
            f"• <b style='color:#eaf0ff'>Новые движущиеся объекты.</b> {_n('h')} и {_low('r')} "
            f"движутся вверх, {_low('q')} и {_low('u')} — вправо. Щит толкает их поперёк "
            "движения; они тоже запускают цепные реакции.<br>"
            f"• <b style='color:#eaf0ff'>{_n('e')}.</b> Особый взрывчатый объект: Щит толкает "
            f"её как {_low('d')}, но при ударе активного объекта она взрывается только в "
            f"своей клетке и уничтожает лишь этот объект; {_low('d')} её не активирует.<br>"
            f"• <b style='color:#eaf0ff'>{_n('F')}.</b> Скользит как {_low('d')} и "
            "останавливается на пассивных объектах; при касании взрывчатки или щита, а "
            "также при ударе движущимся активным объектом взрывается крестом на 1 клетку "
            f"вверх, вниз, влево и вправо. Объекты «{_n('b')}» в этом кресте "
            "уничтожаются, но не взрываются.<br>"
            f"• <b style='color:#eaf0ff'>{_n('K')}.</b> Поддерживает активные элементы со "
            "всех сторон и не ломается, если на него опираются или на него сдвигают объект. "
            f"Движущийся активный объект, врезавшийся в него, разбивает его, как {_n('f')} "
            f"({_low('b')} при этом не взрывается). Щит не может разбить его; взрыв "
            "рядом уничтожает его.<br>"
            f"• <b style='color:#eaf0ff'>{_n('O')}.</b> Тёмный кристалл: так же держит "
            f"активные элементы и останавливает щит, {_low('d')}, {_low('e')} и {_low('F')}. "
            f"Пробить его могут только {_low('i')} и движущиеся бомбы ({_low('b')} при "
            "этом не взрывается); остальные активные объекты не могут его разрушить. "
            "Взрыв рядом уничтожает его.<br>"
            f"• <b style='color:#eaf0ff'>{_n('~')}.</b> Выглядит и скрывает клетки как "
            "обычный туман, но снимается только рядом со щитом (на соседней клетке) или "
            f"объектом «{_n('*')}». Отмена хода возвращает его полностью; в редакторе "
            "его кладут поверх любых объектов.<br>"
            f"• <b style='color:#eaf0ff'>Механизмы.</b> {_n('L')}, {_low('o')}, "
            f"{_low('n')}, Турникеты, {_n('f')}, {_low('l')}, {_low('K')}, {_low('O')}, "
            f"{_low('i')}, {_low('*')}, {_low('X')} и {_low('P')} описаны в легенде ниже."
            f"</div>"
        )
        lay.addWidget(self.rules_extra)

        # Separate block for the extended object set.
        new_box = QWidget()
        new_box.setObjectName("helpBox")
        new_box.setStyleSheet(legend_box.styleSheet())
        nv = QVBoxLayout(new_box)
        nv.setContentsMargins(22, 16, 22, 18)
        nv.setSpacing(12)
        nt = QLabel("Новые объекты")
        nt.setObjectName("helpTitle")
        nv.addWidget(nt)
        ngrid = QGridLayout()
        ngrid.setHorizontalSpacing(22)
        ngrid.setVerticalSpacing(10)
        for idx, (char, _name, desc, wall_vis, exit_open) in enumerate(LEGEND_NEW):
            name = object_name(char)
            row_w = QWidget()
            hb = QHBoxLayout(row_w)
            hb.setContentsMargins(0, 0, 0, 0)
            hb.setSpacing(12)
            sw = TileSwatch(char, wall_vis=wall_vis, exit_open=exit_open)
            hb.addWidget(sw, 0, AMP.AlignTop)
            tv = QVBoxLayout()
            tv.setContentsMargins(0, 2, 0, 0)
            tv.setSpacing(2)
            nl = QLabel(name)
            nl.setObjectName("legName")
            nl.setWordWrap(True)
            dl = QLabel(desc)
            dl.setObjectName("legDesc")
            dl.setWordWrap(True)
            dl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            tv.addWidget(nl)
            tv.addWidget(dl)
            hb.addLayout(tv, 1)
            ngrid.addWidget(row_w, idx // 2, idx % 2)
        ngrid.setColumnStretch(0, 1)
        ngrid.setColumnStretch(1, 1)
        nv.addLayout(ngrid)
        self.new_box = new_box
        lay.addWidget(new_box)

        lay.addWidget(_panel(
            "Совет",
            "Не бойтесь экспериментировать: отмена хода (Z) возвращает всё до мельчайшей детали. "
            "Если Счастлиая маска случайно уничтожена взрывом, просто отмените ход и найдите другой способ."
        ))
        lay.addStretch(1)

        scroll.setWidget(content)
        root.addWidget(scroll, 1)
        self.refresh_visibility()

    def refresh_visibility(self) -> None:
        visible = new_objects_visible(self.save)
        self.new_box.setVisible(visible)
        self.rules_extra.setVisible(visible)

    def showEvent(self, event):  # noqa: N802
        self.refresh_visibility()
        super().showEvent(event)

    def set_back_text(self, text: str) -> None:
        self.btn_back.setText(text)

    def _on_back(self) -> None:
        self.audio.play("click")
        self.back_requested.emit()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        paint_backdrop(p, float(self.width()), float(self.height()), 0.0)
        p.end()
