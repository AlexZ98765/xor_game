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

AMP = Qt.AlignmentFlag

LEGEND = [
    ("A", "Квестор — щит A", "Стартует активным. Пока жив второй щит, гибель Квестора не завершает игру.", True, True),
    ("B", "Магус — щит B", "Второй щит. Смена активного щита стоит один ход и не запускает гравитацию.", True, True),
    ("m", "Счастливая маска", "Соберите нужное количество масок чтобы завершить уровень. Взрыв может уничтожить маску — тогда уровень может стать непроходимым.", True, True),
    ("G", "Выход", "Открывается, когда собрано нужное количество масок. Доведите до него любой из щитов.", True, True),
    ("t", "Фрагмент карты", "Четыре фрагмента по очереди открывают четверти тактической миникарты в панели справа.", True, True),
    ("x", "Маска-переключатель", "Меняет вид стен: твёрдые или призрачные. Проходимость стен при этом не меняется.", True, True),
    ("g", "H-поле, голубое", "Пропускает горизонтально движущиеся объекты и щит, блокирует вертикальные. Разрушается влетевшим объектом горизонтально.", True, True),
    ("w", "V-поле, зелёное", "Пропускает вертикально движущиеся объекты и щит, блокирует горизонтальные. Разрушается влетевшим объектом вертикально.", True, True),
    ("s", "Рыба", "Падает вниз, пока есть куда. Толкается по горизонтали; падающая рыба убивает щит.", True, True),
    ("c", "Курица", "Бежит влево, пока есть куда. Толкается по вертикали; столкновение с курицей убивает щит.", True, True),
    ("b", "Бомба", "Падает вниз и взрывается влево-вправо, если её потревожить. Толкается по горизонтали.", True, True),
    ("p", "Динамит", "Движется влево и взрывается вверх-вниз. Толкается по вертикали.", True, True),
    ("d", "Кукла", "Скользит по прямой, пока путь свободен. Не входит в поля и не толкает другие объекты.", True, True),
    ("T", "Телепорт", "Переносит щит на парную площадку. Работает только парой из двух площадок. Успешный перенос стоит один ход; если площадка занята или разрушена — перенос не срабатывает.", True, True),
    ("#", "Кирпичная стена", "Непроходимая преграда. Призрачный режим меняет только её внешний вид.", True, True),
    # ("!", "Треснувшая стена", "Такая же твёрдая стена, как и обычная кирпичная.", True, True),
    # ("#", "Призрачная стена (режим V)", "Так стены выглядят в призрачном режиме: контур подсказывает форму, но стена по-прежнему непроходима.", False, True),
    (".", "Пустая клетка", "Пол, по которому можно ходить. Ничего не делает.", True, True),
]

# New objects are shown in their own block of the legend ("Новые объекты").
LEGEND_NEW = [
   ("r", "Стриж", "Взлетает вверх, пока сверху нет опоры. Толкается по горизонтали; ломает X-поле и стекло, гибнет в чёрной дыре. С рыбой они взаимно упираются друг в друга.", True, True),
    ("u", "Ёж", "Надувающаяся рыба с колючками: летит вправо, пока справа нет опоры. Толкается по вертикали; ломает X-поле и стекло, гибнет в чёрной дыре. С курицей они взаимно упираются друг в друга.", True, True),
    ("h", "Баллон", "Взлетает вверх и взрывается влево-вправо, если её потревожить. Толкается по горизонтали. С Бомбой они взаимно удерживают друг друга.", True, True),
    ("q", "Реактив", "Летит вправо и взрывается вверх-вниз, если её потревожить. Толкается по вертикали. С Динамитом они взаимно удерживают друг друга.", True, True),
    ("e", "Петарда", "Ведёт себя как кукла: щит толкает её, и она скользит по прямой до препятствия. Взрывается только в своей клетке, уничтожая лишь ударивший её активный объект (курицу, рыбу, бомбу, стрижа, ежа и т. п.); кукла её не активирует, а соседние клетки не задеваются.", True, True),
    ("F", "Фейерверк", "Ведёт себя как кукла: щит толкает его, и он скользит по прямой. Останавливается на пассивных объектах. При столкновении с любой взрывчаткой (бомбы, динамита, баллона, реактива, петарды, другого фейерверка) или щитом, а также при ударе движущимся активным объектом (рыба, курица, стриж, ёж и т. п.) взрывается, разрушая клетки на 1 выше, 1 ниже, 1 слева и 1 справа; задетые бомбы при этом сами не взрываются, а только уничтожаются.", True, True),
    ("f", "X-поле", "Слабое препятствие, которое останавливает только куклу. Щит и любой движущийся или толкаемый объект ломают X-поле и проходят сквозь него; взрыв тоже ломает.", True, True),
    ("l", "Стеклянный забор", "Не пускает щит, куклу и толкаемые объекты. Ломается только при самостоятельном движении объекта (рыба, курица, бомбы, стриж, ёж…) или взрывом.", True, True),
    ("K", "Кристалл", "Держит активные элементы, которые на него опираются или на него сдвинуты, как щит. Если движущаяся рыба, бомба или другой активный объект врезается в кристалл, тот ломается, как X-поле, и пропускает объект дальше (бомба при этом не взрывается). Щит не может разбить кристалл; кукла, петарда и фейерверк останавливаются перед ним. Взрыв рядом и удар каменного истукана уничтожают кристалл.", True, True),
    ("O", "Обсидиан", "Тёмный кристалл, который ведёт себя как обычный: держит активные элементы, которые на него опираются или сдвинуты, а щит, кукла, петарда и фейерверк останавливаются перед ним. Пробить его могут только каменный истукан и движущиеся бомбы (бомба разбивает обсидиан, проходит сквозь него и при этом не взрывается); рыбы, курицы, стрижи, ежи и другие активные объекты просто упираются в обсидиан и не могут его разрушить. Взрыв рядом уничтожает обсидиан.", True, True),
    ("i", "Каменный истукан", "Толкается щитом в любую сторону и скользит до препятствия. Кирпичную стену он трескает, сломанную — разрушает, после чего исчезает. X-поле, стекло, кристалл, обсидиан и силовые поля он ломает и скользит дальше; рамку карты не разрушает. При ударе о бомбу истукан активирует её взрыв и погибает сам.", True, True),
    ("!", "Сломанная стена", "Треснувшая кирпичная стена: такая же твёрдая, как обычная. Повторный удар каменного истукана разрушает её полностью (уничтожает).", True, True),
    ("P", "Портал",
     "Настраиваемый телепорт: пары задаются в редакторе одинаковым числовым ID, у каждой пары своя цветовая гамма. «Только вход» делает площадку входом: с неё можно перенестись к парной, но появиться на ней из парной нельзя; на парной площадке вход отметить нельзя, и её анимация выключена. Успешный перенос стоит один ход.",
     True, True),
    ("*", "Солнышко", "Собрав его, щит снимает всю вуаль тьмы: и поле, и миникарта открываются целиком до конца уровня. При отмене хода солнышко возвращается и тьма возвращается на место.", True, True),
    ("L", "Рычаг", "Наступивший на рычаг щит или въехавший объект переключает все ворота: открытые закрываются, закрытые открываются. Состояние сохраняется до следующего переключения.", True, True),
    ("o", "Нажимная плита", "Пока на плите стоит щит или любой объект, все барьеры открыты; как только плита освободилась — барьеры закрываются.", True, True),
    ("n", "Ворота", "Стоят на четырёх угловых опорах; открытые ворота видны по уголкам и пунктирной рамке. Открыты, когда рычаг включён; закрытые ворота непроходимы. Взрыв уничтожает ворота.", True, True),
    ("N", "Барьер", "Закрытый барьер — энергетическая крестовина с разрядами; непроходим. Открыт, пока занята хотя бы одна нажимная плита: лучи исчезают, остаются угловые столбики с искрящими разрядами. Взрыв уничтожает барьер.", True, True),
    (">", "Турникет вправо", "Пропускает только в направлении стрелки — вправо: войти с другой стороны или свернуть с него нельзя.", True, True),
    ("<", "Турникет влево", "Пропускает только в направлении стрелки — влево: войти с другой стороны или свернуть с него нельзя.", True, True),
    ("^", "Турникет вверх", "Пропускает только в направлении стрелки — вверх: войти с другой стороны или свернуть с него нельзя.", True, True),
    ("v", "Турникет вниз", "Пропускает только в направлении стрелки — вниз: войти с другой стороны или свернуть с него нельзя.", True, True),
    ("z", "Чёрная дыра", "Щит, вошедший в клетку с чёрной дырой, погибает. Толкаемые и движущиеся объекты при входе исчезают, а дыра остаётся. Вереница объектов исчезает целиком. Взрыв может уничтожить чёрную дыру.", True, True),
    ("X", "Сюрприз", "Чёрный ящик с белой буквой X. Если в редакторе задан счётчик масок, выход открывается при сборе этого количества, а при активации щитом или взрывом счётчик вырастает до полного числа масок на уровне. Если задано изменение ходов, при активации положительное число прибавляется к оставшимся ходам и лимиту, а отрицательное уменьшает оставшиеся ходы (и может сразу их исчерпать). Без настроек ничего не меняет.", True, True),
    ("~", "Густой туман", "Полупрозрачный слой тумана, который в редакторе можно размещать поверх любого объекта. В игре выглядит и скрывает клетку как обычный туман, но рассеивается, только когда щит стоит вплотную (на соседней клетке), а также от солнышка. Отмена хода возвращает туман целиком.", True, True),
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
            "Проведите щит по лабиринту, соберите <b style='color:#ffd166'>все счастливые маски</b> "
            "и дойдите до <b style='color:#5dffa0'>выхода</b>. Щитов два — Квестор (B) и Магус (A): "
            "в каждый момент активен один из них, но до выхода может дойти любой. "
            "Каждый успешный шаг, толчок, телепорт или смена щита расходует один ход из лимита "
            "<b style='color:#eaf0ff'>2000 ходов</b>. Если щит погибает, управление автоматически "
            "переходит ко второму; если погибли оба или ходы закончились, отмените ход или начните "
            "уровень заново. На каждом уровне спрятаны 4 фрагмента карты: они открывают тактическую "
            "миникарту в боковой панели."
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
            f"• <b style='color:#eaf0ff'>Гравитация.</b> Бомба и рыба падают вниз, динамит и курица "
            f"движутся влево. Щит толкает каждый объект поперёк его движения. Толчок запускает "
            f"цепную реакцию: соседние объекты тоже приходят в движение.<br>"
            f"• <b style='color:#eaf0ff'>Взрывы.</b> Потревоженная Бомба взрывается и уничтожает всё "
            f"на своём пути: щиты, маски, переключатели, поля и другие объекты. Бомба бьёт по горизонтали, "
            f"Динамит — по вертикали. Уничтоженная маска делает уровень непроходимым — вовремя отменяйте ход.<br>"
            f"• <b style='color:#eaf0ff'>Поля.</b> Голубое H-поле пропускает горизонтальные движения и "
            f"блокирует вертикальные; зелёное V-поле — наоборот. Влетевший объект разрушает поле.<br>"
            f"• <b style='color:#eaf0ff'>Отмена хода.</b> Возвращает и щиты, и все объекты, и видимость "
            f"стен, и счётчик ходов. Отменять можно сколько угодно раз, вплоть до начала уровня."
            f"</div>"
        ))
        # Extra rules that mention the new objects are hidden until unlocked.
        self.rules_extra = _panel(
            "Новые объекты: правила",
            f"<div style='line-height:1.65'>"
            f"• <b style='color:#eaf0ff'>Новые движущиеся объекты.</b> Баллон и стриж движутся вверх, "
            f"реактив и ёж — вправо. Щит толкает их поперёк движения; они тоже запускают цепные реакции.<br>"
            f"• <b style='color:#eaf0ff'>Петарда.</b> Особый взрывчатый объект: щит толкает её как куклу, "
            f"но при ударе активного объекта (курица, рыба, бомба, стриж, ёж и т. п.) она взрывается "
            f"только в своей клетке и уничтожает лишь этот объект; кукла её не активирует.<br>"
            f"• <b style='color:#eaf0ff'>Фейерверк.</b> Скользит как кукла и останавливается на пассивных "
            f"объектах; при касании взрывчатки (включая петарду и другой фейерверк) или щита, а также при "
            f"ударе движущимся активным объектом (рыба, курица, стриж, ёж и т. п.) взрывается крестом "
            f"на 1 клетку вверх, вниз, влево и вправо. Бомбы в этом кресте уничтожаются, но не взрываются.<br>"
            f"• <b style='color:#eaf0ff'>Кристалл.</b> Поддерживает активные элементы со всех сторон "
            f"и не ломается, если на него опираются или его сдвигают. Движущийся активный объект, "
            f"врезавшийся в кристалл, разбивает его, как X-поле (бомба при этом не взрывается). "
            f"Щит не может разбить кристалл; взрыв рядом уничтожает его.<br>"
            f"• <b style='color:#eaf0ff'>Обсидиан.</b> Тёмный кристалл: так же держит активные "
            f"элементы и останавливает щит, куклу, петарду и фейерверк. Пробить его могут "
            f"только каменный истукан и движущиеся бомбы (бомба при этом не взрывается); "
            f"рыбы, курицы, стрижи, ежи и другие активные объекты не могут его разрушить. "
            f"Взрыв рядом уничтожает обсидиан.<br>"
            f"• <b style='color:#eaf0ff'>Густой туман.</b> Выглядит и скрывает клетки как обычный туман, "
            f"но снимается только рядом со щитом (на соседней клетке) или солнышком. Отмена хода "
            f"возвращает его полностью; в редакторе его кладут поверх любых объектов.<br>"
            f"• <b style='color:#eaf0ff'>Механизмы.</b> Рычаг, нажимная плита, ворота, турникеты, "
            f"X-поле, стеклянный забор, кристалл, обсидиан, каменный истукан, солнышко, Сюрприз и Телепорт "
            f"описаны в легенде ниже."
            f"</div>"
        )
        lay.addWidget(self.rules_extra)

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
        for idx, (char, name, desc, wall_vis, exit_open) in enumerate(LEGEND):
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
        for idx, (char, name, desc, wall_vis, exit_open) in enumerate(LEGEND_NEW):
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
            "Если маска случайно уничтожена взрывом, просто отмените ход и найдите другой способ."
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
