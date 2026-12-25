"""A tool's window inside Lumen's on Linux (X11, or XWayland on a Wayland desktop; desktop/tool_view.py).

Windows looks after two things by itself when a window lives inside another program's. X11 does not, and here Lumen does them:

  the place     the tool opens its menus and lists where it believes its window is on the screen. When Lumen's window moves,
                nothing tells the tool; as the window managers do for a window in their frame, it is told with an event of its own.
  the keyboard  a click in the tool takes the keyboard there (embed.py); a click back in Lumen has to bring it back, because
                for the window manager Lumen's window had it all along.

No event filter on the whole application: with one written in Python, Qt WebEngine's window crashed as soon as a tool was
laid into it (2026-12-22). Only the windows and widgets concerned are watched.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QEvent, QObject, QTimer


class Host(QObject):
    def __init__(self, view):
        from Xlib import threaded  # noqa: F401  (the agents' thread asks for the place too)
        from Xlib import X, display, error
        from Xlib.protocol import event

        super().__init__(view)
        self.X, self.protocol, self.errors = X, event, (error.XError, error.ConnectionClosedError, OSError)
        self.view = view
        self.lock = threading.Lock()
        self.d = display.Display()
        self.d.set_error_handler(lambda *_a: None)  # a window that is gone meanwhile is no reason for a word on the console
        self.holders: dict[int, object] = {}
        self.told: dict[int, tuple] = {}
        self.later = QTimer(self)
        self.later.setSingleShot(True)
        self.later.setInterval(60)
        self.later.timeout.connect(self.tell_places)
        self.watched: list = []

    def add(self, handle: int, holder) -> None:
        self.holders[handle] = holder
        self._watch(holder, self.view, self.view.window())
        holder.destroyed.connect(lambda *_a: (self.holders.pop(handle, None), self.told.pop(handle, None)))
        self.later.start()

    def _watch(self, *more) -> None:
        """The widgets whose place matters, and every window of Lumen's own that can be clicked (the page, the browser ...)."""
        from PySide6.QtWidgets import QWidget

        top = self.view.window()
        inside = set(map(id, self.holders.values()))
        windows = [w.windowHandle() for w in (top, *top.findChildren(QWidget)) if w.windowHandle() is not None and id(w) not in inside]
        for w in (*more, *windows):
            if w not in self.watched:
                self.watched.append(w)
                w.installEventFilter(self)

    def rect(self, handle: int) -> tuple[int, int, int, int] | None:
        """Its place on the screen, or None while it is not to be seen."""
        with self.lock:
            try:
                w = self.d.create_resource_object("window", handle)
                if w.get_attributes().map_state != self.X.IsViewable:
                    return None
                size = w.get_geometry()
                at = self.d.screen().root.translate_coords(w, 0, 0)  # where the window's own corner lies on the screen
            except self.errors:
                return None
        if size.width < 20 or size.height < 20:
            return None
        return at.x, at.y, at.x + size.width, at.y + size.height

    def tell_places(self) -> None:
        for handle in list(self.holders):
            rect = self.rect(handle)
            if rect is None or self.told.get(handle) == rect:
                continue
            left, top, right, bottom = rect
            with self.lock:
                try:
                    w = self.d.create_resource_object("window", handle)
                    w.send_event(self.protocol.ConfigureNotify(window=w, event=w, above_sibling=self.X.NONE, x=left, y=top, width=right - left,
                                                            height=bottom - top, border_width=0, override=0),
                                 event_mask=self.X.StructureNotifyMask)
                    self.d.flush()
                except self.errors:
                    continue
            self.told[handle] = rect

    def take_keyboard_back(self) -> None:
        """The keyboard to Lumen's window, when a tool's window inside it has it."""
        with self.lock:
            try:
                if getattr(self.d.get_input_focus().focus, "id", 0) not in self.holders:
                    return
                top = self.d.create_resource_object("window", int(self.view.window().winId()))
                top.set_input_focus(self.X.RevertToParent, self.X.CurrentTime)
                self.d.flush()
            except self.errors:
                return

    def eventFilter(self, obj, event) -> bool:
        kind = event.type()
        if kind in (QEvent.Move, QEvent.Resize, QEvent.Show) and self.holders:
            self.later.start()
        elif kind == QEvent.MouseButtonPress and self.holders and not obj.isWidgetType():  # a window's own event: once a click
            self.take_keyboard_back()
        return False
