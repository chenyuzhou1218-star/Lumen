"""The two panels beside the code: 作曲 (a style, a length, a loudness) and 混音 (how loud each part is). Neither needs a line of code."""
from __future__ import annotations

import json
import re

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QVBoxLayout, QWidget

import look
from look import EDGE, INK, INK2, INK3, RULE, TINT, TINT2

ABOUT = {'古风': '竹笛、二胡、古筝', '战斗': '铜管、战鼓、合唱', '史诗': '圆号、小提琴、战鼓', '悬疑': '单簧管、大提琴、玻璃音', '轻音乐': '钢琴、长笛、弦乐', '田园': '长笛、竖琴，三拍子',
         '电子': '合成器、四踩鼓', '合成器': '复古合成器、808 鼓', '摇滚': '电吉他、贝斯、架子鼓', '爵士': '单簧管、颤音琴、贝斯', '芯片': '老游戏机的声音', '儿歌': '八音盒、尤克里里',
         '冥想': '长笛、竖琴、长音', '菜单': '竖琴、电钢琴，可循环'}
LOUD = {'轻柔': '−20 LUFS，垫在人说话的下面', '标准': '−16 LUFS，动静都留着', '平台': '−14 LUFS，视频网站和音乐平台的播放响度', '响亮': '−12 LUFS，手机外放也听得清'}
LENGTHS = ((15, '15 秒'), (30, '30 秒'), (60, '1 分钟'), (90, '1 分半'), (180, '3 分钟'))
CALL = re.compile(r"cs\.compose\(\s*'([^']+)'\s*(?:,\s*seconds\s*=\s*([\d.]+))?\s*(?:,\s*seed\s*=\s*(\d+))?\s*(?:,\s*loop\s*=\s*(\w+))?\s*\)")
LEVEL = re.compile(r"cs\.master\(\s*'([^']+)'")

TILE = f"""QPushButton{{background:#ffffff;border:1px solid {EDGE};border-radius:10px;min-height:48px;max-height:48px;padding:0;}}
QPushButton:hover{{border-color:#c9c9cf;}} QPushButton:checked{{border:1.5px solid {INK};background:{TINT};}}"""


def recipe(text: str) -> dict | None:
    """What a song.py made here says. None: somebody wrote this song by hand."""
    lines = [x for x in text.splitlines() if x.strip() and not x.strip().startswith('#')]
    call = CALL.search(text)
    if not call or len(lines) > 3:
        return None
    level = LEVEL.search(text)
    return {'style': call[1], 'seconds': float(call[2] or 90), 'seed': int(call[3] or 1), 'loop': {'True': True, 'False': False}.get(call[4] or '', None), 'level': level[1] if level else '标准'}


def code(r: dict) -> str:
    loop = f", loop={bool(r['loop'])}" if r.get('loop') is not None else ''
    return f"import cs\n\ncs.compose({r['style']!r}, seconds={r['seconds']:g}, seed={r['seed']}{loop})\ncs.master({r['level']!r})\n"


class Tile(QPushButton):
    """A style: its name and what plays in it."""

    def __init__(self, name: str, about: str):
        super().__init__()
        self.name = name
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(TILE)
        self.setAccessibleName(name)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 5, 8, 6)
        lay.setSpacing(1)
        top, under = QLabel(name), QLabel(about)
        top.setStyleSheet('font-weight:600;')
        under.setObjectName('faint')
        under.setStyleSheet(f'color:{INK3};font-size:11.5px;')
        under.setMinimumWidth(10)
        for w in (top, under):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(w)


class Choice(QWidget):
    """A few words side by side, one of them chosen."""

    picked = Signal(object)

    def __init__(self, items: list):
        super().__init__()
        self.setObjectName('segs')
        self.setAttribute(Qt.WA_StyledBackground, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.group = QButtonGroup(self)
        self.values = []
        for n, (value, words) in enumerate(items):
            b = QPushButton(words)
            b.setObjectName('tab')
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet('QPushButton{min-width:0;padding:0 8px;}')
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.group.addButton(b, n)
            self.values.append(value)
            row.addWidget(b, 1)
        self.group.idClicked.connect(lambda n: self.picked.emit(self.values[n]))

    def set(self, value) -> None:
        self.group.setExclusive(False)
        for n, v in enumerate(self.values):
            self.group.button(n).setChecked(v == value)
        self.group.setExclusive(True)

    def get(self):
        n = self.group.checkedId()
        return self.values[n] if n >= 0 else None


def _head(text: str) -> QLabel:
    w = QLabel(text)
    w.setStyleSheet(f'color:{INK2};font-weight:600;font-size:12.5px;')
    return w


class Composer(QWidget):
    """What to write, above; the two buttons that write it, always in sight below."""

    wanted = Signal(dict)

    def __init__(self, styles: list):
        super().__init__()
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        whole.addWidget(self.area, 1)
        page = QWidget()
        self.area.setWidget(page)
        col = QVBoxLayout(page)
        col.setContentsMargins(16, 14, 16, 16)
        col.setSpacing(8)
        self.note = QLabel('')
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f'background:{TINT};border-radius:8px;padding:9px 11px;color:{INK2};font-size:12.5px;')
        col.addWidget(self.note)
        col.addWidget(_head('风格'))
        self.grid_box = QWidget()
        self.grid = QGridLayout(self.grid_box)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(8)
        self.group = QButtonGroup(self)
        self.tiles = [Tile(s, ABOUT.get(s, '')) for s in styles]
        for n, t in enumerate(self.tiles):
            self.group.addButton(t, n)
        self.columns = 0
        col.addWidget(self.grid_box)
        col.addSpacing(6)
        col.addWidget(_head('长度'))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.length = Choice(list(LENGTHS))
        self.length.picked.connect(lambda v: self.seconds.setValue(v))
        row.addWidget(self.length, 1)
        self.seconds = QSpinBox()
        self.seconds.setRange(8, 900)
        self.seconds.setSuffix(' 秒')
        self.seconds.setFixedWidth(84)
        self.seconds.setAlignment(Qt.AlignCenter)
        self.seconds.setAccessibleName('秒数')
        self.seconds.valueChanged.connect(self.length.set)
        row.addWidget(self.seconds)
        col.addLayout(row)
        col.addSpacing(6)
        col.addWidget(_head('结构'))
        self.loop = Choice([(False, '有头有尾'), (True, '首尾相接，能一直循环')])
        self.loop.picked.connect(lambda _v: self.tell())
        col.addWidget(self.loop)
        col.addSpacing(6)
        col.addWidget(_head('响度'))
        self.level = Choice([(k, k) for k in LOUD])
        self.level.picked.connect(lambda _v: self.tell())
        col.addWidget(self.level)
        self.about = QLabel('')
        self.about.setObjectName('faint')
        self.about.setWordWrap(True)
        col.addWidget(self.about)
        foot = QLabel('曲子由规则写成，声音全部现算，没有用任何录音和采样，成品归你，可以商用。别人选同样的风格、长度和编号会得到同一首：想要独一份，就在代码里改几个音。')
        foot.setObjectName('faint')
        foot.setWordWrap(True)
        col.addWidget(foot)
        col.addStretch(1)
        under = QWidget()
        under.setObjectName('under')
        under.setAttribute(Qt.WA_StyledBackground, True)
        under.setStyleSheet(f'QWidget#under{{border-top:1px solid {RULE};}}')
        row = QHBoxLayout(under)
        row.setContentsMargins(16, 11, 16, 11)
        row.setSpacing(8)
        self.go = look.button('作曲', self.make, 'primary', '', '写一首，再合成出来听')
        self.other = look.button('换一首', self.another, '', '', '同样的风格和长度，写另一首')
        row.addWidget(self.go)
        row.addWidget(self.other)
        row.addStretch(1)
        words = QLabel('编号')
        words.setObjectName('faint')
        row.addWidget(words)
        self.seed = QSpinBox()
        self.seed.setRange(1, 999999)
        self.seed.setFixedWidth(74)
        self.seed.setAlignment(Qt.AlignCenter)
        self.seed.setToolTip('同样的风格、长度和编号，永远是同一首；换一个编号就是另一首')
        self.seed.setAccessibleName('编号')
        row.addWidget(self.seed)
        whole.addWidget(under)
        self.set({'style': styles[0], 'seconds': 60, 'seed': 1, 'loop': False, 'level': '标准'})
        self.flow()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.flow()

    def flow(self) -> None:
        columns = 3 if self.area.viewport().width() >= 480 else 2
        if columns == self.columns:
            return
        self.columns = columns
        for n, t in enumerate(self.tiles):
            self.grid.addWidget(t, n // columns, n % columns)
        for c in range(3):
            self.grid.setColumnStretch(c, 1 if c < columns else 0)

    def tell(self) -> None:
        self.about.setText(LOUD.get(self.level.get(), '') + ('。游戏、直播背景用；长度会凑成整小节' if self.loop.get() else ''))

    def busy(self, on: bool) -> None:
        self.go.setEnabled(not on)
        self.other.setEnabled(not on)

    def set(self, r: dict) -> None:
        for t in self.tiles:
            t.setChecked(t.name == r['style'])
        self.seconds.setValue(round(r['seconds']))
        self.length.set(round(r['seconds']))
        self.seed.setValue(r['seed'])
        self.loop.set(bool(r['loop']) if r['loop'] is not None else r['style'] == '菜单')
        self.level.set(r['level'])
        self.tell()

    def get(self) -> dict:
        chosen = self.group.checkedButton() or self.tiles[0]
        return {'style': chosen.name, 'seconds': self.seconds.value(), 'seed': self.seed.value(), 'loop': bool(self.loop.get()), 'level': self.level.get() or '标准'}

    def make(self) -> None:
        self.wanted.emit(self.get())

    def another(self) -> None:
        self.seed.setValue(self.seed.value() + 1)
        self.make()

    def show_for(self, text: str) -> None:
        """The panel says what the open song says, or that it was written by hand."""
        r = recipe(text)
        if r:
            self.set(r)
        self.note.setVisible(r is None)
        self.note.setText('现在打开的这首是用代码写的，在“代码”里看。按“作曲”会新写一首，原来的不会丢。')


class Mixer(QScrollArea):
    """A slider for every part. What is set here lies in mix.json beside the song, so the code stays as it was written."""

    changed = Signal(dict)

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.mix: dict = {}
        self.colours: dict = {}
        self.names: list = []

    def show_tracks(self, tracks: list, mix: dict, colours: tuple) -> None:
        self.mix = {k: dict(v) for k, v in mix.items()}
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(16, 14, 16, 16)
        col.setSpacing(4)
        words = QLabel('每个声部的音量。改完点“试听”就按新的合成。' if tracks else '还没有声部：先作曲，或者点“试听”合成一次。')
        words.setObjectName('faint')
        words.setWordWrap(True)
        col.addWidget(words)
        col.addSpacing(4)
        self.names = [t['name'] for t in tracks]
        for n, t in enumerate(tracks):
            col.addWidget(self._row(t['name'], colours[n % len(colours)]))
        if tracks:
            col.addSpacing(6)
            row = QHBoxLayout()
            row.addWidget(look.button('全部还原', self.reset, '', '', '回到写好时的音量'))
            row.addStretch(1)
            col.addLayout(row)
        col.addStretch(1)
        self.setWidget(page)

    def _row(self, name: str, colour: str) -> QWidget:
        now = self.mix.get(name, {})
        w = QWidget()
        w.setObjectName('mixRow')
        w.setStyleSheet(f'QWidget#mixRow{{border-bottom:1px solid {RULE};}}')
        w.setAttribute(Qt.WA_StyledBackground, True)
        w.setFixedHeight(44)
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        dot = QLabel()
        dot.setFixedSize(9, 9)
        dot.setStyleSheet(f'background:{colour};border-radius:4px;')
        row.addWidget(dot)
        label = QLabel(name)
        label.setFixedWidth(96)
        row.addWidget(label)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 200)
        slider.setValue(round(100 * now.get('vol', 1)))
        slider.setAccessibleName(name)
        row.addWidget(slider, 1)
        number = QLabel(f'{slider.value()}%')
        number.setObjectName('faint')
        number.setFixedWidth(40)
        number.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(number)
        mute = QPushButton('静音')
        mute.setObjectName('ghost')
        mute.setCheckable(True)
        mute.setCursor(Qt.PointingHandCursor)
        mute.setChecked(bool(now.get('mute')))
        mute.setStyleSheet(f'QPushButton{{min-width:0;padding:0 9px;}}QPushButton:checked{{background:{TINT2};color:{INK};font-weight:600;}}')
        row.addWidget(mute)

        def put(*_a) -> None:
            number.setText(f'{slider.value()}%')
            slider.setEnabled(not mute.isChecked())
            entry = {}
            if slider.value() != 100:
                entry['vol'] = slider.value() / 100
            if mute.isChecked():
                entry['mute'] = True
            self.mix.pop(name, None)
            if entry:
                self.mix[name] = entry
            self.changed.emit(self.mix)

        slider.setEnabled(not mute.isChecked())
        slider.valueChanged.connect(put)
        mute.toggled.connect(put)
        return w

    def reset(self) -> None:
        self.mix = {}
        self.changed.emit({})

    def sizeHint(self) -> QSize:
        return QSize(420, 400)


def read_mix(path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}
