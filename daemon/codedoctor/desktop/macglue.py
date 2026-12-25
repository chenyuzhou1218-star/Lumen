"""A tool's window on a Mac (desktop/tool_view.py). macOS lays no program's window inside another's, so the tool's own frameless
window lies over the room Lumen leaves for it, and Lumen says on the tool's standard input where that is (embed.py in each tool,
tools/mac/lumenmac.m):

    P x y width height above front show    its place in points; right above Lumen's window, or before all while Lumen is in use
    {"id": 7, "do": "mouse", ...}          what Lumen's AI does in it: answered with LUMEN_DONE={"id": 7, ...}

A click in it leaves Lumen the program in use (its menu bar stays), as a window inside Lumen's would. When Lumen ends, the pipe
ends, and the tool with it.
"""

from __future__ import annotations

import base64
import io
import itertools
import json
import os
import threading
import time

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from codedoctor.mac import native

ANSWER = "LUMEN_DONE="


def works() -> bool:
    return native.lib() is not None


class Tool:
    """One tool's window. Its methods are called by the agents (computer/macos.py), on their own threads."""

    def __init__(self, proc, number: int, holder: QWidget):
        self.proc, self.number, self.holder, self.pid = proc, number, holder, proc.pid
        self.rect: tuple[int, int, int, int] | None = None  # where it is now; None while it is put away
        self.said = ""
        self._ids = itertools.count(1)
        self._writing = threading.Lock()
        self._waiting: dict[int, list] = {}  # id -> [Event, answer]
        os.set_blocking(proc.stdin.fileno(), False)

    def place(self, line: str, again: bool = False) -> None:
        """Lumen's window thread: never waits. A tool too busy to read is told again with the next look (Glue.look)."""
        if (line == self.said and not again) or not self._writing.acquire(blocking=False):
            return
        try:
            os.write(self.proc.stdin.fileno(), line.encode())  # shorter than a pipe's own measure: all of it or nothing
            self.said = line
        except (OSError, ValueError):
            self.said = ""
        finally:
            self._writing.release()

    def answered(self, line: str) -> None:
        try:
            got = json.loads(line)
        except ValueError:
            return
        slot = self._waiting.get(got.get("id"))
        if slot is not None:
            slot[1] = got
            slot[0].set()

    def ask(self, seconds: float = 12.0, **what) -> dict:
        """The tool does this in its window and answers; an answer that does not come is an error in words."""
        n, end = next(self._ids), time.monotonic() + seconds
        slot = self._waiting[n] = [threading.Event(), None]
        data = (json.dumps({"id": n, **what}) + "\n").encode()
        try:
            with self._writing:
                while data and time.monotonic() < end:
                    try:
                        data = data[os.write(self.proc.stdin.fileno(), data):]
                    except BlockingIOError:
                        time.sleep(0.01)
            if data or not slot[0].wait(max(0.0, end - time.monotonic())):
                raise TimeoutError("the tool's window does not answer (it may still be working on something)")
        finally:
            self._waiting.pop(n, None)
        if slot[1].get("error"):
            raise RuntimeError(slot[1]["error"])
        return slot[1]

    def picture(self):
        from PIL import Image

        return Image.open(io.BytesIO(base64.b64decode(self.ask(do="picture")["png"]))).convert("RGB")

    def click(self, x: int, y: int, button: str, count: int) -> None:
        if self.rect is None:
            raise LookupError("the tool's window is not on the screen now")
        self.ask(do="mouse", x=x - self.rect[0], y=y - self.rect[1], button=button, count=count)

    def type_text(self, text: str) -> None:
        self.ask(do="type", text=text)

    def press(self, keys: list[str]) -> None:
        self.ask(do="keys", keys=list(keys))


class Glue(QObject):
    """Keeps the tools' windows where Lumen's window has room for them: when it moves, is put away, or another program comes."""
    WATCHED = {QEvent.Move, QEvent.Resize, QEvent.Show, QEvent.Hide, QEvent.WindowActivate, QEvent.WindowDeactivate, QEvent.WindowStateChange}

    def __init__(self, view: QWidget):
        super().__init__(view)
        self.view, self.lib = view, native.lib()
        self.tools: dict[str, Tool] = {}
        self.state = -1
        self.watched: list[QObject] = []
        self.timer = QTimer(self)  # what no event tells: another desktop (Mission Control), Lumen hidden with ⌘H
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.look)
        QApplication.instance().applicationStateChanged.connect(lambda _s: self.look())
        QApplication.instance().focusWindowChanged.connect(lambda _w: self.look())

    def add(self, key: str, proc, number: int, holder: QWidget) -> Tool:
        from codedoctor.computer import macos

        tool = self.tools[key] = macos.TOOLS[number] = Tool(proc, number, holder)
        for w in (holder, self.view, self.view.window()):
            if w not in self.watched:
                self.watched.append(w)
                w.installEventFilter(self)
        self.timer.start()
        return tool

    def remove(self, key: str) -> None:
        from codedoctor.computer import macos

        tool = self.tools.pop(key, None)
        if tool is not None:
            macos.TOOLS.pop(tool.number, None)
        if not self.tools:
            self.timer.stop()

    def eventFilter(self, obj, event) -> bool:
        if event.type() in self.WATCHED:
            QTimer.singleShot(0, self.look)  # after the window has its new place
        return False

    def look(self) -> None:
        """Every tool's place as it should be now, said where it changed."""
        top = self.view.window()
        if not self.tools or top.windowHandle() is None:
            return
        handle = int(top.winId())
        state = self.lib.lumen_window_state(handle)
        came = state != self.state  # Lumen came to the front or went behind: the order is made anew even at the same place
        self.state = state
        above = self.lib.lumen_window_number(handle)
        # Lumen is the program in use (or a file window the tool opened): the tool lies one level up, before Lumen's window
        front = bool(state & 4) or self.lib.lumen_front_pid() in {t.pid for t in self.tools.values()}
        any_shown = False
        for tool in self.tools.values():
            shown = tool.holder.isVisible() and not state & 2
            at, size = tool.holder.mapToGlobal(QPoint(0, 0)), tool.holder.size()
            any_shown |= shown
            tool.rect = (at.x(), at.y(), at.x() + size.width(), at.y() + size.height()) if shown else None
            again = shown and (came or not self.lib.lumen_is_before(tool.number, above))  # a question of Lumen's brought its window forward
            tool.place(f"P {at.x()} {at.y()} {size.width()} {size.height()} {above} {int(front)} {int(shown)}\n", again=again)
        for w in QApplication.topLevelWidgets():  # a question of Lumen's lies over the tool: two levels up
            if w is not top and w.isVisible() and w.windowHandle() is not None and w.windowType() in (Qt.Dialog, Qt.Window, Qt.Sheet):
                self.lib.lumen_window_level(int(w.winId()), 2 if front and any_shown else 0)
