"""QR codes, from the standard: byte mode, error correction L, M, Q or H, versions 1 to 40. No library."""
from __future__ import annotations

import re

from kit import Action, Field, Plugin, Stop, colour, done, need, number

# ISO 18004 tables 7 and 9 for versions 1 to 40: error correction codewords in each block, and how many blocks
_EC = {'L': '7 10 15 20 26 18 20 24 30 18 20 24 26 30 22 24 28 30 28 28 28 28 30 30 26 28 30 30 30 30 30 30 30 30 30 30 30 30 30 30',
       'M': '10 16 26 18 24 16 18 22 22 26 30 22 22 24 24 28 28 26 26 26 26 28 28 28 28 28 28 28 28 28 28 28 28 28 28 28 28 28 28 28',
       'Q': '13 22 18 26 18 24 18 22 20 24 28 26 24 20 30 24 28 28 26 30 28 30 30 30 30 28 30 30 30 30 30 30 30 30 30 30 30 30 30 30',
       'H': '17 28 22 16 22 28 26 26 24 28 24 28 22 24 24 30 28 28 26 28 30 24 30 30 30 30 30 30 30 30 30 30 30 30 30 30 30 30 30 30'}
_BLOCKS = {'L': '1 1 1 1 1 2 2 2 2 4 4 4 4 4 6 6 6 6 7 8 8 9 9 10 12 12 12 13 14 15 16 17 18 19 19 20 21 22 24 25',
           'M': '1 1 1 2 2 4 4 4 5 5 5 8 9 9 10 10 11 13 14 16 17 17 18 20 21 23 25 26 28 29 31 33 35 37 38 40 43 45 47 49',
           'Q': '1 1 2 2 4 4 6 6 8 8 8 10 12 16 12 17 16 18 21 20 23 23 25 27 29 34 34 35 38 40 43 45 48 51 53 56 59 62 65 68',
           'H': '1 1 2 4 4 4 5 6 8 8 11 11 16 16 18 16 19 21 25 25 25 34 30 32 35 37 40 42 45 48 51 54 57 60 63 66 70 74 77 81'}


def _total(v: int) -> int:
    """Codewords a version holds: every module that is not a finder, a line, an alignment mark or a format bit."""
    n = (16 * v + 128) * v + 64
    if v >= 2:
        k = v // 7 + 2
        n -= (25 * k - 10) * k - 55
        if v >= 7:
            n -= 36
    return n // 8


def _groups(level: str, v: int) -> tuple:
    ec, blocks, total = int(_EC[level].split()[v - 1]), int(_BLOCKS[level].split()[v - 1]), _total(v)
    short, more = total // blocks - ec, total % blocks
    return ec, [(blocks - more, short)] + ([(more, short + 1)] if more else [])


def _align(v: int) -> list:
    if v == 1:
        return []
    k = v // 7 + 2
    step = 26 if v == 32 else (v * 4 + k * 2 + 1) // (k * 2 - 2) * 2
    return sorted([6] + [v * 4 + 10 - i * step for i in range(k - 1)])


LEVELS = {lv: {v: _groups(lv, v) for v in range(1, 41)} for lv in 'LMQH'}
TOTAL = {v: _total(v) for v in range(1, 41)}
ALIGN = {v: _align(v) for v in range(1, 41)}
LEVEL_BITS = {'L': 0b01, 'M': 0b00, 'Q': 0b11, 'H': 0b10}
RECOVERS = {'L': '7%', 'M': '15%', 'Q': '25%', 'H': '30%'}
EXP = [0] * 512
LOG = [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 256:
        _x ^= 0x11d
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def _rs(data: list, n: int) -> list:
    gen = [1]
    for i in range(n):
        new = [0] * (len(gen) + 1)
        for j, c in enumerate(gen):
            new[j] ^= c
            new[j + 1] ^= EXP[LOG[c] + i] if c else 0
        gen = new
    rem = list(data) + [0] * n
    for i in range(len(data)):
        c = rem[i]
        if c:
            for j, g in enumerate(gen):
                if g:
                    rem[i + j] ^= EXP[LOG[c] + LOG[g]]
    return rem[len(data):]


def _bits_format(mask: int, level: str = 'M') -> list:
    data = (LEVEL_BITS[level] << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ (((rem >> 9) & 1) * 0x537)
    value = ((data << 10) | rem) ^ 0x5412
    return [(value >> i) & 1 for i in range(15)]


def _version_bits(v: int) -> list:
    rem = v
    for _ in range(12):
        rem = (rem << 1) ^ (((rem >> 11) & 1) * 0x1f25)
    value = (v << 12) | rem
    return [(value >> i) & 1 for i in range(18)]


def _codewords(text: bytes, version: int, level: str = 'M') -> list:
    ec, groups = LEVELS[level][version]
    capacity = sum(b * d for b, d in groups)
    bits = [0, 1, 0, 0]
    size = 8 if version < 10 else 16
    bits += [(len(text) >> i) & 1 for i in range(size - 1, -1, -1)]
    for byte in text:
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    bits += [0] * min(4, capacity * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    data = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0
    while len(data) < capacity:
        data.append((0xec, 0x11)[pad % 2])
        pad += 1
    blocks, at = [], 0
    for count, length in groups:
        for _ in range(count):
            blocks.append(data[at:at + length])
            at += length
    out = []
    for i in range(max(map(len, blocks))):
        out += [b[i] for b in blocks if i < len(b)]
    parity = [_rs(b, ec) for b in blocks]
    for i in range(ec):
        out += [p[i] for p in parity]
    return out


def _matrix(version: int, words: list, mask: int, level: str = 'M') -> list:
    n = 17 + 4 * version
    m = [[None] * n for _ in range(n)]

    def finder(r, c):
        for i in range(-1, 8):
            for j in range(-1, 8):
                if 0 <= r + i < n and 0 <= c + j < n:
                    edge = max(abs(i - 3), abs(j - 3))
                    m[r + i][c + j] = 1 if edge in (0, 1, 3) else 0

    finder(0, 0)
    finder(0, n - 7)
    finder(n - 7, 0)
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = 1 - i % 2
    pos = ALIGN.get(version, [])
    last = len(pos) - 1
    for x, r in enumerate(pos):
        for y, c in enumerate(pos):
            if (x, y) not in ((0, 0), (0, last), (last, 0)):  # those three would land on the finders; the ones on the timing lines stay
                for i in range(-2, 3):
                    for j in range(-2, 3):
                        m[r + i][c + j] = 1 if max(abs(i), abs(j)) != 1 else 0
    m[n - 8][8] = 1
    fmt = _bits_format(mask, level)
    spots = [(0, 8), (1, 8), (2, 8), (3, 8), (4, 8), (5, 8), (7, 8), (8, 8), (8, 7), (8, 5), (8, 4), (8, 3), (8, 2), (8, 1), (8, 0)]
    other = [(8, n - 1 - i) for i in range(8)] + [(n - 15 + i, 8) for i in range(8, 15)]
    for i in range(15):
        r, c = spots[i]
        m[r][c] = fmt[i]
        r, c = other[i]
        m[r][c] = fmt[i]
    if version >= 7:
        vb = _version_bits(version)
        for i in range(18):
            a, b = i // 3, i % 3 + n - 11
            m[a][b] = m[b][a] = vb[i]
    bits = [(w >> i) & 1 for w in words for i in range(7, -1, -1)]
    at, up, c = 0, True, n - 1
    while c > 0:
        if c == 6:
            c -= 1
        for r in (range(n - 1, -1, -1) if up else range(n)):
            for cc in (c, c - 1):
                if m[r][cc] is None:
                    bit = bits[at] if at < len(bits) else 0
                    at += 1
                    if _mask(mask, r, cc):
                        bit ^= 1
                    m[r][cc] = bit
        up = not up
        c -= 2
    return m


def _mask(k, r, c) -> bool:
    return [(r + c) % 2 == 0, r % 2 == 0, c % 3 == 0, (r + c) % 3 == 0, (r // 2 + c // 3) % 2 == 0, (r * c) % 2 + (r * c) % 3 == 0, ((r * c) % 2 + (r * c) % 3) % 2 == 0, ((r + c) % 2 + (r * c) % 3) % 2 == 0][k]


def _penalty(m: list) -> int:
    n = len(m)
    score = 0
    for lines in (m, list(zip(*m))):
        for row in lines:
            run, last = 0, None
            for v in row:
                if v == last:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    run, last = 1, v
    for r in range(n - 1):
        for c in range(n - 1):
            if m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]:
                score += 3
    dark = sum(map(sum, m)) * 100 / (n * n)
    return score + int(abs(dark - 50) / 5) * 10


def encode(text: str, level: str = 'M') -> list:
    raw = text.encode('utf-8')
    for v, (ec, groups) in LEVELS[level].items():
        capacity = sum(b * d for b, d in groups)
        if len(raw) + (2 if v < 10 else 3) <= capacity:
            words = _codewords(raw, v, level)
            return min((_matrix(v, words, k, level) for k in range(8)), key=_penalty)
    most = sum(b * d for b, d in LEVELS[level][40][1]) - 3
    raise Stop(f'内容太长了：{len(raw)} 字节，纠错 {level} 最多 {most} 字节（一个汉字占 3 字节）。换低一级的纠错，或者放一个短网址')



def _lum(c: str) -> float:
    c = c.lstrip('#')
    def f(v):
        v /= 255
        return v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)


def _colour(a: dict, key: str, default: str) -> str:
    return colour(a.get(key) or default)


def _finder(x: float, y: float, k: float, style: str, fg: str, bg: str) -> str:
    """The three big corner squares: square, or with soft corners to go with round modules."""
    r1, r2 = (0, 0) if style == '方块' else (2.2 * k, 1.1 * k)
    return (f'<rect x="{x:g}" y="{y:g}" width="{7 * k:g}" height="{7 * k:g}" rx="{r1:g}" fill="{fg}"/>'
            f'<rect x="{x + k:g}" y="{y + k:g}" width="{5 * k:g}" height="{5 * k:g}" rx="{r1 * .7:g}" fill="{bg}"/>'
            f'<rect x="{x + 2 * k:g}" y="{y + 2 * k:g}" width="{3 * k:g}" height="{3 * k:g}" rx="{r2:g}" fill="{fg}"/>')


def render(a: dict, text: str, out, name: str, caption: str = ''):
    """The code as an SVG (modules as shapes, a logo as an embedded picture) and a PNG drawn from it."""
    import base64
    import io

    import draw
    from draw import INK2, Svg

    level = str(a.get('level') or 'M').upper()[:1]
    if level not in LEVELS:
        raise Stop('纠错等级只有 L、M、Q、H')
    logo = str(a.get('logo') or '').strip()
    notes = []
    if logo and level != 'H':
        notes.append(f'中间放了图标，纠错从 {level} 提到 H（能补回 30% 被挡住的部分）')
        level = 'H'
    m = encode(text, level)
    n = len(m)
    k = max(4.0, min(40.0, number(a, 'size', 10)))
    fg, bg = _colour(a, 'colour', '#111111'), _colour(a, 'background', '#ffffff')
    l_fg, l_bg = _lum(fg), _lum(bg)
    ratio = (max(l_fg, l_bg) + .05) / (min(l_fg, l_bg) + .05)
    warnings = []
    if ratio < 4:
        warnings.append(f'前景和背景对比度只有 {ratio:.1f}:1，有的手机扫不出来，至少 4:1 才稳')
    if l_fg > l_bg:
        warnings.append('浅色码配深色底：不少扫码软件认不出反色码，印出来前用几种手机试一下')
    style = str(a.get('style') or '方块')
    if style not in ('方块', '圆点', '圆角'):
        raise Stop('样式只有 方块、圆点、圆角')
    quiet = 4
    side = (n + 2 * quiet) * k
    cap_h = 0
    caption = str(caption or '').strip()
    if caption:
        lines = draw.wrap(caption, max(14, k * 1.6), side - 2 * k)[:2]
        cap_h = len(lines) * max(14, k * 1.6) * 1.35 + k
    s = Svg(side, side + cap_h, bg)
    # the plate a logo sits on: whole modules cleared, never cut through
    hole = 0
    if logo:
        hole = int(n * .22) | 1 if int(n * .22) % 2 == 0 else int(n * .22)
    lo, hi = (n - hole) // 2, (n - hole) // 2 + hole
    finders = {(0, 0), (0, n - 7), (n - 7, 0)}
    in_finder = lambda r, c: any(fr <= r < fr + 7 and fc <= c < fc + 7 for fr, fc in finders)  # noqa: E731
    shapes = []
    for r in range(n):
        for c in range(n):
            if not m[r][c] or in_finder(r, c) or (logo and lo <= r < hi and lo <= c < hi):
                continue
            x, y = (c + quiet) * k, (r + quiet) * k
            if style == '圆点':
                shapes.append(f'<circle cx="{x + k / 2:g}" cy="{y + k / 2:g}" r="{k * .46:g}"/>')
            elif style == '圆角':
                shapes.append(f'<rect x="{x + k * .04:g}" y="{y + k * .04:g}" width="{k * .92:g}" height="{k * .92:g}" rx="{k * .32:g}"/>')
            else:
                shapes.append(f'M{x:g} {y:g}h{k:g}v{k:g}h{-k:g}z')
    if style == '方块':
        s.add(f'<path d="{"".join(shapes)}" fill="{fg}"/>')
    else:
        s.add(f'<g fill="{fg}">{"".join(shapes)}</g>')
    for fr, fc in finders:
        s.add(_finder((fc + quiet) * k, (fr + quiet) * k, k, style, fg, bg))
    if logo:
        from PIL import Image

        try:
            im = Image.open(logo).convert('RGBA')
        except OSError as e:
            raise Stop(f'打不开图标：{logo}') from e
        box = hole * k
        pad = k * .6
        s.rect((lo + quiet) * k + pad / 2, (lo + quiet) * k + pad / 2, box - pad, box - pad, bg, r=k * 1.2)
        im.thumbnail((int((box - 2 * pad) * 4),) * 2, Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, 'PNG')
        w_, h_ = im.width / 4, im.height / 4
        cx, cy = (lo + quiet) * k + box / 2, (lo + quiet) * k + box / 2
        s.add(f'<image x="{cx - w_ / 2:g}" y="{cy - h_ / 2:g}" width="{w_:g}" height="{h_:g}" href="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}"/>')
    if caption:
        fs = max(14, k * 1.6)
        y = side - k * 1.2
        for line in lines:
            s.text(side / 2, y + fs * .9, line, fs, INK2 if bg == '#ffffff' else fg, anchor='middle')
            y += fs * 1.35
    svg_path, png = out / f'{name}.svg', out / f'{name}.png'
    draw.render(s, png, 1, svg_path=svg_path)
    v = (n - 17) // 4
    if n > 77:
        warnings.append(f'{n}×{n} 格很密：印小了手机扫不出来，至少印 {round((n + 8) * .5 / 10, 1)} 厘米宽。能换成短网址最好')
    pdf = draw.pdf(svg_path.read_text(encoding='utf-8'), out / f'{name}.pdf', max(30, (n + 8) * .5))
    return {'n': n, 'version': v, 'level': level, 'files': [png, svg_path, pdf], 'warnings': warnings, 'notes': notes}


def make(a, out):
    """Text or a link as a QR code: error correction, colours, round modules, a logo in the middle, a line under it."""
    text = str(need(a, 'text', '内容'))
    r = render(a, text, out, 'qr', a.get('caption') or '')
    return done(f'{r["n"]}×{r["n"]} 格（版本 {r["version"]}），纠错 {r["level"]}（能补回 {RECOVERS[r["level"]]}），内容 {len(text.encode())} 字节', *r['notes'],
                'PNG 用在屏幕上；SVG 和 PDF 是矢量，送印刷厂用这两个', files=r['files'], pictures=r['files'][:1], warnings=r['warnings'])


def batch(a, out):
    """A code for every line: 名字|内容, or 名字|内容|下面一行字. For table numbers, coupons, products."""
    rows, wrong, seen = [], [], set()
    for i, line in enumerate(str(need(a, 'text', '清单')).splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split('\t' if '\t' in line else '|')]
        if len(parts) < 2 or not parts[1]:
            wrong.append(f'第 {i} 行少了内容：{line[:30]}')
            continue
        name = re.sub(r'[\\/:*?"<>|\s]+', '_', parts[0]) or f'{i:03d}'
        while name.lower() in seen:
            name += '_2'
        seen.add(name.lower())
        rows.append((name, parts[1], parts[2] if len(parts) > 2 else parts[0]))
    if not rows:
        raise Stop('；'.join(wrong) or '清单是空的：一行一个，写成 名字|内容')
    if len(rows) > 500:
        raise Stop(f'一次最多 500 个，这里有 {len(rows)} 个')
    files, table, warnings = [], [['名字', '内容', '格数']], wrong[:10]
    for name, text, caption in rows:
        r = render(a, text, out, name, caption)
        files += r['files'][:2]
        r['files'][2].unlink(missing_ok=True)
        table.append([name, text[:60], f'{r["n"]}×{r["n"]}'])
        warnings += [f'{name}：{w}' for w in r['warnings']][:1]
    return done(f'做好了 {len(rows)} 个二维码，每个有 PNG 和 SVG', files=files[:80], pictures=files[:1], table=table[:80], warnings=warnings[:12])


def _wifi_escape(s: str) -> str:
    """The WIFI: format escapes backslash, semicolon, comma, colon and double quote with a backslash."""
    return ''.join('\\' + ch if ch in '\\;,:"' else ch for ch in s)


def wifi(a, out):
    """A code that joins a Wi-Fi network when a phone scans it (the WIFI: format phones' cameras read)."""
    ssid = str(need(a, 'ssid', '网络名'))
    password = str(a.get('password') or '')
    kind = {'WPA/WPA2/WPA3': 'WPA', 'WEP': 'WEP', '没有密码': 'nopass'}.get(str(a.get('security') or 'WPA/WPA2/WPA3'))
    if kind is None:
        raise Stop('加密方式有：WPA/WPA2/WPA3、WEP、没有密码')
    if kind != 'nopass' and not password:
        raise Stop('有加密就要填密码；开放网络选“没有密码”')
    text = f'WIFI:T:{kind};S:{_wifi_escape(ssid)};' + (f'P:{_wifi_escape(password)};' if kind != 'nopass' else '') + ('H:true;' if a.get('hidden') else '') + ';'
    caption = a.get('caption') or f'Wi-Fi: {ssid}'
    r = render(a, text, out, 'wifi', caption)
    return done(f'扫一下就连上 {ssid}（{r["n"]}×{r["n"]} 格，纠错 {r["level"]}）', '密码就在码里：只贴在你愿意给人上网的地方', files=r['files'], pictures=r['files'][:1],
                warnings=r['warnings'])


def _logo_sample(o):
    from PIL import Image, ImageDraw

    p = o / 'logo.png'
    im = Image.new('RGBA', (200, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((10, 10, 190, 190), fill='#257de0')
    im.save(p)
    return {'logo': str(p), 'text': 'https://example.com/lumen', 'style': '圆角', 'caption': '扫码看 Lumen'}


COMMON = [Field('level', '纠错', 'choice', 'M', ('L', 'M', 'Q', 'H'), hint='error correction: L recovers 7% of the code, M 15%, Q 25%, H 30%; higher means more modules. A logo forces H.'),
          Field('size', '每格像素', 'number', 10, hint='pixels per module in the PNG, 4 to 40; the SVG scales freely', unit='px', low=4, high=40),
          Field('colour', '颜色', value='#111111', hint='module colour, #rrggbb; keep it darker than the background, contrast at least 4:1'),
          Field('background', '背景色', value='#ffffff', hint='background colour, #rrggbb'),
          Field('style', '样式', 'choice', '方块', ('方块', '圆点', '圆角'), hint='方块 square modules (most robust), 圆点 dots, 圆角 rounded squares; corner finders follow'),
          Field('logo', '中间的图标（可空）', 'file', hint='optional picture put on a plate in the middle, about 22% of the width; forces level H'),
          Field('caption', '下面一行字（可空）', hint='optional words printed under the code, e.g. 扫码关注')]
PLUGIN = Plugin('qr', '二维码', '创作', '把文字或网址做成二维码，手机能扫', [
    Action('make', '生成', [Field('text', '内容', 'area', 'https://example.com', hint='a link or any text; up to 2331 bytes at level M (a Chinese character is 3 bytes); short is easier to scan'), *COMMON], make,
           sample={'text': '你好 Lumen https://example.com'},
           help='A QR code for a link or text that a phone camera opens. Use wifi instead for a Wi-Fi password.',
           example={'text': 'https://lumen.example/menu', 'style': '圆角', 'caption': '扫码看菜单'},
           output='qr.png (for screens), qr.svg and qr.pdf (vector, for print); the line says the grid size, version and error correction'),
    Action('batch', '一次做很多', [Field('text', '清单，一行一个：名字|内容', 'area', '1号桌|https://example.com/t/1\n2号桌|https://example.com/t/2', hint='one code a line: name|content, or name|content|caption; pasted from Excel (tabs) works; at most 500'), *[f for f in COMMON if f.key != 'caption']], batch,
           sample={'text': '1号桌|https://example.com/t/1\n2号桌|https://example.com/t/2|扫码点单'},
           help='Many codes at once (tables, coupons, products), each named by its line.', example={'text': 'A001|https://shop.example/a001\nA002|https://shop.example/a002', 'style': '圆角'},
           output='<name>.png and <name>.svg for every line, and a table of what each holds'),
    Action('wifi', 'Wi-Fi 二维码', [Field('ssid', '网络名'), Field('password', '密码'), Field('security', '加密', 'choice', 'WPA/WPA2/WPA3', ('WPA/WPA2/WPA3', 'WEP', '没有密码')),
                                   Field('hidden', '隐藏的网络', 'check', False), *COMMON], wifi,
           sample={'ssid': 'Lumen 访客', 'password': 'p@ss;word', 'style': '圆点'},
           help='A code that joins a Wi-Fi network when scanned (iPhone and Android cameras read it). The password is inside the code in plain text.',
           example={'ssid': 'Cafe-5G', 'password': 'coffee2026', 'caption': '扫码连 Wi-Fi'},
           output='wifi.png and wifi.svg, with the network name printed under the code unless caption says otherwise'),
], use='QR codes: a link, text or a Wi-Fi login as a code a phone can scan, as PNG and vector SVG, with colours, round modules and a logo')
