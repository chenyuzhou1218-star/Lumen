"""Inside Lumen (2026-11-10). Started with LUMEN_EMBED=1, the window never shows on the desktop by itself: it is made
frameless and off-screen, its handle is printed (LUMEN_HWND=...), and Lumen takes it into its own window, above the
chat (desktop/tool_view.py in Lumen). Without the variable, the window shows as always. The same file in every tool.

Lumen gives the tool whatever room the user leaves it, often less than the window's own layout needs. Qt then lays the
parts over each other (2026-11-12: CodeCut's 素材, 播放器 and 项目概览 overlapped in a short strip). So inside Lumen the
window's content sits in a scroll area: below the size it needs it scrolls, it never overlaps.

A Mac lays no program's window inside another's. There the window lies over the room Lumen leaves for it and follows it: Lumen
says on standard input where it belongs, and what its AI does in the window comes the same way (_Told), so nothing has to be
allowed to control the computer. What the Mac needs for it is in Lumen's own library, whose place LUMEN_NATIVE names."""
import os
import sys


def lumen(desktop: bool = False) -> list | None:
    """The start of the command line that runs Lumen's `codedoctor` (desktop=True: its window). $CODEDOCTOR_SCRIPTS names another one's
    folder; every package has Lumen's own Python beside the tools; a git checkout has .venv; else the one on PATH. None: no Lumen here."""
    from pathlib import Path
    import shutil

    home, nt = Path(__file__).resolve().parents[2], os.name == 'nt'
    app = next((p for p in home.parents if p.suffix == '.app'), None)
    if app is not None:  # a Mac: the app's own program is its Python too, and what the user allowed (and the keys kept) go by that program
        return ['/usr/bin/open', str(app)] if desktop else [str(app / 'Contents' / 'MacOS' / 'Lumen'), '-P', '-m', 'codedoctor']
    script = ('codedoctor-desktop' if desktop else 'codedoctor') + ('.exe' if nt else '')
    given = os.environ.get('CODEDOCTOR_SCRIPTS')
    if given and (Path(given) / script).is_file():
        return [str(Path(given) / script)]
    python = home / 'python' / ('pythonw.exe' if desktop else 'python.exe') if nt else home / 'python' / 'bin' / 'python3'
    if python.is_file():
        return [str(python), '-P', '-m', 'codedoctor.desktop.app' if desktop else 'codedoctor']  # -P: nothing of the project's own is taken for Lumen's
    for place in (home / '.venv', home / 'code-doctor' / '.venv'):
        if (place / ('Scripts' if nt else 'bin') / script).is_file():
            return [str(place / ('Scripts' if nt else 'bin') / script)]
    found = shutil.which(script)
    return [found] if found else None


def _scrolls(win) -> None:
    """The main window's content in a scroll area that fills it and scrolls only when the room is too small."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFrame, QMainWindow, QScrollArea

    if not isinstance(win, QMainWindow) or win.centralWidget() is None:
        return
    body = win.takeCentralWidget()
    area = QScrollArea()
    area.setObjectName('LumenEmbedScroll')
    area.setFrameShape(QFrame.NoFrame)
    area.setWidgetResizable(True)  # as big as the room, never smaller than the content's own minimum
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    area.viewport().setAutoFillBackground(False)
    area.setWidget(body)
    win.setCentralWidget(area)
    win.setMinimumSize(0, 0)  # Lumen decides the size; the scroll area takes up what the content cannot


def _click_takes_keys(win):
    """X11: no window manager gives a window inside another program's window the keyboard, so a click in it takes it."""
    from PySide6.QtCore import QEvent, QObject

    class Keys(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.MouseButtonPress and not win.isActiveWindow():
                win.activateWindow()
            return False

    win._lumen_keys = Keys(win)
    win.windowHandle().installEventFilter(win._lumen_keys)


class _Told:
    """What Lumen's AI does in this window: a line of JSON for each thing, its answer on standard output (LUMEN_DONE=)."""
    KEYS = {'enter': 'Return', 'return': 'Return', 'esc': 'Escape', 'escape': 'Escape', 'del': 'Delete', 'delete': 'Delete', 'backspace': 'Backspace', 'tab': 'Tab',
            'space': 'Space', 'home': 'Home', 'end': 'End', 'pageup': 'PageUp', 'pagedown': 'PageDown', 'up': 'Up', 'down': 'Down', 'left': 'Left', 'right': 'Right',
            'insert': 'Insert'}
    HELD = {'cmd': 'ControlModifier', 'command': 'ControlModifier', 'ctrl': 'MetaModifier', 'control': 'MetaModifier', 'shift': 'ShiftModifier',
            'alt': 'AltModifier', 'option': 'AltModifier'}

    def __init__(self, win, lib, view):
        self.win, self.lib, self.view = win, lib, view

    def line(self, raw: bytes) -> None:
        import json

        try:
            ask = json.loads(raw)
            done = getattr(self, 'do_' + str(ask.get('do')))(ask) or {}
        except Exception as e:  # said to Lumen, never a stop of the tool
            ask, done = locals().get('ask') or {}, {'error': f'{type(e).__name__}: {e}'}
        _say('LUMEN_DONE=' + json.dumps({'id': ask.get('id'), **done}))

    def _others(self):
        """This tool's other windows on the screen, lowest first: an open menu, a list, a question."""
        from PySide6.QtWidgets import QApplication

        return [w for w in QApplication.topLevelWidgets() if w is not self.win and w.isVisible() and w.width() > 1]

    def do_picture(self, ask) -> dict:
        import base64
        from PySide6.QtCore import QBuffer, QPoint
        from PySide6.QtGui import QImage, QPainter

        image = QImage(self.win.size(), QImage.Format_RGB32)
        image.fill(0xffffffff)
        p = QPainter(image)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(self.win.rect(), self.win.grab())
        for w in self._others():
            p.drawPixmap(w.geometry().translated(-self.win.mapToGlobal(QPoint(0, 0))), w.grab())
        p.end()
        out = QBuffer()
        out.open(QBuffer.WriteOnly)
        image.save(out, 'PNG')
        return {'png': base64.b64encode(bytes(out.data())).decode()}

    def _awake(self) -> None:
        """Qt gives a letter only to a window it takes for the active one; the user's keyboard stays where it is."""
        from PySide6.QtWidgets import QApplication

        if not self.win.isActiveWindow() and hasattr(QApplication, 'setActiveWindow'):
            QApplication.setActiveWindow(self.win)

    def do_mouse(self, ask) -> None:
        from PySide6.QtCore import QPoint

        at = self.win.mapToGlobal(QPoint(round(ask['x']), round(ask['y'])))
        view = self.view
        for w in reversed(self._others()):
            if w.geometry().contains(at):
                view, at = int(w.winId()), at - w.geometry().topLeft()
                break
        else:
            at = QPoint(round(ask['x']), round(ask['y']))
        self._awake()
        button = {'left': 0, 'right': 1, 'middle': 2}[ask.get('button', 'left')]
        self.lib.lumen_tool_mouse(view, 0, at.x(), at.y(), button, 0)
        for n in range(1, int(ask.get('count', 1)) + 1):
            self.lib.lumen_tool_mouse(view, 1, at.x(), at.y(), button, n)
            self.lib.lumen_tool_mouse(view, 2, at.x(), at.y(), button, n)

    def _target(self):
        from PySide6.QtWidgets import QApplication

        top = QApplication.activePopupWidget() or QApplication.activeModalWidget() or self.win
        w = QApplication.focusWidget() or top.focusWidget() or top
        return w.focusProxy() or w

    def _key(self, code, held, text: str) -> None:
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtGui import QKeyEvent

        for kind in (QEvent.ShortcutOverride, QEvent.KeyPress, QEvent.KeyRelease):
            to = self._target()
            QCoreApplication.sendEvent(to if kind != QEvent.KeyPress or not held else to.window().windowHandle() or to, QKeyEvent(kind, code, held, text))

    def do_type(self, ask) -> None:
        from PySide6.QtCore import QCoreApplication, Qt
        from PySide6.QtGui import QInputMethodEvent

        self._awake()
        for i, part in enumerate(str(ask['text']).replace('\r\n', '\n').split('\n')):
            if i:
                self._key(Qt.Key_Return, Qt.NoModifier, '\r')
            if part:  # as an input method gives it: any letter of any language, whatever the keyboard has
                e = QInputMethodEvent()
                e.setCommitString(part)
                QCoreApplication.sendEvent(self._target(), e)

    def do_keys(self, ask) -> None:
        from PySide6.QtCore import Qt

        self._awake()
        names = [str(k).lower() for k in ask['keys']]
        held = Qt.NoModifier
        for k in names:
            if k in self.HELD:
                held |= getattr(Qt, self.HELD[k])
        for k in names:
            if k in self.HELD:
                continue
            code = getattr(Qt, 'Key_' + (self.KEYS.get(k) or k.upper()))
            self._key(code, held, k if len(k) == 1 and held == Qt.NoModifier else {'enter': '\r', 'return': '\r', 'tab': '\t', 'space': ' '}.get(k, ''))


def _say(line: str) -> None:
    out = sys.stdout or sys.__stdout__
    if out is not None:
        out.write(line + '\n')
        out.flush()


def _over_lumen(win) -> int:
    """The Mac: this window over Lumen's, kept there by Lumen's word. Its number for the window server."""
    import ctypes

    from PySide6.QtWidgets import QApplication

    lib = ctypes.CDLL(os.environ['LUMEN_NATIVE'])
    lib.lumen_tool_window.restype, lib.lumen_tool_window.argtypes = ctypes.c_long, [ctypes.c_void_p]
    lib.lumen_tool_mouse.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_double, ctypes.c_double, ctypes.c_int, ctypes.c_int]
    lib.lumen_tool_mouse.restype = None
    line, over = ctypes.CFUNCTYPE(None, ctypes.c_char_p), ctypes.CFUNCTYPE(None)
    lib.lumen_tool_follow.argtypes, lib.lumen_tool_follow.restype = [ctypes.c_void_p, line, over], None
    view = int(win.winId())
    told = _Told(win, lib, view)
    win._lumen_calls = line(told.line), over(QApplication.quit)  # kept: the library calls them as long as the tool lives
    number = lib.lumen_tool_window(view)
    lib.lumen_tool_follow(view, *win._lumen_calls)
    return number


def show(win) -> None:
    try:  # the words of the window in Lumen's language (i18n.py + en.json, next to this file)
        import i18n
        i18n.apply(win)
    except ImportError:
        pass
    if os.environ.get('LUMEN_EMBED') != '1':
        win.show()
        return
    from PySide6.QtCore import Qt

    _scrolls(win)
    # Windows' own file dialog loads dozens of shell add-ins and, parented to a window that lives inside Lumen, makes
    # the whole thing flash and stall (CodePage 一键导出, 2026-11-13). Qt's own dialog stays inside this process.
    from PySide6.QtCore import QCoreApplication
    x11, mac = sys.platform.startswith('linux'), sys.platform == 'darwin'
    if not mac:  # a Mac's own is quick, and what is chosen there the tool may open without being asked about once more
        QCoreApplication.setAttribute(Qt.AA_DontUseNativeDialogs, True)
    # X11: the desktop's window manager must not take hold of a window that is about to go inside Lumen's
    win.setWindowFlags(Qt.FramelessWindowHint | (Qt.X11BypassWindowManagerHint if x11 else Qt.Tool))
    win.setAttribute(Qt.WA_ShowWithoutActivating, True)
    win.setAttribute(Qt.WA_MacAlwaysShowToolWindow, True)  # not only while this program is the active one: Lumen is
    win.move(-32000, -32000)
    win.show()
    if x11:
        _click_takes_keys(win)
    _say(f'LUMEN_HWND={_over_lumen(win) if mac else int(win.winId())}')
