"""An agent's question (agents/ask_user.py) in the window drawn by Qt, which is the light Lumen's (light.py): one question at a
time, its options, the user's own words, 上一步 / 跳过 / 下一步 - the same as the page's panel (web/src/Questions.jsx).

Without it the light window said nothing, and the agent waited half an hour for an answer nobody knew it wanted (2026-12-23).
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QPushButton, QWidget

from codedoctor.agents import ask_user, team
from codedoctor.desktop.locale import t
from codedoctor.desktop.theme import C
from codedoctor.desktop.widgets import Card, hbox, label, vbox


class _Mark(QWidget):
    """The round mark of an option, a square one where several may be chosen."""

    def __init__(self, square: bool):
        super().__init__()
        self.square, self.on = square, False
        self.setFixedSize(16, 16)

    def paintEvent(self, _e):  # noqa: N802 (Qt naming)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(C["accent"] if self.on else C["border_strong"]), 1.5))
        p.setBrush(QColor(C["accent"]) if self.on else Qt.NoBrush)
        r = 4 if self.square else 7
        p.drawRoundedRect(QRectF(1, 1, 14, 14), r, r)


class _Option(QFrame):
    """One option: the whole row is the button, and a long text goes on in a second line."""

    clicked = Signal()

    def __init__(self, text: str, square: bool):
        super().__init__()
        self.setObjectName("AskOption")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(text)
        self.mark = _Mark(square)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)
        lay.addWidget(self.mark)
        lay.addWidget(label(text, wrap=True, size=13), 1)
        self.set_on(False)

    def set_on(self, on: bool) -> None:
        self.mark.on = on
        self.mark.update()
        self.setStyleSheet(f"#AskOption {{ border: 1px solid {C['accent'] if on else C['border']}; border-radius: 10px; "
                           f"background: {C['accent_soft'] if on else C['card']}; }} #AskOption:hover, #AskOption:focus {{ border-color: {C['accent']}; }}")

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)


class AskCard(Card):
    def __init__(self, daemon, q: dict, on_done):
        super().__init__(padding=16, spacing=10)
        self.setStyleSheet(f"#Card {{ border: 1px solid {C['accent']}; }}")
        self.d, self.q, self.on_done = daemon, q, on_done
        items = q["items"]
        self.at = 0
        self.picked: list[list[str]] = [[] for _ in items]
        self.other = [""] * len(items)
        who = team.member(q.get("agent", ""))
        self.count = label("", "Faint")
        self.lay.addWidget(hbox(label(f"{who.name if who else q.get('agent', '')} 想先问你几个问题", bold=True, size=14), None, self.count))
        self.body = vbox(spacing=6)
        self.lay.addWidget(self.body)
        self.back, self.skip, self.next = QPushButton(t("上一步")), QPushButton(t("跳过")), QPushButton()
        for b, name, do in ((self.back, "Ghost", self._back), (self.skip, "Ghost", self._skip), (self.next, "Primary", self._next)):
            b.setObjectName(name)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(do)
        self.lay.addWidget(hbox(self.back, None, self.skip, self.next))
        self._show()

    def _show(self) -> None:
        item, n = self.q["items"][self.at], len(self.q["items"])
        lay = self.body.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        lay.addWidget(hbox(label(item["question"], wrap=True, bold=True, size=14), label(t("可多选"), "Faint") if item["multi"] else QWidget(),
                           stretch_at=0))
        self.options: dict[str, _Option] = {}
        for text in item["options"]:
            row = _Option(text, item["multi"])
            row.set_on(text in self.picked[self.at])
            row.clicked.connect(lambda x=text: self._pick(x))
            lay.addWidget(row)
            self.options[text] = row
        self.own = QLineEdit(self.other[self.at])
        self.own.setPlaceholderText(t("写下你的想法"))
        self.own.textChanged.connect(self._typed)
        self.own.returnPressed.connect(self._next)
        lay.addWidget(hbox(label(t("其他，自己写"), size=13, color=C["text2"]), self.own, stretch_at=1, spacing=10))
        self.count.setText(f"第 {self.at + 1} / {n} 题" if n > 1 else "")
        self.back.setVisible(self.at > 0)
        self.next.setText(t("提交答案") if self.at == n - 1 else t("下一步"))

    def _pick(self, text: str) -> None:
        chosen = self.picked[self.at]
        if text in chosen:
            chosen.remove(text)
        elif self.q["items"][self.at]["multi"]:
            chosen.append(text)
        else:
            chosen[:] = [text]
        for x, row in self.options.items():
            row.set_on(x in chosen)

    def _typed(self, text: str) -> None:
        self.other[self.at] = text

    def _back(self) -> None:
        self.at -= 1
        self._show()

    def _skip(self) -> None:
        self.picked[self.at], self.other[self.at] = [], ""
        self._next()

    def _next(self) -> None:
        if self.at < len(self.q["items"]) - 1:
            self.at += 1
            self._show()
            return
        given = [{"choices": p, "other": o, "skipped": not p and not o.strip()} for p, o in zip(self.picked, self.other)]
        ask_user.answer(self.d.s, self.q["id"], given)  # an answer that comes too late (cancelled meanwhile) has nobody waiting
        self.on_done()
