"""A web page as pictures and as PDF, with the browser engine that is inside Qt. Nothing has to be installed: whoever has Lumen has it. Tools that need it carry a copy.

    with Page(1280, 720, scale=1.5) as page:
        page.goto(file)
        page.evaluate('document.title')
        page.screenshot(out, full_page=True)
        page.elements('.slide', [file, ...])            # each element as a picture of its own
        page.pdf(out, width='1280px', height='720px')    # or css=True: size and margins as the page's own @page says
        page.errors                                      # what the page complained about

The engine runs in a program of its own (this file with --serve), off the screen, so that a page that hangs or an engine that will not close hurts nobody.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading

MARK = '\x01'


class PageError(RuntimeError):
    """In words a person can act on."""


class Page:
    def __init__(self, width: int = 1280, height: int = 800, scale: float = 1, patience: float = 90):
        env = {k: v for k, v in os.environ.items() if k not in ('QT_QPA_PLATFORM', 'QTWEBENGINE_CHROMIUM_FLAGS')}
        self.patience, self.errors = patience, []
        self.proc = subprocess.Popen([sys.executable, '-X', 'utf8', str(Path(__file__).resolve()), '--serve', str(int(width)), str(int(height)), f'{scale:g}'],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, creationflags=0x08000000 if os.name == 'nt' else 0)

    def __enter__(self) -> 'Page':
        return self

    def __exit__(self, *_a) -> None:
        self.close()

    def close(self) -> None:
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write(b'{"do": "quit"}\n')
                self.proc.stdin.flush()
                self.proc.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()
        for pipe in (self.proc.stdin, self.proc.stdout):
            try:
                pipe.close()
            except OSError:
                pass

    def _ask(self, **what):
        timer = threading.Timer(self.patience, self.proc.kill)
        timer.start()
        try:
            self.proc.stdin.write(json.dumps(what, ensure_ascii=False).encode('utf-8') + b'\n')
            self.proc.stdin.flush()
            for raw in self.proc.stdout:
                line = raw.decode('utf-8', 'replace')
                if line.startswith(MARK):
                    said = json.loads(line[1:])
                    self.errors += [e for e in said.get('errors') or [] if e not in self.errors]
                    if said.get('wrong'):
                        raise PageError(said['wrong'])
                    return said.get('value')
            raise PageError('网页引擎没有回答：没有图片和 PDF')
        except OSError as e:
            raise PageError(f'网页引擎停了：{e}') from e
        finally:
            timer.cancel()

    def goto(self, file, wait: float = .25) -> None:
        self._ask(do='goto', url=str(file) if '://' in str(file) else Path(file).resolve().as_uri(), wait=wait)

    def size(self, width: int, height: int) -> None:
        self._ask(do='size', width=int(width), height=int(height))

    def evaluate(self, code: str):
        """The value of an expression, or of a function written as () => ..."""
        return self._ask(do='run', code=f'({code})()' if code.lstrip().startswith('() =>') else code)

    def style(self, css: str) -> None:
        self.evaluate(f'(() => {{ const s = document.createElement("style"); s.textContent = {json.dumps(css)}; document.head.append(s); return true; }})()')

    def wait(self, seconds: float) -> None:
        self._ask(do='wait', seconds=seconds)

    def screenshot(self, file, full_page: bool = False) -> None:
        self._ask(do='shot', file=str(file), full=full_page)

    def elements(self, selector: str, files: list) -> int:
        """A picture of each element the selector finds, as many as there are names. How many were made."""
        return self._ask(do='elements', selector=selector, files=[str(f) for f in files])

    def pdf(self, file, width: str = '', height: str = '', css: bool = False) -> None:
        """width, height like '1280px' or '210mm'. css: what the page's @page says, A4 when it says nothing."""
        page = {}
        if css:
            page = self.evaluate("""(() => { let size = '', margin = ''; for (const s of document.styleSheets) { try { for (const r of s.cssRules) if (r.type === 6 && !r.selectorText) { size = r.style.size || size; margin = r.style.margin || margin; } } catch (e) {} } return {size, margin}; })()""") or {}
        self._ask(do='pdf', file=str(file), width=width, height=height, **({'page': page} if css else {}))


def _mm(text: str, otherwise: float = 0) -> float:
    m = re.fullmatch(r'\s*([\d.]+)\s*(px|mm|cm|in|pt)?\s*', str(text or ''))
    return float(m[1]) * {'px': 25.4 / 96, 'mm': 1, 'cm': 10, 'in': 25.4, 'pt': 25.4 / 72, None: 25.4 / 96}[m[2]] if m else otherwise


def serve(width: int, height: int, scale: str) -> None:
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_SCALE_FACTOR'] = scale
    if os.name == 'nt':
        os.environ.setdefault('QT_QPA_FONTDIR', os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts'))
    os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = '--disable-gpu --disable-gpu-compositing --force-color-profile=srgb --font-render-hinting=none'
    import time

    from PySide6.QtCore import QMarginsF, QPoint, QRect, QSizeF, Qt, QUrl
    from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPainter
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    wrong: list = []

    class Quiet(QWebEnginePage):
        def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802 (Qt's name)
            if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
                wrong.append(message[:300])

    view = QWebEngineView()
    page = Quiet(view)
    view.setPage(page)
    page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
    page.settings().setAttribute(QWebEngineSettings.WebAttribute.PrintElementBackgrounds, True)
    page.settings().setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
    view.resize(width, height)
    view.show()

    def pump(seconds: float, until=None) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            if until and until():
                return True
            time.sleep(.003)
        return bool(until and until())

    def run(code: str, patience: float = 40):
        box: list = []
        page.runJavaScript(f'(() => {{ try {{ const v = ({code}\n); return JSON.stringify({{v: v === undefined ? null : v}}); }} catch (e) {{ return JSON.stringify({{e: String(e)}}); }} }})()', 0, box.append)
        if not pump(patience, lambda: box):
            raise PageError('网页没有回答')
        said = json.loads(box[0] or '{"v": null}')
        if 'e' in said:
            raise PageError(said['e'])
        return said['v']

    def settle(extra: float = .05) -> None:
        """Until what was changed has been drawn."""
        box: list = []
        page.runJavaScript('window.__drawn = 0; requestAnimationFrame(() => requestAnimationFrame(() => { window.__drawn = 1; })); 1', 0, box.append)
        pump(3, lambda: box)
        for _ in range(60):
            if run('window.__drawn'):
                break
            pump(.02)
        pump(extra)

    colours = [(255, 0, 255), (0, 255, 0), (0, 0, 255), (255, 128, 0)]
    turn = [0]

    def fresh() -> None:
        """Until a picture would show the page as it is now. A dot in the corner changes its colour and goes away again: when the window has drawn both, it has drawn all the rest.
        Waiting for a time that seemed long enough gave the slide before, now and then."""
        c = colours[turn[0] % len(colours)]
        turn[0] += 1

        def corner():
            return view.grab(QRect(0, 0, 4, 4)).toImage().pixelColor(1, 1).getRgb()[:3]

        run(f'(() => {{ let m = document.getElementById("__dot"); if (!m) {{ m = document.createElement("div"); m.id = "__dot"; m.style.cssText = "position:fixed;left:0;top:0;width:6px;height:6px;z-index:2147483647;pointer-events:none"; document.documentElement.append(m); }} m.style.background = "rgb{c}"; m.style.display = "block"; return 1; }})()')
        pump(3, lambda: max(abs(p - q) for p, q in zip(corner(), c)) < 24)
        run('(document.getElementById("__dot").style.display = "none", 1)')
        pump(3, lambda: max(abs(p - q) for p, q in zip(corner(), c)) > 24)

    def look(x: float, y: float, w: float, h: float) -> QImage:
        """A part of the document as a picture, in pieces the size of the window: the page keeps the height it was made for, and what hangs in place is drawn once."""
        ratio = view.devicePixelRatioF()
        paper = QImage(round(w * ratio), round(h * ratio), QImage.Format.Format_RGB32)
        paper.fill(Qt.GlobalColor.white)
        brush = QPainter(paper)
        top, vw, vh = 0.0, view.width(), view.height()
        hung = False
        while top < h - .5:
            run(f'window.scrollTo({{left: {x}, top: {y + top}, behavior: "instant"}})')
            settle(.03)
            if top > 0 and not hung:  # a bar that stays at the top while scrolling belongs to the first piece only
                run('[...document.querySelectorAll("body *")].forEach((e) => { const p = getComputedStyle(e).position; if (p === "fixed") e.style.setProperty("visibility", "hidden", "important"); else if (p === "sticky") e.style.setProperty("position", "relative", "important"); })')
                hung = True
            fresh()
            sx, sy = run('[window.scrollX, window.scrollY]')
            piece = view.grab().toImage()
            piece.setDevicePixelRatio(1)  # counted in its own pixels from here on
            off_x, off_y = x - sx, y + top - sy
            part = QRect(round(off_x * ratio), round(off_y * ratio), round(min(w, vw - off_x) * ratio), round(min(h - top, vh - off_y) * ratio))
            brush.drawImage(QPoint(0, round(top * ratio)), piece, part)
            if part.height() <= 0:
                break
            top += part.height() / ratio
        brush.end()
        if hung:
            run('[...document.querySelectorAll("body *")].forEach((e) => { if (e.style.visibility === "hidden") e.style.removeProperty("visibility"); if (e.style.position === "relative" && e.style.getPropertyPriority("position")) e.style.removeProperty("position"); })')
        return paper

    def save(image: QImage, file: str) -> None:
        if not image.save(file):
            raise PageError(f'写不了 {Path(file).name}：正开着，或者没有权限')

    def do(job: dict):
        kind = job['do']
        if kind == 'goto':
            done: list = []
            view.loadFinished.connect(done.append)
            view.load(QUrl(job['url']))
            pump(60, lambda: done)
            view.loadFinished.disconnect()
            if not done or not done[0]:
                raise PageError('网页打不开')
            run('(document.fonts.ready.then(() => { window.__fonts = 1; }), 1)')
            for _ in range(100):
                if run('window.__fonts && [...document.images].every((i) => i.complete || i.loading === "lazy")'):
                    break
                pump(.03)
            settle(float(job.get('wait') or .1))
        elif kind == 'size':
            view.resize(job['width'], job['height'])
            pump(4, lambda: run('innerWidth') == job['width'])
            settle()
        elif kind == 'run':
            return run(job['code'])
        elif kind == 'wait':
            pump(float(job['seconds']))
        elif kind == 'shot':
            if job.get('full'):
                w, h = run('[document.documentElement.clientWidth, Math.max(document.documentElement.scrollHeight, innerHeight)]')
                image = look(0, 0, w, min(h, 30000))
                run('window.scrollTo(0, 0)')
            else:
                fresh()
                image = view.grab().toImage()
            save(image, job['file'])
        elif kind == 'elements':
            boxes = run(f'[...document.querySelectorAll({json.dumps(job["selector"])})].map((e) => {{ const r = e.getBoundingClientRect(); return [r.left + scrollX, r.top + scrollY, r.width, r.height]; }})')
            for box, file in zip(boxes, job['files']):
                save(look(*box), file)
            return min(len(boxes), len(job['files']))
        elif kind == 'pdf':
            if 'page' in job:
                size, margin = str(job['page'].get('size') or ''), str(job['page'].get('margin') or '')
                named = {'a4': (210, 297), 'a5': (148, 210), 'a3': (297, 420), 'letter': (215.9, 279.4)}
                parts = size.lower().split()
                w, h = next((named[p] for p in parts if p in named), None) or ((_mm(parts[0], 210), _mm(parts[-1], 297)) if parts and re.match(r'[\d.]', parts[0]) else (210, 297))
                if 'landscape' in parts:
                    w, h = h, w
                m = [_mm(v) for v in margin.split()] or [0]
                m = [m[0], m[1] if len(m) > 1 else m[0], m[2] if len(m) > 2 else m[0], m[3] if len(m) > 3 else m[1] if len(m) > 1 else m[0]]
            else:
                w, h, m = _mm(job['width'], 210), _mm(job['height'], 297), [0, 0, 0, 0]
            layout = QPageLayout(QPageSize(QSizeF(w, h), QPageSize.Unit.Millimeter, '', QPageSize.SizeMatchPolicy.ExactMatch), QPageLayout.Orientation.Portrait, QMarginsF(m[3], m[0], m[1], m[2]), QPageLayout.Unit.Millimeter)
            target = Path(job['file'])
            beside = target.with_name(f'.{target.name}.new')
            ended: list = []
            page.pdfPrintingFinished.connect(lambda _f, ok: ended.append(ok))
            page.printToPdf(str(beside), layout)
            pump(80, lambda: ended)
            page.pdfPrintingFinished.disconnect()
            if not ended or not ended[0] or not beside.is_file():
                raise PageError('PDF 没有做成')
            try:
                os.replace(beside, target)
            except OSError as e:
                beside.unlink(missing_ok=True)
                raise PageError(f'{target.name} 正开着，关掉再生成一次') from e
        return None

    for line in sys.stdin:
        try:
            job = json.loads(line)
            if job['do'] == 'quit':
                break
            answer = {'value': do(job)}
        except PageError as e:
            answer = {'wrong': str(e)}
        except Exception as e:  # noqa: BLE001 (said to the other side, which decides)
            answer = {'wrong': f'{type(e).__name__}: {e}'}
        if wrong:
            answer['errors'] = wrong[:]
            wrong.clear()
        sys.stdout.write(MARK + json.dumps(answer, ensure_ascii=False) + '\n')
        sys.stdout.flush()
    os._exit(0)  # the engine takes its time to close and has nothing left to say


if __name__ == '__main__':
    serve(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4])
