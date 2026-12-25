"""Pictures that look made, not generated: drawn once as SVG, rendered to PNG by Qt with anti-aliasing (2026-12-10).

A plugin writes shapes with Svg, and gets both a vector file and a sharp PNG from the same drawing:

    s = Svg(900, 500)
    s.rect(10, 10, 100, 40, fill=BLUE, r=6)
    s.text(60, 30, '你好', 14, anchor='middle')
    render(s, out / 'a.png', svg_path=out / 'a.svg')

Charts (line_chart, bar_chart) always have axes, ticks, a light grid, a title and units, so a number can be read off them.
Words drawn into a picture go through tr(): they follow Lumen's language like the rest of the window.
"""
from __future__ import annotations

from html import escape
import math
import os
from pathlib import Path

# The palette: a white surface, two inks, a recessive grid, and eight series hues in a fixed, colour-blind-checked order
SURFACE = '#ffffff'
INK = '#191919'
INK2 = '#666666'
INK3 = '#9a9a9a'
GRID = '#eeeeee'
AXIS = '#cfcfcf'
SOFT = '#f6f7f9'
SERIES = ('#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647')
BLUE, ORANGE, AQUA, YELLOW, PINK, GREEN, VIOLET, RED = SERIES
FAMILY = 'Noto Sans SC'  # 思源黑体, SIL OFL: what is drawn with it may be sold, printed and registered
FONTS = ('NotoSansSC-VF.ttf', 'msyh.ttc', 'msyhbd.ttc', 'segoeui.ttf', 'segoeuib.ttf', 'NotoSerifSC-VF.ttf', 'bahnschrift.ttf')

_app = None


def tint(hexc: str, k: float) -> str:
    """The colour mixed with white: k=1 is the colour, k=0 is white."""
    c = hexc.lstrip('#')
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return '#%02x%02x%02x' % tuple(round(255 - (255 - v) * k) for v in (r, g, b))


def qt():
    """A Qt that can draw without a screen, with the Windows fonts loaded (the offscreen platform starts with none)."""
    global _app
    if _app is not None:
        return _app
    from PySide6.QtGui import QFontDatabase, QGuiApplication

    app = QGuiApplication.instance()
    if app is None:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        app = QGuiApplication([])
    folder = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    for name in FONTS:
        if (folder / name).is_file():
            QFontDatabase.addApplicationFont(str(folder / name))
    _app = app
    return app


def tr(text: str) -> str:
    """Words for a picture, in Lumen's language (en.json and the others); 中文 as it is."""
    try:
        import i18n
        return i18n.localize(text)
    except ImportError:
        return text


def qfont(size: float, bold: bool = False, family: str = FAMILY):
    from PySide6.QtGui import QFont

    qt()
    f = QFont(family)
    f.setFamilies([family, 'Noto Sans SC', 'Noto Sans CJK SC', 'PingFang SC', 'Microsoft YaHei', 'Segoe UI'])
    f.setPixelSize(max(1, round(size)))
    f.setBold(bold)
    return f


def width(text: str, size: float, bold: bool = False, family: str = FAMILY) -> float:
    from PySide6.QtGui import QFontMetricsF

    return QFontMetricsF(qfont(size, bold, family)).horizontalAdvance(str(text))


def fit(text: str, size: float, room: float, bold: bool = False) -> str:
    """The text, shortened with … so that it fits in room pixels."""
    text = str(text)
    if width(text, size, bold) <= room:
        return text
    while text and width(text + '…', size, bold) > room:
        text = text[:-1]
    return text + '…' if text else ''


def wrap(text: str, size: float, room: float, bold: bool = False) -> list:
    """Lines no wider than room: Chinese breaks anywhere, Latin words stay whole."""
    import re

    out, line = [], ''
    for piece in re.findall(r'[A-Za-z0-9_.,:;!?\'"()\-]+\s*|\s+|.', str(text)):
        if line and width(line + piece, size, bold) > room:
            out.append(line.rstrip())
            line = piece.lstrip()
        else:
            line += piece
    if line.strip():
        out.append(line.rstrip())
    return out or ['']


def headline(text: str, size: float, room: float, bold: bool = True) -> list:
    """wrap for a title: two lines break where a person would, before 暨 和 与, after a mark, 会 or 的, not in the middle of a word."""
    lines = wrap(text, size, room, bold)
    if len(lines) != 2:
        return lines
    t, best, at = str(text).strip(), None, 0
    for i in range(1, len(t)):
        a, b = t[i - 1], t[i]
        if b in '，。、；：！？”’）》' or a in '（《“‘' or (a.isascii() and b.isascii() and a.isalnum() and b.isalnum()):
            continue
        cost = 0 if a in '，。；：！？—' or b in '暨和与及或' else .05 if a == ' ' else .1 if a in '的会展节店年月日' else .14 if a.isascii() != b.isascii() else .4
        one, two = width(t[:i].rstrip(), size, bold), width(t[i:].lstrip(), size, bold)
        if max(one, two) <= room:
            cost += abs(one - two) / (one + two)
            if best is None or cost < best:
                best, at = cost, i
    return [t[:at].rstrip(), t[at:].lstrip()] if at and best < .36 else lines


def headline_fit(text: str, size: float, room: float) -> tuple:
    """(lines, size): a little smaller when that lets the title break in a better place."""
    plain = wrap(text, size, room, True)
    for k in (1, .95, .9, .85, .8):
        lines = headline(text, size * k, room)
        if len(lines) == 2 and lines != wrap(text, size * k, room, True):
            return lines, size * k
    return plain, size


class Svg:
    def __init__(self, w: float, h: float, background: str | None = SURFACE):
        self.w, self.h = w, h
        self.defs: list = []
        self.parts: list = []
        if background:
            self.parts.append(f'<rect width="{w:g}" height="{h:g}" fill="{background}"/>')

    def add(self, raw: str) -> None:
        self.parts.append(raw)

    def rect(self, x, y, w, h, fill='none', stroke=None, sw=1, r=0, opacity=1):
        extra = f' stroke="{stroke}" stroke-width="{sw:g}"' if stroke else ''
        extra += f' fill-opacity="{opacity:g}"' if opacity != 1 else ''
        self.parts.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{max(0, w):.2f}" height="{max(0, h):.2f}" rx="{r:g}" fill="{fill}"{extra}/>')

    def line(self, x1, y1, x2, y2, stroke=AXIS, sw=1, dash=None, cap='butt', opacity=1):
        extra = f' stroke-dasharray="{dash}"' if dash else ''
        extra += f' stroke-opacity="{opacity:g}"' if opacity != 1 else ''
        self.parts.append(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{stroke}" stroke-width="{sw:g}" stroke-linecap="{cap}"{extra}/>')

    def polyline(self, pts, stroke=BLUE, sw=2, fill='none', opacity=1, dash=None):
        if len(pts) < 2:
            return
        p = ' '.join(f'{x:.2f},{y:.2f}' for x, y in pts)
        extra = f' stroke-dasharray="{dash}"' if dash else ''
        extra += f' fill-opacity="{opacity:g}"' if fill != 'none' and opacity != 1 else ''
        self.parts.append(f'<polyline points="{p}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:g}" stroke-linejoin="round" stroke-linecap="round"{extra}/>')

    def polygon(self, pts, fill=BLUE, opacity=1, stroke=None, sw=1):
        p = ' '.join(f'{x:.2f},{y:.2f}' for x, y in pts)
        extra = f' stroke="{stroke}" stroke-width="{sw:g}" stroke-linejoin="round"' if stroke else ''
        extra += f' fill-opacity="{opacity:g}"' if opacity != 1 else ''
        self.parts.append(f'<polygon points="{p}" fill="{fill}"{extra}/>')

    def path(self, d, stroke=None, sw=1.5, fill='none', opacity=1, dash=None):
        extra = f' stroke="{stroke}" stroke-width="{sw:g}" stroke-linecap="round" stroke-linejoin="round"' if stroke else ''
        extra += f' stroke-dasharray="{dash}"' if dash else ''
        extra += f' fill-opacity="{opacity:g}"' if opacity != 1 else ''
        self.parts.append(f'<path d="{d}" fill="{fill}"{extra}/>')

    def circle(self, cx, cy, r, fill=BLUE, stroke=None, sw=1, opacity=1):
        extra = f' stroke="{stroke}" stroke-width="{sw:g}"' if stroke else ''
        extra += f' fill-opacity="{opacity:g}"' if opacity != 1 else ''
        self.parts.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{fill}"{extra}/>')

    def text(self, x, y, s, size=13, fill=INK, anchor='start', bold=False, middle=False, family=FAMILY, opacity=1, halo=None):
        """middle=True puts y at the middle of the letters instead of on their baseline."""
        if middle:
            y += size * .36
        weight = ' font-weight="bold"' if bold else ''
        extra = f' fill-opacity="{opacity:g}"' if opacity != 1 else ''
        body = escape(str(s))
        if halo:  # a white edge under the letters, so that a label stays readable over lines
            self.parts.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{family}" font-size="{size:g}"{weight} text-anchor="{anchor}" fill="{halo}" stroke="{halo}" stroke-width="{size / 4:.1f}" stroke-linejoin="round">{body}</text>')
        self.parts.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{family}" font-size="{size:g}"{weight} text-anchor="{anchor}" fill="{fill}"{extra}>{body}</text>')

    def gradient(self, gid, stops, x2=0, y2=1):
        s = ''.join(f'<stop offset="{o:g}" stop-color="{c}"/>' for o, c in stops)
        self.defs.append(f'<linearGradient id="{gid}" x1="0" y1="0" x2="{x2:g}" y2="{y2:g}">{s}</linearGradient>')
        return f'url(#{gid})'

    def __str__(self) -> str:
        defs = f'<defs>{"".join(self.defs)}</defs>' if self.defs else ''
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w:g} {self.h:g}" width="{self.w:g}" height="{self.h:g}">'
                f'{defs}{"".join(self.parts)}</svg>')


def image(svg, scale: float = 2.0, transparent: bool = False):
    """The drawing as a PIL image, scale times its size."""
    from PIL import Image
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    qt()
    text = str(svg)
    renderer = QSvgRenderer(QByteArray(text.encode('utf-8')))
    if not renderer.isValid():
        raise ValueError('SVG 画不出来')
    box = renderer.viewBoxF()
    w, h = max(1, round(box.width() * scale)), max(1, round(box.height() * scale))
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(Qt.transparent if transparent else Qt.white)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    renderer.render(p, QRectF(0, 0, w, h))
    p.end()
    data = bytes(img.constBits())
    return Image.frombuffer('RGBA', (w, h), data, 'raw', 'RGBA', img.bytesPerLine(), 1).copy()


def render(svg, png: Path, scale: float = 2.0, svg_path: Path | None = None, transparent: bool = False) -> Path:
    if svg_path is not None:
        Path(svg_path).write_text(str(svg), encoding='utf-8')
    im = image(svg, scale, transparent)
    (im if transparent else im.convert('RGB')).save(png)
    return Path(png)


# --- charts ------------------------------------------------------------------------------------------------------------

def pdf(svg, path: Path, width_mm: float) -> Path:
    """The same drawing as a vector PDF this wide: what a printer asks for."""
    from PySide6.QtCore import QByteArray, QMarginsF, QRectF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
    from PySide6.QtSvg import QSvgRenderer

    qt()
    text = svg if isinstance(svg, str) else svg.text_all() if hasattr(svg, 'text_all') else str(svg)
    r = QSvgRenderer(QByteArray(text.encode('utf-8')))
    size = r.defaultSize()
    w = QPdfWriter(str(path))
    w.setResolution(1200)
    w.setPageSize(QPageSize(QSizeF(width_mm, width_mm * size.height() / max(1, size.width())), QPageSize.Unit.Millimeter))
    w.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
    p = QPainter(w)
    r.render(p, QRectF(0, 0, w.width(), w.height()))
    p.end()
    return path


def nice_ticks(lo: float, hi: float, count: int = 5) -> list:
    """Round numbers that cover lo..hi: 0, 20, 40 ... never 0, 17.3, 34.6."""
    if hi < lo:
        lo, hi = hi, lo
    if hi == lo:
        hi = lo + (abs(lo) or 1)
    raw = (hi - lo) / max(1, count)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = math.floor(lo / step + 1e-9) * step
    ticks = []
    v = start
    while v < hi + step * .999:
        ticks.append(round(v, 12))
        v += step
    return ticks


def si(v: float, unit: str) -> str:
    """1e-06 F as 1 µF, 4700 Ω as 4.7 kΩ."""
    if v == 0:
        return f'0 {unit}'
    for k, p in ((1e9, 'G'), (1e6, 'M'), (1e3, 'k'), (1, ''), (1e-3, 'm'), (1e-6, 'µ'), (1e-9, 'n'), (1e-12, 'p')):
        if abs(v) >= k * .9999:
            return f'{v / k:.4g} {p}{unit}'
    return f'{v:.3g} {unit}'


def num(v: float) -> str:
    """A number for an axis: 1.5k, 2M, 0.25, never 0.30000000004."""
    a = abs(v)
    if a >= 1e9:
        return f'{v / 1e9:g}B'
    if a >= 1e6:
        return f'{v / 1e6:g}M'
    if a >= 1e4:
        return f'{v / 1e3:g}k'
    if a == 0:
        return '0'
    if a < 1e-3:
        return f'{v:.1e}'
    return f'{v:.4g}'


def _frame(s: Svg, title: str, sub: str, left: float) -> float:
    y = 34
    if title:
        s.text(left, y, title, 17, INK, bold=True)
        y += 22
    if sub:
        s.text(left, y, sub, 12.5, INK2)
        y += 18
    return y + 18


def axes(s: Svg, box, xticks, yticks, fx, fy, xfmt=num, yfmt=num, xlabel='', ylabel='', xgrid=False):
    """The grid, the ticks, the zero line and the axis names of a plot in box (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    for t in yticks:
        y = fy(t)
        s.line(x0, y, x1, y, GRID if t != 0 else AXIS, 1)
        s.text(x0 - 10, y, yfmt(t), 11.5, INK2, anchor='end', middle=True)
    for t in xticks:
        x = fx(t)
        if xgrid:
            s.line(x, y0, x, y1, GRID, 1)
        s.line(x, y1, x, y1 + 5, AXIS, 1)
        s.text(x, y1 + 20, xfmt(t), 11.5, INK2, anchor='middle')
    s.line(x0, y1, x1, y1, AXIS, 1)
    if xlabel:
        s.text(x1, y1 + 40, xlabel, 12, INK2, anchor='end')
    if ylabel:
        s.text(24, y0 - 20, ylabel, 12, INK2)


def _clip_runs(pts: list, ylo: float, yhi: float, fx, fy) -> list:
    """The polyline cut to the plot's height: where it leaves, it stops at the edge, where it comes back, it starts at the edge."""
    runs, run = [], []
    inside = lambda y: ylo <= y <= yhi  # noqa: E731
    for (x0, y0), (x1, y1) in zip([(math.nan, math.nan)] + pts, pts):
        if not (math.isfinite(x1) and math.isfinite(y1)):
            if run:
                runs.append(run)
            run = []
            continue
        ok0 = math.isfinite(y0) and math.isfinite(x0)
        if inside(y1):
            if not run and ok0 and not inside(y0):  # coming back in: start on the edge
                edge = yhi if y0 > yhi else ylo
                run.append((fx(x0 + (x1 - x0) * (edge - y0) / (y1 - y0)), fy(edge)))
            run.append((fx(x1), fy(y1)))
        else:
            if run and ok0 and inside(y0):  # going out: end on the edge
                edge = yhi if y1 > yhi else ylo
                run.append((fx(x0 + (x1 - x0) * (edge - y0) / (y1 - y0)), fy(edge)))
            if run:
                runs.append(run)
            run = []
    if run:
        runs.append(run)
    return runs


def line_chart(path: Path, series: list, svg_path: Path | None = None, scale: float = 2.0, **kw):
    """line_svg, rendered to path."""
    return render(line_svg(series, **kw), path, scale, svg_path)


def line_svg(series: list, title: str = '', sub: str = '', xlabel: str = '', ylabel: str = '', w: int = 900, h: int = 500,
             xfmt=num, yfmt=num, y_zero: bool = False, marks: list = (), hlines: list = (), vlines: list = (), xlim=None, ylim=None,
             area: bool = False, xgrid: bool = False, dots: list = (), equal: bool = False, labels: bool = True) -> Svg:
    """series: [{'name', 'points': [(x, y)], 'colour', 'dash', 'step'}]. marks: [(x, y, text)] dots with a note.
    hlines/vlines: [(value, text)] dashed reference lines. The y axis starts at zero when y_zero."""
    s = Svg(w, h)
    pts = [p for se in series for p in se['points'] if all(map(math.isfinite, p))]
    xs = [p[0] for p in pts] or [0, 1]
    ys = [p[1] for p in pts] + [v for v, _ in hlines] + [m[1] for m in marks] or [0, 1]
    xlo, xhi = xlim or (min(xs), max(xs))
    ylo, yhi = ylim or (min(ys), max(ys))
    if y_zero:
        ylo, yhi = min(0, ylo), max(0, yhi)
    yticks = nice_ticks(ylo, yhi, 5)
    xticks = [t for t in nice_ticks(xlo, xhi, 8) if xlo - 1e-9 <= t <= xhi + 1e-9]
    ylo, yhi = (ylim or (yticks[0], yticks[-1]))
    yticks = [t for t in yticks if ylo - 1e-9 <= t <= yhi + 1e-9]
    left = 28 + max(width(yfmt(t), 11.5) for t in yticks)
    legend = len(series) > 1
    head = _frame(s, title, sub, 24)
    top = head + (26 if legend else 0) + (26 if ylabel else 0)
    right = 36 + (max(width(se['name'], 12) for se in series) if labels and 1 < len(series) <= 4 else 0)
    box = (left, top, w - right, h - 54)
    x0, y0, x1, y1 = box
    if equal:  # one metre across is one metre up: shrink whichever axis has room to spare
        k = min((x1 - x0) / ((xhi - xlo) or 1), (y1 - y0) / ((yhi - ylo) or 1))
        x1 = x0 + (xhi - xlo) * k
        y0 = y1 - (yhi - ylo) * k
        box = (x0, y0, x1, y1)
    fx = lambda v: x0 + (v - xlo) / ((xhi - xlo) or 1) * (x1 - x0)  # noqa: E731
    fy = lambda v: y1 - (v - ylo) / ((yhi - ylo) or 1) * (y1 - y0)  # noqa: E731
    axes(s, box, xticks, yticks, fx, fy, xfmt, yfmt, xlabel, ylabel, xgrid)
    for v, label in vlines:
        if xlo <= v <= xhi:
            s.line(fx(v), y0, fx(v), y1, INK3, 1, dash='4 4')
            s.text(fx(v) + 6, y1 - 8, label, 11.5, INK2, halo=SURFACE)
    for v, label in hlines:
        if ylo <= v <= yhi:
            s.line(x0, fy(v), x1, fy(v), INK3, 1, dash='4 4')
            s.text(x1 - 4, fy(v) - 7, label, 11.5, INK2, anchor='end', halo=SURFACE)
    for k, se in enumerate(series):
        colour = se.get('colour') or SERIES[k % len(SERIES)]
        pts = []
        for x, y in se['points']:  # a step line holds its value until the next point
            if se.get('step') and pts and math.isfinite(y) and math.isfinite(pts[-1][1]):
                pts.append((x, pts[-1][1]))
            pts.append((x, y))
        runs = _clip_runs(pts, ylo, yhi, fx, fy)
        for r in runs:
            if area and len(r) > 1:
                s.polygon([*r, (r[-1][0], fy(max(ylo, 0))), (r[0][0], fy(max(ylo, 0)))], fill=colour, opacity=.10)
            s.polyline(r, colour, 2.2, dash=se.get('dash'))
        if labels and 1 < len(series) <= 4 and runs:
            ex, ey = runs[-1][-1]
            s.text(ex + 8, ey, se['name'], 12, INK, middle=True, halo=SURFACE)
    if legend:
        x = x0
        for k, se in enumerate(series):
            colour = se.get('colour') or SERIES[k % len(SERIES)]
            s.line(x, head, x + 18, head, colour, 3, cap='round', dash=se.get('dash'))
            s.text(x + 24, head, se['name'], 12, INK2, middle=True)
            x += 44 + width(se['name'], 12)
    for x, y, label in marks:
        if xlo <= x <= xhi and ylo <= y <= yhi:
            s.circle(fx(x), fy(y), 4.5, SURFACE, stroke=INK, sw=1.6)
            anchor = 'end' if fx(x) > (x0 + x1) / 2 else 'start'
            s.text(fx(x) + (-10 if anchor == 'end' else 10), fy(y) - 10, label, 12, INK, anchor=anchor, halo=SURFACE)
    for x, y, r, colour in dots:  # filled markers, e.g. a moving ball
        s.circle(fx(x), fy(y), r + 2, SURFACE)
        s.circle(fx(x), fy(y), r, colour)
    s.fx, s.fy = fx, fy
    return s


def bar_chart(path: Path, labels: list, values: list, title: str = '', sub: str = '', ylabel: str = '', w: int = 900, h: int = 420,
              colour: str = BLUE, highlight: dict | None = None, every: int = 0, yfmt=num, svg_path: Path | None = None):
    """Vertical bars on a zero baseline. highlight: {index: colour}. every: label one bar in so many (0 = as many as fit)."""
    s = Svg(w, h)
    top = max(values) if values else 1
    yticks = nice_ticks(0, top or 1, 4)
    left = 28 + max(width(yfmt(t), 11.5) for t in yticks)
    head = _frame(s, title, sub, 24) + (26 if ylabel else 0)
    box = (left, head, w - 24, h - 50)
    x0, y0, x1, y1 = box
    n = max(1, len(values))
    slot = (x1 - x0) / n
    gap = max(1.0, min(slot * .28, 10), slot - 64)
    fy = lambda v: y1 - v / (yticks[-1] or 1) * (y1 - y0)  # noqa: E731
    for t in yticks:
        s.line(x0, fy(t), x1, fy(t), GRID if t else AXIS, 1)
        s.text(x0 - 10, fy(t), yfmt(t), 11.5, INK2, anchor='end', middle=True)
    if ylabel:
        s.text(24, y0 - 20, ylabel, 12, INK2)
    for i, v in enumerate(values):
        bx = x0 + i * slot + gap / 2
        bw = max(1.0, slot - gap)
        bh = y1 - fy(v)
        c = (highlight or {}).get(i, colour)
        if bh > 0:
            r = min(4, bw / 2, bh)
            s.path(f'M{bx:.2f} {y1:.2f}V{y1 - bh + r:.2f}Q{bx:.2f} {y1 - bh:.2f} {bx + r:.2f} {y1 - bh:.2f}H{bx + bw - r:.2f}Q{bx + bw:.2f} {y1 - bh:.2f} {bx + bw:.2f} {y1 - bh + r:.2f}V{y1:.2f}Z', fill=c)
    widest = max((width(str(x), 11.5) for x in labels), default=10) + 14
    step = every or max(1, math.ceil(widest / slot))
    for i in range(0, len(labels), step):
        s.text(x0 + (i + .5) * slot, y1 + 20, labels[i], 11.5, INK2, anchor='middle')
    return render(s, path, 2.0, svg_path)


# --- words as outlines ---------------------------------------------------------------------------------------------------

def text_path(text: str, size: float, bold: bool = True, family: str = FAMILY, spacing: float = 0.0, weight: int | None = None):
    """The letters as an SVG path (d), baseline at y=0, and their tight box (x, y, w, h): a logo that looks the same on a computer
    without the font. spacing is extra room between letters, in pixels."""
    from PySide6.QtGui import QFont, QPainterPath

    f = qfont(size, bold, family)
    if weight is not None:
        f.setWeight(QFont.Weight(weight))
    if spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    p = QPainterPath()
    p.addText(0, 0, f, str(text))
    d = []
    i, n = 0, p.elementCount()
    while i < n:
        e = p.elementAt(i)
        if e.type == QPainterPath.ElementType.MoveToElement:
            d.append(f'M{e.x:.2f} {e.y:.2f}')
            i += 1
        elif e.type == QPainterPath.ElementType.LineToElement:
            d.append(f'L{e.x:.2f} {e.y:.2f}')
            i += 1
        else:  # a cubic: this element and the two after it
            c1, c2 = p.elementAt(i + 1), p.elementAt(i + 2)
            d.append(f'C{e.x:.2f} {e.y:.2f} {c1.x:.2f} {c1.y:.2f} {c2.x:.2f} {c2.y:.2f}')
            i += 3
    r = p.boundingRect()
    return ''.join(d) + 'Z' if d else '', (r.x(), r.y(), r.width(), r.height())


def has_han(text: str) -> bool:
    return any('\u4e00' <= ch <= '\u9fff' for ch in str(text))
