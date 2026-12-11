"""Seamless materials made from structure, not from blur (2026-12-10).

Every layer here wraps around: what leaves the right edge comes back on the left, so a texture tiles without a seam.
A material is a colour map, a height map and a normal map (OpenGL convention: green points up), all at their own
resolution: nothing is enlarged.
"""
from __future__ import annotations

import math
import random

from PIL import Image, ImageDraw, ImageFilter


def _smooth(t: float) -> float:
    return t * t * (3 - 2 * t)


def value_noise(size: int, cx: int, cy: int, seed) -> list:
    """Smooth random values on a cx x cy lattice that wraps, sampled at size x size."""
    rnd = random.Random(seed)
    lat = [[rnd.random() for _ in range(cx)] for _ in range(cy)]
    xs = []
    for x in range(size):
        f = x * cx / size
        i = int(f)
        xs.append((i % cx, (i + 1) % cx, _smooth(f - i)))
    out = []
    for y in range(size):
        f = y * cy / size
        j = int(f)
        ty = _smooth(f - j)
        r0, r1 = lat[j % cy], lat[(j + 1) % cy]
        row = []
        for x0, x1, tx in xs:
            a = r0[x0] + (r0[x1] - r0[x0]) * tx
            b = r1[x0] + (r1[x1] - r1[x0]) * tx
            row.append(a + (b - a) * ty)
        out.append(row)
    return out


def fbm(size: int, cx: int, cy: int, octaves: int, seed, gain: float = .5) -> list:
    """Several octaves of value noise, each twice as fine and half as strong, scaled to 0..1."""
    total = [[0.0] * size for _ in range(size)]
    amp = 1.0
    for o in range(octaves):
        layer = value_noise(size, min(cx << o, size), min(cy << o, size), f'{seed}:{o}')
        for y in range(size):
            t, l_ = total[y], layer[y]
            for x in range(size):
                t[x] += l_[x] * amp
        amp *= gain
    return normalize(total)


def normalize(g: list) -> list:
    lo = min(map(min, g))
    hi = max(map(max, g))
    k = 1 / ((hi - lo) or 1)
    return [[(v - lo) * k for v in row] for row in g]


def worley(size: int, n: int, seed, jitter: float = .8, warp=None) -> tuple:
    """Cells around n x n points that wrap: for each pixel the distance to the nearest point (F1), to the second (F2), and
    which cell it is in. warp: (wx, wy, amount) bends the cells, so that their edges curve."""
    rnd = random.Random(seed)
    cs = size / n
    pts = [[((i + .5 + (rnd.random() - .5) * jitter) * cs, (j + .5 + (rnd.random() - .5) * jitter) * cs) for i in range(n)] for j in range(n)]
    f1 = [[0.0] * size for _ in range(size)]
    f2 = [[0.0] * size for _ in range(size)]
    cid = [[0] * size for _ in range(size)]
    for y in range(size):
        for x in range(size):
            if warp:
                wx, wy, amt = warp
                sx, sy = (x + (wx[y][x] - .5) * amt) % size, (y + (wy[y][x] - .5) * amt) % size
            else:
                sx, sy = x, y
            i, j = int(sx / cs), int(sy / cs)
            b1 = b2 = 1e18
            who = 0
            for dj in (-1, 0, 1):
                jj = j + dj
                for di in (-1, 0, 1):
                    ii = i + di
                    px, py = pts[jj % n][ii % n]
                    px += (ii - ii % n) * cs  # the point of a cell beyond the edge, moved round to this side
                    py += (jj - jj % n) * cs
                    d = (px - sx) ** 2 + (py - sy) ** 2
                    if d < b1:
                        b2, b1, who = b1, d, (jj % n) * n + ii % n
                    elif d < b2:
                        b2 = d
            f1[y][x], f2[y][x], cid[y][x] = math.sqrt(b1), math.sqrt(b2), who
    return f1, f2, cid


def mix(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def hexrgb(c: str) -> tuple:
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def to_image(colour: list) -> Image.Image:
    size = len(colour)
    im = Image.new('RGB', (size, size))
    im.putdata([tuple(max(0, min(255, int(v))) for v in px) for row in colour for px in row])
    return im


def height_image(h: list) -> Image.Image:
    size = len(h)
    im = Image.new('L', (size, size))
    im.putdata([max(0, min(255, int(v * 255))) for row in h for v in row])
    return im


def normal_image(h: list, strength: float) -> Image.Image:
    """Normals from the height, wrapping at the edges so that the normal map tiles too. OpenGL: green up."""
    size = len(h)
    data = []
    for y in range(size):
        up, here, down = h[(y - 1) % size], h[y], h[(y + 1) % size]
        for x in range(size):
            dx = (here[(x + 1) % size] - here[(x - 1) % size]) * strength
            dy = (down[x] - up[x]) * strength
            nx, ny, nz = -dx, dy, 1.0
            k = 1 / math.sqrt(nx * nx + ny * ny + nz * nz)
            data.append((int((nx * k + 1) * 127.5), int((ny * k + 1) * 127.5), int((nz * k + 1) * 127.5)))
    im = Image.new('RGB', (size, size))
    im.putdata(data)
    return im


def lit(colour: Image.Image, normal: Image.Image) -> Image.Image:
    """The colour lit from the upper left by the normal map: what the material looks like in a scene."""
    lx, ly, lz = -.5, .55, .67
    k = 1 / math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx * k, ly * k, lz * k
    out = []
    for (r, g, b), (nr, ng, nb) in zip(colour.getdata(), normal.getdata()):
        nx, ny, nz = nr / 127.5 - 1, ng / 127.5 - 1, nb / 127.5 - 1
        d = max(0.0, nx * lx + ny * ly + nz * lz)
        s = .42 + .78 * d
        out.append((min(255, int(r * s)), min(255, int(g * s)), min(255, int(b * s))))
    im = Image.new('RGB', colour.size)
    im.putdata(out)
    return im


# --- the materials ------------------------------------------------------------------------------------------------------------

def stone(size, seed):
    """Fieldstones set in mortar: each stone its own shade, rounded at the edges, rough on top."""
    rnd = random.Random(f'stone:{seed}')
    f1, f2, cid = worley(size, 6, f'{seed}:cells', .85)
    rough = fbm(size, 8, 8, 5, f'{seed}:rough')
    big = fbm(size, 3, 3, 3, f'{seed}:big')
    tones = [hexrgb(c) for c in ('#8b8378', '#9a9285', '#7d776e', '#a39a8b', '#857e74', '#918a80', '#6f6a62')]
    tint = {}
    mortar = hexrgb('#5b564f')
    colour, height = [], []
    for y in range(size):
        crow, hrow = [], []
        for x in range(size):
            e = f2[y][x] - f1[y][x]
            c = cid[y][x]
            if c not in tint:
                tint[c] = (rnd.choice(tones), rnd.uniform(-.06, .06))
            base, lift = tint[c]
            m = _smooth(min(1.0, max(0.0, (e - 2.5) / 7)))
            dome = _smooth(min(1.0, e / 30))
            r_ = rough[y][x]
            h = m * (.55 + .3 * dome + lift) + r_ * .12 * m + (1 - m) * (.08 + r_ * .08)
            shade = .82 + .3 * r_ + .1 * (big[y][x] - .5)
            stone_c = tuple(v * shade for v in base)
            crow.append(mix(mortar, stone_c, m))
            hrow.append(h)
        colour.append(crow)
        height.append(hrow)
    return colour, height, 5.0


def brick(size, seed):
    """Bricks in a running bond: every brick a little different, mortar set back, edges worn."""
    rnd = random.Random(f'brick:{seed}')
    rows, cols = 16, 4  # a brick is size/4 wide and size/16 tall, about 4 to 1 like a real one
    bw, bh = size / cols, size / rows
    rough = fbm(size, 16, 16, 4, f'{seed}:rough')
    stain = fbm(size, 4, 4, 3, f'{seed}:stain')
    tones = [hexrgb(c) for c in ('#9c4a33', '#a85a3f', '#8e432f', '#b0644a', '#93503a', '#7f3e2c')]
    shade = {(i, j): (rnd.choice(tones), rnd.uniform(.88, 1.08)) for j in range(rows) for i in range(cols)}
    mortar = hexrgb('#b8afa3')
    gap = 3.2
    colour, height = [], []
    for y in range(size):
        j = int(y / bh)
        fy = y - j * bh
        off = bw / 2 if j % 2 else 0
        crow, hrow = [], []
        for x in range(size):
            xx = (x + off) % size
            i = int(xx / bw)
            fx = xx - i * bw
            e = min(fx, bw - fx, fy, bh - fy)  # distance to the brick's edge
            r_ = rough[y][x]
            m = _smooth(min(1.0, max(0.0, (e - gap / 2 + (r_ - .5) * 2.4) / 2.2)))
            base, k = shade[(i, j)]
            s = k * (.86 + .26 * r_) * (.92 + .16 * stain[y][x])
            crow.append(mix(tuple(v * (.85 + .2 * r_) for v in mortar), tuple(v * s for v in base), m))
            hrow.append(m * (.62 + .25 * r_) + (1 - m) * (.1 + .1 * r_))
        colour.append(crow)
        height.append(hrow)
    return colour, height, 4.0


def wood(size, seed):
    """Floor planks: grain running along each plank, rings that drift, a dark seam between planks and an end joint."""
    rnd = random.Random(f'wood:{seed}')
    planks = 4
    pw = size / planks
    warp = fbm(size, 2, 6, 3, f'{seed}:warp')
    fibre = fbm(size, 96, 3, 3, f'{seed}:fibre')  # fine and long: wood fibres run the length of the plank
    spots = fbm(size, 6, 6, 3, f'{seed}:spots')
    light, dark = hexrgb('#c49a6c'), hexrgb('#8a5a35')
    # each board is cut from a log: its rings are arches round a pith that sits somewhere across it (or beside it: straight grain)
    looks = [(rnd.uniform(.82, 1.12), rnd.uniform(9, 15), rnd.uniform(.15, .85) * pw, rnd.uniform(0, size), rnd.uniform(0, size), rnd.uniform(.3, .5))
             for _ in range(planks)]
    colour, height = [], []
    for y in range(size):
        crow, hrow = [], []
        for x in range(size):
            i = int(x / pw)
            k, spacing, pith, cy, joint, stretch = looks[i]
            fx = x - i * pw
            dj = min(abs(y - joint), size - abs(y - joint))  # end joint: where two boards meet
            seam = min(fx, pw - fx)
            along = size / math.tau * math.sin(math.tau * (y - cy) / size)  # a distance along the board that wraps
            d = math.sqrt((fx - pith) ** 2 + (along * stretch) ** 2) + warp[y][x] * 9
            ring = .5 + .5 * math.sin(d / spacing * math.tau)
            ring = ring ** 3
            grain = ring * .55 + fibre[y][x] * .45
            c = mix(light, dark, grain * .9)
            c = tuple(v * k * (.92 + .16 * spots[y][x]) for v in c)
            edge = _smooth(min(1.0, seam / 2.2)) * _smooth(min(1.0, dj / 1.6))
            crow.append(tuple(v * (.35 + .65 * edge) for v in c))
            hrow.append(edge * (.6 + .05 * ring + .1 * fibre[y][x]))
        colour.append(crow)
        height.append(hrow)
    return colour, height, 3.0


def grass(size, seed):
    """Thousands of blades over dark soil, drawn twice as large and shrunk; each blade near an edge is drawn again on the other side."""
    rnd = random.Random(f'grass:{seed}')
    k = 2
    S = size * k
    col = Image.new('RGB', (S, S), (44, 58, 28))
    hgt = Image.new('L', (S, S), 20)
    dc, dh = ImageDraw.Draw(col), ImageDraw.Draw(hgt)
    greens = [hexrgb(c) for c in ('#3f6b26', '#4f7d2e', '#5e8c36', '#6f9a3c', '#7fa748', '#8db152', '#56782b', '#a3b85e')]
    for n in range(int(size * size / 22)):
        x, y = rnd.uniform(0, S), rnd.uniform(0, S)
        length = rnd.uniform(14, 34) * k
        ang = math.radians(-90 + rnd.gauss(0, 22))
        bend = rnd.gauss(0, .35)
        wid = rnd.uniform(1.6, 3.2) * k
        depth = n / (size * size / 22)  # later blades lie on top: lighter and higher
        c = mix(rnd.choice(greens), (170, 190, 110), depth * .25)
        tip = (x + math.cos(ang) * length, y + math.sin(ang) * length)
        mid = (x + math.cos(ang + bend) * length * .5, y + math.sin(ang + bend) * length * .5)
        nx, ny = -math.sin(ang) * wid / 2, math.cos(ang) * wid / 2
        poly = [(x - nx, y - ny), (mid[0] - nx * .7, mid[1] - ny * .7), tip, (mid[0] + nx * .7, mid[1] + ny * .7), (x + nx, y + ny)]
        for ox in (-S, 0, S):
            for oy in (-S, 0, S):
                if ox or oy:
                    if not any(-40 * k <= px + ox <= S + 40 * k and -40 * k <= py + oy <= S + 40 * k for px, py in poly):
                        continue
                p = [(px + ox, py + oy) for px, py in poly]
                dc.polygon(p, fill=tuple(int(v) for v in c))
                dh.polygon(p, fill=int(60 + 190 * depth))
    col = col.resize((size, size), Image.LANCZOS)
    hgt = hgt.resize((size, size), Image.LANCZOS).filter(ImageFilter.GaussianBlur(.6))
    colour = [[col.getpixel((x, y)) for x in range(size)] for y in range(size)]
    height = [[hgt.getpixel((x, y)) / 255 for x in range(size)] for y in range(size)]
    return colour, height, 2.5


def sand(size, seed):
    """Wind ripples across the sand, bent by the ground, with grains on top."""
    warp = fbm(size, 3, 3, 3, f'{seed}:warp')
    big = fbm(size, 2, 2, 3, f'{seed}:big')
    rnd = random.Random(f'sand:{seed}')
    lo, hi = hexrgb('#c2a171'), hexrgb('#e8d3a6')
    colour, height = [], []
    for y in range(size):
        crow, hrow = [], []
        for x in range(size):
            t = (y / size * 14 + x / size * 2 + warp[y][x] * 2.2)
            ripple = .5 + .5 * math.sin(t * math.tau)
            ripple = ripple ** 1.6
            grain = rnd.random()
            h = .45 * ripple + .35 * big[y][x] + .2 * grain * .5
            c = mix(lo, hi, .35 + .45 * ripple * .7 + .3 * big[y][x] - .15)
            c = tuple(v * (.95 + .1 * grain) for v in c)
            crow.append(c)
            hrow.append(h)
        colour.append(crow)
        height.append(hrow)
    return colour, height, 2.0


def water(size, seed):
    """Light caught by ripples: a web of caustics bent by the swell, thin where it is faint, over deep and shallow blue."""
    wx, wy = fbm(size, 3, 3, 3, f'{seed}:wx'), fbm(size, 3, 3, 3, f'{seed}:wy')
    f1, f2, _ = worley(size, 8, f'{seed}:cells', 1.0, (wx, wy, size * .22))
    swell = fbm(size, 3, 3, 4, f'{seed}:swell')
    fade = fbm(size, 5, 5, 3, f'{seed}:fade')
    deep, shallow, glint = hexrgb('#0d4466'), hexrgb('#2b8db0'), hexrgb('#e2f6fb')
    colour, height = [], []
    for y in range(size):
        crow, hrow = [], []
        for x in range(size):
            e = f2[y][x] - f1[y][x]
            web = math.exp(-e / (1.6 + 2.4 * fade[y][x])) * (.45 + .55 * fade[y][x])
            c = mix(deep, shallow, swell[y][x] * .75 + .25 * (1 - math.exp(-e / 14)))
            c = mix(c, glint, web * .85)
            crow.append(c)
            hrow.append(.6 * swell[y][x] + .3 * (1 - math.exp(-e / 12)))
        colour.append(crow)
        height.append(hrow)
    return colour, height, 1.6


def cloud(size, seed):
    g = fbm(size, 4, 4, 6, f'{seed}:cloud', .55)
    sky, white = hexrgb('#6f9fd8'), hexrgb('#fbfcfe')
    colour = [[mix(sky, white, _smooth(min(1.0, max(0.0, (v - .32) / .5)))) for v in row] for row in g]
    return colour, g, 1.5


KINDS = {'石头': stone, '砖墙': brick, '木头': wood, '草地': grass, '沙子': sand, '水面': water, '云': cloud}
