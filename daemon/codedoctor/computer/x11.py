"""The desktop an agent can see and act on, on Linux: through the X server (python-xlib). The same methods as WindowsDesktop.

An X11 session: every window, as on Windows. A Wayland session (GNOME and KDE now): Wayland lets no program look at or work
in another one's window, so there only Lumen's own tool on the right is worked in - Lumen and its tools run on X11 there
too (desktop/linuxdesk.py) - and `limits` says so to the agent.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from typing import Callable

from PIL import Image

from codedoctor.computer.desktop import Rect, Window

KEYS = {"ctrl": "Control_L", "control": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "enter": "Return", "return": "Return", "tab": "Tab",
        "esc": "Escape", "escape": "Escape", "backspace": "BackSpace", "delete": "Delete", "del": "Delete", "insert": "Insert", "home": "Home",
        "end": "End", "pageup": "Page_Up", "pagedown": "Page_Down", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
        "space": "space", **{f"f{i}": f"F{i}" for i in range(1, 25)}}
BUTTONS = {"left": 1, "middle": 2, "right": 3}


def reachable() -> bool:
    """There is an X server to talk to."""
    if not os.environ.get("DISPLAY"):
        return False
    try:
        from Xlib import display

        display.Display().close()
        return True
    except Exception:  # not installed, or the server does not answer
        return False


class X11Desktop:
    STOP_HOTKEY = "Ctrl+Alt+End"

    def __init__(self):
        from Xlib import XK, X, display, error, threaded  # noqa: F401  (threaded: the calls come from several threads)
        from Xlib.ext import composite, xtest

        self.X, self.XK, self.xtest, self.composite = X, XK, xtest, composite
        self.bad = (error.XError, error.ConnectionClosedError, error.DisplayConnectionError, OSError)
        self.d = display.Display()
        self.d.set_error_handler(lambda *_a: None)
        self.root = self.d.screen().root
        self.lock = threading.RLock()
        self.wayland = bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"
        self._procs: dict[int, subprocess.Popen] = {}
        self._hotkeys = None
        self._spare: dict[int, int] | None = None  # keys the keyboard does not use -> the letter put on each

    @property
    def limits(self) -> str:
        return ("This desktop runs on Wayland, which lets no program see or work in the windows of others: only the Lumen tool on the "
                "right can be worked in here. In a session on X11 (Xorg) every window can.") if self.wayland else ""

    # --- reading -------------------------------------------------------------------------------------------------------

    def _w(self, handle: int):
        return self.d.create_resource_object("window", int(handle))

    def _prop(self, w, name: str) -> list:
        got = w.get_full_property(self.d.intern_atom(name), self.X.AnyPropertyType)
        return got.value if got is not None else []

    def _title(self, w) -> str:
        for name in ("_NET_WM_NAME", "WM_NAME"):
            value = self._prop(w, name)
            if isinstance(value, (bytes, str)) and value:
                return value.decode("utf-8", "replace") if isinstance(value, bytes) else value
        return ""

    def _rect(self, w) -> Rect:
        """On the screen, with the title bar its frame draws and without the shadow a program draws around itself."""
        size, at = w.get_geometry(), self.root.translate_coords(w, 0, 0)
        left, right, top, bottom = (list(self._prop(w, "_NET_FRAME_EXTENTS")) + [0] * 4)[:4]
        sl, sr, st, sb = (list(self._prop(w, "_GTK_FRAME_EXTENTS")) + [0] * 4)[:4]
        return at.x - left + sl, at.y - top + st, at.x + size.width + right - sr, at.y + size.height + bottom - sb

    def _all(self, minimized: bool, docks: bool = False) -> list[Window]:
        """The managed windows, topmost first."""
        out = []
        with self.lock:
            hidden, dock, back = (self.d.intern_atom(n) for n in ("_NET_WM_STATE_HIDDEN", "_NET_WM_WINDOW_TYPE_DOCK", "_NET_WM_WINDOW_TYPE_DESKTOP"))
            order = self._prop(self.root, "_NET_CLIENT_LIST_STACKING") or self._prop(self.root, "_NET_CLIENT_LIST")
            for handle in reversed(list(order)):
                try:
                    w = self._w(handle)
                    kinds = self._prop(w, "_NET_WM_WINDOW_TYPE")
                    if back in kinds or (dock in kinds and not docks):
                        continue
                    small = hidden in self._prop(w, "_NET_WM_STATE")
                    title = self._title(w)
                    if (small and not minimized) or (not title and not docks):
                        continue
                    pid = (list(self._prop(w, "_NET_WM_PID")) or [0])[0]
                    out.append(Window(int(handle), title, int(pid), self._rect(w), small))
                except self.bad:  # closed while we looked
                    continue
        return out

    def windows(self, minimized: bool = False) -> list[Window]:
        return [] if self.wayland else self._all(minimized)

    def restore(self, handle: int) -> None:
        with self.lock:
            try:
                w = self._w(handle)
                if self.d.intern_atom("_NET_WM_STATE_HIDDEN") in self._prop(w, "_NET_WM_STATE"):
                    w.map()
                    self.d.sync()
                    time.sleep(0.3)
            except self.bad:
                pass

    def foreground(self) -> int | None:
        with self.lock:
            try:
                value = self._prop(self.root, "_NET_ACTIVE_WINDOW")
            except self.bad:
                return None
        return int(value[0]) if len(value) and value[0] else None

    def root_at(self, x: int, y: int) -> int | None:
        return next((w.handle for w in self._all(False, docks=True) if w.contains(x, y)), None)

    def screen_rect(self) -> Rect:
        with self.lock:
            size = self.root.get_geometry()
        return 0, 0, size.width, size.height

    @staticmethod
    def _image(source, x: int, y: int, width: int, height: int, z: int) -> Image.Image:
        raw = source.get_image(x, y, width, height, z, 0xFFFFFFFF)
        return Image.frombytes("RGB", (width, height), raw.data, "raw", "BGRX")

    def capture(self, rect: Rect) -> Image.Image:
        left, top, right, bottom = rect
        _, _, w, h = self.screen_rect()
        x0, y0, x1, y1 = max(0, left), max(0, top), min(w, right), min(h, bottom)
        out = Image.new("RGB", (max(1, right - left), max(1, bottom - top)))
        if x1 > x0 and y1 > y0:
            with self.lock:
                out.paste(self._image(self.root, x0, y0, x1 - x0, y1 - y0, self.X.ZPixmap), (x0 - left, y0 - top))
        return out

    def _top(self, w):
        """The window's outermost one: a child of the root (the window manager's frame, or itself)."""
        while True:
            parent = w.query_tree().parent
            if parent == 0 or parent.id == self.root.id:
                return w
            w = parent

    def capture_window(self, handle: int) -> Image.Image | None:
        """The window's own picture (the Composite extension keeps one for each): what covers it is not in it. None when the
        server has none."""
        with self.lock:
            try:
                w = self._w(handle)
                rect, top = self._rect(w), self._top(w)
                frame = self.root.translate_coords(top, 0, 0)
                size = top.get_geometry()
                top.composite_redirect_window(self.composite.RedirectAutomatic)  # kept by the desktop's compositor too; ours ends below
                try:
                    self.d.sync()
                    picture = top.composite_name_window_pixmap()
                    left, up = max(0, rect[0] - frame.x), max(0, rect[1] - frame.y)
                    width, height = min(size.width - left, rect[2] - rect[0]), min(size.height - up, rect[3] - rect[1])
                    if width < 1 or height < 1:
                        return None
                    img = self._image(picture, left, up, width, height, self.X.ZPixmap)
                    picture.free()
                finally:
                    top.composite_unredirect_window(self.composite.RedirectAutomatic)
                    self.d.flush()
            except (*self.bad, AttributeError, ValueError):
                return None
        return None if max(hi for _, hi in img.getextrema()) == 0 else img

    def cursor(self) -> tuple[int, int]:
        with self.lock:
            at = self.root.query_pointer()
        return at.root_x, at.root_y

    # --- acting --------------------------------------------------------------------------------------------------------

    def _tell_manager(self, handle: int, name: str, data: list[int]) -> None:
        from Xlib.protocol import event

        ev = event.ClientMessage(window=self._w(handle), client_type=self.d.intern_atom(name), data=(32, (data + [0] * 5)[:5]))
        self.root.send_event(ev, event_mask=self.X.SubstructureRedirectMask | self.X.SubstructureNotifyMask)
        self.d.flush()

    def focus(self, handle: int) -> bool:
        if self.foreground() == handle:
            return True
        self.restore(handle)
        with self.lock:
            try:
                self._tell_manager(handle, "_NET_ACTIVE_WINDOW", [2, self.X.CurrentTime, 0])  # 2: asked by the user's own helper
            except self.bad:
                return False
        for _ in range(20):
            if self.foreground() == handle:
                return True
            time.sleep(0.05)
        return False

    def _fake(self, kind: int, detail: int = 0, **more) -> None:
        with self.lock:
            self.xtest.fake_input(self.d, kind, detail, **more)
            self.d.sync()

    def move(self, x: int, y: int) -> None:
        self._fake(self.X.MotionNotify, 0, x=int(x), y=int(y))

    def click(self, x: int, y: int, button: str, count: int) -> None:
        self.move(x, y)
        for _ in range(count):
            self._fake(self.X.ButtonPress, BUTTONS[button])
            self._fake(self.X.ButtonRelease, BUTTONS[button])

    def _code(self, name: str) -> int:
        with self.lock:
            return self.d.keysym_to_keycode(self.XK.string_to_keysym(KEYS.get(name, name)))

    def _letters(self, text: str, send: Callable[[int, bool], None]) -> None:
        """Each letter through the key that has it. Letters no key has (中文) are put on keys the keyboard does not use, and
        stay there: a program that is slow to read them still finds what the key meant. Put anew only when all are taken."""
        with self.lock:
            low, high = self.d.display.info.min_keycode, self.d.display.info.max_keycode
            table = self.d.get_keyboard_mapping(low, high - low + 1)
        if self._spare is None:
            self._spare = {low + i: 0 for i, row in enumerate(table) if not any(row)}
        plain: dict[int, tuple[int, bool]] = {}
        for i, row in enumerate(table):
            for level in (1, 0):
                if low + i not in self._spare and len(row) > level and row[level]:
                    plain[row[level]] = (low + i, level == 1)

        def keysym(ch: str) -> int:
            n = ord(ch)
            return self.XK.string_to_keysym("Return") if ch == "\n" else self.XK.string_to_keysym("Tab") if ch == "\t" else \
                n if 0x20 <= n <= 0x7E or 0xA0 <= n <= 0xFF else 0x01000000 | n

        i = 0
        while i < len(text):
            codes, taken, new = [], {}, {}
            while i < len(text):  # as many letters as the free keys can hold at once
                sym = keysym(text[i])
                if sym in plain:
                    codes.append(plain[sym])
                else:
                    code = next((c for c, s in self._spare.items() if s == sym), None)
                    if code is None or taken.get(code, sym) != sym:
                        code = next((c for c in self._spare if c not in taken), None)
                        if code is None:
                            break
                        new[code] = sym
                        self._spare.pop(code)
                        self._spare[code] = sym  # the last to be put anew
                    taken[code] = sym
                    codes.append((code, False))
                i += 1
            if not codes:
                raise OSError("no key is free to type this letter with")
            if new:
                time.sleep(0.25)  # what was typed with these keys before is read first
                with self.lock:
                    for code, sym in new.items():
                        self.d.change_keyboard_mapping(code, [[sym, sym]])
                    self.d.sync()
                time.sleep(0.25)  # the programs read the new keys before they are pressed
            for code, shift in codes:
                send(code, shift)

    def type_text(self, text: str) -> None:
        shift = self._code("shift")

        def send(code: int, shifted: bool) -> None:
            if shifted:
                self._fake(self.X.KeyPress, shift)
            self._fake(self.X.KeyPress, code)
            self._fake(self.X.KeyRelease, code)
            if shifted:
                self._fake(self.X.KeyRelease, shift)
            time.sleep(0.004)
        self._letters(text.replace("\r\n", "\n"), send)

    def press(self, keys: list[str]) -> None:
        self.hold(keys, 0)

    def look(self, dx: int, dy: int) -> None:
        steps = max(1, min(40, int(max(abs(dx), abs(dy)) / 20)))
        done_x = done_y = 0
        for i in range(1, steps + 1):
            tx, ty = round(dx * i / steps), round(dy * i / steps)
            self._fake(self.X.MotionNotify, 1, x=tx - done_x, y=ty - done_y)  # 1: from where the pointer is
            done_x, done_y = tx, ty
            time.sleep(0.008)

    def hold(self, keys: list[str], seconds: float) -> None:
        codes = [self._code(k) for k in keys]
        for code in codes:
            self._fake(self.X.KeyPress, code)
        try:
            time.sleep(seconds)
        finally:
            for code in reversed(codes):
                self._fake(self.X.KeyRelease, code)

    def mouse_hold(self, button: str, seconds: float) -> None:
        self._fake(self.X.ButtonPress, BUTTONS[button])
        try:
            time.sleep(seconds)
        finally:
            self._fake(self.X.ButtonRelease, BUTTONS[button])

    # --- in the window itself: the user's mouse, keyboard and front window are not touched ------------------------------

    def _deepest(self, handle: int, x: int, y: int):
        """The innermost window at a point of the screen, and the point in it."""
        w = self._w(handle)
        while True:
            at = w.translate_coords(self.root, int(x), int(y))
            if not at.child:
                return w, at.x, at.y
            w = at.child if hasattr(at.child, "id") else self._w(at.child)

    def _event(self, kind, w, detail: int, state: int, x: int, y: int, sx: int, sy: int):
        return kind(time=self.X.CurrentTime, root=self.root, window=w, same_screen=1, child=self.X.NONE, root_x=int(sx), root_y=int(sy),
                    event_x=int(x), event_y=int(y), state=state, detail=detail)

    def post_click(self, handle: int, x: int, y: int, button: str, count: int) -> None:
        from Xlib.protocol import event

        n = BUTTONS[button]
        with self.lock:
            w, cx, cy = self._deepest(handle, x, y)
            self.__dict__.setdefault("_clicked", {})[handle] = (w, cx, cy)
            w.send_event(self._event(event.MotionNotify, w, 0, 0, cx, cy, x, y), event_mask=self.X.PointerMotionMask)
            for _ in range(count):
                w.send_event(self._event(event.ButtonPress, w, n, 0, cx, cy, x, y), event_mask=self.X.ButtonPressMask)
                w.send_event(self._event(event.ButtonRelease, w, n, 0x80 << n, cx, cy, x, y), event_mask=self.X.ButtonReleaseMask)
            self.d.sync()
        time.sleep(0.05)

    def _post_key(self, handle: int, code: int, shifted: bool) -> None:
        from Xlib.protocol import event

        with self.lock:
            w = self.__dict__.get("_clicked", {}).get(handle, (self._w(handle), 1, 1))[0]
            for kind, mask in ((event.KeyPress, self.X.KeyPressMask), (event.KeyRelease, self.X.KeyReleaseMask)):
                w.send_event(self._event(kind, w, code, self.X.ShiftMask if shifted else 0, 1, 1, 1, 1), event_mask=mask)
            self.d.sync()

    def post_text(self, handle: int, text: str) -> None:
        def send(code: int, shifted: bool) -> None:
            self._post_key(handle, code, shifted)
            time.sleep(0.006)
        self._letters(text.replace("\r\n", "\n"), send)

    def post_keys(self, handle: int, keys: list[str]) -> None:
        for key in keys:
            self._post_key(handle, self._code(key), False)
            time.sleep(0.02)

    # --- programs ------------------------------------------------------------------------------------------------------

    def launch(self, path: str, args: list[str], cwd: str | None, quiet: bool = False) -> int:
        proc = subprocess.Popen([path, *args], cwd=cwd, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        self._procs[proc.pid] = proc
        return proc.pid

    def close(self, pid: int, force: bool) -> bool:
        proc = self._procs.get(pid)
        if proc is None:
            return False
        if force:
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                proc.terminate()
            return True
        closed = False
        for w in self._all(True):
            if w.pid == pid:
                with self.lock:
                    self._tell_manager(w.handle, "_NET_CLOSE_WINDOW", [self.X.CurrentTime, 2])  # the program may still ask to save
                closed = True
        return closed

    def running(self, pid: int) -> bool:
        proc = self._procs.get(pid)
        return proc is not None and proc.poll() is None

    def watch_stop_hotkey(self, on_stop: Callable[[], None]) -> None:
        """Ctrl+Alt+End anywhere stops all computer use, with a connection of its own that waits for the keys."""
        def loop():
            from Xlib import display

            try:
                d = self._hotkeys = display.Display()
                d.set_error_handler(lambda *_a: None)
                root, code = d.screen().root, d.keysym_to_keycode(self.XK.string_to_keysym("End"))
                for extra in (0, self.X.LockMask, self.X.Mod2Mask, self.X.LockMask | self.X.Mod2Mask):  # Caps Lock and Num Lock on or off
                    root.grab_key(code, self.X.ControlMask | self.X.Mod1Mask | extra, 1, self.X.GrabModeAsync, self.X.GrabModeAsync)
                d.sync()
                while True:
                    if d.next_event().type == self.X.KeyPress:
                        on_stop()
            except Exception:  # the connection closed (shutdown), or another program owns the keys
                return
        threading.Thread(target=loop, name="computer-stop-hotkey", daemon=True).start()

    def shutdown(self) -> None:
        d, self._hotkeys = self._hotkeys, None
        if d is not None:
            try:
                d.display.socket.close()
            except OSError:
                pass
