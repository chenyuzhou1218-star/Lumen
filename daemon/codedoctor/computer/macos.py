"""The desktop an agent can see and act on, on a Mac: through liblumenmac.dylib (mac/native.py). The same methods as WindowsDesktop.

macOS asks the user twice before a program may do this: seeing the screen, and acting in other programs (System Settings,
Privacy & Security). Its own window asks when Lumen first needs it, and until then the agent is told in words what is
missing (`refused`). Lumen's own tool on the right needs neither: that program takes its clicks and gives its picture itself
(TOOLS, filled by desktop/macglue.py).

Places are points, as Qt has them on a Mac (one point is two pixels of a Retina screen), so a picture is as large as its window.
"""

from __future__ import annotations

import ctypes
import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from PIL import Image

from codedoctor.computer.desktop import Rect, Window
from codedoctor.mac import native

BUTTONS = {"left": 0, "right": 1, "middle": 2}
# the keys that are the same on every keyboard, by Apple's numbers; letters are looked up on the user's own (AZERTY has another a)
CODES = {"cmd": 0x37, "command": 0x37, "shift": 0x38, "alt": 0x3A, "option": 0x3A, "ctrl": 0x3B, "control": 0x3B, "enter": 0x24, "return": 0x24,
         "tab": 0x30, "space": 0x31, "backspace": 0x33, "esc": 0x35, "escape": 0x35, "delete": 0x75, "del": 0x75, "insert": 0x72, "home": 0x73,
         "end": 0x77, "pageup": 0x74, "pagedown": 0x79, "left": 0x7B, "right": 0x7C, "down": 0x7D, "up": 0x7E,
         **dict(zip((f"f{i}" for i in range(1, 21)), (0x7A, 0x78, 0x63, 0x76, 0x60, 0x61, 0x62, 0x64, 0x65, 0x6D, 0x67, 0x6F, 0x69, 0x6B, 0x71, 0x6A, 0x40, 0x4F,
                                                      0x50, 0x5A)))}
US = dict(zip("asdfhgzxcv", range(10))) | dict(zip("bqweryt123465=97-80]ou[ip", (0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18, 0x19,
                                                                          0x1A, 0x1B, 0x1C, 0x1D, 0x1E, 0x1F, 0x20, 0x21, 0x22, 0x23))) | \
    dict(zip("lj'k;\\,/nm.`", (0x25, 0x26, 0x27, 0x28, 0x29, 0x2A, 0x2B, 0x2C, 0x2D, 0x2E, 0x2F, 0x32)))
TOOLS: dict[int, object] = {}  # window number -> Lumen's own tool on the right (desktop/macglue.Tool)

SEE = ("macOS does not let Lumen see the screen yet. The user allows it once: System Settings > Privacy & Security > Screen & System Audio "
       "Recording > Lumen, and then opens Lumen again. Tell them so and stop here; do not try again before they did it.")
ACT = ("macOS does not let Lumen work in other programs yet. The user allows it once: System Settings > Privacy & Security > Accessibility > "
       "Lumen. Tell them so and stop here; do not try again before they did it.")


class MacDesktop:
    STOP_HOTKEY = "⌃⌥Esc"
    TOOL_SHORTCUTS = True  # the tool on the right takes its keys itself, ⌘Z too
    KEYS = {*CODES, *(c for c in US if c.isalnum())}
    # shortcuts that act outside the window: other programs, the system's own menus, the lock screen, pictures of the screen
    BLOCKED = [{"cmd", "tab"}, {"cmd", "space"}, {"ctrl", "space"}, {"alt", "cmd", "esc"}, {"ctrl", "cmd", "q"}, {"shift", "cmd", "q"},
               {"ctrl", "up"}, {"ctrl", "down"}, {"ctrl", "left"}, {"ctrl", "right"}, {"cmd", "h"}, {"shift", "cmd", "3"}, {"shift", "cmd", "4"},
               {"shift", "cmd", "5"}, {"f3"}, {"f4"}, {"f11"}]
    IRREVERSIBLE = {frozenset({"cmd", "q"}): "quits the program, possibly without saving",
                    frozenset({"cmd", "backspace"}): "moves files to the Trash", frozenset({"cmd", "delete"}): "moves files to the Trash",
                    frozenset({"shift", "cmd", "backspace"}): "empties the Trash"}

    def __init__(self, lib=None):
        self.lib = lib or native.lib()
        self._procs: dict[int, subprocess.Popen | None] = {}  # started here; None: an app, which the system started for us
        self._asked: set[str] = set()
        self._away: tuple[float, list[dict]] = (-9.0, [])
        self._letters: dict[str, int] = {}
        self._called = None  # the stop keys' way back: kept as long as the library may call it
        self._lock = threading.Lock()

    # --- what the user allows ------------------------------------------------------------------------------------------

    def _may(self, what: str) -> bool:
        """Allowed by the user; the Mac's own window asks them the first time it is really needed."""
        ask = what not in self._asked
        self._asked.add(what)
        return bool(self.lib.lumen_may_see(ask) if what == "see" else self.lib.lumen_may_act(ask))

    def refused(self, kind: str) -> str:
        """Why macOS would not let this be done now, in words for the agent; "" when it would (computer/gate.py asks first)."""
        if kind in ("launch", "terminal"):
            return ""
        return "" if self._may("act") else ACT

    @property
    def limits(self) -> str:
        """For the agent, with the list of windows. Nobody is asked anything here."""
        return "\n".join(text for text, ok in ((SEE, self.lib.lumen_may_see(0)), (ACT, self.lib.lumen_may_act(0))) if not ok)

    # --- reading -------------------------------------------------------------------------------------------------------

    @staticmethod
    def _window(row: dict, minimized: bool = False) -> Window:
        """Named as on other systems: what the window shows, and its program. Without leave to see the screen only the program."""
        title, app = row["title"].strip(), row["app"].strip()
        name = title if app.casefold() in title.casefold() else f"{title} - {app}" if title else app
        left, top = round(row["x"]), round(row["y"])
        return Window(int(row["id"]), name or app, int(row["pid"]), (left, top, left + round(row["w"]), top + round(row["h"])), minimized)

    def _all(self, minimized: bool = False) -> list[Window]:
        """Topmost first: normal windows, palettes and questions; not the menu bar, the Dock and notices."""
        rows = [r for r in native.rows(self.lib.lumen_windows()) if r["layer"] in (0, 3, 8) and r["w"] >= 40 and r["h"] >= 40]
        out = [self._window(r) for r in rows]
        if minimized:
            with self._lock:
                at, away = self._away
                if time.monotonic() - at > 1.0:
                    away = native.rows(self.lib.lumen_put_away())
                    self._away = (time.monotonic(), away)
            here = {w.handle for w in out}
            out += [self._window(r, True) for r in away if r["id"] not in here]
        return out

    def windows(self, minimized: bool = False) -> list[Window]:
        tools = {getattr(t, "pid", 0) for t in TOOLS.values()}
        return [w for w in self._all(minimized) if w.pid not in tools]  # Lumen's own tools come through the gate's sandbox

    def _pid(self, handle: int) -> int:
        w = next((w for w in self._all(True) if w.handle == handle), None)
        return w.pid if w else 0

    def restore(self, handle: int) -> None:
        if (pid := self._pid(handle)) and self.lib.lumen_window(pid, handle, 0):
            time.sleep(0.4)
            self._away = (-9.0, [])

    def foreground(self) -> int | None:
        pid = self.lib.lumen_front_pid()
        return next((w.handle for w in self._all() if w.pid == pid), None)

    def root_at(self, x: int, y: int) -> int | None:
        return int(self.lib.lumen_window_at(float(x), float(y))) or None

    def screen_rect(self) -> Rect:
        at = (ctypes.c_double * 4)()
        self.lib.lumen_screen(at)
        return round(at[0]), round(at[1]), round(at[0] + at[2]), round(at[1] + at[3])

    def capture(self, rect: Rect) -> Image.Image:
        if not self._may("see"):
            raise PermissionError(SEE)
        left, top, right, bottom = rect
        width, height = max(1, right - left), max(1, bottom - top)
        img = native.pixels(self.lib.lumen_look(float(left), float(top), width, height), width, height)
        if img is None:
            raise PermissionError("macOS gave no picture of the screen")
        return img

    def capture_window(self, handle: int) -> Image.Image | None:
        if (tool := TOOLS.get(handle)) is not None:
            return tool.picture()
        if not self._may("see"):
            raise PermissionError(SEE)
        width, height = ctypes.c_int(), ctypes.c_int()
        got = self.lib.lumen_look_at(handle, ctypes.byref(width), ctypes.byref(height))
        return native.pixels(got, width.value, height.value)

    def cursor(self) -> tuple[int, int]:
        at = (ctypes.c_double * 2)()
        self.lib.lumen_pointer(at)
        return round(at[0]), round(at[1])

    # --- acting --------------------------------------------------------------------------------------------------------

    def _must(self) -> None:
        if not self._may("act"):
            raise PermissionError(ACT)

    def focus(self, handle: int) -> bool:
        if self.foreground() == handle:
            return True
        pid = self._pid(handle)
        if not pid or not self.lib.lumen_window(pid, handle, 1):
            return False
        self._away = (-9.0, [])
        for _ in range(30):
            if self.foreground() == handle:
                return True
            time.sleep(0.05)
        return False

    def _mouse(self, kind: int, x: float, y: float, button: str = "left", click: int = 0, dx: float = 0, dy: float = 0, pid: int = 0, window: int = 0) -> None:
        self.lib.lumen_mouse(kind, float(x), float(y), BUTTONS[button], click, float(dx), float(dy), pid, window)

    def move(self, x: int, y: int) -> None:
        self._must()
        at = self.cursor()
        self._mouse(0, x, y, dx=x - at[0], dy=y - at[1])

    def click(self, x: int, y: int, button: str, count: int) -> None:
        self.move(x, y)
        time.sleep(0.03)  # what lies under the pointer notices it first (a menu, a button that lights up)
        for n in range(1, count + 1):
            self._mouse(1, x, y, button, n)
            time.sleep(0.02)
            self._mouse(2, x, y, button, n)
            time.sleep(0.02)

    def _code(self, name: str) -> int:
        name = name.lower()
        if name in CODES:
            return CODES[name]
        if not self._letters:
            found = (ctypes.c_int * 128)()
            self.lib.lumen_keyboard(found)
            self._letters = {chr(i): code for i, code in enumerate(found) if code >= 0} or dict(US)
        return self._letters.get(name, US.get(name, 0))

    def _letter(self, ch: str, pid: int = 0) -> None:
        if ch in "\n\t":
            code = CODES["enter" if ch == "\n" else "tab"]
            self.lib.lumen_key(code, 1, pid)
            self.lib.lumen_key(code, 0, pid)
        else:
            self.lib.lumen_letter(ch.encode("utf-8"), pid)

    def type_text(self, text: str) -> None:
        self._must()
        for ch in text.replace("\r\n", "\n"):
            self._letter(ch)
            time.sleep(0.006)

    def press(self, keys: list[str]) -> None:
        self.hold(keys, 0.03)

    def look(self, dx: int, dy: int) -> None:
        self._must()
        steps = max(1, min(40, int(max(abs(dx), abs(dy)) / 20)))
        done_x = done_y = 0
        left, top, right, bottom = self.screen_rect()
        for i in range(1, steps + 1):
            tx, ty = round(dx * i / steps), round(dy * i / steps)
            x, y = self.cursor()
            sx, sy = tx - done_x, ty - done_y
            self._mouse(0, min(max(x + sx, left), right - 1), min(max(y + sy, top), bottom - 1), dx=sx, dy=sy)  # a game reads how far, not where
            done_x, done_y = tx, ty
            time.sleep(0.008)

    def hold(self, keys: list[str], seconds: float) -> None:
        self._must()
        order = sorted(keys, key=lambda k: CODES.get(k.lower(), 0) not in range(0x37, 0x3C))  # what is held comes first
        codes = [self._code(k) for k in order]
        try:
            for code in codes:
                self.lib.lumen_key(code, 1, 0)
                time.sleep(0.008)
            time.sleep(seconds)
        finally:
            for code in reversed(codes):
                self.lib.lumen_key(code, 0, 0)

    def mouse_hold(self, button: str, seconds: float) -> None:
        self._must()
        x, y = self.cursor()
        self._mouse(1, x, y, button, 1)
        try:
            time.sleep(seconds)
        finally:
            self._mouse(2, x, y, button, 1)

    # --- in the window itself: the user's mouse, keyboard and front window are not touched ------------------------------

    def post_click(self, handle: int, x: int, y: int, button: str, count: int) -> None:
        if (tool := TOOLS.get(handle)) is not None:
            tool.click(x, y, button, count)
            return
        self._must()
        pid = self._pid(handle)
        self._mouse(0, x, y, pid=pid, window=handle)
        for n in range(1, count + 1):
            self._mouse(1, x, y, button, n, pid=pid, window=handle)
            self._mouse(2, x, y, button, n, pid=pid, window=handle)
        time.sleep(0.05)

    def post_text(self, handle: int, text: str) -> None:
        if (tool := TOOLS.get(handle)) is not None:
            tool.type_text(text)
            return
        self._must()
        pid = self._pid(handle)
        for ch in text.replace("\r\n", "\n"):
            self._letter(ch, pid)
            time.sleep(0.006)

    def post_keys(self, handle: int, keys: list[str]) -> None:
        if (tool := TOOLS.get(handle)) is not None:
            tool.press(keys)
            return
        self._must()
        pid = self._pid(handle)
        for key in keys:
            code = self._code(key)
            self.lib.lumen_key(code, 1, pid)
            self.lib.lumen_key(code, 0, pid)
            time.sleep(0.02)

    # --- programs ------------------------------------------------------------------------------------------------------

    def find_program(self, name: str) -> str | None:
        """An app by its path or its name (Safari, 备忘录), else a program a terminal knows."""
        from codedoctor import programs

        name = name.strip().strip('"')
        if not name:
            return None
        whole = os.path.expanduser(name)
        if whole.rstrip("/").endswith(".app") and os.path.isdir(whole):
            return whole.rstrip("/")
        if os.path.isabs(whole):
            return whole if os.path.isfile(whole) else None
        return find_app(name) or native.text(self.lib.lumen_find_app(name.encode("utf-8"))) or programs.which(name)

    def launch(self, path: str, args: list[str], cwd: str | None, quiet: bool = False) -> int:
        if path.endswith(".app"):
            pid = self.lib.lumen_open_app(path.encode("utf-8"), json.dumps([str(a) for a in args]).encode("utf-8"), int(quiet))
            if not pid:
                raise OSError(f"macOS did not start {os.path.basename(path)}")
            self._procs[pid] = None
            return pid
        proc = subprocess.Popen([path, *args], cwd=cwd, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        self._procs[proc.pid] = proc
        return proc.pid

    def close(self, pid: int, force: bool) -> bool:
        if pid not in self._procs:
            return False
        if self.lib.lumen_quit_app(pid, int(force)):  # asked to quit as its menu does it: it may still ask to save
            return True
        proc = self._procs[pid]
        if proc is None:
            return False
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            proc.terminate()
        return True

    def running(self, pid: int) -> bool:
        if pid not in self._procs:
            return False
        if (proc := self._procs[pid]) is not None:
            return proc.poll() is None
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def watch_stop_hotkey(self, on_stop: Callable[[], None]) -> None:
        """⌃⌥Esc anywhere stops all computer use."""
        def pressed() -> None:
            threading.Thread(target=on_stop, name="computer-stop", daemon=True).start()  # it writes to the database: not on the window's thread

        self._called = native.NOTHING(pressed)
        self.lib.lumen_stop_keys(self._called)

    def shutdown(self) -> None:
        self.lib.lumen_stop_keys(ctypes.cast(None, native.NOTHING))
        self._called = None


FOLDERS = ("/Applications", "~/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities",
           "/System/Library/CoreServices", "/System/Library/CoreServices/Applications")


def _names(app: Path) -> set[str]:
    """What the Mac calls this app, in every language it has (Notes: 备忘录, Notizen, Notas)."""
    import plistlib

    out: set[str] = set()
    spots = [app / "Contents" / "Resources", app / "Wrapper"]
    for file in [spots[0] / "InfoPlist.loctable", *spots[0].glob("*.lproj/InfoPlist.strings")]:
        try:
            got = plistlib.loads(file.read_bytes())
        except (OSError, ValueError, plistlib.InvalidFileException):
            continue
        for words in (got.values() if file.suffix == ".loctable" else [got]):
            if isinstance(words, dict):
                out |= {str(words[k]).casefold() for k in ("CFBundleDisplayName", "CFBundleName") if words.get(k)}
    return out


def find_app(name: str) -> str | None:
    """The app of this name, as its .app folder: by the folder's own name first, then by what it is called in the user's language."""
    wanted = name.removesuffix(".app").strip().casefold()
    apps: list[Path] = []
    for folder in FOLDERS:
        apps += sorted(Path(folder).expanduser().glob("*.app"))
    return next((str(a) for a in apps if a.stem.casefold() == wanted), None) or next((str(a) for a in apps if wanted in _names(a)), None)
