"""Things to look at: logos, animation, diagrams, icons, sprites, textures, colours."""
from __future__ import annotations

from html import escape
import json
import math
import os
from pathlib import Path
import random
import re

from PIL import Image

from kit import Action, Field, Plugin, Stop, colour, done, need, number, path_of, within

PALETTES = {'日落': ('#2d2a5e', '#e8706a', '#f6c98e'), '海洋': ('#0b3954', '#087e8b', '#bfd7ea'), '森林': ('#1e3d2f', '#4f8a5b', '#cfe3c1'),
            '墨白': ('#111111', '#555555', '#f4f4f4'), '樱花': ('#7a2e4d', '#e77fa3', '#fde3ec'), '金属': ('#22262c', '#7d8a99', '#e4e8ee')}


def _colours(a: dict, default: str) -> tuple:
    """(deep, mid, light): the person's own colours when given (one to three #rrggbb, the brand colour first), else a palette.
    From one colour the other two are made in OKLCH: a deep shade of it and a pale tint of it."""
    own = re.findall(r'#?[0-9a-fA-F]{6}\b', str(a.get('colours') or ''))
    if not own:
        return PALETTES.get(a.get('palette'), PALETTES[default])
    own = ['#' + c.lstrip('#').lower() for c in own[:3]]
    if len(own) == 3:
        return tuple(own)
    base = own[0]
    L, C, H = _to_oklch(base)
    deep = own[0] if L < .65 else _oklch_hex(.32, min(C, .1), H)  # a brand colour dark enough to carry white text stays itself
    mid = own[1] if len(own) > 1 else base
    light = _oklch_hex(.92, min(C, .05), H)
    return deep, mid, light


def hex_rgb(c: str) -> tuple:
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


# --- logos and posters --------------------------------------------------------------------------------------------------

# A logo is drawn as outlines: the letters are paths, not <text>, so the SVG is the same on a computer without the font.

def _cell(kind: str, rot: int, x: float, y: float, c: float) -> str:
    """One square of a geometric mark as an SVG path: quarter circle, half circle, circle, leaf, triangle or square."""
    corners = [(x, y), (x + c, y), (x + c, y + c), (x, y + c)]
    if kind == 'quarter':  # a quarter circle centred on one corner
        cx, cy = corners[rot % 4]
        ax, ay = corners[(rot + 1) % 4]
        bx, by = corners[(rot + 3) % 4]
        return f'M{cx:g} {cy:g}L{ax:g} {ay:g}A{c:g} {c:g} 0 0 1 {bx:g} {by:g}Z'
    if kind == 'half':  # a half circle standing on one side
        ax, ay = corners[rot % 4]
        bx, by = corners[(rot + 1) % 4]
        return f'M{ax:g} {ay:g}L{bx:g} {by:g}A{c / 2:g} {c / 2:g} 0 0 1 {ax:g} {ay:g}Z'
    if kind == 'circle':
        r = c / 2
        return f'M{x:g} {y + r:g}A{r:g} {r:g} 0 1 0 {x + c:g} {y + r:g}A{r:g} {r:g} 0 1 0 {x:g} {y + r:g}Z'
    if kind == 'leaf':  # two quarter arcs between opposite corners
        ax, ay = corners[rot % 2]
        bx, by = corners[rot % 2 + 2]
        return f'M{ax:g} {ay:g}A{c:g} {c:g} 0 0 1 {bx:g} {by:g}A{c:g} {c:g} 0 0 1 {ax:g} {ay:g}Z'
    if kind == 'triangle':
        p = [corners[(rot + k) % 4] for k in range(3)]
        return 'M' + 'L'.join(f'{px:g} {py:g}' for px, py in p) + 'Z'
    return f'M{x:g} {y:g}H{x + c:g}V{y + c:g}H{x:g}Z'


def _symbol(name: str, cols: tuple, n: int = 2, size: float = 400) -> str:
    """A modernist mark worked out from the name: the same name always gives the same mark, another name another one."""
    rnd = random.Random('mark:' + name)
    deep, mid, _ = cols
    c = size / n
    kinds = ['quarter', 'half', 'circle', 'leaf', 'quarter', 'half', 'triangle']
    while True:
        cells = [(rnd.choice(kinds), rnd.randrange(4), rnd.random() < .5) for _ in range(n * n)]
        if len({k for k, _, _ in cells}) >= 2 and any(d for *_, d in cells) and not all(d for *_, d in cells):
            break
    out = []
    for i, (kind, rot, dark) in enumerate(cells):
        x, y = (i % n) * c, (i // n) * c
        out.append(f'<path d="{_cell(kind, rot, x, y, c)}" fill="{deep if dark else mid}"/>')
    return ''.join(out)


def _container(shape: str, x: float, y: float, s: float) -> str:
    """The outline a monogram sits in, as a path."""
    k = s / 512
    if shape == '圆':
        r = s / 2
        return f'M{x:g} {y + r:g}A{r:g} {r:g} 0 1 0 {x + s:g} {y + r:g}A{r:g} {r:g} 0 1 0 {x:g} {y + r:g}Z'
    if shape == '方':
        r = 116 * k
        return f'M{x + r:g} {y:g}H{x + s - r:g}Q{x + s:g} {y:g} {x + s:g} {y + r:g}V{y + s - r:g}Q{x + s:g} {y + s:g} {x + s - r:g} {y + s:g}H{x + r:g}Q{x:g} {y + s:g} {x:g} {y + s - r:g}V{y + r:g}Q{x:g} {y:g} {x + r:g} {y:g}Z'
    if shape == '六边':
        pts = [(256, 14), (466, 135), (466, 377), (256, 498), (46, 377), (46, 135)]
    elif shape == '盾':
        return (f'M{x + 256 * k:g} {y + 12 * k:g}L{x + 470 * k:g} {y + 84 * k:g}V{y + 250 * k:g}'
                f'C{x + 470 * k:g} {y + 380 * k:g} {x + 376 * k:g} {y + 462 * k:g} {x + 256 * k:g} {y + 500 * k:g}'
                f'C{x + 136 * k:g} {y + 462 * k:g} {x + 42 * k:g} {y + 380 * k:g} {x + 42 * k:g} {y + 250 * k:g}V{y + 84 * k:g}Z')
    else:
        raise Stop('形状只有 圆、方、六边、盾')
    return 'M' + 'L'.join(f'{x + px * k:g} {y + py * k:g}' for px, py in pts) + 'Z'


def _word(text: str, size: float, colour: str, x: float, y_mid: float, serif: bool = False, spacing: float = 0, anchor: str = 'start', bold: bool = True):
    """Words as a path, placed by the middle of their letters. Returns (svg, width)."""
    import draw

    family = 'Noto Serif SC' if serif else 'Noto Sans SC'  # both SIL OFL: a logo made of them may be registered and sold
    d, (bx, by, bw, bh) = draw.text_path(text, size, bold and not serif, family, spacing, 600 if serif else 800 if bold else 400)
    left = x - bx - (bw if anchor == 'end' else bw / 2 if anchor == 'middle' else 0)
    top = y_mid - (by + bh / 2)
    return f'<path transform="translate({left:.2f} {top:.2f})" d="{d}" fill="{colour}"/>', bw


def _monogram(letter: str, shape: str, cols: tuple, x: float, y: float, s: float) -> str:
    import draw

    deep, mid, light = cols
    d, (bx, by, bw, bh) = draw.text_path(letter, s * .5, True, 'Noto Sans SC', 0, 800)
    k = s * .46 / max(bw, bh)  # the letter takes the same share of the badge whatever it is
    cx, cy = x + s / 2, y + s / 2 + (s * .03 if shape == '盾' else 0)
    tx, ty = cx - (bx + bw / 2) * k, cy - (by + bh / 2) * k
    return (f'<path d="{_container(shape, x, y, s)}" fill="{deep}"/>'
            f'<path transform="translate({tx:.2f} {ty:.2f}) scale({k:.4f})" d="{d}" fill="{light}"/>')


def _logos(name: str, shape: str, cols: tuple) -> dict:
    """Four directions, each (inner svg, width, height)."""
    import draw

    deep, mid, light = cols
    han = draw.has_han(name)
    out = {}
    # 1 字标: the name alone, set with care; Latin tight with a full stop in the accent, Chinese in a serif with room between
    if han:
        word, w = _word(name, 150, deep, 60, 150, serif=True, spacing=24)
        rule = f'<rect x="60" y="246" width="{w:.1f}" height="6" rx="3" fill="{mid}"/>'
        out['wordmark'] = (word + rule, w + 120, 300)
    else:
        word, w = _word(name, 170, deep, 50, 150, spacing=-4)
        dot = f'<circle cx="{50 + w + 30:.1f}" cy="196" r="17" fill="{mid}"/>'
        out['wordmark'] = (word + dot, w + 130, 300)
    # 2 组合: the badge and the name side by side
    badge = _monogram(name[0].upper(), shape, cols, 40, 40, 220)
    word, w = _word(name, 118, deep, 40 + 220 + 56, 150)
    out['lockup'] = (badge + word, 40 + 220 + 56 + w + 50, 300)
    # 3 单字: the badge alone, for an app icon or an avatar
    out['monogram'] = (_monogram(name[0].upper(), shape, cols, 32, 32, 448), 512, 512)
    # 4 几何: a mark from the name, with the name under it
    mark = f'<g transform="translate(96 40)">{_symbol(name, cols, 2, 320)}</g>'
    label = name if han else name.upper()
    word, w = _word(label, 44, deep, 256, 440, spacing=0 if han else 10, anchor='middle')
    out['symbol'] = (mark + word, 512, 512)
    # 5 印章 (a Chinese name of two to four characters) or 环 (a Latin name): the name as a mark that also works alone
    if han and 2 <= len(name) <= 4 and all(draw.has_han(c) for c in name):
        cells = {2: ((0, .5), (1, .5)), 3: ((1, 0), (1, 1), (0, .5)), 4: ((1, 0), (1, 1), (0, 0), (0, 1))}[len(name)]  # read as a seal is: down, then to the left
        body = f'<rect x="36" y="36" width="440" height="440" rx="54" fill="{mid}"/><rect x="58" y="58" width="396" height="396" rx="38" fill="none" stroke="{light}" stroke-width="7"/>'
        for c, (cx, cy) in zip(name if len(name) != 2 else name[::-1], cells if len(name) != 2 else cells[::-1]):
            d, (bx, by, bw, bh) = draw.text_path(c, 160, False, 'Noto Serif SC', 0, 700)
            k, x, y = 158 / max(bw, bh), 166 + cx * 180, 166 + cy * 180
            body += f'<path transform="translate({x - (bx + bw / 2) * k:.2f} {y - (by + bh / 2) * k:.2f}) scale({k:.4f})" d="{d}" fill="{light}"/>'
        out['seal'] = (body, 512, 512)
    else:
        d, (bx, by, bw, bh) = draw.text_path(''.join(w[0] for w in name.split()[:2]).upper() if not han else name[0], 200, True, 'Noto Sans SC', 0, 800)
        k = 190 / max(bw, bh)
        out['seal'] = (f'<circle cx="256" cy="256" r="196" fill="none" stroke="{deep}" stroke-width="40"/><circle cx="256" cy="60" r="30" fill="{mid}"/><path transform="translate({256 - (bx + bw / 2) * k:.2f} {256 - (by + bh / 2) * k:.2f}) scale({k:.4f})" d="{d}" fill="{deep}"/>', 512, 512)
    # 6 细体: wide letters over a line, for a quiet brand
    label = name if han else name.upper()
    word, w = _word(label, 96, deep, 60, 120, spacing=34 if han else 20, bold=False)
    out['light'] = (word + f'<rect x="60" y="206" width="{w:.1f}" height="3" fill="{mid}"/><rect x="60" y="222" width="{min(56, w):.1f}" height="8" fill="{mid}"/>', w + 120, 290)
    return out


def _one_ink(inner: str, cols: tuple, ink: str, paper: str) -> str:
    """The mark in one colour, for a stamp, a receipt, engraving: the deep and the accent colour become the ink, the light one the paper."""
    for c, now in ((cols[0], ink), (cols[1], ink), (cols[2], paper)):
        inner = inner.replace(f'"{c}"', f'"@{now[1:]}"')
    return inner.replace('"@', '"#')


def _cmyk(c: str) -> str:
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    k = 1 - max(r, g, b)
    return ' '.join(f'{round((1 - v - k) / (1 - k) * 100) if k < 1 else 0}' for v in (r, g, b)) + f' {round(k * 100)}'


def _guide(name: str, cols: tuple, made: dict, out):
    """One page for whoever will use the logo: space around it, the smallest size, one-colour versions, the colours."""
    import draw
    from draw import INK, INK2, Svg, tr

    s = Svg(1684, 1190, '#ffffff')
    s.text(70, 84, f'{name}  ·  ' + tr('标志使用说明'), 28, INK, bold=True)
    inner, w, h = made['lockup']
    k = min(560 / w, 190 / h)
    x, y, gap = 130, 200, 34
    s.text(70, 144, tr('四周留白'), 17, INK, bold=True)
    s.rect(x - gap, y - gap, w * k + 2 * gap, h * k + 2 * gap, 'none', '#c9ced8', 1.2)
    s.add(f'<g transform="translate({x} {y}) scale({k:.4f})">{inner}</g>')
    s.text(70, y + h * k + gap + 36, tr('留出图形高度的五分之一，里面不放别的东西'), 14, INK2)
    s.text(900, 144, tr('一种颜色'), 17, INK, bold=True)
    for i, (ink, paper) in enumerate((('#111111', '#ffffff'), ('#ffffff', '#111111'))):
        bx = 900 + i * 362
        s.rect(bx, 172, 344, 210, paper, '#e3e6ec', 1, r=12)
        kk = min(280 / w, 130 / h)
        s.add(f'<g transform="translate({bx + (344 - w * kk) / 2:.1f} {172 + (210 - h * kk) / 2:.1f}) scale({kk:.4f})">{_one_ink(inner, cols, ink, paper)}</g>')
    s.text(70, 560, tr('最小尺寸'), 17, INK, bold=True)
    mono, mw, mh = made['monogram']
    at = 70
    for size, said in ((96, '24 mm'), (64, '16 mm'), (40, '10 mm'), (28, '7 mm')):
        s.add(f'<g transform="translate({at} {600 + 96 - size}) scale({size / mw:.4f})">{mono}</g>')
        s.text(at + size / 2, 726, said, 13, INK2, anchor='middle')
        at += size + 64
    s.text(70, 764, tr('再小就只用单字徽章，不用带名字的'), 14, INK2)
    s.text(900, 560, tr('颜色'), 17, INK, bold=True)
    for i, c in enumerate(cols):
        bx = 900 + i * 240
        s.rect(bx, 590, 222, 110, c, '#e3e6ec', 1, r=12)
        for j, line in enumerate((c.upper(), 'RGB ' + ' '.join(str(int(c[q:q + 2], 16)) for q in (1, 3, 5)), 'CMYK ≈ ' + _cmyk(c))):
            s.text(bx, 728 + j * 22, line, 14, INK if j == 0 else INK2, bold=j == 0)
    s.text(70, 860, tr('不要这样用'), 17, INK, bold=True)
    bad = ((f'scale({k * .62:.4f} {k * .34:.4f})', '拉扁或拉长'), (f'rotate(-9) scale({k * .5:.4f})', '歪着放'), (f'scale({k * .5:.4f})', '换别的颜色'), (f'scale({k * .5:.4f})', '放在花的底上'))
    for i, (how, said) in enumerate(bad):
        bx = 70 + i * 392
        s.rect(bx, 890, 368, 190, '#f6f7f9' if i < 3 else 'url(#busy)', r=12)
        if i == 3:
            for q in range(12):
                s.rect(bx + q * 30.6, 890, 15.3, 190, ('#f0b36b', '#7fb1a2', '#c77d8f')[q % 3])
        shown = inner if i != 2 else inner.replace(cols[0], '#c2378b').replace(cols[1], '#5bbd3a')
        s.add(f'<g transform="translate({bx + 40} {955 + (14 if i == 1 else 0)}) {how}">{shown}</g>')
        s.line(bx + 330, 906, bx + 350, 926, '#d14343', 3)
        s.line(bx + 350, 906, bx + 330, 926, '#d14343', 3)
        s.text(bx, 1108, tr(said), 14, INK2)
    draw.render(s, out / 'logo-guide.png', 1)
    return [draw.pdf(s, out / 'logo-guide.pdf', 297), out / 'logo-guide.png']


LOGO_NAMES = {'wordmark': '字标', 'lockup': '图形加名字', 'monogram': '单字徽章', 'symbol': '几何图形', 'seal': '印章', 'light': '细体'}


def logo(a, out):
    """Four directions from a name, each an SVG made of outlines and a transparent PNG, and a sheet to compare them on."""
    import draw
    from draw import INK, INK2, Svg, tr

    name = str(need(a, 'name', '名字')).strip()
    cols = _colours(a, '日落')
    shape = a.get('shape') or '方'
    made = _logos(name, shape, cols)
    files = []
    for key, (inner, w, h) in made.items():
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="{w:.0f}" height="{h:.0f}">{inner}</svg>'
        sp, pp = out / f'logo-{key}.svg', out / f'logo-{key}.png'
        draw.render(svg, pp, 1024 / max(w, h) * (1 if key in ('monogram', 'symbol') else 1.6), svg_path=sp, transparent=True)
        files += [sp, pp, draw.pdf(svg, out / f'logo-{key}.pdf', 120)]
        for tone, ink, paper in (('black', '#111111', '#ffffff'), ('white', '#ffffff', '#111111')):
            one = out / f'logo-{key}-{tone}.svg'
            one.write_text(svg.replace(inner, _one_ink(inner, cols, ink, paper)), encoding='utf-8')
            files.append(one)
    files += _guide(name, cols, made, out)
    # the sheet: each direction on a card, then the small sizes and the reversed versions, where a logo usually fails
    W, H = 1600, 1626
    s = Svg(W, H, '#f4f5f7')
    s.text(48, 58, name, 22, INK, bold=True)
    s.text(48, 86, tr('六个方向，字都是轮廓，SVG 可以无限放大'), 13, INK2)
    cw, ch = 744, 430
    for i, (key, (inner, w, h)) in enumerate(made.items()):
        x, y = 48 + (i % 2) * (cw + 16), 116 + (i // 2) * (ch + 16)
        s.rect(x, y, cw, ch, '#ffffff', r=14)
        s.text(x + 24, y + 36, tr(LOGO_NAMES[key]), 13, INK2)
        k = min((cw - 120) / w, (ch - 120) / h)
        s.add(f'<g transform="translate({x + (cw - w * k) / 2:.1f} {y + 30 + (ch - 30 - h * k) / 2:.1f}) scale({k:.4f})">{inner}</g>')
    y = 116 + 3 * (ch + 16)
    s.rect(48, y, W - 96, 158, cols[0], r=14)
    s.text(72, y + 34, tr('深色底和小尺寸'), 13, '#ffffff', opacity=.75)
    x = 72
    rev = (cols[2], cols[1], cols[0])
    inner_m = _monogram(name[0].upper(), shape, rev, 32, 32, 448)
    for size in (96, 64, 40, 24):
        s.add(f'<g transform="translate({x:.1f} {y + 52 + (96 - size) / 2:.1f}) scale({size / 512:.4f})">{inner_m}</g>')
        x += size + 28
    word = _word(name, 52, '#ffffff', x + 40, y + 100)[0]
    s.add(word)
    sheet = out / 'logos.png'
    draw.render(s, sheet, 1)
    return done(f'{name} 的标志：六个方向，每个有 SVG、PDF、透明底 PNG，还有黑、白单色稿', 'logo-guide.pdf 是使用说明：留白、最小尺寸、颜色、不能怎么用', '字体是思源黑体和思源宋体（SIL OFL），可以商用；拿去注册商标前，先在商标局网站查有没有重名和近似的',
                files=[sheet, *files], pictures=[sheet, out / 'logo-guide.png'])


POSTER_SIZES = {'A4 竖版': (1240, 1754, 2), '方形': (1080, 1080, 1.5), '手机竖屏 9:16': (1080, 1920, 1), '横幅 16:9': (1920, 1080, 1)}


def _qr_path(text: str, x: float, y: float, side: float, colour: str) -> str:
    """A QR code as one SVG path inside a square, for a poster: the link a phone opens."""
    from plugins.qr import encode

    m = encode(text, 'M')
    n = len(m) + 8
    k = side / n
    d = ''.join(f'M{x + (c + 4) * k:.2f} {y + (r + 4) * k:.2f}h{k:.2f}v{k:.2f}h{-k:.2f}z' for r, row in enumerate(m) for c, v in enumerate(row) if v)
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{side:.1f}" height="{side:.1f}" rx="{side * .04:.1f}" fill="#ffffff"/><path d="{d}" fill="{colour}"/>'


def poster(a, out):
    """A poster in one of three layouts and four sizes: the title, a subtitle, details in small type and, if given, a QR code
    for a link. Drawn as an SVG (the words as outlines, print-ready) and a PNG."""
    import draw

    title = str(need(a, 'title', '标题')).strip()
    sub = str(a.get('sub') or '').strip()
    details = [x.strip() for x in str(a.get('details') or '').splitlines() if x.strip()][:6]
    link = str(a.get('link') or '').strip()
    cols = _colours(a, '海洋')
    deep, mid, light = cols
    style = str(a.get('style') or '几何')
    if style not in ('几何', '留白', '大字'):
        raise Stop('版式只有 几何、留白、大字')
    size = str(a.get('size') or 'A4 竖版')
    if size not in POSTER_SIZES:
        raise Stop(f'尺寸有：{"、".join(POSTER_SIZES)}')
    W, H, scale = POSTER_SIZES[size]
    s = draw.Svg(W, H, None)
    m = round(min(W, H) * .09)
    wide = W > H
    foot = 0  # room kept at the bottom for details and the code
    qr_side = min(W, H) * (.16 if wide else .2)
    if details or link:
        foot = max(qr_side if link else 0, len(details) * min(W, H) * .045) + m * .6

    def title_lines(room, biggest, most):
        size_ = biggest
        while size_ > biggest * .35:
            lines_ = draw.headline(title, size_, room, True)
            if len(lines_) <= most:
                return draw.headline_fit(title, size_, room) if len(lines_) == 2 else (lines_, size_)
            size_ -= biggest * .05
        return draw.headline(title, size_, room, True)[:most], size_

    ink = deep
    if style == '几何':
        s.rect(0, 0, W, H, draw.tint(light, .35))
        n = 4 if wide else 3
        area_w = W * (.5 if wide else 1) - 2 * m + (m if wide else 0)
        c = area_w / n
        rnd = random.Random('poster:' + title)
        rows_ = max(1, int((H * (1 if wide else .52) - m) // (c * .78)))
        for i in range(n * rows_):
            x = (W * .5 if wide else m) + (i % n) * c
            y = m + (i // n) * c * .78
            kind = rnd.choice(['quarter', 'half', 'circle', 'leaf', 'quarter', 'none'])
            if kind != 'none' and y + c * .75 < H - m:
                s.add(f'<path d="{_cell(kind, rnd.randrange(4), x + c * .125, y, c * .75)}" fill="{rnd.choice([deep, mid, mid, light])}"/>')
        room = (W * .5 - 1.5 * m) if wide else (W - 2 * m)
        lines, fs = title_lines(room, W * (.075 if wide else .14), 3 if wide else 2)
        y = (H * .42 if wide else H - m - foot) - (len(lines) - 1) * fs * 1.18 - fs * .5 - (fs * .9 if sub else 0)
    elif style == '留白':
        s.rect(0, 0, W, H, '#ffffff')
        r = min(W, H) * .42
        s.circle(W - m * .4, H - foot - m * .4 - r * .35, r, draw.tint(mid, .9))
        s.circle(W - m * .4, H - foot - m * .4 - r * .35, r * .6, deep)
        lines, fs = title_lines(W * (.62 if wide else 1) - 2 * m, min(W, H) * .16, 3)
        y = m + fs * .6
    else:  # 大字
        s.rect(0, 0, W, H, deep)
        s.rect(m, m, min(W, H) * .11, min(W, H) * .009, mid, r=4)
        lines, fs = title_lines(W - 2 * m, min(W, H) * .2, 4)
        y = m + min(W, H) * .13 + fs * .5
        ink = '#ffffff'
    for k, line in enumerate(lines):
        s.add(_word(line, fs, ink, m, y)[0])
        if k < len(lines) - 1:
            y += fs * 1.18
    if sub:
        s.add(_word(sub, fs * .3, mid if style != '大字' else light, m, y + fs * .5 + fs * .42, bold=False)[0])
    small = min(W, H) * .032
    fg = draw.INK if style != '大字' else '#ffffff'
    if details:
        top = H - m - len(details) * small * 1.45
        s.rect(m, top - small * 1.1, min(W, H) * .06, 3, mid if style != '大字' else light, r=1.5)
        for i, line in enumerate(details):
            s.add(_word(line, small, fg, m, top + i * small * 1.45 + small * .4, bold=False)[0])
    if link:
        s.add(_qr_path(link, W - m - qr_side, H - m - qr_side, qr_side, draw.INK))
    svg_path, png = out / 'poster.svg', out / 'poster.png'
    draw.render(s, png, scale, svg_path=svg_path)
    pdf_path = draw.pdf(s, out / 'poster.pdf', {'A4 竖版': 210, '方形': 200, '手机竖屏 9:16': 108, '横幅 16:9': 400}[size])
    lines_out = [f'海报做好了：{style}版式，{size}，{int(W * scale)}×{int(H * scale)}', '换版式或配色再出一张对比；SVG 里的字是轮廓，送印不缺字体']
    if size == 'A4 竖版':
        lines_out.append('A4 按 300 dpi 出图，自己打印用 PNG；送印刷厂用 PDF（矢量，没有出血，满版的底色要请他们加 3 毫米）')
    if link:
        lines_out.append(f'右下角的二维码打开：{link}')
    return done(*lines_out, files=[png, svg_path, pdf_path], pictures=[png])



# --- animation ---------------------------------------------------------------------------------------------------------

def _gif_out(frames, out, name, hold_ms: int = 1400, still_at: int = -1, ms: int = 40):
    """PIL frames as a GIF on one shared palette (no flicker, no banding on flat colours); the last frame stays a while."""
    from PIL import Image

    sample = Image.new('RGB', (frames[0].width, frames[0].height * 4))
    for i, f in enumerate(frames[::max(1, len(frames) // 4)][:4]):
        sample.paste(f.convert('RGB'), (0, i * frames[0].height))
    pal = sample.quantize(128, method=Image.Quantize.MEDIANCUT)
    q = [f.convert('RGB').quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
    path = out / name
    q[0].save(path, save_all=True, append_images=q[1:], duration=[ms] * (len(q) - 1) + [hold_ms], loop=0)
    still = out / (name.rsplit('.', 1)[0] + '.png')
    frames[still_at].convert('RGB').save(still)
    return path, still


def _ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


ANIM_SIZES = {'16:9': (960, 540), '1:1': (720, 720), '9:16': (540, 960)}
EFFECTS = ('上浮', '打字机', '逐字', '擦除', '弹入')


def _back(t: float) -> float:
    """Ease out with a small overshoot, for things that pop in."""
    t = min(1.0, max(0.0, t))
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def anim_text(a, out):
    """Words that arrive: rising lines, a typewriter, letters one by one, a colour bar that wipes them in, or lines that pop.
    A GIF for chats and pages, an MP4 for video."""
    import shutil
    import subprocess
    import tempfile

    import draw
    from kit import ffmpeg

    text = str(need(a, 'text', '文字')).strip()
    effect = str(a.get('effect') or '上浮')
    if effect not in EFFECTS:
        raise Stop(f'效果有：{"、".join(EFFECTS)}')
    look = str(a.get('look') or '深色')
    ratio = str(a.get('size') or '16:9')
    if ratio not in ANIM_SIZES:
        raise Stop('尺寸有：16:9、1:1、9:16')
    cols = _colours(a, '日落')
    deep, mid, light = cols
    bg, ink, accent = (deep, '#ffffff', mid) if look == '深色' else ('#fbfaf8', deep, mid)
    seconds = within(a, 'seconds', 4, 1, 12, '秒数')
    fps = 25
    W, H = ANIM_SIZES[ratio]
    margin = W * .1
    raw = [x.strip() for x in text.split('\n') if x.strip()] or [text]
    size = min(W, H) * .19
    while size > 22:
        lines = [part for x in raw for part in draw.wrap(x, size, W - 2 * margin, True)]
        if len(lines) <= 5 and len(lines) * size * 1.3 < H - 2 * margin:
            break
        size -= 2
    gap = size * 1.3
    block = gap * (len(lines) - 1)
    center = effect == '弹入' or ratio != '16:9'
    count = int(seconds * fps)
    span = .7  # the words have all arrived by this share of the time; the rest holds still
    chars = [len(x) for x in lines]
    total = sum(chars)
    frames = []
    for f in range(count):
        t = f / max(1, count - 1) / span
        s = draw.Svg(W, H, bg)
        y0 = H / 2 - block / 2
        done_chars = 0
        for i, line in enumerate(lines):
            y = y0 + i * gap
            lw = draw.width(line, size, True)
            x = (W - lw) / 2 if center else margin
            anchor_x = W / 2 if center else margin
            anchor = 'middle' if center else 'start'
            enter = 1 / (len(lines) + 1.5)
            k = _ease((t - i * enter * .7) / enter)
            if effect == '上浮':
                if k > 0:
                    s.text(anchor_x, y + (1 - k) * size * .5, line, size, ink, anchor=anchor, bold=True, middle=True, opacity=k)
            elif effect == '打字机':
                shown = int(total * min(1.0, t)) - done_chars
                part = line[:max(0, shown)]
                if part:
                    s.text(x, y, part, size, ink, bold=True, middle=True)
                if 0 <= shown < len(line) or (i == len(lines) - 1 and shown >= len(line)):
                    cx = x + draw.width(part, size, True) + size * .08
                    if (f // 8) % 2 == 0 or shown < len(line):
                        s.rect(cx, y - size * .55, size * .07, size * 1.1, accent)
            elif effect == '逐字':
                cx = x
                for j, ch in enumerate(line):
                    g = (done_chars + j) / max(1, total)
                    kk = _ease((t - g * .75) / .25)
                    if kk > 0:
                        s.text(cx, y + (1 - kk) * size * .35, ch, size, ink, bold=True, middle=True, opacity=kk)
                    cx += draw.width(ch, size, True)
            elif effect == '擦除':
                p1 = _ease((t - i * enter * .7) / (enter * .5))
                p2 = _ease((t - i * enter * .7 - enter * .5) / (enter * .5))
                if p1 >= 1:
                    s.text(x, y, line, size, ink, bold=True, middle=True)
                left = x + lw * p2
                right = x + lw * p1
                if right > left:
                    s.rect(left - size * .1, y - size * .62, right - left + size * .2, size * 1.24, accent)
            else:  # 弹入
                kk = _back((t - i * enter * .7) / enter)
                if t - i * enter * .7 > 0:
                    sc = .6 + .4 * kk
                    s.add(f'<g transform="translate({W / 2:.1f} {y:.1f}) scale({sc:.3f}) translate({-W / 2:.1f} {-y:.1f})">')
                    s.text(W / 2, y, line, size, ink, anchor='middle', bold=True, middle=True, opacity=min(1.0, max(0.0, k * 1.5)))
                    s.add('</g>')
            done_chars += len(line)
        r = _ease((t - .2) / .6)
        rule_w = min(W, H) * .18 * r
        rx = (W - rule_w) / 2 if center else margin
        s.rect(rx, y0 + block + size * .95, rule_w, max(3, size * .07), accent, r=2)
        frames.append(draw.image(s, 1).convert('RGB'))
    path, still = _gif_out(frames, out, 'anim.gif', hold_ms=1500, ms=int(1000 / fps))
    files = [path, still]
    ff = ffmpeg()
    if ff and a.get('mp4', True):
        tmp = Path(tempfile.mkdtemp(prefix='anim-', dir=out))
        for i, im in enumerate(frames + [frames[-1]] * int(fps * 1.5)):
            im.save(tmp / f'{i:05d}.png')
        mp4 = out / 'anim.mp4'
        res = subprocess.run([ff, '-y', '-loglevel', 'error', '-framerate', str(fps), '-i', str(tmp / '%05d.png'), '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', str(mp4)],
                             capture_output=True, creationflags=0x08000000 if os.name == 'nt' else 0, timeout=600)
        shutil.rmtree(tmp, ignore_errors=True)
        if res.returncode == 0 and mp4.is_file():
            files.insert(1, mp4)
    return done(f'{effect}，{len(frames)} 帧，{seconds:g} 秒，{W}×{H}', 'GIF 放进聊天和网页，MP4 放进视频剪辑', files=files, pictures=[still])



def anim_chart(a, out):
    """Bars that grow, or, with several numbers a row (名字|2019|2020|2021), a race through the periods with the order changing."""
    import draw
    from draw import INK, INK2, INK3, Svg, fit, num, width

    rows, heads = [], []
    for line in str(need(a, 'data', '数据')).splitlines():
        parts = [x.strip() for x in re.split(r'[|,，\t]', line) if x.strip() != '']
        if len(parts) < 2:
            continue
        try:
            rows.append((parts[0], [float(x.replace(',', '')) for x in parts[1:]]))
        except ValueError:
            if not rows and not heads:
                heads = parts[1:]  # a first line of words: the names of the periods
            else:
                raise Stop(f'这一行的数字不对：{line}') from None
    if len(rows) > 1 and not heads:  # a first line of years (地区|2024|2025|2026) names the periods, it is not a row of data
        first = rows[0][1]
        if len(first) > 1 and all(v == int(v) and 1800 <= v <= 2200 for v in first) and all(b_ - a_ == 1 for a_, b_ in zip(first, first[1:])):
            heads = [f'{int(v)}' for v in first]
            rows = rows[1:]
    if not rows:
        raise Stop('数据一行一个：名字|数字（几期就写几个数：名字|2019|2020）')
    whole = all(v == int(v) for _, vs in rows for v in vs)
    periods = max(len(v) for _, v in rows)
    rows = [(n, v + [v[-1]] * (periods - len(v))) for n, v in rows]
    heads = (heads + [str(i + 1) for i in range(periods)])[:periods]
    colour = {n: draw.SERIES[i] if i < 8 else '#8a94a3' for i, (n, _) in enumerate(rows)}  # a colour follows its name, never its rank
    shown = min(len(rows), 10)
    w, h = 960, 120 + 46 * shown + 50
    top_v = max(max(v) for _, v in rows) or 1
    per = 30 if periods > 1 else 36
    frames = []
    name_w = min(200, max(width(n, 14) for n, _ in rows) + 24)
    x0, x1 = 32 + name_w, w - 110
    title = str(a.get('title') or '')
    for f in range((periods - 1) * per + 1 if periods > 1 else per + 1):
        if periods > 1:
            p, k = divmod(f, per)
            k = _ease(k / per) if p < periods - 1 else 0.0
            vals = {n: v[min(p, periods - 1)] + (v[min(p + 1, periods - 1)] - v[min(p, periods - 1)]) * k for n, v in rows}
            label = heads[min(p + (1 if k > .5 else 0), periods - 1)]
        else:
            k = _ease(f / per)
            vals = {n: v[0] * k for n, v in rows}
            label = ''
        order = sorted(vals, key=lambda n: -vals[n])
        scale_top = max(vals.values()) if periods > 1 else top_v
        scale_top = max(scale_top, top_v * .05) or 1
        ticks = draw.nice_ticks(0, scale_top, 4)
        s = Svg(w, h)
        s.text(32, 46, title, 20, INK, bold=True)
        if label:
            s.text(w - 32, h - 40, label, 64, '#e6e9ee', anchor='end', bold=True)
        fx = lambda v: x0 + v / ticks[-1] * (x1 - x0)  # noqa: E731
        for tk in ticks:
            s.line(fx(tk), 96, fx(tk), h - 52, draw.GRID if tk else draw.AXIS, 1)
            s.text(fx(tk), 86, num(tk), 11.5, INK3, anchor='middle')
        for rank, n in enumerate(order[:shown]):
            y = 112 + rank * 46
            v = vals[n]
            s.text(x0 - 12, y + 15, fit(n, 14, name_w - 16), 14, INK, anchor='end', middle=True)
            s.rect(x0, y, max(2, fx(v) - x0), 30, colour[n], r=4)
            s.text(fx(v) + 8, y + 15, f'{v:,.0f}' if abs(v) >= 100 or whole else f'{v:,.1f}', 13, INK2, middle=True)
        frames.append(draw.image(s, 1))
    path, still = _gif_out(frames, out, 'chart.gif', hold_ms=1800, ms=40)
    said = f'{len(rows)} 项，{periods} 期，排名会动' if periods > 1 else f'{len(rows)} 项，条从零长到数值'
    return done(said, files=[path, still], pictures=[still])


# --- diagrams ---------------------------------------------------------------------------------------------------------

def flow(a, out):
    """A -> B lines laid out in layers like a drawn flowchart: loops go back along the side, decisions are diamonds, edges may carry words."""
    import draw
    import graph

    made = graph.flowchart(str(need(a, 'text', '内容')), 'LR' if str(a.get('direction') or '') in ('LR', '从左到右') else 'TB')
    if made is None:
        raise Stop('每行写：开始 -> 下一步 -> 结束')
    svg, nodes, edges, loops = made
    path, png = out / 'flow.svg', out / 'flow.png'
    draw.render(svg, png, 2, svg_path=path)
    more = [f'{loops} 条回头的线画成虚线'] if loops else []
    pdf_path = draw.pdf(svg, out / 'flow.pdf', min(400, max(120, svg.w * .2)))
    return done(f'{nodes} 个步骤，{edges} 条连线', *more, files=[pdf_path, path, png], pictures=[png])


def mind(a, out):
    """An indented outline as a mind map: branches shared left and right, each with its own colour, nothing overlapping."""
    import draw
    import graph

    tree = graph.parse_outline(str(need(a, 'text', '内容')))
    if tree is None:
        raise Stop('第一行写中心，下面用缩进写分支')
    if not tree['k']:
        raise Stop('中心下面还没有分支：用两个空格缩进写')
    svg = graph.mindmap(tree)
    path, png = out / 'mind.svg', out / 'mind.png'
    draw.render(svg, png, 2, svg_path=path)
    count = sum(1 for _ in _walk(tree)) - 1
    pdf_path = draw.pdf(svg, out / 'mind.pdf', min(400, max(120, svg.w * .2)))
    return done(f'思维导图做好了：{len(tree["k"])} 个分支，{count} 个节点', files=[pdf_path, path, png], pictures=[png])


def _walk(n):
    yield n
    for k in n['k']:
        yield from _walk(k)


# --- icons, sprites, textures, colours ------------------------------------------------------------------------------------

ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)  # what Windows asks an .ico for, at 100% to 200% scaling
PNG_SIZES = {16: 'favicon', 32: 'favicon', 48: 'Windows', 64: '', 128: 'macOS', 180: 'apple-touch-icon', 192: 'Android', 256: 'Windows',
             512: 'Android / PWA', 1024: 'App Store / macOS'}


def _write_ico(path, images: dict) -> None:
    """An .ico with one PNG-compressed image per size (Windows Vista and later read these at every size)."""
    import io
    import struct

    blobs = []
    for size in sorted(images):
        buf = io.BytesIO()
        images[size].save(buf, 'PNG', optimize=True)
        blobs.append((size, buf.getvalue()))
    head = struct.pack('<HHH', 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries, data = b'', b''
    for size, blob in blobs:
        s = 0 if size >= 256 else size  # 0 means 256 in an icon directory
        entries += struct.pack('<BBBBHHII', s, s, 0, 0, 1, 32, len(blob), offset + len(data))
        data += blob
    path.write_bytes(head + entries + data)


def _icon_master(src, fit: str, pad: float, shape: str, bg: str, size: int = 1024):
    """The picture placed on a square: cut to fill it, or whole inside it with room around; then the outline of the icon."""
    from PIL import ImageChops, ImageDraw

    master = Image.new('RGBA', (size, size), (0, 0, 0, 0) if bg == 'transparent' else hex_rgb(bg) + (255,))
    inner = size * (1 - 2 * pad)
    if fit == '裁切':
        side = min(src.size)
        left, top = (src.width - side) // 2, (src.height - side) // 2
        piece = src.crop((left, top, left + side, top + side)).resize((round(inner), round(inner)), Image.LANCZOS)
    else:
        k = inner / max(src.size)
        piece = src.resize((max(1, round(src.width * k)), max(1, round(src.height * k))), Image.LANCZOS)
    master.alpha_composite(piece, ((size - piece.width) // 2, (size - piece.height) // 2))
    if shape != '方':
        mask = Image.new('L', (size * 4, size * 4), 0)  # drawn 4 x larger and shrunk: a smooth edge
        d = ImageDraw.Draw(mask)
        if shape == '圆形':
            d.ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
        else:  # 圆角: about the corner of an iOS or macOS icon
            d.rounded_rectangle((0, 0, size * 4 - 1, size * 4 - 1), radius=int(size * 4 * .225), fill=255)
        mask = mask.resize((size, size), Image.LANCZOS)
        master.putalpha(ImageChops.multiply(master.getchannel('A'), mask))
    return master


def _icon_at(master, size: int):
    """One size: shrunk in steps (a 1024 picture straight to 16 loses its lines), the smallest sharpened a little."""
    from PIL import ImageFilter

    im = master
    while im.width > size * 2:
        im = im.resize((max(size, im.width // 2),) * 2, Image.LANCZOS)
    im = im.resize((size, size), Image.LANCZOS)
    if size <= 48:
        r, g, b, alpha = im.split()
        rgb = Image.merge('RGB', (r, g, b)).filter(ImageFilter.UnsharpMask(radius=.8, percent=60, threshold=1))
        im = Image.merge('RGBA', (*rgb.split(), alpha))
    return im


def icon_set(a, out):
    """One picture to every icon an app, a Windows program and a web page need: a real multi-size .ico, a favicon and PNGs."""
    import draw
    from draw import INK, INK2, Svg, tr

    src = Image.open(str(path_of(a, 'image'))).convert('RGBA')
    fit = str(a.get('fit') or '完整放入')
    if fit not in ('完整放入', '裁切'):
        raise Stop('放法只有 完整放入、裁切')
    pad = max(0.0, min(30.0, number(a, 'padding', 8))) / 100
    shape = str(a.get('shape') or '圆角')
    if shape not in ('方', '圆角', '圆形'):
        raise Stop('形状只有 方、圆角、圆形')
    bg = str(a.get('background') or '透明').strip()
    bg = 'transparent' if bg in ('透明', 'transparent', 'none', '') else ('#' + bg.lstrip('#'))
    if bg != 'transparent' and not re.fullmatch(r'#[0-9a-fA-F]{6}', bg):
        raise Stop('背景写 透明，或 #ffffff 这样的颜色')
    master = _icon_master(src, fit, pad, shape, bg)
    folder = out / 'icons'
    folder.mkdir(exist_ok=True)
    made = {s: _icon_at(master, s) for s in sorted(set(ICO_SIZES) | set(PNG_SIZES))}
    files = []
    for s in sorted(PNG_SIZES):
        name = 'apple-touch-icon.png' if s == 180 else f'icon-{s}.png'
        made[s].save(folder / name, optimize=True)
        files.append(folder / name)
    ico, fav = out / 'app.ico', out / 'favicon.ico'
    _write_ico(ico, {s: made[s] for s in ICO_SIZES})
    _write_ico(fav, {s: made[s] for s in (16, 32, 48)})
    (out / 'icons.html').write_text('\n'.join([
        '<link rel="icon" href="favicon.ico" sizes="16x16 32x32 48x48">',
        '<link rel="icon" type="image/png" sizes="192x192" href="icons/icon-192.png">',
        '<link rel="apple-touch-icon" href="icons/apple-touch-icon.png">', '']), encoding='utf-8')
    # the preview: every size at its real pixels on light and on dark, the smallest also enlarged to see their edges
    sizes = (16, 24, 32, 48, 64, 128, 256)
    W, H = 1240, 900
    s = Svg(W, H)
    s.text(32, 46, tr('图标全套'), 20, INK, bold=True)
    s.text(32, 72, f'{tr(fit)}  ·  {tr("留边")} {pad * 100:g}%  ·  {tr(shape)}  ·  {tr("背景")} {tr("透明") if bg == "transparent" else bg}', 12.5, INK2)
    s.rect(32, 96, W - 64, 330, '#f4f5f7', r=14)
    s.rect(32, 442, W - 64, 130, '#1f2329', r=14)
    s.rect(32, 588, W - 64, 280, '#f4f5f7', r=14)
    x = 60
    spots = []
    for size in sizes:
        spots.append((size, x))
        s.text(x + size / 2, 410, f'{size}', 11.5, INK2, anchor='middle')
        x += size + 36
    s.text(60, 620, tr('放大看小尺寸：16、32 像素各放大 6 倍'), 12.5, INK2)
    sheet = draw.image(s, 1)
    for size, x in spots:
        sheet.alpha_composite(made[size], (x, 386 - size))
        if size <= 64:
            sheet.alpha_composite(made[size], (x, 507 - size // 2))
    for k_, size in enumerate((16, 32)):
        big = made[size].resize((size * 6, size * 6), Image.NEAREST)
        sheet.alpha_composite(big, (60 + k_ * 160, 640 + (192 - big.height)))
    preview = out / 'icons_preview.png'
    sheet.convert('RGB').save(preview)
    return done(f'{len(PNG_SIZES)} 个 PNG，app.ico 里有 {len(ICO_SIZES)} 个尺寸（16 到 256），favicon.ico 有 16、32、48',
                'apple-touch-icon.png 给 iPhone，icon-192 和 icon-512 给安卓和网页应用，icons.html 是网页里要加的三行',
                files=[preview, ico, fav, *files, out / 'icons.html'], pictures=[preview])


def _creature(rnd, n: int = 16) -> list:
    """A symmetric body: cells drawn by chance inside a rounded silhouette, smoothed by a majority rule, only the biggest piece kept."""
    half = n // 2
    wide, tall = rnd.uniform(.55, .95), rnd.uniform(.6, .95)
    grid = [[0] * n for _ in range(n)]
    for y in range(1, n - 1):
        for x in range(1, half):
            dx = (half - x - .5) / (half * wide)
            dy = (y - n / 2 + .5) / (n / 2 * tall)
            inside = dx * dx + dy * dy
            if rnd.random() < (.92 if inside < .55 else .45 if inside < 1 else .06):
                grid[y][x] = grid[y][n - 1 - x] = 1
    for _ in range(2):  # smoothing: a cell follows most of its neighbours
        nxt = [row[:] for row in grid]
        for y in range(1, n - 1):
            for x in range(1, n - 1):
                around = sum(grid[y + dy][x + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy)
                nxt[y][x] = 1 if around >= 5 else 0 if around <= 2 else grid[y][x]
        grid = nxt
    seen, best = set(), []
    for y in range(n):
        for x in range(n):
            if grid[y][x] and (x, y) not in seen:
                part, stack = [], [(x, y)]
                seen.add((x, y))
                while stack:
                    cx, cy = stack.pop()
                    part.append((cx, cy))
                    for ax, ay in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                        if 0 <= ax < n and 0 <= ay < n and grid[ay][ax] and (ax, ay) not in seen:
                            seen.add((ax, ay))
                            stack.append((ax, ay))
                if len(part) > len(best):
                    best = part
    keep = set(best)
    out = [[1 if (x, y) in keep else 0 for x in range(n)] for y in range(n)]
    ys = [y for x, y in keep]
    if ys:
        top, bottom = min(ys), max(ys)
        if rnd.random() < .45 and top >= 3:  # antennae or ears
            ax = rnd.choice((half - 3, half - 4, half - 2))
            for k in range(1, rnd.choice((2, 3)) if top >= 3 else 2):
                if out[top + 1][ax] or out[top][ax]:
                    out[top - k][ax] = out[top - k][n - 1 - ax] = 1
        if rnd.random() < .7 and bottom <= n - 3:  # feet
            fx = rnd.choice((half - 2, half - 3, half - 4))
            if out[bottom][fx]:
                out[bottom + 1][fx] = out[bottom + 1][n - 1 - fx] = 1
    return out


def _sprite(rnd, hue: float, n: int = 16):
    """One creature as an n x n RGBA image: an outline, light from the top left, a shadow below, two eyes."""
    for _ in range(20):
        g = _creature(rnd, n)
        if sum(map(sum, g)) >= n * n * .22:
            break
    ramp = [_oklch_hex(L, c, hue) for L, c in ((.30, .06), (.50, .12), (.66, .14), (.80, .11))]  # outline, shadow, body, light
    rgb = [hex_rgb(c) + (255,) for c in ramp]
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    px = im.load()
    filled = lambda x, y: 0 <= x < n and 0 <= y < n and g[y][x]  # noqa: E731
    for y in range(n):
        for x in range(n):
            if filled(x, y):
                if not filled(x, y - 1) or not filled(x - 1, y) and x < n // 2:
                    px[x, y] = rgb[3]
                elif not filled(x, y + 1) or not filled(x, y + 2):
                    px[x, y] = rgb[1]
                else:
                    px[x, y] = rgb[2]
            elif any(filled(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                px[x, y] = rgb[0]
    # eyes: the highest row with room for two, a pupil looking slightly down
    for y in range(3, n // 2 + 2):
        ex = n // 2 - 3
        if all(filled(x, yy) for x in (ex, ex + 1, n - 1 - ex, n - 2 - ex) for yy in (y - 1, y, y + 1)):
            for x in (ex, n - 2 - ex):
                px[x, y], px[x + 1, y] = (255, 255, 255, 255), (255, 255, 255, 255)
                px[x, y + 1], px[x + 1, y + 1] = (255, 255, 255, 255), hex_rgb('#1d1f24') + (255,)
            break
    return im


def _frames(im) -> list:
    """Eight frames of one creature: 0-1 standing (it breathes), 2-5 walking (the feet take turns, the body bobs), 6 hurt (white), 7 fallen."""
    n = im.width
    box = im.getbbox() or (0, 0, n, n)
    feet = max(1, round((box[3] - box[1]) * .22))
    top, legs = im.crop((0, 0, n, box[3] - feet)), im.crop((0, box[3] - feet, n, box[3]))
    half = (box[0] + box[2]) // 2

    def put(body=0, left=0, right=0, lean=0):
        f = Image.new('RGBA', (n, n), (0, 0, 0, 0))
        f.alpha_composite(legs.crop((0, 0, half, feet)), (0, max(0, box[3] - feet + left)))
        f.alpha_composite(legs.crop((half, 0, n, feet)), (half, max(0, box[3] - feet + right)))
        if body < 0:  # the body rises: its last row is drawn again where it was, so that no gap opens over the legs
            f.alpha_composite(top.crop((0, top.height - 1, n, top.height)), (0, top.height - 1))
        f.paste(top, (lean, body), top)
        return f

    hurt = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    hurt.paste(Image.new('RGBA', (n, n), (255, 255, 255, 255)), (0, 0), im.getchannel('A'))
    lying = im.rotate(90)
    low = lying.getbbox() or (0, 0, n, n)
    down = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    down.paste(lying, (0, box[3] - low[3]), lying)
    return [im.copy(), put(body=1), put(body=0, left=-1), put(body=-1 if box[1] else 0), put(body=0, right=-1), put(body=-1 if box[1] else 0), hurt, down]


MOVES = {'idle': [0, 1], 'walk': [2, 3, 4, 5], 'hurt': [6], 'dead': [7]}


def sprites(a, out):
    """Small symmetric creatures from a seed: each one 16 x 16 with an outline and shading, the same seed gives the same batch."""
    import draw
    from draw import INK, INK2, Svg, tr

    seed = str(a.get('seed') or 'seed')
    rnd = random.Random(seed)
    count = max(1, min(64, int(number(a, 'count', 16))))
    n = 16
    hues = [25, 50, 145, 175, 210, 240, 280, 320, 350]
    made = [_sprite(rnd, rnd.choice(hues) + rnd.uniform(-8, 8), n) for _ in range(count)]
    folder = out / 'sprites'
    folder.mkdir(exist_ok=True)
    files = []
    for i, im in enumerate(made, 1):
        p = folder / f'sprite_{i:02d}.png'
        im.save(p)
        files.append(p)
    cols = min(8, count)
    rows = (count + cols - 1) // cols
    sheet = Image.new('RGBA', (cols * n, rows * n), (0, 0, 0, 0))  # the game sheet: 16 px a cell, no gaps
    for i, im in enumerate(made):
        sheet.paste(im, ((i % cols) * n, (i // cols) * n))
    sheet_path = out / 'sprites.png'
    sheet.save(sheet_path)
    frames = [_frames(im) for im in made]  # one row a creature, eight frames across
    moves = Image.new('RGBA', (8 * n, count * n), (0, 0, 0, 0))
    for i, row in enumerate(frames):
        for k, f in enumerate(row):
            moves.paste(f, (k * n, i * n))
    moves_path, plan_path = out / 'sprites_anim.png', out / 'sprites_anim.json'
    moves.save(moves_path)
    plan_path.write_text(json.dumps({'image': moves_path.name, 'frame': [n, n], 'columns': 8, 'rows': count, 'animations': {k: {'frames': v, 'fps': 3 if k == 'idle' else 8, 'loop': k in ('idle', 'walk')} for k, v in MOVES.items()}}, indent=1), encoding='utf-8')
    show = []
    for step in range(12):  # twelve steps of the first eight, walking
        g = Image.new('RGB', (min(8, count) * n * 5 + 20, n * 5 + 20), '#f4f5f7')
        for i, row in enumerate(frames[:8]):
            f = row[MOVES['walk'][step % 4]].resize((n * 5, n * 5), Image.NEAREST)
            g.paste(f, (10 + i * n * 5, 10), f)
        show.append(g)
    walk_path = out / 'walk.gif'
    show[0].save(walk_path, save_all=True, append_images=show[1:], duration=125, loop=0)
    # a preview on white: each at 6x, nearest neighbour, on a soft tile with its number
    zoom, pad = 6, 18
    tile = n * zoom + pad * 2
    W, H = 40 + cols * (tile + 14), 110 + rows * (tile + 34)
    s = Svg(W, H)
    s.text(32, 46, tr('像素精灵'), 20, INK, bold=True)
    s.text(32, 72, f'{count} × {n}×{n} px  ·  ' + tr('种子') + f' “{seed}”', 12.5, INK2)
    for i in range(count):
        x, y = 32 + (i % cols) * (tile + 14), 96 + (i // cols) * (tile + 34)
        s.rect(x, y, tile, tile, '#f4f5f7', r=12)
        s.text(x + tile / 2, y + tile + 20, f'#{i + 1}', 11.5, INK2, anchor='middle')
    preview = draw.image(s, 1)
    for i, im in enumerate(made):
        x, y = 32 + (i % cols) * (tile + 14) + pad, 96 + (i // cols) * (tile + 34) + pad
        big = im.resize((n * zoom, n * zoom), Image.NEAREST)
        preview.alpha_composite(big, (x, y))
    view = out / 'preview.png'
    preview.convert('RGB').save(view)
    return done(f'{count} 个小精灵，每个 {n}×{n} 像素', '单个的在 sprites 文件夹；sprites.png 是不留缝的整张，游戏里按 16 像素一格切', 'sprites_anim.png 是动作：每只一行八格，站立 2、走路 4、受伤 1、倒下 1，哪几格是哪个动作写在 json 里',
                files=[view, sheet_path, moves_path, plan_path, walk_path, *files[:40]], pictures=[view, walk_path])


def texture(a, out):
    """A seamless material: colour, height and normal maps at their own resolution, and a lit 2 x 2 tiling to check the seams."""
    import draw
    import material
    from draw import INK, INK2, Svg, tr

    kind = a.get('kind') or '石头'
    if kind not in material.KINDS:
        raise Stop(f'材质有：{"、".join(material.KINDS)}')
    size = int(number(a, 'size', 512))
    if size not in (256, 512, 1024):
        raise Stop('尺寸可以是 256、512、1024')
    seed = str(a.get('seed') or '1')
    colour, height, strength = material.KINDS[kind](size, seed)
    col = material.to_image(colour)
    hgt = material.height_image(height)
    nrm = material.normal_image(height, strength * size / 512)
    paths = [out / f'{kind}.png', out / f'{kind}_height.png', out / f'{kind}_normal.png']
    col.save(paths[0])
    hgt.save(paths[1])
    nrm.save(paths[2])
    base, swing = {'石头': (.82, .25), '砖墙': (.88, .2), '木头': (.55, .5), '草地': (.9, .15), '沙子': (.94, .08), '水面': (.06, .06), '云': (1, 0)}.get(kind, (.8, .2))
    paths += [out / f'{kind}_roughness.png', out / f'{kind}_normal_dx.png']
    hgt.convert('L').point(lambda v: max(0, min(255, round(255 * (base + (.5 - v / 255) * swing))))).save(paths[3])  # the low parts hold dust and are rougher
    r_, g_, b_ = nrm.split()
    Image.merge('RGB', (r_, g_.point(lambda v: 255 - v), b_)).save(paths[4])
    # the preview: lit, tiled 2 x 2 so that any seam would show, and the three maps beside it
    view = material.lit(col, nrm)
    T = 400
    W, H = 32 + 2 * T + 40 + 260 + 32, 110 + 2 * T + 32
    s = Svg(W, H)
    s.text(32, 46, tr(kind), 20, INK, bold=True)
    s.text(32, 72, f'{size}×{size} px  ·  ' + tr('无缝，2×2 平铺打光预览') + f'  ·  {tr("种子")} {seed}', 12.5, INK2)
    tx = 32 + 2 * T + 40
    for k_, label in enumerate((tr('颜色'), tr('高度'), tr('法线（OpenGL）'))):
        s.text(tx, 110 + k_ * 280 + 4, label, 12.5, INK2)
    sheet = draw.image(s, 1).convert('RGB')
    tile = view.resize((T, T), Image.LANCZOS)
    for i in range(2):
        for j in range(2):
            sheet.paste(tile, (32 + i * T, 110 + j * T))
    for k_, im in enumerate((col, hgt.convert('RGB'), nrm)):
        sheet.paste(im.resize((240, 240), Image.LANCZOS), (tx, 110 + k_ * 280 + 16))
    preview = out / f'{kind}_预览.png'
    sheet.save(preview)
    return done(f'{tr(kind)}：{size}×{size}，颜色、高度、法线、粗糙度都能无缝平铺',
                '法线图有两张：normal 是 OpenGL 约定，Code3D、Blender、Unity 用；normal_dx 给 Unreal 和 DirectX', '图案是算出来的，没有用任何别人的照片，可以商用',
                files=[*paths, preview], pictures=[preview])


def _lum(c):
    def f(v):
        v /= 255
        return v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4
    r, g, b = hex_rgb(c)
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)


def _to_oklch(hexc: str) -> tuple:
    def lin(v):
        v /= 255
        return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in hex_rgb(hexc))
    l_ = (.4122214708 * r + .5363325363 * g + .0514459929 * b) ** (1 / 3)
    m_ = (.2119034982 * r + .6806995451 * g + .1073969566 * b) ** (1 / 3)
    s_ = (.0883024619 * r + .2817188376 * g + .6299787005 * b) ** (1 / 3)
    L = .2104542553 * l_ + .7936177850 * m_ - .0040720468 * s_
    A = 1.9779984951 * l_ - 2.4285922050 * m_ + .4505937099 * s_
    B = .0259040371 * l_ + .7827717662 * m_ - .8086757660 * s_
    return L, math.hypot(A, B), math.degrees(math.atan2(B, A)) % 360


def _from_oklch(L: float, C: float, H: float):
    """sRGB for a colour in OKLCH, or None when it is outside what a screen can show."""
    A, B = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
    l_ = (L + .3963377774 * A + .2158037573 * B) ** 3
    m_ = (L - .1055613458 * A - .0638541728 * B) ** 3
    s_ = (L - .0894841775 * A - 1.2914855480 * B) ** 3
    rgb = (4.0767416621 * l_ - 3.3077115913 * m_ + .2309699292 * s_, -1.2684380046 * l_ + 2.6097574011 * m_ - .3413193965 * s_,
           -.0041960863 * l_ - .7034186147 * m_ + 1.7076147010 * s_)
    if any(v < -1e-4 or v > 1 + 1e-4 for v in rgb):
        return None
    def enc(v):
        v = min(1.0, max(0.0, v))
        return 12.92 * v if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055
    return '#%02x%02x%02x' % tuple(round(enc(v) * 255) for v in rgb)


def _oklch_hex(L, C, H) -> str:
    """The colour, its chroma lowered until a screen can show it (the hue and lightness stay)."""
    while C > 0:
        got = _from_oklch(L, C, H)
        if got:
            return got
        C -= .004
    return _from_oklch(L, 0, H)


STEPS = (50, 100, 200, 300, 400, 500, 600, 700, 800, 900)
LIGHT = (.975, .94, .885, .805, .715, .625, .545, .465, .385, .29)  # perceptual lightness of each step, like Tailwind and Radix


def _scale(hue: float, chroma: float) -> list:
    out = []
    for L in LIGHT:
        bell = 1 - ((L - .6) / .42) ** 2  # strongest in the middle, softer at the light and dark ends
        out.append(_oklch_hex(L, max(0.0, chroma * (.25 + .75 * max(0.0, bell))), hue))
    return out


def _ratio(a: str, b: str) -> float:
    l1, l2 = sorted((_lum(a), _lum(b)), reverse=True)
    return (l1 + .05) / (l2 + .05)


def _ase(path, colours: list):
    """Adobe Swatch Exchange: the palette as swatches a designer's program opens."""
    import struct

    body = b''
    for name, c in colours:
        word = name.encode('utf-16-be') + b'\0\0'
        entry = struct.pack('>H', len(word) // 2) + word + b'RGB ' + struct.pack('>3f', *(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))) + struct.pack('>H', 0)
        body += struct.pack('>HI', 1, len(entry)) + entry
    path.write_bytes(b'ASEF' + struct.pack('>HHI', 1, 0, len(colours)) + body)
    return path


def palette(a, out):
    """A base colour grown into what a design system needs: ten steps of it, steps for its companions by the chosen rule and a
    neutral grey with a hint of its hue, each step marked with the text colour that reads on it. Also as CSS variables and JSON."""
    import draw
    from draw import INK, INK2, INK3, Svg, tr

    base = colour(need(a, 'base', '主色'), '主色')
    L, C, H = _to_oklch(base)
    rule = a.get('rule') or '相邻'
    turns = {'相邻': (('辅色', 30), ('点缀', -30)), '互补': (('互补色', 180),), '三色': (('第二色', 120), ('第三色', 240))}.get(rule)
    if turns is None:
        raise Stop('配色方式有：相邻、互补、三色')
    C = max(C, .04)
    families = [('主色', _scale(H, C))] + [(name, _scale((H + d) % 360, C)) for name, d in turns] + [('中性灰', _scale(H, .012))]
    # where the base sits: the step nearest in lightness
    at = min(range(len(LIGHT)), key=lambda i: abs(LIGHT[i] - L))
    families[0][1][at] = base  # the colour the person gave stays exactly itself, in the step it belongs to
    W = 1430
    row = 132
    s = Svg(W, 150 + row * len(families) + 30)
    s.text(40, 50, tr('配色'), 20, INK, bold=True)
    s.text(40, 76, f'{tr("主色")} {base}  ·  {tr(rule)}  ·  ' + tr('每格写着放什么颜色的字读得清，和对比度'), 12.5, INK2)
    x0, cw, gap = 150, 118, 6
    for i, step in enumerate(STEPS):
        s.text(x0 + i * (cw + gap) + cw / 2, 126, str(step), 12, INK3, anchor='middle')
    for r, (name, cols) in enumerate(families):
        y = 140 + r * row
        s.text(40, y + 40, tr(name), 14, INK, bold=True)
        for i, c in enumerate(cols):
            x = x0 + i * (cw + gap)
            s.rect(x, y, cw, 76, c, r=10)
            on_white, on_black = _ratio(c, '#ffffff'), _ratio(c, '#111111')
            ink, ratio = ('#ffffff', on_white) if on_white >= on_black else ('#111111', on_black)
            s.text(x + 12, y + 30, 'Aa', 17, ink, bold=True)
            s.text(x + cw - 10, y + 30, f'{ratio:.1f}', 11.5, ink, anchor='end', opacity=.85)
            s.text(x + 12, y + 60, 'AA' if ratio >= 4.5 else tr('大字') if ratio >= 3 else '—', 11, ink, opacity=.8)
            s.text(x + 2, y + 96, c, 11.5, INK2)
            if r == 0 and i == at:
                s.circle(x + cw - 12, y + 60, 4, ink)
    path = out / 'palette.png'
    draw.render(s, path, 1.5)
    css = [':root {']
    tokens = {}
    for name, cols in families:
        key = {'主色': 'primary', '辅色': 'secondary', '点缀': 'accent', '互补色': 'complement', '第二色': 'second', '第三色': 'third', '中性灰': 'neutral'}[name]
        tokens[key] = dict(zip(map(str, STEPS), cols))
        css += [f'  --{key}-{step}: {c};' for step, c in zip(STEPS, cols)]
    css.append('}')
    css_path, json_path = out / 'palette.css', out / 'palette.json'
    css_path.write_text('\n'.join(css) + '\n', encoding='utf-8')
    json_path.write_text(json.dumps(tokens, indent=1), encoding='utf-8')
    ase_path = _ase(out / 'palette.ase', [(f'{key}-{step}', c) for key, steps in tokens.items() for step, c in steps.items()])
    main = families[0][1]
    button = next((c for c in main[at:] if _ratio(c, '#ffffff') >= 4.5), main[-1])
    return done(f'{len(families)} 组颜色，每组 10 档；主色放在 {STEPS[at]} 档',
                f'按钮用 {button}（白字对比度 {_ratio(button, "#ffffff"):.1f}），浅底用 {main[0]}，正文用 {families[-1][1][8]}',
                'palette.ase 能直接导进 Illustrator、Photoshop 和 Affinity', files=[path, css_path, json_path, ase_path], pictures=[path])


def _with_l(hexc: str, L: float) -> str:
    _, C, Hh = _to_oklch(hexc)
    return _oklch_hex(L, C, Hh)


def contrast(a, out):
    """Text colour against background, by WCAG 2: the ratio, what it passes, and when it fails the nearest text colour (same hue,
    only lighter or darker) that passes AA and AAA, shown side by side at body and heading sizes."""
    import draw
    from draw import INK2, Svg

    fg, bg = colour(need(a, 'text', '文字色'), '文字色'), colour(need(a, 'background', '背景色'), '背景色')
    ratio = _ratio(fg, bg)
    verdict = '正文可用（AA）' if ratio >= 4.5 else '只适合大字（18pt 以上或 14pt 粗体）' if ratio >= 3 else '太淡了，看不清'
    L0 = _to_oklch(fg)[0]
    darker = _lum(bg) > .18  # on a light background text goes darker, on a dark one lighter

    def nearest(want):
        steps = [L0 + (-1 if darker else 1) * i / 400 for i in range(401)]
        for L in steps:
            if 0 <= L <= 1:
                c = _with_l(fg, L)
                if _ratio(c, bg) >= want:
                    return c
        return '#000000' if darker else '#ffffff'

    aa, aaa = (fg if ratio >= 4.5 else nearest(4.5)), (fg if ratio >= 7 else nearest(7))
    table = [['等级', '要求', '结果'], ['正文 AA', '4.5', '过' if ratio >= 4.5 else '不过'], ['大字 AA', '3', '过' if ratio >= 3 else '不过'],
             ['正文 AAA', '7', '过' if ratio >= 7 else '不过'], ['图标和边框', '3', '过' if ratio >= 3 else '不过']]
    show = [(fg, f'{fg}  ·  {ratio:.2f}:1')]
    if aa != fg:
        show.append((aa, f'{aa}  ·  {_ratio(aa, bg):.2f}:1  ·  AA'))
    if aaa not in (fg, aa):
        show.append((aaa, f'{aaa}  ·  {_ratio(aaa, bg):.2f}:1  ·  AAA'))
    W = 380 * len(show) + 40
    s = Svg(W, 280)
    for i, (c, label) in enumerate(show):
        x = 20 + i * 380
        s.rect(x, 20, 360, 205, bg, '#e3e6ea', 1, r=12)
        s.text(x + 24, 80, draw.tr('标题文字'), 28, c, bold=True)
        s.text(x + 24, 130, draw.tr('这是一段正文，看看读起来费不费力。'), 16, c)
        s.text(x + 24, 160, 'The quick brown fox jumps over the lazy dog.', 14, c)
        s.text(x + 24, 190, draw.tr('小字说明 12px'), 12, c)
        s.text(x + 4, 254, label, 13, INK2)
    path = out / 'contrast.png'
    draw.render(s, path, 2)
    lines = [f'对比度 {ratio:.2f} : 1，{verdict}']
    if aa != fg:
        lines.append(f'同色相里最接近、能过 AA 的文字色：{aa}（{_ratio(aa, bg):.2f}:1）')
    if aaa != fg:
        lines.append(f'能过 AAA 的：{aaa}（{_ratio(aaa, bg):.2f}:1）')
    return done(*lines, table=table, files=[path], pictures=[path])


CHOICE_PALETTE = tuple(PALETTES)
PAL_HINT = '日落 dusk purple/coral, 海洋 navy/teal, 森林 greens, 墨白 black and grey, 樱花 plum/pink, 金属 steel greys'
PLUGINS = [
    Plugin('logo', '标志设计', '创作', '从名字做出四个方向的标志，SVG 是真矢量', [
        Action('logo', '做标志', [Field('name', '名字', value='Lumen', hint='the brand name; Chinese or Latin, 1 to about 12 characters'),
                                 Field('shape', '形状', 'choice', '方', ('圆', '方', '六边', '盾'), hint='outline of the badge: 圆 circle, 方 rounded square, 六边 hexagon, 盾 shield'),
                                 Field('palette', '配色', 'choice', '日落', CHOICE_PALETTE, hint=PAL_HINT), Field('colours', '自定义颜色（可空，填了就不用配色）', hint='your own colours instead of a palette: one to three #rrggbb separated by commas, the brand colour first; from one colour a deep shade and a pale tint are made')], logo, sample={'name': '列国'},
               help='Four logo directions from a name at once: a wordmark, a badge with the name, a monogram badge and a geometric mark worked out from the name. Letters are outlines, so the SVGs look the same everywhere. Brand colours: pass colours="#2F6F5E,#8FBF9F" (one to three hex colours, brand colour first) and the palette is ignored; do not redraw the SVGs by hand to change colours. Use it for a first set of options, not a finished brand identity.',
               example={'name': '青禾咖啡', 'shape': '圆', 'colours': '#2F6F5E,#8FBF9F'},
               output='logos.png (all four side by side, also on dark and at 96-24 px), logo-wordmark/lockup/monogram/symbol as .svg and transparent .png'),
        Action('poster', '做海报', [Field('title', '标题', value='春日音乐会', hint='the headline; wrapped to 2-4 lines automatically'),
                                   Field('sub', '副标题', value='四月十二日', hint='one short line under the title, e.g. the date'),
                                   Field('details', '详细信息（每行一条，可空）', 'area', hint='up to 6 short lines in small type at the bottom: time, place, price, organiser'),
                                   Field('link', '二维码链接（可空）', hint='a link printed as a QR code in the bottom right'),
                                   Field('style', '版式', 'choice', '几何', ('几何', '留白', '大字'), hint='几何 geometric shapes, 留白 white space with circles, 大字 huge type on dark'),
                                   Field('size', '尺寸', 'choice', 'A4 竖版', tuple(POSTER_SIZES), hint='A4 portrait (2480x3508, 300 dpi), square 1620, phone 9:16 1080x1920, banner 16:9 1920x1080'),
                                   Field('palette', '配色', 'choice', '海洋', CHOICE_PALETTE, hint=PAL_HINT), Field('colours', '自定义颜色（可空，填了就不用配色）', hint='your own colours instead of a palette: one to three #rrggbb separated by commas, the brand colour first; from one colour a deep shade and a pale tint are made')], poster,
               sample={'title': '春日音乐会', 'sub': '四月十二日', 'details': '19:30 城市剧场\n免费入场', 'link': 'https://example.com'},
               help='An event or announcement poster with real typography in one of three layouts and four sizes, print-ready as SVG (letters as outlines). Brand colours: colours="#rrggbb,..." instead of a palette. Make two or three with different style/palette and let the person choose.',
               example={'title': '周末读书会', 'sub': '12 月 20 日 下午两点', 'details': '城西图书馆三楼\n报名请扫码', 'link': 'https://example.com/join', 'style': '留白', 'size': '手机竖屏 9:16'},
               output='poster.png and poster.svg')], use='Brand and print: four logo directions from a name, and event posters (A4, square, phone, banner) with an optional QR code'),
    Plugin('anim', '小动画', '创作', '文字动画和会动的图表，出 GIF', [
        Action('text', '文字动画', [Field('text', '文字（可换行）', 'area', '把想法\n做成真的', hint='one to five short lines; long lines wrap'),
                                   Field('effect', '效果', 'choice', '上浮', EFFECTS, hint='上浮 lines rise and fade in, 打字机 typewriter with a caret, 逐字 letters one by one, 擦除 a colour bar wipes each line in, 弹入 lines pop in centred'),
                                   Field('look', '底色', 'choice', '深色', ('深色', '浅色'), hint='深色 light words on the palette’s dark colour, 浅色 dark words on off-white'),
                                   Field('size', '尺寸', 'choice', '16:9', tuple(ANIM_SIZES), hint='16:9 960x540, 1:1 720x720, 9:16 540x960 (phone stories)'),
                                   Field('seconds', '秒数', 'number', 4, hint='1 to 12 seconds; the words finish arriving at 70% and then hold', unit='s', low=1, high=12),
                                   Field('palette', '配色', 'choice', '日落', CHOICE_PALETTE, hint=PAL_HINT), Field('colours', '自定义颜色（可空，填了就不用配色）', hint='your own colours instead of a palette: one to three #rrggbb separated by commas, the brand colour first; from one colour a deep shade and a pale tint are made'), Field('mp4', '也出 MP4', 'check', True)], anim_text,
               sample={'text': '把想法\n做成真的', 'seconds': 1, 'effect': '擦除'},
               help='A short title animation: words arriving with one of five effects, for a video opening, a social post or a slide. Not for long text.',
               example={'text': '新品发布\n12 月 20 日', 'effect': '打字机', 'look': '浅色', 'size': '9:16', 'seconds': 5},
               output='anim.gif, anim.mp4 (when ffmpeg is there) and anim.png, the last frame'),
        Action('chart', '动态条形图', [Field('title', '标题', value='各地销量'),
                                      Field('data', '数据：名字|数字；多期写 名字|2024|2025|2026', 'area', '地区|2024|2025|2026\n华东|420|460|510\n华南|300|390|520\n华北|260|280|300\n西南|180|260|340',
                                            hint='one row a line: name|number, or name|n1|n2|n3 for several periods; a first line of years (or words) names the periods; up to 10 bars shown')], anim_chart,
               sample={'title': '销量', 'data': '华东|420\n华南|300'},
               help='An animated horizontal bar chart: bars grow from zero, or with several periods a bar-chart race where the order changes and the period is shown large. Colours follow each name.',
               example={'title': '各城市用户数', 'data': '城市|2023|2024|2025\n上海|120|180|260\n成都|80|150|240'},
               output='chart.gif and chart.png (the last frame)')], use='Animation: title text with typewriter, wipe and other effects (GIF and MP4), and animated or racing bar charts'),
    Plugin('diagram', '流程图和导图', '创作', '用文字写，自动排版成图', [
        Action('flow', '流程图', [Field('text', '每行写 甲 -> 乙；甲 -(是)-> 乙 给线加字；以问号结尾的是判断', 'area', '开始 -> 写代码 -> 测试通过？\n测试通过？ -(是)-> 上线 -> 结束\n测试通过？ -(否)-> 修改 -> 写代码',
                                         hint='edges: A -> B -> C (chains allowed); A -(label)-> B puts words on an edge; a step ending in ? or written {like this} is a decision diamond, (like this) a rounded terminal; loops are fine'),
                                   Field('direction', '方向', 'choice', '从上到下', ('从上到下', '从左到右'))], flow,
               sample={'text': '开始 -> 写代码 -> 测试\n测试 -> 上线\n测试 -> 写代码'},
               help='A flowchart laid out automatically from text: layers, few crossings, right-angled edges with labels, loops drawn back along the side. For processes, decisions and approval flows. Not for org charts with many siblings in one row (use mind for trees).',
               example={'text': '提交申请 -> 主管审批？\n主管审批？ -(同意)-> 财务付款 -> 结束\n主管审批？ -(退回)-> 修改申请 -> 提交申请'},
               output='flow.svg and flow.png; the lines count steps and edges and say how many lines go back'),
        Action('mind', '思维导图', [Field('text', '第一行是中心，下面用两个空格缩进', 'area', '旅行\n  准备\n    机票\n    酒店\n  路线\n    第一天\n    第二天\n  预算',
                                       hint='first line is the centre; children indented (2 spaces, tab, - or * bullets, or Markdown # headings); any depth')], mind,
               sample={'text': '旅行\n  准备\n    机票\n  路线\n  预算'},
               help='A mind map from an indented outline, branches balanced left and right, each with its own colour. For brainstorming, outlines, study notes.',
               example={'text': '年会策划\n  节目\n    合唱\n    抽奖\n  场地\n  预算'},
               output='mind.svg and mind.png')], use='Diagrams from text: flowcharts with decisions and loops, and mind maps from an indented outline (SVG and PNG)'),
    Plugin('icons', '图标全套', '创作', '一张图做出应用需要的全部尺寸和 .ico', [
        Action('make', '生成', [Field('image', '图片', 'file', hint='a PNG, JPG or WebP, ideally square and at least 512 px'),
                               Field('fit', '放法', 'choice', '完整放入', ('完整放入', '裁切'), hint='完整放入 keeps the whole picture with room around, 裁切 crops the middle square to fill'),
                               Field('padding', '留边（%）', 'number', 8, hint='empty margin on each side, 0 to 30 percent', unit='%', low=0, high=30),
                               Field('shape', '形状', 'choice', '圆角', ('圆角', '圆形', '方'), hint='圆角 rounded square like iOS/macOS, 圆形 circle, 方 square'),
                               Field('background', '背景（透明或 #ffffff）', value='透明', hint='透明 for transparent, or a colour #rrggbb behind the picture')],
               icon_set, sample={'_setup': lambda o: _pic(o)},
               help='Every icon file an app, a Windows program and a website need, from one picture: a real multi-size .ico, a favicon, apple-touch-icon and Android/PWA sizes, with the small sizes sharpened.',
               example={'image': 'logo.png', 'shape': '圆角', 'padding': 10, 'background': '#ffffff'},
               output='icons_preview.png, app.ico (16-256, ten sizes), favicon.ico, icons/icon-16 ... icon-1024.png, icons/apple-touch-icon.png, icons.html (the <link> lines)')],
           use='App and website icons from one picture: multi-size .ico, favicon, iOS/Android/PWA PNGs'),
    Plugin('sprites', '像素精灵', '创作', '随机生成成批的像素小角色', [
        Action('make', '生成', [Field('seed', '种子（换一个就换一批）', value='森林', hint='any word; the same seed always gives the same batch'),
                               Field('count', '数量', 'number', 16, hint='1 to 64 sprites', low=1, high=64)], sprites, sample={'seed': 'x', 'count': 8},
               help='A batch of small 16x16 pixel creatures for a game or placeholder art: outlined, shaded, with eyes; each its own PNG and a gapless sheet.',
               example={'seed': '地下城', 'count': 24},
               output='preview.png (enlarged on white), sprites.png (16 px cells, no gaps), sprites/sprite_01.png ...')], use='Pixel-art creatures, 16x16, generated in batches for games'),
    Plugin('texture', '无缝材质', '创作', '石头、木头、草地等可以平铺的贴图', [
        Action('make', '生成', [Field('kind', '材质', 'choice', '石头', ('石头', '砖墙', '木头', '草地', '沙子', '水面', '云'), hint='stone, brick wall, wood planks, grass, sand, water caustics, clouds'),
                               Field('size', '尺寸', 'choice', '512', ('256', '512', '1024'), hint='pixels per side; 1024 takes about 20 seconds'),
                               Field('seed', '种子', value='1', hint='another seed gives another variation')], texture, sample={'kind': '云', 'size': 256},
               help='A seamless, tileable material for a game or 3D scene: colour, height and normal maps that all tile without a seam.',
               example={'kind': '砖墙', 'size': '1024', 'seed': '2'},
               output='<kind>.png (colour), <kind>_height.png, <kind>_normal.png (OpenGL, green up), <kind>_预览.png (lit 2x2 tiling)')],
           use='Seamless game/3D textures (stone, brick, wood, grass, sand, water, clouds) with height and normal maps'),
    Plugin('color', '配色工具', '创作', '算文字和背景够不够清楚，生成一组配色', [
        Action('contrast', '查对比度', [Field('text', '文字色', value='#767676', hint='#rrggbb'), Field('background', '背景色', value='#ffffff', hint='#rrggbb')], contrast,
               sample={'text': '#999999', 'background': '#ffffff'},
               help='Is this text readable on this background? The WCAG 2 contrast ratio, which levels it passes, and when it fails the nearest colour of the same hue that passes AA and AAA, with a preview.',
               example={'text': '#8e9aaf', 'background': '#ffffff'},
               output='the ratio and verdict, suggested colours, a pass/fail table and contrast.png'),
        Action('palette', '生成配色', [Field('base', '主色', value='#2f6fed', hint='the brand colour, #rrggbb; it stays exactly itself in the scale'),
                                      Field('rule', '方式', 'choice', '相邻', ('相邻', '互补', '三色'), hint='相邻 analogous (±30°), 互补 complementary, 三色 triadic')], palette, sample={'base': '#2f6fed'},
               help='A design-system palette from one colour: ten perceptual steps (50-900, OKLCH) for it and its companions plus a tinted grey, each step marked with the readable text colour and contrast.',
               example={'base': '#e8706a', 'rule': '互补'},
               output='palette.png, palette.css (CSS variables like --primary-500) and palette.json')], use='Colour: check text/background contrast (WCAG) with fixes, and build a 10-step palette with CSS variables'),
]


def _pic(out):
    """A wide picture with something in the middle and something near an edge, so that cut and fit look different."""
    from PIL import ImageDraw

    p = out / 'in.png'
    im = Image.new('RGB', (600, 400), '#2f6fed')
    d = ImageDraw.Draw(im)
    d.ellipse((220, 120, 380, 280), fill='#ffffff')
    d.rectangle((20, 20, 90, 90), fill='#f2a600')
    im.save(p)
    return {'image': str(p)}
