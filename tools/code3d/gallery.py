"""新建: which scene to begin with. A picture for each, and an empty one. The chosen scene is copied: the one that came with the program stays as it is."""
from __future__ import annotations

from pathlib import Path
import shutil

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

import code3d as core
import look
from look import EDGE, INK, INK2, INK3, TINT

SCENES = (('still-life', '静物'), ('living-room', '客厅'), ('cafe-window', '雨后咖啡馆'), ('desk', '桌上的东西'), ('meadow', '山湖'), ('seaside', '海边'), ('autumn', '秋林'),
          ('winter', '雪夜小屋'), ('camp', '星空露营'), ('tropic', '热带海滩'), ('city', '城市夜景'))


class Tile(QWidget):
    picked = Signal(str)

    def __init__(self, key: str, title: str, picture: Path | None):
        super().__init__()
        self.key, self.title = key, title
        self.pix = QPixmap(str(picture)) if picture and picture.is_file() else QPixmap()
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        self.over = False

    def sizeHint(self) -> QSize:
        return QSize(216, 154)

    def enterEvent(self, _e):
        self.over = True
        self.update()

    def leaveEvent(self, _e):
        self.over = False
        self.update()

    def focusInEvent(self, _e):
        self.update()

    def focusOutEvent(self, _e):
        self.update()

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.position().toPoint()):
            self.picked.emit(self.key)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.picked.emit(self.key)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        box = QRectF(1, 1, self.width() - 2, (self.width() - 2) * 9 / 16)
        shape = QPainterPath()
        shape.addRoundedRect(box, 10, 10)
        p.fillPath(shape, QColor(TINT))
        if not self.pix.isNull():
            p.save()
            p.setClipPath(shape)
            p.drawPixmap(box, self.pix, QRectF(self.pix.rect()))
            p.restore()
        else:
            p.setPen(QPen(QColor(INK3), 1.6, Qt.SolidLine, Qt.RoundCap))
            c = box.center()
            p.drawLine(c.x() - 9, c.y(), c.x() + 9, c.y())
            p.drawLine(c.x(), c.y() - 9, c.x(), c.y() + 9)
        chosen = self.over or self.hasFocus()
        p.setPen(QPen(QColor(INK if chosen else EDGE), 1.6 if chosen else 1))
        p.drawPath(shape)
        p.setPen(QColor(INK if chosen else INK2))
        p.drawText(QRectF(4, box.bottom() + 6, self.width() - 8, 20), Qt.AlignLeft | Qt.AlignVCenter, self.title)


class Gallery(QDialog):
    """exec(), then .folder is the new project's folder, or None."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.folder: Path | None = None
        self.setWindowTitle('新建')
        self.resize(760, 620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(12)
        head = QLabel('从哪个场景开始？')
        head.setObjectName('big')
        lay.addWidget(head)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        self.grid = QGridLayout(inner)
        self.grid.setContentsMargins(0, 0, 6, 0)
        self.grid.setSpacing(14)
        self.tiles = [Tile('', '空白', None)] + [Tile(k, t, core.ROOT / 'examples' / k / 'picture.jpg') for k, t in SCENES]
        for n, tile in enumerate(self.tiles):
            tile.setFixedHeight(154)
            tile.setMinimumWidth(180)
            tile.picked.connect(self.make)
            self.grid.addWidget(tile, n // 3, n % 3)
        area.setWidget(inner)
        lay.addWidget(area, 1)
        row = QHBoxLayout()
        self.where = QLabel('')
        self.where.setObjectName('faint')
        self.place = look.projects('Code3D')
        row.addWidget(self.where, 1)
        row.addWidget(look.button('换个地方放', self.other))
        lay.addLayout(row)
        self.tell()

    def tell(self) -> None:
        self.where.setText(f'放在：{self.place}')

    def other(self) -> None:
        name = QFileDialog.getExistingDirectory(self, '新项目放在哪个文件夹里', str(self.place if self.place.is_dir() else Path.home()))
        if name:
            self.place = Path(name)
            self.tell()

    def make(self, key: str) -> None:
        title = dict(SCENES).get(key, '新场景')
        n = 1
        while (self.place / f'{title} {n}').exists():
            n += 1
        folder = self.place / f'{title} {n}'
        try:
            if key:
                shutil.copytree(core.ROOT / 'examples' / key, folder, ignore=shutil.ignore_patterns('__pycache__', 'out', 'picture.jpg'))
            else:
                folder.mkdir(parents=True)
                answer = core.cmd_init(core.parser().parse_args(['init', str(folder)]))
                if not answer.get('ok'):
                    raise core.Stop(str(answer.get('error')))
        except (OSError, core.Stop) as e:
            self.where.setText(f'没有建成：{e}')
            return
        self.folder = folder
        self.accept()
