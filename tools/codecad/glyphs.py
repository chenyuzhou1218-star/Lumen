"""Letters as outlines for cad.label: 思源黑体 bold (Noto Sans SC, SIL OFL: free on anything one makes or sells). Blender can only use this font's thinnest
cut, so the outlines of the characters a script contains are made here first and handed over with the job."""
from __future__ import annotations

import os
from pathlib import Path


def _apart(rings: list) -> list:
    """Strokes that touch only at a corner make an edge that belongs to four faces, which is no solid: such a corner is drawn a hair back into its own ring."""
    seen, out = {}, []
    for ring in rings:
        n = len(ring)
        turn = 1 if sum(ring[i - 1][0] * ring[i][1] - ring[i][0] * ring[i - 1][1] for i in range(n)) > 0 else -1
        now = list(ring)
        for i, (x, y) in enumerate(ring):
            key = (round(x * 250), round(y * 250))
            near = [(key[0] + a, key[1] + b) for a in (-1, 0, 1) for b in (-1, 0, 1)]
            if any(seen.get(k, id(ring)) != id(ring) or (k in seen and k == key) for k in near):
                (ax, ay), (bx, by) = ring[i - 1], ring[(i + 1) % n]
                dx, dy = bx - ax, by - ay
                long = (dx * dx + dy * dy) ** .5 or 1
                now[i] = (round(x - dy / long * turn * .008, 5), round(y + dx / long * turn * .008, 5))
            seen.setdefault(key, id(ring))
        out.append(now)
    return out


def outlines(text: str) -> dict:
    """{character: {'wide': advance, 'rings': [[(x, y), ...], ...]}}, one em high, y up."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QPainterPath

    app = QGuiApplication.instance() or QGuiApplication([])
    if QGuiApplication.platformName() == 'offscreen':
        f = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / 'NotoSansSC-VF.ttf'
        if f.is_file():
            QFontDatabase.addApplicationFont(str(f))
    if not any(x in QFontDatabase.families() for x in ('Noto Sans SC', 'Noto Sans CJK SC', 'Source Han Sans SC')):
        return {}
    font = QFont('Noto Sans SC')
    font.setFamilies(['Noto Sans SC', 'Noto Sans CJK SC', 'Source Han Sans SC'])
    font.setPixelSize(200)
    font.setBold(True)
    m, out = QFontMetricsF(font), {}
    for c in dict.fromkeys(text):
        if c.isspace():
            out[c] = {'wide': m.horizontalAdvance(c if c == ' ' else ' ') / 200, 'rings': []}
            continue
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)  # this font's strokes lie over one another: together they are the letter, not holes in it
        path.addText(0, 0, font, c)
        rings = []
        for poly in path.simplified().toSubpathPolygons():
            ring = []
            for p in poly:                      # corners closer together than a printer can show only make holes in the solid
                q = (round(p.x() / 200, 5), round(-p.y() / 200, 5))
                if not ring or abs(q[0] - ring[-1][0]) + abs(q[1] - ring[-1][1]) > .003:
                    ring.append(q)
            while len(ring) > 1 and abs(ring[0][0] - ring[-1][0]) + abs(ring[0][1] - ring[-1][1]) <= .003:
                ring.pop()
            if len(ring) >= 3:
                rings.append(ring)
        out[c] = {'wide': m.horizontalAdvance(c) / 200, 'rings': _apart(rings)}
    del app
    return out
