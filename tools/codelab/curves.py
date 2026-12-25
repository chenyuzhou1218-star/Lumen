"""Training curves as a person reads them: one panel for each kind of number, the noise faint and the trend on top, the best point marked, axes with round
numbers. As SVG (the report), and the same drawing as a PNG (the window, the AI)."""
from __future__ import annotations

from html import escape
import math
import os
from pathlib import Path

INK, INK2, GRID = '#14171f', '#5b6270', '#e7e9ee'
COLOURS = ('#2458e6', '#ee7a2f', '#1a9e7a', '#8b5cf6', '#d9455f', '#b8860b', '#4a90a4', '#8a94a3')
W, H = 760, 380


def zh() -> bool:
    return (os.environ.get('LUMEN_LANG') or 'zh').lower().startswith('zh')


def num(v: float) -> str:
    a = abs(v)
    if v == 0:
        return '0'
    if a >= 1e6 or a < 1e-3:
        m, e = f'{v:.1e}'.split('e')
        return f'{m.rstrip("0").rstrip(".")}e{int(e)}'
    if a >= 1e4:
        return f'{v / 1000:.4g}k'
    return f'{v:.4g}'


def nice(lo: float, hi: float, count: int = 5) -> list:
    if hi <= lo:
        hi = lo + (abs(lo) * .1 or 1)
    raw = (hi - lo) / count
    p = 10 ** math.floor(math.log10(raw))
    step = next((m * p for m in (1, 2, 2.5, 5) if raw <= m * p * 1.0001), 10 * p)
    at, out = math.floor(lo / step + 1e-9) * step, []
    while at <= hi + step * .999:
        out.append(round(at, 12))
        at += step
    return out


def smooth(points: list, span: int) -> list:
    """A moving average over the neighbours on both sides; near the ends over those there are, so that one last wild value is not taken for the trend."""
    if span < 2:
        return points
    sums = [0.0]
    for _s, v in points:
        sums.append(sums[-1] + v)
    half, n, out = span // 2, len(points), []
    for i, (s, _v) in enumerate(points):
        a, b = max(0, i - half), min(n - 1, i + half)
        if i < half:
            a, b = 0, max(2 * i, 2)                          # the steep start is followed closely
        out.append((s, (sums[b + 1] - sums[a]) / (b - a + 1)))
    return out


def thin(points: list, most: int = 900) -> list:
    """Fewer points for the drawing; of each handful the lowest and the highest stay, so no spike is lost."""
    if len(points) <= most:
        return points
    size, out = len(points) / (most / 2), []
    for i in range(most // 2):
        part = points[int(i * size):max(int(i * size) + 1, int((i + 1) * size))]
        lo, hi = min(part, key=lambda p: p[1]), max(part, key=lambda p: p[1])
        out += sorted({lo, hi})
    return out


def panel(title: str, series: dict, better: str = 'low', xname: str = '') -> str:
    """series: {name: [(step, value)]}. better: low, high or '' for numbers that are neither."""
    clean = {k: [(s, v) for s, v in pts if isinstance(v, (int, float)) and math.isfinite(v)] for k, pts in series.items()}
    clean = {k: v for k, v in clean.items() if v}
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="\'Noto Sans SC\',\'Microsoft YaHei\',\'PingFang SC\',sans-serif"><rect width="{W}" height="{H}" fill="#fff"/>']

    def text(x, y, s, size=12.5, fill=INK2, anchor='start', weight=400):
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{escape(str(s))}</text>')
    text(16, 27, title, 16, INK, weight=700)
    if not clean:
        text(W / 2, H / 2, '没有能画的数' if zh() else 'Nothing to draw', 14, INK2, 'middle')
        return ''.join(out) + '</svg>'
    every = [v for pts in clean.values() for _s, v in pts]
    lo, hi = min(every), max(every)
    if lo == hi:
        text(W / 2, H / 2, (f'一直是 {num(lo)}' if zh() else f'{num(lo)} throughout'), 17, INK, 'middle', 600)
        return ''.join(out) + '</svg>'
    ordered = sorted(every)
    log = lo > 0 and ordered[int(len(ordered) * .98)] / max(1e-300, ordered[int(len(ordered) * .02)]) > 60
    left, right, top, bottom = 66, W - 74, 62, H - 40
    if log:
        a, b = math.floor(math.log10(lo)), math.ceil(math.log10(hi))
        marks = [m * 10 ** e for e in range(a, b + 1) for m in ((1, 2, 5) if b - a <= 2 else (1,)) if lo * .8 <= m * 10 ** e <= hi * 1.25]
        f = lambda v: math.log10(max(v, 1e-300))  # noqa: E731
        y0, y1 = f(lo) - (f(hi) - f(lo)) * .03, f(hi) + (f(hi) - f(lo)) * .03
    else:
        top_seen = ordered[-1] if ordered[-1] <= ordered[int(len(ordered) * .995)] * 3 or lo < 0 else ordered[int(len(ordered) * .995)] * 1.4   # one wild spike does not flatten the rest
        marks = nice(lo, top_seen)
        f = lambda v: v  # noqa: E731
        y0, y1 = marks[0], max(marks[-1], top_seen)
    x0, x1 = min(p[0][0] for p in clean.values()), max(p[-1][0] for p in clean.values())
    fx = lambda s: left + (s - x0) / ((x1 - x0) or 1) * (right - left)  # noqa: E731
    fy = lambda v: max(top - 6, bottom - (f(v) - y0) / ((y1 - y0) or 1) * (bottom - top))  # noqa: E731
    for m in marks:
        out.append(f'<line x1="{left}" x2="{right}" y1="{fy(m):.1f}" y2="{fy(m):.1f}" stroke="{GRID}"/>')
        text(left - 9, fy(m) + 4.5, num(m), 12, INK2, 'end')
    for m in nice(x0, x1, 6):
        if x0 <= m <= x1:
            text(fx(m), bottom + 20, num(m), 12, INK2, 'middle')
    if xname:
        text(right, bottom + 35, xname, 11.5, INK2, 'end')
    if log:
        text(right, 27, '对数刻度' if zh() else 'log scale', 11.5, INK2, 'end')
    at, ends = 16, []
    for k, (name, pts) in enumerate(sorted(clean.items(), key=lambda q: (not q[0].startswith('train') and q[0] != 'loss', q[0]))):
        c = COLOURS[k % len(COLOURS)]
        out.append(f'<rect x="{at}" y="38" width="11" height="11" rx="2.5" fill="{c}"/>')
        text(at + 17, 48, name, 12.5, INK)
        at += 34 + sum(13 if ord(ch) > 0x2E7F else 7.4 for ch in name)
        noisy = len(pts) >= 60
        line = lambda q: 'M' + 'L'.join(f'{fx(s):.1f} {fy(v):.1f}' for s, v in q)  # noqa: E731
        out.append(f'<path d="{line(thin(pts))}" fill="none" stroke="{c}" stroke-width="{1.1 if noisy else 2.2}" stroke-opacity="{.28 if noisy else 1}" stroke-linejoin="round"/>')
        soft = smooth(pts, max(5, len(pts) // 25)) if noisy else pts
        if noisy:
            out.append(f'<path d="{line(thin(soft, 400))}" fill="none" stroke="{c}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>')
        if better:
            s, v = (min if better == 'low' else max)(soft, key=lambda p: p[1])
            out.append(f'<circle cx="{fx(s):.1f}" cy="{fy(v):.1f}" r="4.5" fill="#fff" stroke="{c}" stroke-width="2.2"/>')
        ends.append([fy(soft[-1][1]), num(soft[-1][1]), c])
    ends.sort()
    for i in range(1, len(ends)):                       # last values at the right, not on top of one another
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 15)
    for y, label, c in ends:
        text(right + 8, y + 4.5, label, 12.5, c, weight=700)
    return ''.join(out) + '</svg>'


def png(panels: list, path: Path) -> None:
    """The panels two across, twice as sharp as the screen asks for."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QFontDatabase, QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication.instance() or QGuiApplication([])
    if QGuiApplication.platformName() == 'offscreen':
        for f in ('NotoSansSC-VF.ttf', 'msyh.ttc'):
            p = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / f
            if p.is_file():
                QFontDatabase.addApplicationFont(str(p))
    cols = 1 if len(panels) == 1 else 2
    rows = -(-len(panels) // cols)
    k = 1.6
    im = QImage(int(cols * W * k), int(rows * H * k), QImage.Format.Format_RGB32)
    im.fill(Qt.GlobalColor.white)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, svg in enumerate(panels):
        QSvgRenderer(QByteArray(svg.encode('utf-8'))).render(p, QRectF((i % cols) * W * k, (i // cols) * H * k, W * k, H * k))
    p.end()
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(str(path))
    del app


STYLE = """@page{size:A4;margin:16mm 15mm}*{box-sizing:border-box}body{margin:0;background:#fff;color:#14171f;font:15px/1.7 'Segoe UI','Microsoft YaHei','PingFang SC','Noto Sans CJK SC',system-ui,sans-serif}main{max-width:860px;margin:0 auto;padding:52px 28px 64px}
h1{font-size:28px;line-height:1.3;margin:0 0 4px}.sub{color:#5b6270;font-size:13.5px;margin:0 0 22px;overflow-wrap:anywhere}h2{font-size:18px;margin:34px 0 8px;break-after:avoid}p{margin:8px 0}table{border-collapse:collapse;width:100%;font-size:14px}thead{display:table-header-group}th{text-align:left;color:#5b6270;border-bottom:1.5px solid #14171f;padding:7px 10px}td{border-bottom:1px solid #e7e9ee;padding:7px 10px}th+th,td+td{text-align:right;font-variant-numeric:tabular-nums}
figure{margin:14px 0;break-inside:avoid}svg{display:block;width:100%;height:auto}.warn{background:#fff8eb;border:1px solid #f3e0b8;color:#7a4b06;border-radius:10px;padding:9px 14px;margin:8px 0}footer{color:#5b6270;font-size:13px;margin-top:32px;border-top:1px solid #e7e9ee;padding-top:10px}@media print{main{max-width:none;padding:0}}"""


def report(title: str, answer: dict, panels: list) -> str:
    c = zh()
    rows = ''.join(f'<tr><td>{escape(m["name"])}</td><td>{"NaN" if m.get("all_bad") else escape(str(m.get("last")))}</td><td>{escape(str(m.get("best", "—")))}</td><td>{escape(str(m.get("best_at", "—")))}</td></tr>' for m in answer.get('metrics') or [])
    head = ('指标', '现在', '最好', '最好在第几步') if c else ('Metric', 'Now', 'Best', 'Best at step')
    warn = ''.join(f'<div class="warn">{escape(w)}</div>' for w in answer.get('warnings') or [])
    return (f'<!doctype html><html lang="{"zh-CN" if c else "en"}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{escape(title)}</title><style>{STYLE}</style></head><body><main><h1>{escape(title)}</h1><p class="sub">{escape(str(answer.get("log", "")))}</p>'
            f'<p>{escape(str(answer.get("summary") or ""))}</p>{f"<h2>{chr(35201) + chr(30041) + chr(24847) if c else chr(87) + "hat to look at"}</h2>{warn}" if warn else ""}<h2>{"曲线" if c else "Curves"}</h2>{"".join(f"<figure>{p}</figure>" for p in panels)}'
            f'<h2>{"数字" if c else "Figures"}</h2><table><thead><tr>{"".join(f"<th>{h}</th>" for h in head)}</tr></thead><tbody>{rows}</tbody></table>'
            f'<footer>{"细线是每一步的原始值，粗线是附近的平均，圆圈是粗线最好的地方。只读日志，没有碰正在跑的训练。" if c else "Thin lines are the values as logged, thick ones the average nearby, the circle its best point. Only the log was read; the training was not touched."}</footer></main></body></html>')
