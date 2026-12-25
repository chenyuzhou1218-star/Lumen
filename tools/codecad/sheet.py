"""An engineering drawing of a part: front, top and left view in first-angle projection and one in the round, with overall sizes and hole diameters, as PDF and SVG,
and the views as DXF at full size for cutting."""
from __future__ import annotations

from datetime import date
from html import escape
import os
from pathlib import Path

SCALES = (10, 5, 4, 2, 1, .5, .25, .2, .1, .05, .02)
SAY = {'zh': {'front': '主视图', 'top': '俯视图', 'left': '左视图', 'name': '名称', 'material': '材料', 'scale': '比例', 'unit': '单位', 'weight': '重量', 'date': '日期', 'first': '第一角', 'note': '未注公差按双方约定。生产前请核对关键尺寸。', 'font': 'Noto Sans SC'},
       'en': {'front': 'Front', 'top': 'Top', 'left': 'Left', 'name': 'Part', 'material': 'Material', 'scale': 'Scale', 'unit': 'Unit', 'weight': 'Weight', 'date': 'Date', 'first': 'First angle', 'note': 'Tolerances as agreed. Check critical sizes before production.', 'font': 'Noto Sans SC'}}


def _num(v: float) -> str:
    return f'{v:.2f}'.rstrip('0').rstrip('.')


def _box(view: dict) -> tuple:
    xs = [v for s in view['seen'] + view['hidden'] for v in (s[0], s[2])] or [0, 1]
    ys = [v for s in view['seen'] + view['hidden'] for v in (s[1], s[3])] or [0, 1]
    return min(xs), min(ys), max(xs), max(ys)


def drawing(name: str, views: dict, part: dict, zh: bool = True) -> tuple:
    """(svg, paper size in mm)."""
    say = SAY['zh' if zh else 'en']
    b = {k: _box(v) for k, v in views.items()}
    w, h, d = b['front'][2] - b['front'][0], b['front'][3] - b['front'][1], b['top'][3] - b['top'][1]
    real = part.get('size_mm') or [w, d, h]                   # the sizes written are the measured ones
    for paper in ((297, 210), (420, 297)):
        room_w, room_h = paper[0] - 20 - 3 * 24, paper[1] - 20 - 3 * 22
        k = next((s for s in SCALES if (w + d) * s <= room_w and (h + d) * s <= room_h), SCALES[-1])
        if k >= .5 or paper[0] == 420:
            break
    W, H = paper
    out = [f'<rect x="10" y="10" width="{W - 20}" height="{H - 20}" fill="none" stroke="#111" stroke-width=".6"/>']

    def text(x, y, s, size=3.2, anchor='middle', turn=0, weight=400):
        spin = f' transform="rotate({turn} {x:.2f} {y:.2f})"' if turn else ''
        out.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{say["font"]}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="#111"{spin}>{escape(str(s))}</text>')

    def line(x1, y1, x2, y2, width=.18, dash=''):
        out.append(f'<line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" stroke="#111" stroke-width="{width}" stroke-linecap="round"{f" stroke-dasharray={chr(34)}{dash}{chr(34)}" if dash else ""}/>')

    def arrow(x, y, dx, dy):
        out.append(f'<path d="M{x:.3f} {y:.3f}L{x + dx * 2.6 - dy * .5:.3f} {y + dy * 2.6 + dx * .5:.3f}L{x + dx * 2.6 + dy * .5:.3f} {y + dy * 2.6 - dx * .5:.3f}Z" fill="#111"/>')

    def across(x1, x2, y, at, label):           # a size measured along
        line(x1, at, x1, y + 1.6 if y > at else y - 1.6), line(x2, at, x2, y + 1.6 if y > at else y - 1.6), line(x1, y, x2, y)
        if x2 - x1 > 7:
            arrow(x1, y, 1, 0), arrow(x2, y, -1, 0)
        else:
            line(x1 - 5, y, x1, y), line(x2, y, x2 + 5, y), arrow(x1, y, -1, 0), arrow(x2, y, 1, 0)
        text((x1 + x2) / 2, y - 1, label, 3.4)

    def upright(y1, y2, x, at, label):
        line(at, y1, x - 1.6 if x < at else x + 1.6, y1), line(at, y2, x - 1.6 if x < at else x + 1.6, y2), line(x, y1, x, y2)
        if y2 - y1 > 7:
            arrow(x, y1, 0, 1), arrow(x, y2, 0, -1)
        text(x - 1, (y1 + y2) / 2, label, 3.4, turn=-90)
    gap = 24
    x0, y0 = 10 + 22 + (room_w - (w + d) * k) / 2 * .7, 10 + 16 + (room_h - (h + d) * k) / 2 * .6
    place = {'front': (x0, y0), 'top': (x0, y0 + h * k + gap), 'left': (x0 + w * k + gap + 6, y0)}
    size = {'front': (w, h), 'top': (w, d), 'left': (d, h)}
    for v, (px, py) in place.items():
        lo_x, _lo_y, _hx, hi_y = b[v]
        fx, fy = (lambda x, px=px, lo_x=lo_x: px + (x - lo_x) * k), (lambda y, py=py, hi_y=hi_y: py + (hi_y - y) * k)
        for s in views[v]['hidden']:
            line(fx(s[0]), fy(s[1]), fx(s[2]), fy(s[3]), .16, '1.8 1')
        for s in views[v]['seen']:
            line(fx(s[0]), fy(s[1]), fx(s[2]), fy(s[3]), .42)
        kinds: dict = {}
        for cx, cy, dia in views[v]['circles']:
            kinds.setdefault(dia, []).append((cx, cy))
        for n, (dia, spots) in enumerate(sorted(kinds.items(), key=lambda q: -len(q[1]))[:5]):
            for cx, cy in spots:
                r = dia / 2 * k + 1.6
                line(fx(cx) - r, fy(cy), fx(cx) + r, fy(cy), .12, '3 .8 .6 .8'), line(fx(cx), fy(cy) - r, fx(cx), fy(cy) + r, .12, '3 .8 .6 .8')
            cx, cy = max(spots, key=lambda q: q[0] + q[1])
            a, bb = .7071 * dia / 2 * k, 7 + n * 5
            tx, ty = fx(cx) + a, fy(cy) - a
            line(tx, ty, tx + bb, ty - bb), arrow(tx, ty, .7071, -.7071), line(tx + bb, ty - bb, tx + bb + 14, ty - bb)
            text(tx + bb + 7, ty - bb - 1, (f'{len(spots)}×' if len(spots) > 1 else '') + f'Ø{_num(dia)}', 3.2)
        text(px + size[v][0] * k / 2, py - 5, say[v], 3)
    px, py = place['front']
    across(px, px + w * k, py + h * k + 9, py + h * k + 1, _num(real[0]))
    upright(py, py + h * k, px - 9, px - 1, _num(real[2]))
    tx, ty = place['top']
    upright(ty, ty + d * k, tx - 9, tx - 1, _num(real[1]))
    # in the round, in what is left at the lower right
    bx, by, bw, bh = place['left'][0], place['top'][1] - 4, W - 14 - place['left'][0], H - 10 - 40 - place['top'][1]
    q = b['iso']
    if bw > 20 and bh > 16 and views['iso']['seen']:
        m = min(bw / max(1e-6, q[2] - q[0]), bh / max(1e-6, q[3] - q[1]), k * 1.2)
        ox, oy = bx + (bw - (q[2] - q[0]) * m) / 2, by + (bh - (q[3] - q[1]) * m) / 2
        for s in views['iso']['seen']:
            line(ox + (s[0] - q[0]) * m, oy + (q[3] - s[1]) * m, ox + (s[2] - q[0]) * m, oy + (q[3] - s[3]) * m, .28)
    # the title block
    tw, th = 130, 32
    tx, ty = W - 10 - tw, H - 10 - th
    out.append(f'<rect x="{tx}" y="{ty}" width="{tw}" height="{th}" fill="#fff" stroke="#111" stroke-width=".5"/>')
    line(tx, ty + 14, tx + tw, ty + 14, .25), line(tx, ty + 23, tx + tw, ty + 23, .25)
    text(tx + 4, ty + 4.6, say['name'], 2.5, 'start'), text(tx + 4, ty + 11.2, name, 5, 'start', weight=700)
    ratio = f'{_num(k)}:1' if k >= 1 else f'1:{_num(1 / k)}'
    for i, (label, value) in enumerate(((say['material'], part.get('material', '')), (say['weight'], f"{part.get('weight_g', '')} g"), (say['scale'], ratio), (say['unit'], 'mm'), (say['date'], date.today().isoformat()))):
        cx = tx + 4 + i * 25.2
        text(cx, ty + 17.2, label, 2.4, 'start'), text(cx, ty + 21.4, value, 3.3, 'start')
        if i:
            line(cx - 2, ty + 14, cx - 2, ty + 23, .18)
    text(tx + 4, ty + 28.6, say['note'], 2.5, 'start')
    # the sign for first-angle projection
    sx, sy = tx + tw - 20, ty + 27.5
    out.append(f'<path d="M{sx} {sy - 1.6}L{sx + 6} {sy - 2.8}V{sy + 2.8}L{sx} {sy + 1.6}Z" fill="none" stroke="#111" stroke-width=".25"/><circle cx="{sx + 12}" cy="{sy}" r="2.8" fill="none" stroke="#111" stroke-width=".25"/><circle cx="{sx + 12}" cy="{sy}" r="1.6" fill="none" stroke="#111" stroke-width=".25"/>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}mm" height="{H}mm"><rect width="{W}" height="{H}" fill="#fff"/>{"".join(out)}</svg>', paper


def dxf(view: dict) -> str:
    """One view at full size, in millimetres, as DXF R12: what a laser cutter's program and every CAD reads. Circles are circles."""
    rows = ['0', 'SECTION', '2', 'HEADER', '9', '$ACADVER', '1', 'AC1009', '9', '$INSUNITS', '70', '4', '0', 'ENDSEC', '0', 'SECTION', '2', 'TABLES', '0', 'TABLE', '2', 'LAYER', '70', '2',
            '0', 'LAYER', '2', 'VISIBLE', '70', '0', '62', '7', '6', 'CONTINUOUS', '0', 'LAYER', '2', 'HIDDEN', '70', '0', '62', '8', '6', 'CONTINUOUS', '0', 'ENDTAB', '0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES']
    rounds = view['circles']

    def on_round(s) -> bool:
        return any(abs(((s[0] - x) ** 2 + (s[1] - y) ** 2) ** .5 - dia / 2) < .03 and abs(((s[2] - x) ** 2 + (s[3] - y) ** 2) ** .5 - dia / 2) < .03 for x, y, dia in rounds)
    for layer, segments in (('VISIBLE', view['seen']), ('HIDDEN', view['hidden'])):
        for s in segments:
            if not on_round(s):
                rows += ['0', 'LINE', '8', layer, '10', f'{s[0]:.4f}', '20', f'{s[1]:.4f}', '11', f'{s[2]:.4f}', '21', f'{s[3]:.4f}']
    for x, y, dia in rounds:
        rows += ['0', 'CIRCLE', '8', 'VISIBLE', '10', f'{x:.4f}', '20', f'{y:.4f}', '40', f'{dia / 2:.4f}']
    return '\n'.join(rows + ['0', 'ENDSEC', '0', 'EOF']) + '\n'


def to_pdf(svg: str, paper: tuple, pdf: Path, png: Path | None = None) -> None:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import QByteArray, QMarginsF, QRectF, QSizeF, Qt
    from PySide6.QtGui import QFontDatabase, QGuiApplication, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication.instance() or QGuiApplication([])
    if QGuiApplication.platformName() == 'offscreen':
        for f in ('NotoSansSC-VF.ttf', 'msyh.ttc'):
            p = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / f
            if p.is_file():
                QFontDatabase.addApplicationFont(str(p))
    r = QSvgRenderer(QByteArray(svg.encode('utf-8')))
    w = QPdfWriter(str(pdf))
    w.setResolution(1200)
    w.setPageSize(QPageSize(QSizeF(*paper), QPageSize.Unit.Millimeter))
    w.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
    p = QPainter(w)
    r.render(p, QRectF(0, 0, w.width(), w.height()))
    p.end()
    if png:
        im = QImage(int(paper[0] * 6), int(paper[1] * 6), QImage.Format.Format_RGB32)
        im.fill(Qt.GlobalColor.white)
        p = QPainter(im)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r.render(p, QRectF(0, 0, im.width(), im.height()))
        p.end()
        im.save(str(png))
    del app
