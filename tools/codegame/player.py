"""The machine player's hands and eyes: the finished game in Qt's own browser engine, off the screen. codegame.py play starts this as a program of its own.

    player.py job.json      {"page": "…/out/index.html", "steps": […], "out": "…/out", "phone": false}

One JSON line comes back: what happened after each step, the pictures, the mistakes the page made. Nothing has to be installed for it: the window uses the same engine.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import time

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
if os.name == 'nt':
    os.environ.setdefault('QT_QPA_FONTDIR', os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts'))
# WebGL drawn by the processor, and the page put together without the graphics chip: then a picture of a window that is not on the screen has the game in it
# (Linux: without --use-gl=angle Qt's engine gives a page no WebGL there)
os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = ('--use-gl=angle ' if sys.platform.startswith('linux') else '') + '--disable-gpu-compositing --use-angle=swiftshader --enable-unsafe-swiftshader --ignore-gpu-blocklist --autoplay-policy=no-user-gesture-required --mute-audio'

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript, QWebEngineSettings  # noqa: E402
from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


class Page(QWebEnginePage):
    def __init__(self, *args):
        super().__init__(*args)
        self.wrong: list = []

    def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802 (Qt's name)
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            self.wrong.append((message[:400], int(line or 0)))


def main() -> int:
    job = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    app = QApplication(sys.argv[:1])
    view = QWebEngineView()
    page = Page(view)
    view.setPage(page)
    view.resize(*((390, 844) if job.get('phone') else (1280, 720)))
    page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
    first = QWebEngineScript()
    first.setSourceCode(f"window.__machine = {json.dumps(not job.get('person'))}; window.__phone = {json.dumps(bool(job.get('phone')))};" + ("window.__cover = true;" if job.get('cover') else ''))
    first.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    first.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    page.scripts().insert(first)

    def wait(seconds: float, until=None) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            if until and until():
                return True
            time.sleep(.004)
        return False

    def ask(code: str):
        box: list = []
        page.runJavaScript(code, 0, box.append)
        wait(20, lambda: box)
        try:
            return json.loads(box[0]) if box and box[0] else None
        except (TypeError, ValueError):
            return None

    loaded: list = []
    view.loadFinished.connect(loaded.append)
    view.load(QUrl.fromLocalFile(job['page']))
    view.show()
    wait(60, lambda: loaded)
    started = False
    for _ in range(200):  # models and sounds may still be on their way
        if ask('JSON.stringify(!!(window.G && window.__report && G.frame > (window.__machine ? 1 : 0)))') or page.wrong:
            started = True
            break
        wait(.1)
    log, pictures = [], []
    out = Path(job['out'])

    def look(name: str) -> None:
        name = re.sub(r'[^\w-]', '_', name)
        wait(.15)
        if view.grab().save(str(out / f'play_{name}.png')):
            pictures.append(f'out/play_{name}.png')

    if started:
        wait(.6)
        for index, s in enumerate(job['steps']):
            for x in (s.get('run'),):  # a line of JavaScript, for a test that wants to change something
                if x:
                    ask(f'(() => {{ {x}; return "1"; }})()')
            ask(f"(window.__press({json.dumps(s.get('keys') or [])}, {json.dumps(s.get('thumb'))}), '1')")
            wait(max(.05, float(s.get('seconds', 1))))
            if s.get('look'):
                look(str(s['look']))
            ask("(window.__press([]), '1')")
            now = ask('JSON.stringify(window.__report())')
            if now is None:
                break
            log.append({'step': index + 1, 'keys': s.get('keys') or [], **({'thumb': s['thumb']} if s.get('thumb') else {}), **{k: now.get(k) for k in ('player', 'watched', 'ended', 'fps', 'things')}})
        if not pictures:
            look('end')
    skipped = ask('JSON.stringify(window.__GAME ? window.__GAME.skipped : 1e9)') or 1e9

    def told(message: str, line: int) -> str:
        inside = re.search(r'index\.html:(\d+):\d+', message)  # a promise that failed says where in its own words
        at = (int(inside[1]) if inside else line) - skipped
        return message.split('\n')[0] + (f'（game.js 第 {at} 行）' if at > 0 else '')

    print(json.dumps({'started': started, 'played': log, 'pictures': pictures, 'errors': list(dict.fromkeys(told(*w) for w in page.wrong))}, ensure_ascii=False), flush=True)
    os._exit(0)  # the browser engine has nothing left to do, and closing it properly can take longer than the game


if __name__ == '__main__':
    main()
