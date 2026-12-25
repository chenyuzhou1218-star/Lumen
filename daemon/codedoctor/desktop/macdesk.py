"""Lumen on a Mac's desktop (2026-12-24): what has to be right before Qt starts, and what Windows gives by itself.

    usual_places()   the PATH a terminal has, for a Lumen started from Finder: Homebrew, node, Claude Code, Codex
    before_qt()      around the first window: names, letters, the Dock's icon
    Menu(win)        the menu bar at the top of the screen
    paper(win, ui)   the strip above the page in the page's own colour
    leave()          what the user has to allow before Lumen may see the screen and work in other programs
    tell()           a notification of the Mac's, and what a click on it does
    show_in_finder() a file selected in its folder

Used on a Mac only.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

from codedoctor.desktop.macwords import QT, word

MAC = sys.platform == "darwin"
CODEX = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"  # ChatGPT brings Codex along


# --- programs of the user ------------------------------------------------------------------------------------------

def _paths_files() -> list[str]:
    """What the Mac itself gives every terminal: /etc/paths and the files in /etc/paths.d."""
    out = []
    for file in [Path("/etc/paths"), *sorted(Path("/etc/paths.d").glob("*"))]:
        try:
            out += [line.strip() for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
        except OSError:
            pass
    return out


def usual_places(ask_shell: bool = True) -> None:
    """Finder starts a program with four folders in its PATH. A terminal's has more: Homebrew's come first, as Homebrew puts
    them, then the system's list, then the folders the AI programs and node are usually in (as on Linux). What the user's own
    shell adds beyond that is asked from the shell itself, in the background."""
    from codedoctor.desktop import linuxdesk

    have = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    if "/usr/local/bin" not in have:  # a terminal's PATH has it on every Mac: this one came from Finder
        first = ["/opt/homebrew/bin", "/opt/homebrew/sbin", "/Library/Frameworks/Python.framework/Versions/Current/bin", *_paths_files()]
        os.environ["PATH"] = os.pathsep.join(dict.fromkeys(p for p in [*first, *have] if os.path.isdir(p)))
        if ask_shell:
            threading.Thread(target=_ask_shell, name="lumen-path", daemon=True).start()
    linuxdesk.usual_places()


def _ask_shell(seconds: float = 10.0) -> None:
    from codedoctor.desktop import posixpty

    mark = "LUMEN-PATH="
    try:
        out = subprocess.run([posixpty.shell(), "-l", "-i", "-c", f'printf "\\n{mark}%s\\n" "$PATH"'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=seconds, start_new_session=True, cwd=str(Path.home())).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return
    line = next((x[len(mark):] for x in out.splitlines() if x.startswith(mark)), "")
    if ":" not in line and line:
        line = line.replace(" ", os.pathsep)  # fish keeps it as a list
    if line:
        now = os.environ.get("PATH", "").split(os.pathsep)
        os.environ["PATH"] = os.pathsep.join(dict.fromkeys(p for p in [*line.split(os.pathsep), *now] if p))


# --- before Qt -------------------------------------------------------------------------------------------------------

def before_qt() -> None:
    """Finder names no language: without this, programs started here write ? for every letter that is not English."""
    usual_places()
    if not any(os.environ.get(k) for k in ("LC_ALL", "LC_CTYPE", "LANG")):
        os.environ["LC_CTYPE"] = "UTF-8"


# --- the menu bar ------------------------------------------------------------------------------------------------------

def _translator():
    from PySide6.QtCore import QTranslator

    class Words(QTranslator):
        def translate(self, context, source, disambiguation=None, n=-1):  # noqa: ARG002
            key = QT.get(source) if context == "MAC_APPLICATION_MENU" else None
            return word(key).replace("Lumen", "%1") if key else None  # None: ask the next one ("" would be the answer to everything)

        def isEmpty(self):  # noqa: N802 (Qt asks nobody who says so)
            return False
    return Words()


def _edit(what: str) -> None:
    """撤销, 拷贝 ... for whatever has the keyboard: a box of Lumen's, or the page (its text boxes, the terminal)."""
    from PySide6.QtWebEngineCore import QWebEnginePage
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication

    w = QApplication.focusWidget()
    at = w
    while at is not None and not isinstance(at, QWebEngineView):
        at = at.parentWidget()
    if at is not None:
        at.page().triggerAction(getattr(QWebEnginePage, what[0].upper() + what[1:]))
    elif w is not None and callable(getattr(w, what, None)):
        getattr(w, what)()


class Menu:
    """The menu bar of one Lumen window. The keys in it are the window's shortcuts: app.MainWindow makes no others for them."""
    KEYS = {"Ctrl+N", "Ctrl+Shift+N", "Ctrl+K", "Ctrl+F", "Ctrl+B", "Ctrl+J", "Ctrl+Shift+B", "Ctrl+,", "Ctrl+/", "Ctrl+-"}

    def __init__(self, win, new_window):
        from PySide6.QtCore import QCoreApplication, QTimer
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QMenuBar

        from codedoctor.mac import native

        self.translator = _translator()
        QCoreApplication.installTranslator(self.translator)
        self.bar = QMenuBar(None)  # nobody's child: the screen's, whichever of Lumen's windows is in front
        self.actions: dict[str, QAction] = {}
        self.menus = {}
        go = win.navigate
        lib = native.lib()
        self._menu("file", [("new_chat", "Ctrl+N", lambda: go("home")), ("new_window", "Ctrl+Shift+N", new_window), ("search", "Ctrl+K", win.open_palette), None,
                            ("open", "Ctrl+O", win.open_folder), ("in_finder", "", win.open_project_folder), ("export", "", win.export_chat), None,
                            ("close", "Ctrl+W", win.close),
                            ("settings", "Ctrl+,", lambda: go("settings")), ("about", "", lambda: lib and lib.lumen_about())])
        self._menu("edit", [("undo", "Ctrl+Z", None), ("redo", "Ctrl+Shift+Z", None), None, ("cut", "Ctrl+X", None), ("copy", "Ctrl+C", None),
                            ("paste", "Ctrl+V", None), ("selectAll", "Ctrl+A", None), None, ("find", "Ctrl+F", win.find_in_chat)])
        self._menu("view", [("side", "Ctrl+B", win.toggle_sidebar), ("terminal", "Ctrl+J", lambda: go("terminal")), ("browser", "Ctrl+Shift+B", lambda: go("browser")),
                            ("plugins", "", lambda: go("plugins")), None, ("bigger", "Ctrl++", lambda: win.step_text(1)), ("smaller", "Ctrl+-", lambda: win.step_text(-1)), None,
                            ("full", "Meta+Ctrl+F", lambda: win.showNormal() if win.isFullScreen() else win.showFullScreen())])
        self._menu("window", [("minimize", "Ctrl+M", win.showMinimized), ("zoom", "", lambda: win.showNormal() if win.isMaximized() else win.showMaximized())])
        self._menu("help", [("book", "Ctrl+?", lambda: go("book")), ("keys", "Ctrl+/", win.show_keys)])
        self.actions["settings"].setMenuRole(QAction.PreferencesRole)
        self.actions["about"].setMenuRole(QAction.AboutRole)
        self.helped = native.NOTHING(lambda: QTimer.singleShot(0, lambda: go("book")))
        if lib is not None:
            lib.lumen_help_key(self.helped)
            QTimer.singleShot(0, self._its_own)  # once the bar is on the screen

    def _menu(self, name: str, items: list) -> None:
        from PySide6.QtGui import QAction, QKeySequence

        menu = self.menus[name] = self.bar.addMenu(word(name))
        for item in items:
            if item is None:
                menu.addSeparator()
                continue
            key, keys, do = item
            act = self.actions[key] = QAction(word(key), menu)
            act.setMenuRole(QAction.NoRole)  # Qt would move whatever sounds like settings by itself
            if keys:
                act.setShortcut(QKeySequence(keys, QKeySequence.PortableText))
            act.triggered.connect(lambda _=False, do=do, key=key: do() if do else _edit(key))
            menu.addAction(act)

    @staticmethod
    def _its_own() -> None:
        from codedoctor.mac import native

        if (lib := native.lib()) is not None:
            lib.lumen_menu_bar(word("window").encode("utf-8"))
            lib.lumen_app_menu(*(word(k).encode("utf-8") for k in ("services", "hide", "hide_others", "show_all", "quit")))

    def retitle(self) -> None:
        """The interface language changed (设置 → 外观)."""
        from PySide6.QtCore import QCoreApplication

        for key, act in self.actions.items():
            act.setText(word(key))
        for key, menu in self.menus.items():
            menu.setTitle(word(key))
        QCoreApplication.removeTranslator(self.translator)  # put in again: Qt asks once more for its own part of the menu
        QCoreApplication.installTranslator(self.translator)
        self._its_own()

    def close(self) -> None:
        from PySide6.QtCore import QCoreApplication

        from codedoctor.mac import native

        if (lib := native.lib()) is not None:
            lib.lumen_help_key(native.NOTHING())
        QCoreApplication.removeTranslator(self.translator)
        self.bar.deleteLater()


def paper(win, ui: dict) -> None:
    """The strip above the page has the page's own white, or its dark."""
    from PySide6.QtWidgets import QApplication

    from codedoctor.desktop.web_chat import paper as colour
    from codedoctor.mac import native

    if QApplication.platformName() != "cocoa":  # a test without a screen
        return
    if (lib := native.lib()) is not None and win.windowHandle() is not None:
        c = colour(ui)
        lib.lumen_window_paper(int(win.winId()), c.redF(), c.greenF(), c.blueF(), int(ui.get("mode") == "dark"))


# --- what the user allows once -------------------------------------------------------------------------------------------------

_PANES = {"see": "Privacy_ScreenCapture", "act": "Privacy_Accessibility"}


def leave() -> list[dict]:
    """The two things macOS asks its user about before computer use can work, for the 电脑操作 page. Nobody is asked anything here."""
    from codedoctor.desktop.locale import t
    from codedoctor.mac import native

    if not MAC or (lib := native.lib()) is None:
        return []
    return [{"key": "see", "label": t("看屏幕"), "note": t("截屏，读窗口的标题"), "ok": bool(lib.lumen_may_see(0))},
            {"key": "act", "label": t("动鼠标和键盘"), "note": t("在别的程序里点击、打字"), "ok": bool(lib.lumen_may_act(0))}]


def ask_leave(what: str) -> None:
    """The button beside it: the Mac puts Lumen into its list, and System Settings opens at that list."""
    from codedoctor.mac import native

    if what not in _PANES or (lib := native.lib()) is None:
        return
    (lib.lumen_may_see if what == "see" else lib.lumen_may_act)(1)
    subprocess.Popen(["/usr/bin/open", f"x-apple.systempreferences:com.apple.preference.security?{_PANES[what]}"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --- notifications, and files -----------------------------------------------------------------------------------------------

_clicked = None  # the last one's way back: kept as long as the Mac may call it
_told = 0


def tell(title: str, text: str, clicked=None) -> bool:
    """A notification of the Mac's own. `clicked` is called on the window's thread when the user clicks the last one. False: this
    Lumen is not an app of the Mac's (run from its code)."""
    global _clicked, _told
    from codedoctor.mac import native

    lib = native.lib()
    if lib is None:
        return False
    _told += 1
    name = f"lumen-{os.getpid()}-{_told}"
    _clicked = native.NAMED(lambda got: clicked() if clicked and got == name.encode() else None)
    return bool(lib.lumen_notify(name.encode(), title.encode("utf-8"), text.encode("utf-8"), _clicked))


def keep_clipboard() -> None:
    """The last thing before Lumen ends (app.end_process): what was copied in it can still be pasted afterwards."""
    from PySide6.QtGui import QGuiApplication

    from codedoctor.mac import native

    if QGuiApplication.instance() is not None and QGuiApplication.platformName() == "cocoa" and (lib := native.lib()) is not None:
        lib.lumen_keep_clipboard()


def show_in_finder(path: Path) -> None:
    subprocess.Popen(["/usr/bin/open", "-R", str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
