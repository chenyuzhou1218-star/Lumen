"""One slide -> a list of placed things on a 1280 x 720 page. The web page, the PDF and the PowerPoint file are all drawn from this list,
so that they show the same thing.

A thing is {'kind': 'text'|'rect'|'ellipse'|'path'|'line'|'image'|'chart'|'table', 'x','y','w','h', ...}.
Text: 'paras': [{'runs': [{'text', 'bold', 'color', 'link'}], 'size', 'bold', 'color', 'align', 'bullet', 'space'}]; 'role' says which PowerPoint
placeholder it becomes (title, subtitle, body, footer, number), so that the outline, the layouts and a screen reader know the page.
"""
from __future__ import annotations

import re

import measure

W, H = 1280, 720
M = 64                    # left and right margin
FOOT = 690                # where the footer's line of words sits

THEMES = {
    '清爽': {'bg': '#ffffff', 'ink': '#14213d', 'ink2': '#5b6577', 'line': '#dfe4ec', 'accent': '#2458e6', 'soft': '#f3f6fc', 'dark': '#0f1b3d', 'on_dark': '#ffffff', 'muted': '#bcc8de',
           'series': ('#2458e6', '#f0883e', '#17a398', '#8b5cf6', '#e5484d', '#94a3b8'), 'cover': 'tiles'},
    '商务': {'bg': '#ffffff', 'ink': '#1b2430', 'ink2': '#5c6570', 'line': '#dfe3e2', 'accent': '#0e5e5e', 'soft': '#f0f4f3', 'dark': '#0c3234', 'on_dark': '#ffffff', 'muted': '#b9c9c7',
           'series': ('#0e5e5e', '#c98a2b', '#4a7fb5', '#8c5e7a', '#7a8f3c', '#9aa5a8'), 'cover': 'panel'},
    '暖色': {'bg': '#fffbf6', 'ink': '#2b1f17', 'ink2': '#75655a', 'line': '#ebddcf', 'accent': '#c54e20', 'soft': '#fbf0e5', 'dark': '#3a2115', 'on_dark': '#fff6ec', 'muted': '#e0c8b4',
           'series': ('#c54e20', '#2f7f86', '#e0a32e', '#7c5ca8', '#5e8c4a', '#a8988a'), 'cover': 'sun'},
    '深色': {'bg': '#14161d', 'ink': '#f1f3f8', 'ink2': '#a3a9b8', 'line': '#2e323f', 'accent': '#7c9cff', 'soft': '#1e212b', 'dark': '#0b0c11', 'on_dark': '#ffffff', 'muted': '#4a5166',
           'series': ('#7c9cff', '#ffb15c', '#4fd1b5', '#c59bff', '#ff8a8a', '#8a93a8'), 'cover': 'bars'},
    '科技': {'bg': '#0b1220', 'ink': '#eaf1ff', 'ink2': '#9db0cf', 'line': '#22304a', 'accent': '#35d0c6', 'soft': '#131e33', 'dark': '#060b15', 'on_dark': '#ffffff', 'muted': '#3a4b6b',
           'series': ('#35d0c6', '#6aa8ff', '#ffc45c', '#b794ff', '#ff7e9d', '#8398b8'), 'cover': 'grid'},
    '极简': {'bg': '#ffffff', 'ink': '#0a0a0a', 'ink2': '#6a6a6a', 'line': '#e4e4e4', 'accent': '#0a0a0a', 'soft': '#f5f5f5', 'dark': '#0a0a0a', 'on_dark': '#ffffff', 'muted': '#c6c6c6',
           'series': ('#0a0a0a', '#8a8a8a', '#d9532f', '#5a7fa8', '#bdbdbd', '#e0b23f'), 'cover': 'plain'},
    '森林': {'bg': '#fbfcf9', 'ink': '#18261e', 'ink2': '#5c6b61', 'line': '#dde6dc', 'accent': '#2a7350', 'soft': '#eff5ee', 'dark': '#143526', 'on_dark': '#ffffff', 'muted': '#b9cdbd',
           'series': ('#2a7350', '#d98e2b', '#3e86a0', '#96703f', '#a6b93e', '#97a69b'), 'cover': 'hills'},
    '水墨': {'bg': '#f8f5ee', 'ink': '#1f1e1b', 'ink2': '#6b675e', 'line': '#ddd6c6', 'accent': '#a5322a', 'soft': '#f0ebdf', 'dark': '#22211e', 'on_dark': '#f8f5ee', 'muted': '#c9c1af',
           'series': ('#a5322a', '#3f4a4a', '#b8863b', '#5f7f6b', '#7a6a8a', '#a69f90'), 'cover': 'seal'},
}
KINDS = ('title', 'section', 'agenda', 'points', 'cards', 'two', 'image', 'hero', 'quote', 'numbers', 'chart', 'table', 'steps', 'timeline', 'matrix', 'funnel', 'team', 'big', 'pictures', 'end')
TOTAL = re.compile(r'^\s*(合计|总计|小计|总和|(total|subtotal|sum|gesamt|totale|totaal)\b)', re.I)
NUMBER = re.compile(r'^[\s+\-−–(（¥$€£￥]*\d[\d,.\s]*\s*(%|％|‰|元|万|亿|万元|亿元|[kKmMbB]|pp|pct|个|家|人|天|x|倍)?[)）]?$')
INLINE = re.compile(r'\*\*(.+?)\*\*|\[([^\]]+)\]\((https?://[^)\s]+|mailto:[^)\s]+)\)')


def on(color: str) -> str:
    """White or near-black text, whichever reads better on this background."""
    c = str(color).lstrip('#')
    if len(c) != 6:
        return '#ffffff'
    r, g, b = [int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (r, g, b)]
    light = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return '#111111' if (light + .05) / .0555 > 1.05 / (light + .05) else '#ffffff'


def clear(color: str, back: str) -> str:
    """The colour, made lighter until it can be read on a dark ground."""
    lum = lambda c: sum(k * ((v / 12.92) if v <= .03928 else ((v + .055) / 1.055) ** 2.4) for k, v in zip((.2126, .7152, .0722), [int(c.lstrip('#')[i:i + 2], 16) / 255 for i in (0, 2, 4)]))  # noqa: E731
    for part in (0, .15, .3, .45, .6, .8, 1):
        now = mix(color, '#ffffff', part)
        if (lum(now) + .05) / (lum(back) + .05) >= 3.2:
            return now
    return '#ffffff'


def mix(a: str, b: str, part: float) -> str:
    """a with this much of b in it."""
    x, y = [[int(c.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)] for c in (a, b)]
    return '#' + ''.join(f'{round(p + (q - p) * part):02x}' for p, q in zip(x, y))


def words(v) -> str:
    return '' if v is None else str(v).strip()


def many(v) -> list:
    """A list, whatever was written: one string becomes a list of one."""
    if v is None or v == '':
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def runs(value, accent: str = '') -> list:
    """**important** words are bold (and in the accent colour where one is given); [words](https://...) is a link."""
    out, at, value = [], 0, words(value)
    for m in INLINE.finditer(value):
        if m.start() > at:
            out.append({'text': value[at:m.start()]})
        if m.group(1):
            out.append({'text': m.group(1), 'bold': True, **({'color': accent} if accent else {})})
        else:
            out.append({'text': m.group(2), 'link': m.group(3)})
        at = m.end()
    if at < len(value):
        out.append({'text': value[at:]})
    return out


class Page:
    """Collects one slide's things; every text is fitted to its box as it is added, and what does not fit is remembered."""

    def __init__(self, theme: dict, font: str):
        self.t, self.font, self.things, self.over = theme, font, [], []

    def text(self, x, y, w, h, paras, valign='top', role='', floor=.74, name=''):
        paras = [p for p in ([paras] if isinstance(paras, dict) else paras) if measure.plain(p)]
        if not paras:
            return 0.0
        paras, ok = measure.fit(paras, w, h, self.font, floor)
        if not ok:
            self.over.append(measure.plain(paras[0])[:24])
        self.things.append({'kind': 'text', 'x': x, 'y': y, 'w': w, 'h': h, 'paras': paras, 'valign': valign, 'role': role, 'name': name})
        return measure.height(paras, w, self.font)

    def p(self, value, size, color='', bold=False, align='left', accent='', **more) -> dict:
        return {'runs': runs(value, accent), 'size': size, 'color': color or self.t['ink'], 'bold': bold, 'align': align, **more}

    def title(self, value, size, room, **more) -> dict:
        value = words(value)
        return self.p(value if '**' in value or '](' in value else measure.tidy(value, size, room, self.font), size, bold=True, **more)

    def rect(self, x, y, w, h, fill, radius=0, **more):
        self.things.append({'kind': 'rect', 'x': x, 'y': y, 'w': w, 'h': h, 'fill': fill, 'radius': radius, **more})

    def ellipse(self, x, y, w, h, fill='', **more):
        self.things.append({'kind': 'ellipse', 'x': x, 'y': y, 'w': w, 'h': h, 'fill': fill, **more})

    def path(self, x, y, w, h, d, fill, **more):
        """d: a path in the box's own 0..1000 coordinates."""
        self.things.append({'kind': 'path', 'x': x, 'y': y, 'w': w, 'h': h, 'd': d, 'fill': fill, **more})

    def line(self, x1, y1, x2, y2, color='', width=1):
        self.things.append({'kind': 'line', 'x': min(x1, x2), 'y': min(y1, y2), 'w': abs(x2 - x1), 'h': abs(y2 - y1), 'color': color or self.t['line'], 'width': width})

    def image(self, x, y, w, h, path, radius=0, alt='', fit='cover', shape=''):
        self.things.append({'kind': 'image', 'x': x, 'y': y, 'w': w, 'h': h, 'path': words(path), 'radius': radius, 'alt': words(alt), 'fit': fit, 'shape': shape})

    def add(self, **thing):
        self.things.append(thing)

    # ---- the frame every inner page has

    def heading(self, s, ctx, room=W - 2 * M, size=34) -> float:
        """The title at the top, with the part's name above it. Returns where the page's own content may start."""
        y = 40
        if ctx.get('part'):
            self.text(M, 34, room, 22, self.p(ctx['part'], 14.5, self.t['accent'], True), name='部分')
            y = 58
        para = self.title(s.get('title'), size, room, lead=1.24, accent=self.t['accent'])
        if not measure.plain(para):
            return y + 8
        # two lines at most; a longer title gets smaller letters before a third line
        tall = min(2, measure.lines(measure.plain(para), size, room * .985, self.font, True)) * size * 1.24
        self.text(M, y, room, tall + 4, para, role='title', floor=.7)
        return y + tall + 30

    def footer(self, s, ctx, dark=False):
        color = mix(self.t['on_dark'], self.t['dark'], .35) if dark else self.t['ink2']
        if words(s.get('source')):
            self.text(M, 652, W - 2 * M - 120, 20, self.p(s['source'], 13, color), 'bottom', name='来源')
        if ctx.get('footer'):
            self.text(M, FOOT - 12, 800, 20, self.p(ctx['footer'], 12, color), 'middle', role='footer')
        if ctx.get('numbers', True):
            self.text(W - M - 100, FOOT - 12, 100, 20, {'text': str(ctx['number']), 'size': 12, 'color': color, 'align': 'right'}, 'middle', role='number')

    def points(self, items, size=26, color='', note='', accent='') -> list:
        out = []
        for item in many(items):
            head, sub = (item.get('text') or item.get('title'), item.get('note')) if isinstance(item, dict) else (item, None)
            if words(head):
                out.append(self.p(head, size, color or self.t['ink'], bullet=True, space=6 if words(sub) else 14, accent=accent or self.t['accent'], **({'mark': color} if color else {})))
            if words(sub):
                out.append(self.p(sub, round(size * .74), note or self.t['ink2'], indent=True, space=16))
        return out

    def takeaway(self, s, bottom) -> float:
        """One sentence to remember, in a band under the content."""
        value = s.get('takeaway')
        if not words(value):
            return bottom
        self.rect(M, bottom - 62, W - 2 * M, 62, self.t['soft'], 10)
        self.text(M + 24, bottom - 62, W - 2 * M - 48, 62, self.p(value, 21, bold=True, accent=self.t['accent']), 'middle', name='结论')
        return bottom - 62 - 22


# ---- covers: each theme has its own drawing, made of shapes that stay shapes in PowerPoint ----------------------------------

QUARTER = {'tl': 'M1000 0C448 0 0 448 0 1000L1000 1000Z', 'tr': 'M0 0C552 0 1000 448 1000 1000L0 1000Z', 'bl': 'M0 0L1000 0L1000 1000C448 1000 0 552 0 0Z', 'br': 'M0 0L1000 0C1000 552 552 1000 0 1000Z'}


def _cover(p: Page, style: str, letter: str) -> None:
    t = p.t
    a, d, s2 = t['accent'], t['dark'], t['series'][1]
    pale = mix(t['bg'], a, .16)
    if style == 'tiles':
        size = 180
        for c, r, what, fill in ((0, 0, 'tl', pale), (1, 0, 'box', a), (2, 0, 'br', d), (0, 1, 'o', s2), (1, 1, 'tr', d), (2, 1, 'box', pale), (0, 2, 'bl', a), (1, 2, 'o', pale), (2, 2, 'tl', a), (0, 3, 'box', d), (1, 3, 'br', a), (2, 3, 'tr', s2)):
            x, y = W - (3 - c) * size, r * size
            if what == 'box':
                p.rect(x, y, size, size, fill)
            elif what == 'o':
                p.ellipse(x, y, size, size, fill)
            else:
                p.path(x, y, size, size, QUARTER[what], fill)
    elif style == 'panel':
        p.rect(820, 0, 460, H, d)
        for i, r in enumerate((420, 320, 220, 120)):
            p.ellipse(1050 - r / 2 + 60, 360 - r / 2 + 40, r, r, '' if i < 3 else t['series'][1], stroke=mix(d, '#ffffff', .22 + i * .1), width=1.5)
    elif style == 'sun':
        p.ellipse(790, 120, 560, 560, a)
        p.path(700, 470, 580, 250, 'M0 1000C180 520 420 380 640 520C800 620 900 420 1000 300L1000 1000Z', d)
        p.path(640, 560, 640, 160, 'M0 1000C240 420 520 260 1000 700L1000 1000Z', s2)
    elif style == 'bars':
        for i, tall in enumerate((150, 230, 190, 320, 270, 410, 360, 520)):
            p.rect(800 + i * 60, H - tall, 40, tall + 20, mix(t['bg'], a, .18 + i * .115), 8)
    elif style == 'grid':
        for i in range(9):
            p.line(760 + i * 65, 0, 760 + i * 65, H, t['line'])
        for i in range(11):
            p.line(760, i * 72, W, i * 72, t['line'])
        nodes = [(825, 504), (955, 432), (1085, 288), (1215, 144)]
        for (x1, y1), (x2, y2) in zip(nodes, nodes[1:]):
            p.path(x1, y2, x2 - x1, y1 - y2, 'M0 985L985 0L1000 15L15 1000Z', a)
        for i, (x, y) in enumerate(nodes):
            r = 9 + i * 4
            p.ellipse(x - r, y - r, 2 * r, 2 * r, a if i < 3 else t['series'][2])
    elif style == 'plain':
        p.rect(M, M, 92, 12, a)
        p.line(M, 604, W - M, 604, t['ink'], 1.5)
    elif style == 'hills':
        p.ellipse(960, 110, 150, 150, t['series'][1])
        for y, tall, part, curve in ((330, 390, .28, 'M0 620C160 300 300 120 460 260C620 400 760 60 1000 0L1000 1000L0 1000Z'), (430, 290, .55, 'M0 420C200 120 380 40 560 300C720 520 860 220 1000 260L1000 1000L0 1000Z'), (540, 180, 1, 'M0 560C240 120 460 180 660 420C820 600 920 420 1000 300L1000 1000L0 1000Z')):
            p.path(0 if part == 1 else 420, y, W if part == 1 else W - 420, tall, curve, mix(t['bg'], a, part) if part < 1 else d)
    elif style == 'seal':
        p.ellipse(850, 130, 400, 400, '', stroke=mix(t['bg'], t['ink'], .14), width=34)
        p.rect(1010, 262, 86, 86, a, 8)
        p.text(1010, 262, 86, 86, p.p(letter, 48, '#ffffff', True, 'center'), 'middle')


def _front(p: Page, s: dict, ctx: dict, last: bool) -> str:
    t = p.t
    style = t['cover']
    picture = words(s.get('image'))
    if picture:
        p.image(690, 0, W - 690, H, picture, alt=s.get('title'))
    else:
        _cover(p, style, (words(ctx.get('company')) or words(ctx.get('deck')) or '印')[0])
    room = 560 if picture else {'plain': W - 2 * M, 'hills': 820}.get(style, 640)
    if ctx.get('logo'):
        p.image(M, 52, 220, 40, ctx['logo'], alt=ctx.get('company') or 'logo', fit='logo')
    elif words(ctx.get('company')) and style != 'plain':
        p.text(M, 52, room, 30, p.p(ctx['company'], 18, bold=True), 'middle')
    title = p.title(s.get('title') or ('谢谢' if last else ''), 76 if style == 'plain' else 58, room, lead=1.22)
    sub = p.p(s.get('subtitle'), 23, t['ink2'])
    if style == 'hills' and not picture:
        top, tall = 112, 230
        p.text(M, top, room, tall, title, 'top', 'title', .5)
        down = top + min(tall, measure.height([title], room, p.font)) + 18
        p.text(M, down, 560, 84, sub, 'top', 'subtitle')
        p.text(M, 640, 600, 26, p.p(s.get('note') or ctx.get('by'), 16, t['on_dark']), 'middle')
        return t['bg']
    p.text(M, 150, room, 270, title, 'bottom', 'title', .5)
    p.text(M, 440, min(room, 600), 110, sub, 'top', 'subtitle')
    p.text(M, 630, room, 26, p.p(s.get('note') or ctx.get('by'), 16, t['ink2']), 'middle')
    return t['bg']


# ---- the pages --------------------------------------------------------------------------------------------------------------

def _two(p, s, ctx, top, bottom):
    t, gap = p.t, 28
    w = (W - 2 * M - gap) / 2
    sides = [s.get('left') or {}, s.get('right') or {}]
    sides = [x if isinstance(x, dict) else {'points': many(x)} for x in sides]
    strong = {'left': 0, 'right': 1}.get(words(s.get('emphasis')), -1)
    need = max([260] + [72 + (46 if words(x.get('title')) else 0) + measure.height(p.points(x.get('points') or x.get('text'), 25), w - 72, p.font) for x in sides])
    tall = min(bottom - top, max(need, (bottom - top) * .8))
    for i, part in enumerate(sides):
        x, dark = M + i * (w + gap), i == strong
        ink, ink2, mark = (t['on_dark'], mix(t['on_dark'], t['dark'], .3), t['on_dark']) if dark else (t['ink'], t['ink2'], t['accent'])
        p.rect(x, top, w, tall, t['dark'] if dark else t['soft'], 14)
        y = top + 30
        if words(part.get('title')):
            p.text(x + 36, y, w - 72, 40, p.p(part['title'], 27, mark, True), 'middle')
            y += 60
        p.text(x + 36, y, w - 72, top + tall - y - 24, p.points(part.get('points') or part.get('text'), 25, ink, ink2, ink))


def _cards(p, items, top, bottom, numbered=False):
    """Two to eight things side by side. The boxes are as tall as the longest needs, not as the page."""
    t, n, gap = p.t, len(items), 22
    cols = n if n <= 4 else (3 if n <= 6 else 4)
    if n == 4 and any(measure.width(words(i.get('text')), 18, p.font) > 1100 for i in items):
        cols = 2
    rows = -(-n // cols)
    w = (W - 2 * M - gap * (cols - 1)) / cols
    pic = (190 if rows == 1 else 130) if any(words(i.get('image')) for i in items) else 0
    big, small = (28, 21) if rows == 1 and n <= 3 else (24, 18.5) if rows == 1 else (22, 17)
    side = 32 if n <= 3 else 26
    body = [[p.p(i.get('title'), big, bold=True, space=12, accent=t['accent']), p.p(i.get('text') or i.get('note'), small, t['ink2'], accent=t['ink'])] for i in items]
    need = max(measure.height(b, w - 2 * side, p.font) for b in body) + 64 + (52 if numbered else 0) + pic
    room = (bottom - top - gap * (rows - 1)) / rows
    tall = min(room, max(need, room * .66 if rows == 1 else room * .9))
    for k, item in enumerate(items):
        x, y = M + (k % cols) * (w + gap), top + (k // cols) * (tall + gap)
        p.rect(x, y, w, tall, t['soft'], 14)
        at = y + side - 2
        if pic:
            p.image(x, y, w, pic, item.get('image'), 14, item.get('title'))
            at = y + pic + 20
        if numbered:
            p.text(x + side, at, w - 2 * side, 40, p.p(f'{k + 1:02d}', 26 if rows == 1 else 20, t['accent'], True), 'top')
            at += 54 if rows == 1 else 42
        p.text(x + side, at, w - 2 * side, y + tall - at - 18, body[k])


def _points(p, s, ctx, top, bottom):
    items = [i for i in many(s.get('points')) if words(i.get('text') or i.get('title') if isinstance(i, dict) else i)]
    dicts = [i if isinstance(i, dict) else {'text': i} for i in items]
    if 2 <= len(items) <= 4 and s.get('as') != 'list':
        w = (W - 2 * M - 22 * (len(items) - 1)) / len(items) - 52
        if all(measure.lines(words(i.get('text') or i.get('title')), 24, w, p.font, True) <= 3 for i in dicts):
            return _cards(p, [{'title': i.get('text') or i.get('title'), 'text': i.get('note')} for i in dicts], top, bottom)
    size = 27 if len(items) <= 5 else 24
    paras = p.points(items, size)
    room = W - 2 * M - 40
    free = (bottom - top) * .9 - measure.height(paras, room, p.font)
    gaps = max(1, len(items) - 1)
    extra = max(0, min(22, free / gaps))
    for i, q in enumerate(paras):
        if i + 1 < len(paras) and paras[i + 1].get('bullet'):
            q['space'] = q.get('space', 0) + extra
    p.text(M, top, room, bottom - top, paras, role='body')


def _numbers(p, s, ctx, top, bottom):
    t = p.t
    items = [i if isinstance(i, dict) else {'value': i} for i in many(s.get('numbers'))][:4]
    if not items:
        return
    below = s.get('points')
    n, w = len(items), (W - 2 * M) / len(items)
    size = min([88 if n <= 3 else 72] + [88 * (w - 44) / max(1, measure.width(words(i.get('value')), 88, p.font, True)) for i in items])
    y = top + (18 if below else max(30, (bottom - top - 250) * .42))
    for k, item in enumerate(items):
        x = M + k * w + (28 if k else 0)
        room = w - (28 if k else 0) - 16
        if k:
            p.line(M + k * w, y + 8, M + k * w, y + 226)
        p.text(x, y, room, 116, p.p(item.get('value'), size, t['accent'] if k == 0 or n <= 2 else t['ink'], True, lead=1.15), 'bottom')
        p.text(x, y + 128, room, 60, p.p(item.get('label'), 21, bold=True), 'top')
        p.text(x, y + 128 + min(60, measure.height([p.p(item.get('label'), 21, bold=True)], room, p.font)) + 6, room, 66, p.p(item.get('note'), 17, t['ink2']))
    if below:
        p.rect(M, y + 262, W - 2 * M, bottom - y - 262, t['soft'], 14)
        p.text(M + 30, y + 262 + 22, W - 2 * M - 60, bottom - y - 262 - 44, p.points(below, 21), 'middle')


def _chart(p, s, ctx, top, bottom):
    t = p.t
    spec = s.get('chart') if isinstance(s.get('chart'), dict) else {}
    notes = many(s.get('points'))
    room = W - 2 * M - (330 if notes else 0)
    if spec.get('type') in ('donut', 'pie'):
        parts = spec['parts']                      # [(name, value, share, colour)], made by deckcharts.ready
        size = min(bottom - top, 430)
        p.add(kind='chart', x=M, y=top, w=size, h=size, chart=spec, alt=s.get('title', ''))
        x, wide = M + size + 48, room - size - 48
        row = min(54, (size - 10) / max(1, len(parts)))
        y = top + (size - row * len(parts)) / 2
        for name, value, share, color in parts:
            p.rect(x, y + row / 2 - 7, 14, 14, color, 3)
            p.text(x + 28, y, wide - 28 - 96, row, p.p(name, 21), 'middle')
            p.text(x + wide - 96, y, 96, row, p.p(share, 23, bold=True, align='right'), 'middle')
            y += row
            if name != parts[-1][0]:
                p.line(x, y, x + wide, y)
    else:
        p.add(kind='chart', x=M, y=top, w=room, h=bottom - top, chart=spec, alt=s.get('title', ''))
    if notes:
        x = W - M - 300
        paras = p.points(notes, 20)
        tall = min(bottom - top, max(180, measure.height(paras, 248, p.font) + 56))
        p.rect(x, top, 300, tall, t['soft'], 14)
        p.text(x + 26, top + 26, 248, tall - 46, paras)


def _table(p, s, ctx, top, bottom):
    rows = [[words(c) for c in many(r)] for r in many(s.get('rows')) if many(r)]
    if not rows:
        return
    cols = max(len(r) for r in rows)
    rows = [r + [''] * (cols - len(r)) for r in rows]
    size = 22 if len(rows) <= 7 else 20 if len(rows) <= 9 else 17 if len(rows) <= 12 else 15
    body = rows[1:] or rows
    right = [c > 0 and sum(bool(NUMBER.match(r[c])) for r in body if r[c]) >= max(1, .6 * sum(bool(r[c]) for r in body)) for c in range(cols)]
    pad, free = 14, W - 2 * M
    want = [min(520, max(measure.width(r[c], size, p.font, i == 0) for i, r in enumerate(rows)) + 2 * pad + 8) for c in range(cols)]
    total = sum(want)
    widths = [w * free / total for w in want]
    while True:
        tall = [max(measure.lines(r[c], size, widths[c] - 2 * pad, p.font) for c in range(cols)) * size * measure.LEAD + 2 * (size * .55) for r in rows]
        if sum(tall) <= bottom - top or size <= 11:
            break
        size -= 1
    if sum(tall) > bottom - top + 2:
        p.over.append(f'{len(rows)} 行的表格')
    room = min(1.6 if len(rows) <= 6 else 1.35, (bottom - top) / sum(tall))
    p.add(kind='table', x=M, y=top, w=free, h=sum(tall) * room, rows=rows, widths=widths, heights=[h * room for h in tall], size=size, right=right, pad=pad,
          total=[i for i, r in enumerate(rows) if i and TOTAL.match(r[0])], mark=[int(i) for i in many(s.get('highlight')) if str(i).isdigit()], theme=p.t)


def _steps(p, s, ctx, top, bottom):
    t = p.t
    items = [i if isinstance(i, dict) else {'title': i} for i in many(s.get('steps'))][:6]
    if not items:
        return
    n, gap = len(items), 10
    w = (W - 2 * M - gap * (n - 1)) / n
    text = [p.p(i.get('text') or i.get('note'), 21, t['ink2'], accent=t['ink']) for i in items]
    y = top + max(16, (bottom - top - 170 - max(measure.height([x], w - 24, p.font) for x in text)) * .36)
    paper = on(t['accent'])                        # one colour of words on every step: the tint stays dark (or light) enough for it
    deep = next((d for d in (.34, .26, .18, .1) if on(mix(t['accent'], t['bg'], d)) == paper), 0)
    for k, item in enumerate(items):
        x = M + k * (w + gap)
        fill = mix(t['accent'], t['bg'], deep * (n - 1 - k) / max(1, n - 1))
        tip = 24 / w * 1000
        d = f'M0 0L{1000 - tip:.0f} 0L1000 500L{1000 - tip:.0f} 1000L0 1000' + (f'L{tip:.0f} 500Z' if k else 'Z')
        p.path(x, y, w, 84, d, fill)
        p.text(x + (38 if k else 24), y, w - (38 if k else 24) - 28, 84, p.p(item.get('title'), 24, paper, True), 'middle')
        p.text(x + 4, y + 108, 90, 50, p.p(f'{k + 1:02d}', 32, t['accent'], True))
        p.text(x + 4, y + 164, w - 24, bottom - y - 170, text[k])


def _timeline(p, s, ctx, top, bottom):
    t = p.t
    items = [i if isinstance(i, dict) else {'what': i} for i in many(s.get('items'))][:8]
    if not items:
        return
    n = len(items)
    zig = n > 5                                    # many: above and below by turns, so that each has room
    w = (W - 2 * M) / (n / 2 + .5 if zig else n)
    step = (W - 2 * M) / n
    y = (top + bottom) / 2 + (0 if zig else -46)
    p.rect(M, y - 1.5, W - 2 * M, 3, t['muted'], 1)
    for k, item in enumerate(items):
        x, up = M + k * step, zig and k % 2 == 0
        p.ellipse(x, y - 9, 18, 18, t['accent'], stroke=t['bg'], width=3)
        when, what = p.p(item.get('when'), 29 if not zig else 25, t['accent'], True, space=6), p.p(item.get('what') or item.get('text'), 21 if not zig else 18.5, accent=t['accent'])
        if zig:
            p.text(x, y - 196 if up else y + 26, w - 20, 170, [when, what], 'bottom' if up else 'top')
        else:
            p.text(x, y - 66, w - 20, 44, when, 'bottom')
            p.text(x, y + 28, w - 24, bottom - y - 40, what)


def _matrix(p, s, ctx, top, bottom):
    t, gap = p.t, 14
    items = [i if isinstance(i, dict) else {'title': i} for i in many(s.get('cells') or s.get('items'))][:4]
    side = 34 if words(s.get('y')) else 0
    low = 30 if words(s.get('x')) else 0
    w, h = (W - 2 * M - side - gap) / 2, (bottom - top - low - gap) / 2
    fills = (t['accent'], t['soft'], t['soft'], t['soft']) if not s.get('plain') else (t['soft'],) * 4
    for k, item in enumerate(items):
        x, y = M + side + (k % 2) * (w + gap), top + (k // 2) * (h + gap)
        ink = on(fills[k]) if fills[k] == t['accent'] else t['ink']
        p.rect(x, y, w, h, fills[k], 12)
        p.text(x + 26, y + 20, w - 52, 34, p.p(item.get('title'), 23, ink if fills[k] == t['accent'] else t['accent'], True), 'middle')
        p.text(x + 26, y + 62, w - 52, h - 78, p.points(item.get('points') or item.get('text'), 18.5, ink, ink, ink))
    if side:
        p.text(M - 6, top, 26, bottom - top - low, [p.p(c, 16, t['ink2'], align='center', lead=1.15) for c in words(s['y'])] if not words(s['y']).isascii() else p.p(s['y'], 13, t['ink2']), 'middle')
    if low:
        p.text(M + side, bottom - 24, W - 2 * M - side, 24, p.p(s['x'], 16, t['ink2'], align='center'), 'middle')


def _funnel(p, s, ctx, top, bottom):
    t = p.t
    items = [i if isinstance(i, dict) else {'label': i} for i in many(s.get('items'))][:6]
    if not items:
        return
    n, gap, wide = len(items), 6, 620
    h = min(118, (bottom - top - gap * (n - 1)) / n)
    shrink = lambda k: 1 - .62 * k / n  # noqa: E731
    for k, item in enumerate(items):
        y = top + k * (h + gap)
        a, b = wide * shrink(k), wide * shrink(k + 1)
        cut = (a - b) / 2 / a * 1000
        fill = mix(t['accent'], t['bg'], .5 * k / max(1, n - 1) if n > 1 else 0)
        p.path(M + (wide - a) / 2, y, a, h, f'M0 0L1000 0L{1000 - cut:.0f} 1000L{cut:.0f} 1000Z', fill)
        p.text(M + (wide - b) / 2 + 14, y, b - 28, h, p.p(item.get('value'), 30, on(fill), True, 'center'), 'middle')
        p.line(M + (wide + a) / 2 + 12, y + h / 2, M + wide + 40, y + h / 2)
        p.text(M + wide + 56, y, W - 2 * M - wide - 56, h, [p.p(item.get('label') or item.get('title'), 22, bold=True, space=2), p.p(item.get('note') or item.get('text'), 17, t['ink2'])], 'middle')


def _team(p, s, ctx, top, bottom):
    t = p.t
    people = [i if isinstance(i, dict) else {'name': i} for i in many(s.get('people') or s.get('items'))][:8]
    if not people:
        return
    cols = len(people) if len(people) <= 4 else 4
    rows = -(-len(people) // cols)
    w, h = (W - 2 * M) / cols, (bottom - top) / rows
    face = 190 if rows == 1 else 104
    down = max(0, (bottom - top - face - 16 - 130) * .3) if rows == 1 else 0
    for k, who in enumerate(people):
        x, y = M + (k % cols) * w, top + (k // cols) * h + down
        cx = x + (w - face) / 2
        if words(who.get('image')):
            p.image(cx, y, face, face, who['image'], alt=who.get('name'), shape='circle')
        else:
            p.ellipse(cx, y, face, face, mix(t['bg'], t['accent'], .14))
            p.text(cx, y, face, face, p.p(words(who.get('name'))[:1], face * .4, t['accent'], True, 'center'), 'middle')
        p.text(x + 10, y + face + 16, w - 20, h - face - 24 if rows > 1 else 190, [p.p(who.get('name'), 25 if rows == 1 else 20, bold=True, align='center', space=4), p.p(who.get('role'), 18 if rows == 1 else 15, t['accent'], align='center', space=8), p.p(who.get('text') or who.get('note'), 16 if rows == 1 else 14, t['ink2'], align='center')])


def _pictures(p, s, ctx, top, bottom):
    items = [i if isinstance(i, dict) else {'path': i} for i in many(s.get('images'))][:6]
    n, gap, wide = len(items), 16, W - 2 * M
    low = 34 if any(words(i.get('caption')) for i in items) else 0
    tall = bottom - top
    if n == 3:
        a = wide * .58
        boxes = [(M, top, a, tall), (M + a + gap, top, wide - a - gap, (tall - gap) / 2), (M + a + gap, top + (tall + gap) / 2, wide - a - gap, (tall - gap) / 2)]
    else:
        cols = n if n <= 2 else (2 if n == 4 else 3)
        rows = -(-n // cols) if n else 1
        w, h = (wide - gap * (cols - 1)) / max(1, cols), (tall - gap * (rows - 1)) / rows
        boxes = [(M + (k % cols) * (w + gap), top + (k // cols) * (h + gap), w, h) for k in range(n)]
    for item, (x, y, w, h) in zip(items, boxes):
        p.image(x, y, w, h - low, item.get('path') or item.get('image'), 12, item.get('caption') or s.get('title'))
        if low:
            p.text(x, y + h - low + 6, w, low - 6, p.p(item.get('caption'), 16, p.t['ink2']), 'middle')


def place(s: dict, t: dict, ctx: dict) -> tuple:
    """Returns (background colour, things, texts that do not fit). ctx: number, part (the section's name), footer, company, logo, by, font, section number."""
    p = Page(t, ctx.get('font', '微软雅黑'))
    kind = s.get('kind', 'points')
    if kind in ('title', 'end'):
        return _front(p, s, ctx, kind == 'end'), p.things, p.over
    if kind == 'section':
        p.text(M, 120, 420, 184, p.p(f"{ctx.get('section', 1):02d}", 118, clear(t['accent'], t['dark']), True, lead=1.1), 'bottom')
        title = p.title(s.get('title'), 50, W - 2 * M - 120, color=t['on_dark'], lead=1.2)
        p.text(M, 316, W - 2 * M - 120, 150, title, 'top', 'title')
        used = measure.height([title], W - 2 * M - 120, p.font)
        p.text(M, 316 + min(150, used) + 16, W - 2 * M - 200, 90, p.p(s.get('subtitle'), 23, mix(t['on_dark'], t['dark'], .3)), 'top', 'subtitle')
        p.footer({}, ctx, dark=True)
        return t['dark'], p.things, p.over
    if kind == 'big':
        fill = t['accent']
        ink = on(fill)
        lines = [p.title(s.get('text') or s.get('title'), 62, W - 2 * M - 160, color=ink, space=22, lead=1.22), p.p(s.get('note'), 24, mix(ink, fill, .18))]
        p.text(M + 20, 120, W - 2 * M - 160, 460, lines, 'middle', 'title')
        return fill, p.things, p.over
    if kind == 'hero':
        p.image(0, 0, W, H, s.get('image'), alt=s.get('title'))
        p.rect(0, 0, W, H, '#000000', alpha=(0, .72))
        p.text(M, 380, 900, 170, p.p(s.get('title') or s.get('text'), 52, '#ffffff', True, lead=1.2), 'bottom', 'title')
        p.text(M, 566, 820, 80, p.p(s.get('subtitle') or s.get('note'), 22, '#ffffff'), 'top', 'subtitle')
        return '#111111', p.things, p.over
    if kind == 'quote':
        face = words(s.get('image'))
        x = M + (330 if face else 40)
        room = W - M - x - 60
        said = p.p(s.get('text'), 40, lead=1.42, accent=t['accent'])
        used = min(300, measure.height([said], room, p.font))
        y = 210 if face else max(190, (H - used - 110) / 2 + 24)
        if face:
            p.image(M, 200, 260, 260, face, alt=s.get('who'), shape='circle')
        else:
            p.text(x - 4, y - 164, 200, 210, p.p('“', 150, t['accent'], True, lead=1.32), 'top')
        p.text(x, y, room, 310, said, 'top', 'title', .55)
        p.text(x, y + used + 34, room, 34, p.p(s.get('who'), 21, bold=True), 'middle')
        p.text(x, y + used + 70, room, 30, p.p(s.get('role') or s.get('note'), 17, t['ink2']), 'middle')
        p.footer(s, ctx)
        return t['soft'], p.things, p.over
    if kind == 'agenda':
        p.text(M, 64, 340, 200, p.p(s.get('title') or '目录', 46, bold=True, lead=1.2), 'top', 'title')
        items = many(s.get('items'))[:9]
        x, room = 470, W - M - 470
        row = min(118, 580 / max(1, len(items)))
        for k, item in enumerate(items):
            head, sub = (item.get('text') or item.get('title'), item.get('note')) if isinstance(item, dict) else (item, '')
            y = 64 + k * row
            p.line(x, y, W - M, y)
            p.text(x, y, 64, row, p.p(f'{k + 1:02d}', 21, t['accent'], True), 'middle')
            p.text(x + 78, y, room - 78, row, [p.p(head, 28 if row > 80 else 25 if row > 66 else 21, bold=True, space=2), p.p(sub, 17, t['ink2'])], 'middle')
        p.footer(s, ctx)
        return t['bg'], p.things, p.over
    if kind == 'image':
        left = s.get('side') == 'left'
        wide = 560
        p.image(0 if left else W - wide, 0, wide, H, s.get('image'), alt=s.get('title'))
        shift = wide if left else 0
        q = Page(t, p.font)
        top = q.heading(s, ctx, W - wide - 2 * M + 8, 32)
        q.text(M, top + 6, W - wide - 2 * M + 8, 640 - top, q.points(s.get('points') or s.get('text'), 23))
        q.text(M, 652, W - wide - 2 * M, 20, q.p(s.get('source'), 13, t['ink2']), 'bottom')
        p.things += [{**x, 'x': x['x'] + shift} for x in q.things]
        p.over += q.over
        return t['bg'], p.things, p.over
    top = p.heading(s, ctx)
    bottom = p.takeaway(s, 640 if words(s.get('source')) else 652)
    if kind == 'points':
        _points(p, s, ctx, top, bottom)
    elif kind == 'cards':
        cards = [i if isinstance(i, dict) else {'title': i} for i in many(s.get('cards') or s.get('items'))][:8]
        if cards:
            _cards(p, cards, top, bottom, bool(s.get('numbered')))
    else:
        {'two': _two, 'numbers': _numbers, 'chart': _chart, 'table': _table, 'steps': _steps, 'timeline': _timeline, 'matrix': _matrix, 'funnel': _funnel, 'team': _team, 'pictures': _pictures}[kind](p, s, ctx, top, bottom)
    p.footer(s, ctx)
    return t['bg'], p.things, p.over
