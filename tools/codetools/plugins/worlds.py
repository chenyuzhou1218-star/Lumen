"""For games and films: worlds, balance, and pictures, words and music put together into a video."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys

from PIL import Image, ImageDraw

from kit import Action, Field, Plugin, Stop, done, need, number, path_of

TOOLS = Path(__file__).resolve().parents[2]


def _noise_grid(size: int, seed: int, base: int = 4, octaves: int = 6) -> list:
    """Fractal value noise that wraps around, so that a map can tile."""
    rnd = random.Random(seed)
    out = [[0.0] * size for _ in range(size)]
    amp, cells = 1.0, base
    for _ in range(octaves):
        lattice = [[rnd.random() for _ in range(cells)] for _ in range(cells)]
        step = size / cells
        for y in range(size):
            fy = y / step
            y0 = int(fy) % cells
            y1 = (y0 + 1) % cells
            ty = fy - int(fy)
            ty = ty * ty * (3 - 2 * ty)
            row0, row1 = lattice[y0], lattice[y1]
            line = out[y]
            for x in range(size):
                fx = x / step
                x0 = int(fx) % cells
                x1 = (x0 + 1) % cells
                tx = fx - int(fx)
                tx = tx * tx * (3 - 2 * tx)
                top = row0[x0] + (row0[x1] - row0[x0]) * tx
                low = row1[x0] + (row1[x1] - row1[x0]) * tx
                line[x] += amp * (top + (low - top) * ty)
        amp *= .5
        cells = min(cells * 2, size)
    lo = min(map(min, out))
    hi = max(map(max, out))
    return [[(v - lo) / (hi - lo) for v in row] for row in out]


BIOME = [(.34, (28, 72, 122)), (.42, (52, 112, 168)), (.45, (214, 200, 148)), (.58, (98, 150, 78)), (.72, (56, 112, 62)), (.84, (118, 106, 92)), (1.01, (240, 240, 245))]


def world(a, out):
    """A map from nothing: height, water, rivers running downhill, cities in good places, and files a game can read."""
    seed = int(number(a, 'seed', 7))
    size = 384
    h = _noise_grid(size, seed)
    wet = _noise_grid(size, seed + 1, 3, 4)
    island = bool(a.get('island'))
    if island:
        for y in range(size):
            for x in range(size):
                d = math.hypot(x / size - .5, y / size - .5) / .55
                h[y][x] *= max(0.0, 1.15 - d * d)
    sea = .38
    rnd = random.Random(seed)
    rivers = set()
    courses = []  # each river in order from its spring to the sea, for drawing it as a line
    for _ in range(int(number(a, 'rivers', 14))):
        for _try in range(40):
            x, y = rnd.randrange(size), rnd.randrange(size)
            if h[y][x] > .62:
                break
        course = []
        courses.append(course)
        for _step in range(size * 2):
            rivers.add((x, y))
            course.append((x, y))
            if h[y][x] < sea:
                break
            best = min(((h[(y + dy) % size][(x + dx) % size], dx, dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if ((x + dx) % size, (y + dy) % size) not in rivers), default=None)
            if best is None:
                break
            x, y = (x + best[1]) % size, (y + best[2]) % size
    places = []
    score = []
    for y in range(8, size - 8, 6):
        for x in range(8, size - 8, 6):
            v = h[y][x]
            if sea + .03 < v < .6:
                near = sum(1 for r in rivers if abs(r[0] - x) + abs(r[1] - y) < 10)
                score.append((min(near, 6) + (1 - abs(v - .5) * 6) + rnd.random() * .6, x, y))
    for _, x, y in sorted(score, reverse=True):
        if all(math.hypot(x - p[0], y - p[1]) > 48 for p in places):
            places.append((x, y))
        if len(places) >= int(number(a, 'cities', 8)):
            break
    names = ['青州', '云阳', '临海', '白水', '长平', '定远', '安澜', '朔方', '南浦', '西陵', '北固', '东川']
    cities = [{'name': names[i % len(names)], 'x': x, 'y': y, 'height': round(h[y][x], 3)} for i, (x, y) in enumerate(places)]
    big = _map_picture(h, wet, sea, courses, cities, 2)
    path = out / 'map.png'
    big.save(path)  # (drawn at twice the grid, from the heights themselves: coasts and rivers are smooth, not enlarged pixels)
    height = Image.new('L', (size, size))
    height.putdata([int(v * 255) for row in h for v in row])
    hp = out / 'height.png'
    height.save(hp)
    data = out / 'world.json'
    data.write_text(json.dumps({'size': size, 'sea': sea, 'seed': seed, 'cities': cities}, ensure_ascii=False, indent=1), encoding='utf-8')
    land = sum(v >= sea for row in h for v in row) / size ** 2
    return done(f'陆地占 {land:.0%}，{len(courses)} 条河（{len(rivers)} 格），{len(cities)} 座城', f'地图 {size * 2}×{size * 2}，高度图和 world.json 是 {size}×{size} 的格子',
                files=[path, hp, data], pictures=[path])


def _ramp(v: float, sea: float) -> tuple:
    """The colour of a height: deep sea, shallows, beach, lowland, forest, rock, snow, blended between, never stepped."""
    stops = ((0.0, (20, 58, 102)), (sea - .16, (28, 74, 124)), (sea - .045, (36, 94, 146)), (sea - .012, (66, 136, 178)), (sea - .001, (98, 162, 192)),
             (sea + .002, (214, 202, 152)), (sea + .03, (196, 190, 132)), (sea + .06, (118, 160, 86)), (.58, (86, 138, 70)),
             (.69, (62, 110, 60)), (.76, (112, 104, 88)), (.84, (148, 140, 130)), (.88, (232, 233, 238)), (1.01, (246, 247, 250)))
    for (h0, c0), (h1, c1) in zip(stops, stops[1:]):
        if v < h1:
            k = max(0.0, min(1.0, (v - h0) / ((h1 - h0) or 1)))
            return tuple(a + (b - a) * k for a, b in zip(c0, c1))
    return stops[-1][1]


def _map_picture(h, wet, sea, courses, cities, scale: int):
    """The map at scale times the grid: every pixel's height read between the grid points (so a coast is a curve), a soft
    light from the north-west on the land, dry lands turning olive, rivers as smooth lines growing wider downstream."""
    import draw
    from PIL import ImageDraw

    size = len(h)
    S = size * scale
    data = []
    for Y in range(S):
        fy = (Y + .5) / scale - .5
        y0 = math.floor(fy)
        ty = fy - y0
        r0, r1 = h[y0 % size], h[(y0 + 1) % size]
        w0, w1 = wet[y0 % size], wet[(y0 + 1) % size]
        for X in range(S):
            fx = (X + .5) / scale - .5
            x0 = math.floor(fx)
            tx = fx - x0
            xa, xb = x0 % size, (x0 + 1) % size
            top = r0[xa] + (r0[xb] - r0[xa]) * tx
            low = r1[xa] + (r1[xb] - r1[xa]) * tx
            v = top + (low - top) * ty
            c = _ramp(v, sea)
            if v > sea + .03:
                wv = (w0[xa] + (w0[xb] - w0[xa]) * tx) * (1 - ty) + (w1[xa] + (w1[xb] - w1[xa]) * tx) * ty
                dry = max(0.0, min(1.0, (.42 - wv) / .1)) * max(0.0, min(1.0, (v - sea - .04) / .04)) * max(0.0, min(1.0, (.74 - v) / .05))
                c = tuple(a + (b - a) * dry * .7 for a, b in zip(c, (180, 170, 108)))
                gx = (r0[xb] - r0[xa]) * (1 - ty) + (r1[xb] - r1[xa]) * ty
                gy = (low - top)
                shade = 1 + (-gx - gy) * 5.5  # light from the upper left
                c = tuple(ch * max(.6, min(1.35, shade)) for ch in c)
            data.append(tuple(max(0, min(255, int(ch))) for ch in c))
    im = Image.new('RGB', (S, S))
    im.putdata(data)
    # rivers: the staircase of grid steps rounded off (Chaikin), drawn four times larger and shrunk
    k = 4
    layer = Image.new('L', (S * k, S * k), 0)
    d = ImageDraw.Draw(layer)
    for course in courses:
        pts = [(x, y) for x, y in course if h[y][x] >= sea - .02]
        if len(pts) < 3:
            continue
        line = [(x + .5, y + .5) for x, y in pts]
        for _ in range(3):
            line = [line[0]] + [q for a_, b_ in zip(line, line[1:]) for q in ((a_[0] * .75 + b_[0] * .25, a_[1] * .75 + b_[1] * .25), (a_[0] * .25 + b_[0] * .75, a_[1] * .25 + b_[1] * .75))] + [line[-1]]
        n = len(line)
        for i in range(n - 1):
            (ax, ay), (bx, by) = line[i], line[i + 1]
            if abs(ax - bx) > size / 2 or abs(ay - by) > size / 2:
                continue  # it ran across the edge of the wrapping world
            wdt = (.55 + 1.1 * i / n) * scale * k
            d.line((ax * scale * k, ay * scale * k, bx * scale * k, by * scale * k), fill=255, width=max(1, round(wdt)))
            d.ellipse((bx * scale * k - wdt / 2, by * scale * k - wdt / 2, bx * scale * k + wdt / 2, by * scale * k + wdt / 2), fill=255)
    mask = layer.resize((S, S), Image.LANCZOS)
    im.paste(Image.new('RGB', (S, S), (58, 120, 172)), (0, 0), mask)
    # the cities, with names that stay readable on any ground
    s = draw.Svg(S, S, None)
    for c in cities:
        x, y = (c['x'] + .5) * scale, (c['y'] + .5) * scale
        s.circle(x, y, 6.5, '#ffffff', stroke='#1f2329', sw=2.2)
        s.circle(x, y, 2.2, '#1f2329')
        s.text(x + 11, y, c['name'], 15, '#1f2329', bold=True, middle=True, halo='#ffffff')
    out = im.convert('RGBA')
    out.alpha_composite(draw.image(s, 1, transparent=True))
    return out.convert('RGB')


# --- balance ------------------------------------------------------------------------------------------------------------

def _units(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        p = [x.strip() for x in line.split('|')]
        if len(p) >= 5:
            out[p[0]] = {'hp': float(p[1]), 'attack': float(p[2]), 'armor': float(p[3]), 'speed': float(p[4]), 'cost': float(p[5]) if len(p) > 5 else 100.0, 'range': float(p[6]) if len(p) > 6 else 0}
    if len(out) < 2:
        raise Stop('至少两个兵种：名字|生命|攻击|护甲|速度|价格|射程')
    return out


def _fight(a: dict, b: dict, count_a: int, count_b: int, rnd) -> bool:
    """Two groups strike by turns with a little luck. True if a wins."""
    ha, hb = a['hp'] * count_a, b['hp'] * count_b
    head = max(0.0, (a['range'] - b['range']) * .5)
    t = 0.0
    for _ in range(4000):
        na, nb = math.ceil(ha / a['hp']), math.ceil(hb / b['hp'])
        if t >= -head or a['range'] > 0:
            hb -= na * max(1.0, a['attack'] * rnd.uniform(.8, 1.2) - b['armor']) * a['speed'] * .1
        if b['range'] > 0 or t >= head:
            ha -= nb * max(1.0, b['attack'] * rnd.uniform(.8, 1.2) - a['armor']) * b['speed'] * .1
        t += .1
        if ha <= 0 or hb <= 0:
            return ha > hb
    return ha / (a['hp'] * count_a) > hb / (b['hp'] * count_b)


def balance(a, out):
    """Equal money on both sides, thousands of fights, for every pair. It finds what nothing beats and what beats nothing."""
    units = _units(str(need(a, 'units', '兵种')))
    games = int(number(a, 'games', 400))
    money = 3000
    rnd = random.Random(1)
    names = list(units)
    table = {x: {} for x in names}
    for x in names:
        for y in names:
            if x == y:
                table[x][y] = .5
            elif y in table and x in table[y]:
                table[x][y] = 1 - table[y][x]
            else:
                ca, cb = max(1, int(money / units[x]['cost'])), max(1, int(money / units[y]['cost']))
                table[x][y] = sum(_fight(units[x], units[y], ca, cb, rnd) for _ in range(games)) / games
    rows = [['', *names, '平均胜率']]
    means = {}
    for x in names:
        others = [table[x][y] for y in names if y != x]
        means[x] = sum(others) / len(others)
        rows.append([x, *[f'{table[x][y]:.0%}' for y in names], f'{means[x]:.0%}'])
    warnings = []
    for x in names:
        if means[x] > .72:
            warnings.append(f'{x} 太强了：同样的钱，平均胜率 {means[x]:.0%}')
        if means[x] < .28:
            warnings.append(f'{x} 太弱了：同样的钱，平均胜率 {means[x]:.0%}')
        if all(table[x][y] > .6 for y in names if y != x):
            warnings.append(f'{x} 没有克星：所有兵种都打不过它')
    import draw
    from draw import INK, INK2, Svg, fit, tr

    n = len(names)
    cell = 84 if n <= 8 else 60
    name_w = 120
    top = 150
    W = max(640, 40 + name_w + cell * (n + 1) + 40)
    H = top + cell * n + 80
    s = Svg(W, H)
    s.text(32, 46, tr('兵种对打胜率'), 20, INK, bold=True)
    s.text(32, 72, f'{tr("行打列")}  ·  {tr("每边")} {money} {tr("块钱")}  ·  {tr("每一对打")} {games} {tr("场")}', 12.5, INK2)

    def colour(v):  # 50% is a neutral grey; winning goes blue, losing goes red
        lo, mid, hi = (236, 70, 71), (239, 239, 239), (37, 125, 224)
        k = min(1.0, abs(v - .5) * 2)
        end = hi if v >= .5 else lo
        return '#%02x%02x%02x' % tuple(round(m + (e - m) * k) for m, e in zip(mid, end)), k
    x0 = 32 + name_w
    for j, y_ in enumerate(names):
        s.text(x0 + j * cell + cell / 2, top - 14, fit(y_, 12.5, cell - 6), 12.5, INK2, anchor='middle')
    s.text(x0 + n * cell + cell / 2 + 8, top - 14, tr('平均'), 12.5, INK2, anchor='middle', bold=True)
    for i, x in enumerate(names):
        y = top + i * cell
        s.text(32, y + cell / 2, fit(x, 13.5, name_w - 12), 13.5, INK, middle=True, bold=True)
        for j, y_ in enumerate(names):
            v = table[x][y_]
            c, k = colour(v)
            s.rect(x0 + j * cell + 2, y + 2, cell - 4, cell - 4, c, r=8)
            s.text(x0 + j * cell + cell / 2, y + cell / 2, '—' if x == y_ else f'{v:.0%}', 14, '#ffffff' if k > .55 else INK, anchor='middle', middle=True)
        c, k = colour(means[x])
        s.rect(x0 + n * cell + 10, y + 2, cell - 4, cell - 4, c, r=8)
        s.text(x0 + n * cell + 8 + cell / 2, y + cell / 2, f'{means[x]:.0%}', 14, '#ffffff' if k > .55 else INK, anchor='middle', middle=True, bold=True)
    ly = H - 36
    for k_, (v, label) in enumerate(((0.0, tr('总是输')), (.5, tr('五五开')), (1.0, tr('总是赢')))):
        c, _ = colour(v)
        lx = 32 + k_ * 150
        s.rect(lx, ly - 8, 16, 16, c, r=4)
        s.text(lx + 24, ly, label, 12, INK2, middle=True)
    path = out / 'balance.png'
    draw.render(s, path, 1.5)
    return done(f'{len(names)} 个兵种，每一对打 {games} 场，每边 {money} 块钱', table=rows, warnings=warnings, files=[path], pictures=[path])


def economy(a, out):
    """Does a game's income and price curve work? A simple player buying whenever they can."""
    income, growth, cost, cost_up = number(a, 'income', 10), number(a, 'growth', 1.0), number(a, 'cost', 50), number(a, 'cost_up', 1.15)
    minutes = int(number(a, 'minutes', 30))
    gold, level = 0.0, 0
    series = []
    for m in range(minutes * 60):
        gold += (income + growth * level) / 60
        price = cost * cost_up ** level
        if gold >= price:
            gold -= price
            level += 1
        if m % 60 == 0:
            series.append(level)
    gaps = [i for i in range(1, len(series)) if series[i] == series[i - 1]]
    import draw

    marks = []
    if len(series) > 11:
        marks.append((len(series) - 1, series[-1], f'{len(series) - 1} min · {series[-1]} ' + draw.tr('级')))
    half = len(series) // 2
    marks.append((half, series[half], f'{half} min · {series[half]} ' + draw.tr('级')))
    path = out / 'economy.png'
    draw.line_chart(path, [{'name': draw.tr('等级'), 'points': list(enumerate(series)), 'step': True}], title=draw.tr('升级曲线'),
                    sub=f'{draw.tr("每分钟收入")} {income:g} + {growth:g}/{draw.tr("级")}  ·  {draw.tr("第一级价格")} {cost:g}  ·  {draw.tr("每级涨价")} ×{cost_up:g}',
                    xlabel=draw.tr('分钟'), ylabel=draw.tr('等级'), y_zero=True, area=True, marks=marks, h=420)
    warnings = [f'后期太慢：最后十分钟只升了 {series[-1] - series[-11]} 级'] if len(series) > 11 and series[-1] - series[-11] < 2 else []
    return done(f'{minutes} 分钟到 {level} 级，有 {len(gaps)} 分钟一级没升', files=[path], pictures=[path], warnings=warnings)


# --- a film -----------------------------------------------------------------------------------------------------------

def film(a, out):
    """Pictures of a folder, a line of words on each, music under it: a CodeCut project, cut and exported."""
    folder = path_of(a, 'folder')
    items = [p for p in sorted(folder.iterdir()) if p.suffix.lower() in ('.png', '.jpg', '.jpeg')]
    if not items:
        raise Stop('文件夹里没有图片')
    lines = [x.strip() for x in str(a.get('text') or '').splitlines()]
    seconds = number(a, 'seconds', 4)
    size = (1280, 720)
    frames = out / 'slides'
    frames.mkdir(exist_ok=True)
    clips = []
    for i, p in enumerate(items):
        slide = _slide(p, size)
        if i < len(lines) and lines[i]:
            slide.alpha_composite(_caption(lines[i], size))
        path = frames / f'{i:03d}.png'
        slide.convert('RGB').save(path)
        clips.append(path)
    cut = TOOLS / 'codecut' / 'codecut.py'
    if not cut.is_file():
        raise Stop('没有找到 CodeCut')
    project = out / 'film.json'
    project.unlink(missing_ok=True)
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}

    def call(*args):
        res = subprocess.run([sys.executable, str(cut), *args], capture_output=True, env=env, creationflags=0x08000000 if os.name == 'nt' else 0, timeout=900)
        for line in reversed(res.stdout.decode('utf-8', 'replace').splitlines()):
            try:
                return json.loads(line)
            except ValueError:
                continue
        raise Stop(res.stderr.decode('utf-8', 'replace')[-500:] or '没有结果')

    return _assemble(call, project, clips, seconds, a, out)


def _slide(p: Path, size: tuple):
    """A picture on a 16:9 frame: cut to fill when it is about that shape; a tall or narrow one stays whole, over a blurred,
    darkened copy of itself (as phones and TV do), instead of losing its top and bottom."""
    from PIL import ImageEnhance, ImageFilter, ImageOps

    im = Image.open(p)
    try:
        im = ImageOps.exif_transpose(im)
    except (OSError, ValueError, SyntaxError):
        pass
    im = im.convert('RGB')
    W, H = size
    ratio = (im.width / im.height) / (W / H)
    cover = max(W / im.width, H / im.height)
    if .8 <= ratio <= 1.25:
        big = im.resize((round(im.width * cover), round(im.height * cover)), Image.LANCZOS)
        x, y = (big.width - W) // 2, (big.height - H) // 2
        return big.crop((x, y, x + W, y + H)).convert('RGBA')
    back = im.resize((max(W, round(im.width * cover)) // 8 + 1, max(H, round(im.height * cover)) // 8 + 1), Image.BILINEAR)
    back = back.filter(ImageFilter.GaussianBlur(6)).resize((max(W, round(im.width * cover)), max(H, round(im.height * cover))), Image.BICUBIC)
    x, y = (back.width - W) // 2, (back.height - H) // 2
    back = ImageEnhance.Brightness(back.crop((x, y, x + W, y + H))).enhance(.55)
    k = min(W / im.width, H / im.height)
    front = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    back.paste(front, ((W - front.width) // 2, (H - front.height) // 2))
    return back.convert('RGBA')


def _caption(text: str, size: tuple):
    """Words over the lower third: a soft dark fall-off behind them instead of a box, white letters with a faint shadow,
    wrapped to at most two lines and kept inside the TV-safe area."""
    import draw

    W, H = size
    s = draw.Svg(W, H, None)
    fade = s.gradient('fade', [(0, '#000000')], 0, 1)
    s.defs[-1] = ('<linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#000" stop-opacity="0"/>'
                  '<stop offset="1" stop-color="#000" stop-opacity=".62"/></linearGradient>')
    s.rect(0, H * .55, W, H * .45, fade)
    fs = 44
    lines = draw.wrap(text, fs, W * .8, True)
    while len(lines) > 2 and fs > 28:
        fs -= 4
        lines = draw.wrap(text, fs, W * .8, True)
    lines = lines[:2]
    y = H - H * .1 - (len(lines) - 1) * fs * 1.3
    for line in lines:
        s.text(W / 2 + 1.5, y + 2, line, fs, '#000000', anchor='middle', bold=True, opacity=.45)
        s.text(W / 2, y, line, fs, '#ffffff', anchor='middle', bold=True)
        y += fs * 1.3
    return draw.image(s, 1, transparent=True)


def _assemble(call, project, clips, seconds, a, out):
    res = call('init', str(project), '--width', '1280', '--height', '720', '--fps', '30')
    if res.get('ok') is False:
        raise Stop(str(res.get('error')))
    at = 0.0
    for c in clips:
        res = call('add', str(project), 'image', str(c), '--duration', str(seconds))
        if res.get('ok') is False:
            raise Stop(str(res.get('error')))
        at += seconds
    if a.get('music'):
        res = call('add', str(project), 'audio', str(a['music']), '--start', '0', '--duration', str(at))
        if res.get('ok') is False:
            raise Stop(str(res.get('error')))
    target = out / 'film.mp4'
    res = call('render', str(project), '-o', str(target), '--force')
    if res.get('ok') is False or not target.is_file():
        raise Stop(f'导出失败：{res}')
    return done(f'{len(clips)} 个画面，{at:g} 秒', files=[target, project], pictures=[clips[0]])


def _units_text():
    return '步兵|100|12|4|1.0|100\n骑兵|140|18|3|1.6|180\n弓手|60|16|1|1.0|120|5\n重甲|220|10|12|.7|220'


def _film_sample(o):
    d = o / 'pics'
    d.mkdir()
    for i, c in enumerate(('#2f6fed', '#e8702a')):
        Image.new('RGB', (800, 600), c).save(d / f'p{i}.png')
    return {'folder': str(d), 'text': '第一幕\n第二幕', 'seconds': 1}


PLUGINS = [
    Plugin('world', '世界地图', '游戏', '生成地形、河流和城市，给游戏用的高度图和数据', [
        Action('make', '生成', [Field('seed', '种子', 'number', 7), Field('island', '做成岛屿', 'check', False), Field('rivers', '河流数', 'number', 14), Field('cities', '城市数', 'number', 8)], world, sample={'seed': 3, 'island': True})]),
    Plugin('balance', '数值平衡', '游戏', '让兵种成千上万次对打，找出太强太弱；模拟经济曲线', [
        Action('fight', '兵种对打', [Field('units', '名字|生命|攻击|护甲|速度|价格|射程', 'area', _units_text()), Field('games', '每对打几场', 'number', 400)], balance, sample={'units': _units_text(), 'games': 60}),
        Action('economy', '经济曲线', [Field('income', '每分钟收入', 'number', 10), Field('growth', '每级加收入', 'number', 1), Field('cost', '第一级价格', 'number', 50), Field('cost_up', '涨价倍数', 'number', 1.15), Field('minutes', '分钟', 'number', 30)], economy, sample={})]),
    Plugin('film', '短片合成', '游戏', '图片加字幕加音乐，用 CodeCut 导出成 MP4', [
        Action('make', '合成', [Field('folder', '图片文件夹', 'folder'), Field('text', '每张图一句话', 'area'), Field('seconds', '每张几秒', 'number', 4), Field('music', '音乐文件（可空）', 'file')], film, sample={'_setup': _film_sample})]),
]
