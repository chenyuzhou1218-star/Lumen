"""QR codes, from the standard: byte mode, error correction L, M, Q or H, versions 1 to 15. No library."""
from __future__ import annotations

import re

from kit import Action, Field, Plugin, Stop, done, need, number

# ISO 18004 table 9, versions 1 to 15: level -> version -> (ec codewords per block, [(blocks, data codewords per block)])
LEVELS = {
    'L': {1: (7, [(1, 19)]), 2: (10, [(1, 34)]), 3: (15, [(1, 55)]), 4: (20, [(1, 80)]), 5: (26, [(1, 108)]), 6: (18, [(2, 68)]), 7: (20, [(2, 78)]),
          8: (24, [(2, 97)]), 9: (30, [(2, 116)]), 10: (18, [(2, 68), (2, 69)]), 11: (20, [(4, 81)]), 12: (24, [(2, 92), (2, 93)]), 13: (26, [(4, 107)]),
          14: (30, [(3, 115), (1, 116)]), 15: (22, [(5, 87), (1, 88)])},
    'M': {1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]), 6: (16, [(4, 27)]), 7: (18, [(4, 31)]),
          8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]), 10: (26, [(4, 43), (1, 44)]), 11: (30, [(1, 50), (4, 51)]), 12: (22, [(6, 36), (2, 37)]),
          13: (22, [(8, 37), (1, 38)]), 14: (24, [(4, 40), (5, 41)]), 15: (24, [(5, 41), (5, 42)])},
    'Q': {1: (13, [(1, 13)]), 2: (22, [(1, 22)]), 3: (18, [(2, 17)]), 4: (26, [(2, 24)]), 5: (18, [(2, 15), (2, 16)]), 6: (24, [(4, 19)]),
          7: (18, [(2, 14), (4, 15)]), 8: (22, [(4, 18), (2, 19)]), 9: (20, [(4, 16), (4, 17)]), 10: (24, [(6, 19), (2, 20)]), 11: (28, [(4, 22), (4, 23)]),
          12: (26, [(4, 20), (6, 21)]), 13: (24, [(8, 20), (4, 21)]), 14: (20, [(11, 16), (5, 17)]), 15: (30, [(5, 24), (7, 25)])},
    'H': {1: (17, [(1, 9)]), 2: (28, [(1, 16)]), 3: (22, [(2, 13)]), 4: (16, [(4, 9)]), 5: (22, [(2, 11), (2, 12)]), 6: (28, [(4, 15)]),
          7: (26, [(4, 13), (1, 14)]), 8: (26, [(4, 14), (2, 15)]), 9: (24, [(4, 12), (4, 13)]), 10: (28, [(6, 15), (2, 16)]), 11: (24, [(3, 12), (8, 13)]),
          12: (28, [(7, 14), (4, 15)]), 13: (22, [(12, 11), (4, 12)]), 14: (24, [(11, 12), (5, 13)]), 15: (24, [(11, 12), (7, 13)])},
}
TOTAL = {1: 26, 2: 44, 3: 70, 4: 100, 5: 134, 6: 172, 7: 196, 8: 242, 9: 292, 10: 346, 11: 404, 12: 466, 13: 532, 14: 581, 15: 655}
LEVEL_BITS = {'L': 0b01, 'M': 0b00, 'Q': 0b11, 'H': 0b10}
RECOVERS = {'L': '7%', 'M': '15%', 'Q': '25%', 'H': '30%'}
ALIGN = {2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50], 11: [6, 30, 54], 12: [6, 32, 58], 13: [6, 34, 62], 14: [6, 26, 46, 66], 15: [6, 26, 48, 70]}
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
    most = sum(b * d for b, d in LEVELS[level][15][1]) - 3
    raise Stop(f'内容太长了：{len(raw)} 字节，纠错 {level} 最多 {most} 字节（一个汉字占 3 字节）。换低一级的纠错，或者放一个短网址')


def _lum(c: str) -> float:
    c = c.lstrip('#')
    def f(v):
        v /= 255
        return v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)


def _colour(a: dict, key: str, default: str) -> str:
    c = str(a.get(key) or default).strip()
    if not re.fullmatch(r'#?[0-9a-fA-F]{6}', c):
        raise Stop(f'颜色写成 #1f2329 这样：{c}')
    return '#' + c.lstrip('#').lower()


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
    return {'n': n, 'version': v, 'level': level, 'files': [png, svg_path], 'warnings': warnings, 'notes': notes}


def make(a, out):
    """Text or a link as a QR code: error correction, colours, round modules, a logo in the middle, a line under it."""
    text = str(need(a, 'text', '内容'))
    r = render(a, text, out, 'qr', a.get('caption') or '')
    return done(f'{r["n"]}×{r["n"]} 格（版本 {r["version"]}），纠错 {r["level"]}（能补回 {RECOVERS[r["level"]]}），内容 {len(text.encode())} 字节', *r['notes'],
                'PNG 用于屏幕，SVG 是矢量，送印用它', files=r['files'], pictures=r['files'][:1], warnings=r['warnings'])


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
    Action('make', '生成', [Field('text', '内容', 'area', 'https://example.com', hint='a link or any text; up to about 400 bytes at level M (a Chinese character is 3 bytes)'), *COMMON], make,
           sample={'text': '你好 Lumen https://example.com'},
           help='A QR code for a link or text that a phone camera opens. Use wifi instead for a Wi-Fi password.',
           example={'text': 'https://lumen.example/menu', 'style': '圆角', 'caption': '扫码看菜单'},
           output='qr.png (for screens) and qr.svg (vector, for print); the line says the grid size, version and error correction'),
    Action('wifi', 'Wi-Fi 二维码', [Field('ssid', '网络名'), Field('password', '密码'), Field('security', '加密', 'choice', 'WPA/WPA2/WPA3', ('WPA/WPA2/WPA3', 'WEP', '没有密码')),
                                   Field('hidden', '隐藏的网络', 'check', False), *COMMON], wifi,
           sample={'ssid': 'Lumen 访客', 'password': 'p@ss;word', 'style': '圆点'},
           help='A code that joins a Wi-Fi network when scanned (iPhone and Android cameras read it). The password is inside the code in plain text.',
           example={'ssid': 'Cafe-5G', 'password': 'coffee2026', 'caption': '扫码连 Wi-Fi'},
           output='wifi.png and wifi.svg, with the network name printed under the code unless caption says otherwise'),
], use='QR codes: a link, text or a Wi-Fi login as a code a phone can scan, as PNG and vector SVG, with colours, round modules and a logo')
