"""Numbers and thinking: exact maths, circuits, logic, physics, plans, spreadsheets, notes."""
from __future__ import annotations

import ast
from datetime import date, timedelta
from fractions import Fraction
import itertools
import json
import math
from pathlib import Path
import re
import zipfile
from xml.sax.saxutils import escape

from kit import Action, Field, Plugin, Stop, done, need, number, path_of

OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b, ast.Pow: lambda a, b: a ** b, ast.Mod: lambda a, b: a % b, ast.FloorDiv: lambda a, b: a // b}
FUNCS = {k: getattr(math, k) for k in ('sin', 'cos', 'tan', 'sqrt', 'log', 'log10', 'exp', 'floor', 'ceil', 'radians', 'degrees', 'asin', 'acos', 'atan')} | {'abs': abs, 'round': round, 'max': max, 'min': min}
NAMES = {'pi': math.pi, 'e': math.e}


def _value(node, names):
    if isinstance(node, ast.Expression):
        return _value(node.body, names)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return Fraction(str(node.value)) if isinstance(node.value, float) else node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        a, b = _value(node.left, names), _value(node.right, names)
        if isinstance(node.op, ast.Pow) and isinstance(a, Fraction) and b != int(b):
            a = float(a)
        if isinstance(node.op, ast.Pow) and isinstance(b, Fraction) and b.denominator == 1:
            b = int(b)
        if isinstance(node.op, ast.Pow) and abs(float(b)) > 4096:
            raise Stop('指数太大了')
        if isinstance(node.op, ast.Div) and isinstance(a, int):
            a = Fraction(a)
        return OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _value(node.operand, names)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.Name) and node.id in names:
        return names[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS:
        return FUNCS[node.func.id](*[float(_value(x, names)) for x in node.args])
    raise Stop(f'不认识：{ast.unparse(node) if isinstance(node, ast.AST) else node}')


def evaluate(text: str, names: dict | None = None):
    try:
        tree = ast.parse(text.strip().replace('^', '**').replace('×', '*').replace('÷', '/'), mode='eval')
    except SyntaxError as e:
        raise Stop(f'算式写错了：{text}') from e
    try:
        return _value(tree, {**NAMES, **(names or {})})
    except ZeroDivisionError as e:
        raise Stop('除以零了') from e


def calc(a, out):
    """Fractions stay exact: 1/3 + 1/6 is 1/2, not 0.5000000001."""
    lines = []
    names = {}
    for line in str(need(a, 'text', '算式')).splitlines():
        if not line.strip():
            continue
        m = re.match(r'^\s*([A-Za-z_一-鿿]\w*)\s*=(?!=)(.+)$', line)
        v = evaluate(m.group(2) if m else line, names)
        if m:
            names[m.group(1)] = v
        shown = f'{v}' + (f'  ≈ {float(v):.10g}' if isinstance(v, Fraction) and v.denominator != 1 else '')
        lines.append(f'{line.strip()}  =  {shown}')
    return done(*lines)


def plot(a, out):
    """One or more functions of x (separate them with ;), with axes, the zeros and the highest and lowest points marked."""
    import draw

    exprs = [e.strip() for e in re.split(r'[;；\n]', str(need(a, 'expr', '函数'))) if e.strip()][:6]
    lo, hi = number(a, 'from', -10), number(a, 'to', 10)
    if hi <= lo:
        raise Stop('右端要大于左端')
    n = 800
    series, said, every_y = [], [], []
    for expr in exprs:
        try:
            tree = ast.parse(expr.replace('^', '**').removeprefix('y=').removeprefix('y ='), mode='eval')
        except SyntaxError as e:
            raise Stop(f'算式写错了：{expr}') from e
        pts = []
        for i in range(n + 1):
            x = lo + (hi - lo) * i / n
            try:
                y = float(_value(tree, {**NAMES, 'x': x}))
            except (ValueError, ZeroDivisionError, OverflowError, TypeError, Stop):
                y = math.nan
            pts.append((x, y if math.isfinite(y) else math.nan))
        good = [p for p in pts if math.isfinite(p[1])]
        if not good:
            raise Stop(f'{expr} 在这个区间里算不出值')
        series.append({'name': f'y = {expr}', 'points': pts})
        every_y += [p[1] for p in good]
        top, bottom = max(good, key=lambda p: p[1]), min(good, key=lambda p: p[1])
        steps = sorted(abs(y1 - y0) for (_, y0), (_, y1) in zip(pts, pts[1:]) if math.isfinite(y0) and math.isfinite(y1))
        usual = steps[len(steps) // 2] if steps else 0
        # a sign change is a zero only where the curve moves as it usually does: across a pole (tan at π/2) it leaps
        zeros = [round(x0 - y0 * (x1 - x0) / (y1 - y0), 4) if y1 != y0 else x0 for (x0, y0), (x1, y1) in zip(pts, pts[1:])
                 if math.isfinite(y0) and math.isfinite(y1) and (y0 == 0 or y0 * y1 < 0) and abs(y1 - y0) <= max(usual * 20, 1e-12)]
        said.append(f'y = {expr}：最高 ({top[0]:.4g}, {top[1]:.4g})，最低 ({bottom[0]:.4g}, {bottom[1]:.4g})'
                    + (f'，过零点 x ≈ {", ".join(f"{z:g}" for z in zeros[:8])}' if zeros else '，没有过零点'))
    ys = sorted(every_y)
    ylo, yhi = ys[len(ys) // 100], ys[-1 - len(ys) // 100]  # a pole (tan, 1/x) must not flatten the rest
    if yhi == ylo:
        ylo, yhi = ylo - 1, yhi + 1
    span = yhi - ylo
    for se in series:  # a jump across the whole picture is a pole: the line breaks there
        pts = se['points']
        broken = [pts[0]]
        for p0, p1 in zip(pts, pts[1:]):
            if math.isfinite(p0[1]) and math.isfinite(p1[1]) and abs(p1[1] - p0[1]) > span * .8:
                broken.append((p1[0], math.nan))
            broken.append(p1)
        se['points'] = broken
    marks = []
    if len(series) == 1:
        good = [p for p in series[0]['points'] if math.isfinite(p[1]) and ylo <= p[1] <= yhi]
        if good:
            top = max(good, key=lambda p: p[1])
            marks.append((top[0], top[1], f'({top[0]:.3g}, {top[1]:.3g})'))
    path = out / 'plot.png'
    draw.line_chart(path, series, svg_path=out / 'plot.svg', title=' ,  '.join(s['name'] for s in series) if len(series) == 1 else draw.tr('函数图像'),
                    sub=f'x ∈ [{lo:g}, {hi:g}]', xlabel='x', ylabel='y', ylim=(ylo - span * .06, yhi + span * .06), xlim=(lo, hi), marks=marks)
    return done(*said, files=[path, out / 'plot.svg'], pictures=[path])


UNITS = {'长度': {'米': 1, '千米': 1000, '厘米': .01, '毫米': .001, '英寸': .0254, '英尺': .3048, '英里': 1609.344, '市尺': 1 / 3}, '重量': {'千克': 1, '克': .001, '吨': 1000, '斤': .5, '磅': .45359237, '盎司': .0283495},
         '面积': {'平方米': 1, '平方千米': 1e6, '亩': 666.667, '公顷': 1e4, '平方英尺': .092903}, '时间': {'秒': 1, '分': 60, '小时': 3600, '天': 86400}, '容量': {'升': 1, '毫升': .001, '加仑': 3.78541}, '数据': {'字节': 1, 'KB': 1024, 'MB': 1024 ** 2, 'GB': 1024 ** 3, 'TB': 1024 ** 4}}


def units(a, out):
    v = number(a, 'value', 1)
    src, dst = str(need(a, 'from', '原单位')), str(need(a, 'to', '目标单位'))
    if {src, dst} <= {'摄氏', '华氏', '开尔文'}:
        c = {'摄氏': v, '华氏': (v - 32) / 1.8, '开尔文': v - 273.15}[src]
        return done(f'{v:g} {src} = {({"摄氏": c, "华氏": c * 1.8 + 32, "开尔文": c + 273.15}[dst]):.6g} {dst}')
    for table in UNITS.values():
        if src in table and dst in table:
            return done(f'{v:g} {src} = {v * table[src] / table[dst]:.8g} {dst}')
    raise Stop('这两个单位换算不了。有：' + '；'.join('、'.join(t) for t in UNITS.values()))


# --- circuits ----------------------------------------------------------------------------------------------------------

def _solve(m: list, b: list) -> list:
    n = len(m)
    a = [row[:] + [b[i]] for i, row in enumerate(m)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(a[r][i]))
        if abs(a[p][i]) < 1e-12:
            raise Stop('电路解不出来：有节点悬空，或者电压源成了回路')
        a[i], a[p] = a[p], a[i]
        for r in range(n):
            if r != i:
                k = a[r][i] / a[i][i]
                for c in range(i, n + 1):
                    a[r][c] -= k * a[i][c]
    return [a[i][n] / a[i][i] for i in range(n)]


def _parts(text: str) -> list:
    out = []
    for line in text.splitlines():
        p = line.split()
        if len(p) >= 4:
            scale = {'k': 1e3, 'M': 1e6, 'm': 1e-3, 'u': 1e-6, 'n': 1e-9}
            v = p[3]
            value = float(v[:-1]) * scale[v[-1]] if v[-1] in scale else float(v)
            out.append((p[0], p[1], p[2], value))
    if not out:
        raise Stop('一行一个元件：R1 a b 1k（节点 0 是地）')
    return out


def circuit(a, out):
    """Modified nodal analysis, the method SPICE uses. R1 a b 1k · V1 a 0 5 · I1 a 0 1m."""
    parts = _parts(str(need(a, 'text', '电路')))
    nodes = sorted({n for _, x, y, _ in parts for n in (x, y)} - {'0'})
    if '0' not in {n for _, x, y, _ in parts for n in (x, y)}:
        raise Stop('要有一个节点 0 作为地')
    sources = [p for p in parts if p[0][0].upper() == 'V']
    size = len(nodes) + len(sources)
    G = [[0.0] * size for _ in range(size)]
    b = [0.0] * size
    at = {n: i for i, n in enumerate(nodes)}
    for name, x, y, v in parts:
        i, j = at.get(x), at.get(y)
        kind = name[0].upper()
        if kind == 'R':
            g = 1 / v
            if i is not None:
                G[i][i] += g
            if j is not None:
                G[j][j] += g
            if i is not None and j is not None:
                G[i][j] -= g
                G[j][i] -= g
        elif kind == 'I':
            if i is not None:
                b[i] -= v
            if j is not None:
                b[j] += v
        elif kind == 'V':
            k = len(nodes) + sources.index((name, x, y, v))
            if i is not None:
                G[i][k] += 1
                G[k][i] += 1
            if j is not None:
                G[j][k] -= 1
                G[k][j] -= 1
            b[k] = v
        else:
            raise Stop(f'{name}：这里只算电阻 R、电压源 V、电流源 I')
    x = _solve(G, b)
    volts = {n: x[at[n]] for n in nodes}
    volts['0'] = 0.0
    rows = [['元件', '电压 V', '电流 mA', '功率 mW']]
    for name, n1, n2, v in parts:
        dv = volts[n1] - volts[n2]
        if name[0].upper() == 'R':
            i = dv / v
        elif name[0].upper() == 'V':
            i = x[len(nodes) + sources.index((name, n1, n2, v))]
        else:
            i = v
        rows.append([name, f'{dv:.4g}', f'{i * 1000:.4g}', f'{abs(dv * i) * 1000:.4g}'])
    return done('节点电压：' + '，'.join(f'{k}={v:.4g} V' for k, v in sorted(volts.items()) if k != '0'), table=rows)


def rc(a, out):
    """A capacitor charging through a resistor, then let go: the voltage over time, with τ and 5τ marked."""
    import draw

    r, c, v = number(a, 'r', 1000), number(a, 'c', 1e-6), number(a, 'v', 5)
    if r <= 0 or c <= 0:
        raise Stop('电阻和电容要大于零')
    tau = r * c
    unit, k = (('s', 1) if tau >= .5 else ('ms', 1e3) if tau >= 5e-4 else ('µs', 1e6))
    end = 6 * tau
    charge = [(i * end / 400 * k, v * (1 - math.exp(-(i * end / 400) / tau))) for i in range(401)]
    current = [(x, v / r * math.exp(-(x / k) / tau) * 1e3) for x, _ in charge]
    path = out / 'rc.png'
    draw.line_chart(path, [{'name': draw.tr('电容电压'), 'points': charge}], title=draw.tr('RC 充电'),
                    sub=f'R = {draw.si(r, "Ω")}  ·  C = {draw.si(c, "F")}  ·  V = {v:g} V  ·  τ = RC = {tau * k:.4g} {unit}',
                    xlabel=draw.tr('时间') + f' ({unit})', ylabel=draw.tr('电压') + ' (V)', y_zero=True, area=True,
                    hlines=[(v, draw.tr('电源') + f' {v:g} V')], vlines=[(tau * k, '1τ'), (5 * tau * k, '5τ')],
                    marks=[(tau * k, v * (1 - math.exp(-1)), f'63.2% · {v * (1 - math.exp(-1)):.3g} V'), (5 * tau * k, v * (1 - math.exp(-5)), f'99.3% · {v * (1 - math.exp(-5)):.3g} V')])
    ipath = out / 'rc_current.png'
    draw.line_chart(ipath, [{'name': draw.tr('电流'), 'points': current, 'colour': draw.ORANGE}], title=draw.tr('充电电流'),
                    sub=f'I₀ = V / R = {v / r * 1e3:.4g} mA', xlabel=draw.tr('时间') + f' ({unit})', ylabel=draw.tr('电流') + ' (mA)', y_zero=True, h=360,
                    vlines=[(tau * k, '1τ')], marks=[(tau * k, v / r * 1e3 * math.exp(-1), f'36.8% · {v / r * 1e3 * math.exp(-1):.3g} mA')])
    return done(f'τ = {tau * k:.4g} {unit}，一个 τ 后 {v * (1 - math.exp(-1)):.3g} V（63.2%），5τ = {5 * tau * k:.4g} {unit} 后 99.3%',
                f'起始电流 {v / r * 1e3:.4g} mA，电容最后存了 {.5 * c * v * v:.3g} J', files=[path, ipath], pictures=[path, ipath])


# --- logic ------------------------------------------------------------------------------------------------------------

def _logic_parse(text: str):
    """Tighter to looser: not, and, or, ->, <->. A statement becomes nested tuples."""
    tokens = re.findall(r'<->|->|\(|\)|[A-Za-z_一-鿿]\w*', text)
    if ''.join(tokens) != re.sub(r'\s+', '', text):
        raise Stop('只认识 and or not，-> 表示推出，<-> 表示等价')
    at = [0]

    def peek():
        return tokens[at[0]] if at[0] < len(tokens) else None

    def take():
        at[0] += 1
        return tokens[at[0] - 1]

    def atom():
        t = peek()
        if t is None:
            raise Stop('命题没写完')
        take()
        if t == 'not':
            return ('not', atom())
        if t == '(':
            inner = iff()
            if peek() != ')':
                raise Stop('括号没有配对')
            take()
            return inner
        if t in (')', '->', '<->', 'and', 'or'):
            raise Stop(f'这里不该是 {t}')
        return ('var', t)

    def conj():
        left = atom()
        while peek() == 'and':
            take()
            left = ('and', left, atom())
        return left

    def disj():
        left = conj()
        while peek() == 'or':
            take()
            left = ('or', left, conj())
        return left

    def impl():
        left = disj()
        if peek() == '->':
            take()
            return ('imp', left, impl())
        return left

    def iff():
        left = impl()
        while peek() == '<->':
            take()
            left = ('iff', left, impl())
        return left

    tree = iff()
    if peek() is not None:
        raise Stop(f'多了 {peek()}')
    return tree


def _logic_eval(t, env):
    kind = t[0]
    if kind == 'var':
        return env[t[1]]
    if kind == 'not':
        return not _logic_eval(t[1], env)
    a, b = _logic_eval(t[1], env), _logic_eval(t[2], env)
    return {'and': a and b, 'or': a or b, 'imp': (not a) or b, 'iff': a == b}[kind]


def _logic_vars(t) -> set:
    return {t[1]} if t[0] == 'var' else set().union(*[_logic_vars(x) for x in t[1:]])


def logic(a, out):
    """Is a statement always true? A truth table does not guess: it checks every case and shows a counterexample."""
    text = str(need(a, 'text', '命题')).replace('∧', ' and ').replace('∨', ' or ').replace('¬', ' not ').replace('→', '->').replace('↔', '<->')
    tree = _logic_parse(text)
    names = sorted(_logic_vars(tree))
    if len(names) > 14:
        raise Stop('变量太多了，最多 14 个')
    rows = [[*names, '结果']]
    bad = None
    trues = 0
    for values in itertools.product((False, True), repeat=len(names)):
        env = dict(zip(names, values))
        v = _logic_eval(tree, env)
        trues += v
        if len(rows) <= 32:
            rows.append(['真' if x else '假' for x in values] + ['真' if v else '假'])
        if not v and bad is None:
            bad = env
    total = 2 ** len(names)
    if bad is None:
        verdict = f'恒真：{total} 种情况全部成立'
    elif trues == 0:
        verdict = '恒假：没有一种情况成立'
    else:
        verdict = f'不总成立，反例：{"，".join(f"{k}={"真" if v else "假"}" for k, v in bad.items())}'
    return done(verdict, table=rows)


# --- physics ----------------------------------------------------------------------------------------------------------

def _gif(frames, out, name, still_at: int = -1):
    """Frames (PIL images) as a looping GIF with one shared palette, so that colours do not flicker from frame to frame."""
    from PIL import Image

    path = out / name
    sheet = Image.new('RGB', (frames[0].width, frames[0].height * min(len(frames), 6)))
    for i, f in enumerate(frames[::max(1, len(frames) // 6)][:6]):
        sheet.paste(f.convert('RGB'), (0, i * frames[0].height))
    pal = sheet.quantize(96, method=Image.Quantize.MEDIANCUT)
    q = [f.convert('RGB').quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
    q[0].save(path, save_all=True, append_images=q[1:], duration=40, loop=0, optimize=False)
    still = out / (Path(name).stem + '.png')
    frames[still_at].convert('RGB').save(still)
    return path, still


def _rk4(f, s, dt):
    k1 = f(s)
    k2 = f(tuple(a_ + dt / 2 * b for a_, b in zip(s, k1)))
    k3 = f(tuple(a_ + dt / 2 * b for a_, b in zip(s, k2)))
    k4 = f(tuple(a_ + dt * b for a_, b in zip(s, k3)))
    return tuple(a_ + dt / 6 * (p + 2 * q + 2 * r_ + t_) for a_, p, q, r_, t_ in zip(s, k1, k2, k3, k4))


def throw(a, out):
    """A throw with air resistance, stepped by Runge-Kutta, drawn to scale beside the same throw without air (the textbook parabola)."""
    import draw

    v0, deg, drag = number(a, 'speed', 30), number(a, 'angle', 45), number(a, 'drag', .02)
    if v0 <= 0 or not 0 < deg < 90:
        raise Stop('速度要大于零，角度在 0 到 90 度之间')
    g, dt = 9.81, .005

    def fly(k):
        def f(s):
            x, y, vx, vy = s
            sp = math.hypot(vx, vy)
            return (vx, vy, -k * sp * vx, -g - k * sp * vy)
        s = (0.0, 0.0, v0 * math.cos(math.radians(deg)), v0 * math.sin(math.radians(deg)))
        path = [(0.0, s)]
        t_ = 0.0
        while len(path) < 400000:
            n = _rk4(f, s, dt)
            t_ += dt
            if n[1] < 0:  # land exactly: the last step cut where it crosses the ground
                k_ = s[1] / (s[1] - n[1])
                n = tuple(p + (q - p) * k_ for p, q in zip(s, n))
                path.append((t_ - dt + dt * k_, n))
                break
            s = n
            path.append((t_, s))
        return path

    real, bare = fly(drag), fly(0.0)
    reach, flight = real[-1][1][0], real[-1][0]
    top = max(real, key=lambda p: p[1][1])
    impact = math.hypot(real[-1][1][2], real[-1][1][3])
    xmax = max(reach, bare[-1][1][0]) * 1.04
    ymax = max(p[1][1] for p in bare) * 1.15
    ref = {'name': draw.tr('没有空气'), 'points': [(p[1][0], p[1][1]) for p in bare[::20]] + [(bare[-1][1][0], 0)], 'colour': draw.INK3, 'dash': '5 5'}
    frames = []
    tall = int(min(620, max(340, 190 + 760 * ymax / xmax)))  # drawn to scale: the picture is as tall as the throw needs
    count = 72
    for i in range(count + 1):
        k = min(len(real) - 1, round(i / count * (len(real) - 1)))
        trail = [(p[1][0], p[1][1]) for p in real[:k + 1:15]] + [(real[k][1][0], real[k][1][1])]
        last = i == count
        svg = draw.line_svg([ref, {'name': draw.tr('有空气阻力'), 'points': trail, 'colour': draw.BLUE}], title=draw.tr('抛体运动'),
                            sub=f'v₀ = {v0:g} m/s  ·  {deg:g}°  ·  {draw.tr("阻力系数")} {drag:g}  ·  t = {real[k][0]:.2f} s',
                            xlabel=draw.tr('距离') + ' (m)', ylabel=draw.tr('高度') + ' (m)', w=900, h=tall, xlim=(0, xmax), ylim=(0, ymax), equal=True, labels=False,
                            dots=[(real[k][1][0], real[k][1][1], 7, draw.ORANGE)],
                            marks=[(top[1][0], top[1][1], f'{draw.tr("最高")} {top[1][1]:.1f} m'), (reach, 0, f'{reach:.1f} m')] if last else [])
        frames.append(draw.image(svg, 1))
    frames += [frames[-1]] * 25  # rest on the result before it starts again
    gif, still = _gif(frames, out, 'throw.gif')
    return done(f'飞了 {reach:.1f} 米，最高 {top[1][1]:.1f} 米，用时 {flight:.2f} 秒，落地速度 {impact:.1f} m/s',
                f'没有空气时：{bare[-1][1][0]:.1f} 米，最高 {max(p[1][1] for p in bare):.1f} 米，用时 {bare[-1][0]:.2f} 秒', files=[gif, still], pictures=[still])


def pendulum(a, out):
    """A pendulum swinging with the full equation (sin θ, not θ), beside the curve of its angle over time."""
    import draw
    from draw import INK, INK2, INK3, Svg

    L, start, damp = number(a, 'length', 1), number(a, 'angle', 40), number(a, 'damp', .1)
    if L <= 0 or not 0 < abs(start) < 180:
        raise Stop('长度要大于零，角度在 0 到 180 度之间')
    g, dt, T = 9.81, .002, 10.0
    s = (math.radians(start), 0.0)
    f = lambda s: (s[1], -g / L * math.sin(s[0]) - damp * s[1])  # noqa: E731
    hist, crossings = [(0.0, s[0])], []
    t_ = 0.0
    while t_ < T:
        n = _rk4(f, s, dt)
        t_ += dt
        if s[0] > 0 >= n[0]:
            crossings.append(t_ - dt + dt * s[0] / (s[0] - n[0]))
        s = n
        hist.append((t_, s[0]))
    small = 2 * math.pi * math.sqrt(L / g)
    period = crossings[1] - crossings[0] if len(crossings) > 1 else small
    frames = []
    count = 120
    amp = max(abs(h[1]) for h in hist)
    for i in range(count + 1):
        k = round(i / count * (len(hist) - 1))
        tt, th = hist[k]
        chart = draw.line_svg([{'name': 'θ', 'points': [(h[0], math.degrees(h[1])) for h in hist[:k + 1:10]] + [(tt, math.degrees(th))]}],
                              title='', xlabel=draw.tr('时间') + ' (s)', ylabel=draw.tr('角度') + ' (°)', w=560, h=430, xlim=(0, T),
                              ylim=(-math.degrees(amp) * 1.15, math.degrees(amp) * 1.15), dots=[(tt, math.degrees(th), 5, draw.BLUE)])
        sv = Svg(980, 430)
        sv.text(32, 40, draw.tr('单摆'), 17, INK, bold=True)
        sv.text(32, 64, f'L = {L:g} m  ·  θ₀ = {start:g}°  ·  {draw.tr("周期")} {period:.3f} s', 12.5, INK2)
        px, py, rr = 210, 110, 250
        sv.rect(px - 50, py - 6, 100, 6, '#d5dae1', r=2)
        sv.line(px, py, px, py + rr + 20, INK3, 1, dash='3 5')
        arc = math.radians(start)
        sv.path(f'M{px + rr * math.sin(-arc):.1f} {py + rr * math.cos(arc):.1f}A{rr} {rr} 0 0 0 {px + rr * math.sin(arc):.1f} {py + rr * math.cos(arc):.1f}', '#dfe3e8', 1.4, dash='4 5')
        bx, by = px + rr * math.sin(th), py + rr * math.cos(th)
        sv.line(px, py, bx, by, '#3a3f47', 2.2, cap='round')
        sv.circle(px, py, 4.5, '#3a3f47')
        sv.circle(bx, by, 19, '#ffffff')
        sv.circle(bx, by, 16, draw.BLUE)
        sv.text(px + 14, py + 48, f'θ = {math.degrees(th):+.1f}°', 13, INK, halo='#ffffff')
        sv.text(32, 412, f't = {tt:.2f} s', 12, INK2)
        sv.add(f'<g transform="translate(420 0)">{"".join(chart.parts)}</g>')
        frames.append(draw.image(sv, 1))
    gif, still = _gif(frames, out, 'pendulum.gif', still_at=len(frames) // 3)
    return done(f'周期约 {period:.3f} 秒（小角度公式给 {small:.3f}，大角度时真实的更长）',
                f'{T:g} 秒后摆幅还剩 {abs(math.degrees(hist[-1][1])):.1f}°' if damp else '没有阻尼：摆幅不变', files=[gif, still], pictures=[still])


# --- plans ------------------------------------------------------------------------------------------------------------

def plan(a, out):
    """Tasks with lengths and what they wait for: the dates, the critical path, the slack, and a Gantt chart with a date axis."""
    import draw
    from draw import INK, INK2, INK3, Svg, fit, tr, width

    tasks = {}
    for line in str(need(a, 'text', '任务')).splitlines():
        p = [x.strip() for x in line.split('|')]
        if len(p) >= 2 and p[0]:
            try:
                days = float(p[1])
            except ValueError as e:
                raise Stop(f'{p[0]} 的天数要是数字：{p[1]}') from e
            tasks[p[0]] = {'days': days, 'after': [x.strip() for x in re.split(r'[,，、]', p[2]) if x.strip()] if len(p) > 2 and p[2] else []}
    if not tasks:
        raise Stop('一行一个任务：名字|天数|前置任务')
    for k, t_ in tasks.items():
        for x in t_['after']:
            if x not in tasks:
                raise Stop(f'{k} 等的“{x}”不在列表里')
    finish, state = {}, {}

    def end(k):
        if state.get(k) == 1:
            raise Stop(f'任务绕成了圈：{k}')
        if k not in finish:
            state[k] = 1
            start = max((end(x) for x in tasks[k]['after']), default=0)
            finish[k] = start + tasks[k]['days']
            state[k] = 2
        return finish[k]

    total = max(end(k) for k in tasks)
    late = {k: total for k in tasks}
    for k in sorted(tasks, key=lambda k: -finish[k]):
        for x in tasks[k]['after']:
            late[x] = min(late[x], late[k] - tasks[k]['days'])
    critical = [k for k in tasks if abs(late[k] - finish[k]) < 1e-9]
    try:
        start_day = date.fromisoformat(str(a.get('start') or date.today().isoformat()))
    except ValueError as e:
        raise Stop('开始日期写成 2026-12-14 这样') from e
    workdays = bool(a.get('workdays'))
    days_list = []  # the calendar day of each working day
    d = start_day
    while len(days_list) < math.ceil(total) + 2:
        if not workdays or d.weekday() < 5:
            days_list.append(d)
        d += timedelta(days=1)

    def on(offset: float) -> date:
        return days_list[min(len(days_list) - 1, int(math.floor(offset + 1e-9)))]

    def last(k):  # the last day a task is worked on
        return on(max(finish[k] - 1, finish[k] - tasks[k]['days']))

    order = sorted(tasks, key=lambda k: (finish[k] - tasks[k]['days'], finish[k]))
    rows = [['任务', '开始', '结束', '天数', '可以拖几天']]
    for k in order:
        rows.append([k, str(on(finish[k] - tasks[k]['days'])), str(last(k)), f'{tasks[k]["days"]:g}', f'{late[k] - finish[k]:g}'])
    # the chart, on calendar days: weekends are drawn even when they are not worked, so that a week looks like a week
    first, final = start_day, max(last(k) for k in tasks)
    span = (final - first).days + 1
    name_w = min(220, max(width(k, 13) for k in tasks) + 36)
    W = 1200
    x0, x1 = 32 + name_w, W - 40
    row_h = 38
    top = 150
    H = top + row_h * len(order) + 70
    s = Svg(W, H)
    s.text(32, 48, tr('项目排期'), 20, INK, bold=True)
    s.text(32, 74, f'{first} → {final}  ·  {total:g} ' + (tr('个工作日') if workdays else tr('天')) + f'  ·  {len(tasks)} ' + tr('个任务'), 12.5, INK2)
    path_txt = ' → '.join(sorted(critical, key=lambda k: finish[k]))
    s.text(32, 98, fit(tr('关键路径') + '：' + path_txt, 12.5, W - 64), 12.5, INK2)
    day_w = (x1 - x0) / span
    X = lambda d_: x0 + (d_ - first).days * day_w  # noqa: E731
    step = next(n for n in (1, 2, 7, 14, 28, 56) if n * day_w >= 46)
    for i in range(span):
        d_ = first + timedelta(days=i)
        if d_.weekday() >= 5 and day_w >= 3:
            s.rect(X(d_), top - 8, day_w, row_h * len(order) + 8, '#f5f6f8')
        if i % step == 0 if step < 7 else d_.weekday() == 0 and (d_ - first).days // 7 % (step // 7) == 0:
            s.line(X(d_), top - 8, X(d_), top + row_h * len(order), draw.GRID, 1)
            s.text(X(d_) + 4, top - 16, f'{d_.month}/{d_.day}', 11.5, INK2)
    s.line(x0, top + row_h * len(order), x1, top + row_h * len(order), draw.AXIS, 1)
    place = {}
    for r, k in enumerate(order):
        y = top + r * row_h
        b0, b1 = X(on(finish[k] - tasks[k]['days'])), X(last(k)) + day_w
        place[k] = (b0, b1, y + row_h / 2)
        s.text(32, y + row_h / 2, fit(k, 13, name_w - 20), 13, INK, middle=True)
    for k in order:  # what waits for what: a thin elbow from the end of one bar to the start of the next
        for x in tasks[k]['after']:
            ax, _, ay = place[x][1], 0, place[x][2]
            bx, by = place[k][0], place[k][2]
            mid = min(ax + 6, bx - 3)  # down right after the end, then along the waiting task's own (still empty) row
            s.path(f'M{ax:.1f} {ay:.1f}H{mid:.1f}V{by:.1f}H{bx - 1:.1f}', '#c4cad3', 1.1)
    for k in order:
        b0, b1, cy = place[k]
        crit = k in critical
        colour = draw.RED if crit else draw.BLUE
        slack = late[k] - finish[k]
        if slack > 1e-9:
            sx = X(on(late[k] - 1)) + day_w
            s.add(f'<rect x="{b1:.1f}" y="{cy - 9:.1f}" width="{max(0, sx - b1):.1f}" height="18" rx="4" fill="none" stroke="#b9c2cd" stroke-dasharray="3 3"/>')
        s.rect(b0, cy - 11, max(3, b1 - b0 - 2), 22, colour, r=5)
        label = f'{tasks[k]["days"]:g} ' + tr('天')
        if b1 - b0 > width(label, 11.5) + 14:
            s.text(b0 + 8, cy, label, 11.5, '#ffffff', middle=True)
        else:
            s.text(b1 + 6, cy, label, 11.5, INK2, middle=True)
    ly = H - 34
    s.rect(32, ly - 6, 14, 12, draw.RED, r=3)
    s.text(52, ly, tr('关键路径：耽误一天，整个项目晚一天'), 12, INK2, middle=True)
    lx = 52 + width(tr('关键路径：耽误一天，整个项目晚一天'), 12) + 28
    s.rect(lx, ly - 6, 14, 12, draw.BLUE, r=3)
    s.add(f'<rect x="{lx + 24:.1f}" y="{ly - 6:.1f}" width="22" height="12" rx="3" fill="none" stroke="#b9c2cd" stroke-dasharray="3 3"/>')
    s.text(lx + 54, ly, tr('有余量：虚线是还能拖的天数'), 12, INK2, middle=True)
    path = out / 'plan.png'
    draw.render(s, path, 1.5)
    return done(f'一共 {total:g} 个工作日，到 {final}' if workdays else f'一共 {total:g} 天，到 {final}', '不能耽误的：' + path_txt, table=rows, files=[path], pictures=[path])


# --- a spreadsheet -----------------------------------------------------------------------------------------------------

def _col(n: int) -> str:
    out = ''
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def sheet(a, out):
    """A real .xlsx from a table written as text: numbers are numbers, =SUM(...) stays a formula, the header is fixed."""
    rows = [[c.strip() for c in line.split('|')] for line in str(need(a, 'text', '表格')).splitlines() if line.strip()]
    xml = []
    strings: list = []
    for r, row in enumerate(rows, 1):
        cells = []
        for c, v in enumerate(row):
            ref = f'{_col(c)}{r}'
            style = ' s="1"' if r == 1 else ''
            if v.startswith('='):
                cells.append(f'<c r="{ref}"{style}><f>{escape(v[1:])}</f></c>')
            elif re.fullmatch(r'-?\d+(\.\d+)?', v):
                cells.append(f'<c r="{ref}"{style}><v>{v}</v></c>')
            elif v:
                if v not in strings:
                    strings.append(v)
                cells.append(f'<c r="{ref}" t="s"{style}><v>{strings.index(v)}</v></c>')
        xml.append(f'<row r="{r}">{"".join(cells)}</row>')
    widths = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="16" customWidth="1"/>' for i in range(max(map(len, rows))))
    NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    path = out / 'table.xlsx'
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                   '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{escape(str(a.get("name") or "表格"))}" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{NS}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>{widths}</cols><sheetData>{"".join(xml)}</sheetData></worksheet>')
        z.writestr('xl/sharedStrings.xml', f'<?xml version="1.0" encoding="UTF-8"?><sst xmlns="{NS}" count="{len(strings)}" uniqueCount="{len(strings)}">' + ''.join(f'<si><t>{escape(s)}</t></si>' for s in strings) + '</sst>')
        z.writestr('xl/styles.xml', f'<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="{NS}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFEEF2FA"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs></styleSheet>')
    return done(f'{len(rows)} 行的表格', files=[path])


# --- notes ------------------------------------------------------------------------------------------------------------

def _force_layout(names: list, pairs: list, seed: str, w: float, h: float) -> dict:
    """Fruchterman-Reingold: linked notes pull together, all notes push apart, the heat drops until it settles."""
    import random

    rnd = random.Random(seed)
    n = len(names)
    pos = {k: [rnd.uniform(0, w), rnd.uniform(0, h)] for k in names}
    k_ = math.sqrt(w * h / max(1, n)) * .62
    t = w / 8
    for it in range(260 if n < 150 else 120):
        disp = {v: [0.0, 0.0] for v in names}
        for i in range(n):
            a = names[i]
            ax, ay = pos[a]
            for j in range(i + 1, n):
                b = names[j]
                dx, dy = ax - pos[b][0], ay - pos[b][1]
                d2 = dx * dx + dy * dy or .01
                f = k_ * k_ / d2
                disp[a][0] += dx * f
                disp[a][1] += dy * f
                disp[b][0] -= dx * f
                disp[b][1] -= dy * f
        for a, b in pairs:
            dx, dy = pos[a][0] - pos[b][0], pos[a][1] - pos[b][1]
            d = math.hypot(dx, dy) or .01
            f = d / k_
            disp[a][0] -= dx * f
            disp[a][1] -= dy * f
            disp[b][0] += dx * f
            disp[b][1] += dy * f
        for v in names:  # a little pull to the middle keeps separate groups from drifting off
            disp[v][0] += (w / 2 - pos[v][0]) * .02 * k_ / 10
            disp[v][1] += (h / 2 - pos[v][1]) * .02 * k_ / 10
            dx, dy = disp[v]
            d = math.hypot(dx, dy) or .01
            pos[v][0] += dx / d * min(d, t)
            pos[v][1] += dy / d * min(d, t)
        t = max(1.0, t * .975)
    xs, ys = [p[0] for p in pos.values()], [p[1] for p in pos.values()]
    sx = (max(xs) - min(xs)) or 1
    sy = (max(ys) - min(ys)) or 1
    out = {k: [(p[0] - min(xs)) / sx * w, (p[1] - min(ys)) / sy * h] for k, p in pos.items()}
    # then no two closer than a label's height: a dot must never sit on another's name
    keys = list(out)
    for _ in range(60):
        moved = False
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a, b = out[keys[i]], out[keys[j]]
                dx, dy = b[0] - a[0], b[1] - a[1]
                if abs(dy) < 26 and abs(dx) < 90:  # a label runs to the right: keep a wide, flat gap
                    push = (26 - abs(dy)) / 2 + .5
                    sgn = 1 if dy >= 0 else -1
                    a[1] -= sgn * push
                    b[1] += sgn * push
                    moved = True
        for v in out.values():
            v[0] = min(max(v[0], 0), w)
            v[1] = min(max(v[1], 0), h)
        if not moved:
            break
    return {k: (v[0], v[1]) for k, v in out.items()}


def notes(a, out):
    """A folder of Markdown notes linked by [[names]]: who points at whom, what is orphaned, and links that lead nowhere."""
    import draw
    from draw import INK, INK2, INK3, Svg, fit, tr, width

    folder = path_of(a, 'folder')
    pages = {p.stem: p.read_text(encoding='utf-8', errors='replace') for p in folder.rglob('*.md')}
    if not pages:
        raise Stop('这个文件夹里没有 .md 笔记')
    links = {k: [x.strip() for x in re.findall(r'\[\[([^\]|#]+)', t)] for k, t in pages.items()}
    back = {k: [] for k in pages}
    broken, ghosts = [], {}
    for k, out_links in links.items():
        for t in out_links:
            if t in back:
                if k not in back[t]:
                    back[t].append(k)
            else:
                broken.append(f'{k} 指向不存在的 [[{t}]]')
                ghosts.setdefault(t, []).append(k)
    alone = [k for k in pages if not links[k] and not back[k]]
    linked = [k for k in pages if k not in alone]
    pairs = sorted({tuple(sorted((k, t))) for k, ls in links.items() for t in ls if t in pages and t != k})
    # groups: notes that reach each other through links
    group, gid = {}, 0
    for k in linked:
        if k in group:
            continue
        stack = [k]
        while stack:
            x = stack.pop()
            if x in group:
                continue
            group[x] = gid
            stack += [b for a_, b in pairs if a_ == x] + [a_ for a_, b in pairs if b == x]
        gid += 1
    sizes = {}
    for k, g in group.items():
        sizes[g] = sizes.get(g, 0) + 1
    rank = {g: i for i, g in enumerate(sorted(sizes, key=lambda g: -sizes[g]))}
    shown = sorted(linked, key=lambda k: -(len(back[k]) + len(links[k])))[:300]
    ghost_names = list(ghosts)[:40]
    W, H = 1400, 980
    top, bottom = 110, (90 if alone else 30)
    pos = _force_layout(shown + [f'?{g}' for g in ghost_names],
                        [p for p in pairs if p[0] in shown and p[1] in shown] + [(f'?{g}', k) for g in ghost_names for k in ghosts[g] if k in shown],
                        folder.name, W - 240, H - top - bottom - 80)
    X = lambda k: 120 + pos[k][0]  # noqa: E731
    Y = lambda k: top + 40 + pos[k][1]  # noqa: E731
    s = Svg(W, H)
    s.text(40, 50, tr('笔记关系图'), 20, INK, bold=True)
    s.text(40, 76, f'{len(pages)} ' + tr('篇笔记') + f'  ·  {len(pairs)} ' + tr('条链接') + f'  ·  {len(alone)} ' + tr('个孤岛') + f'  ·  {len(broken)} ' + tr('条断链'), 12.5, INK2)
    s.text(W - 40, 76, tr('圆越大，被链接得越多；同一种颜色互相连得到'), 12, INK3, anchor='end')
    colour = lambda k: draw.SERIES[rank[group[k]]] if rank[group[k]] < 8 and sizes[group[k]] > 1 else '#8a94a3'  # noqa: E731
    for a_, b in pairs:
        if a_ in pos and b in pos:
            s.line(X(a_), Y(a_), X(b), Y(b), '#c5ccd6', 1.2)
    for g in ghost_names:
        for k in ghosts[g]:
            if k in pos:
                s.line(X(k), Y(k), X(f'?{g}'), Y(f'?{g}'), draw.RED, 1.2, dash='4 4', opacity=.7)
    radius = {k: 5 + 3.2 * math.sqrt(len(back[k])) for k in shown}
    for k in shown:
        s.circle(X(k), Y(k), radius[k] + 2.5, '#ffffff')
        s.circle(X(k), Y(k), radius[k], colour(k))
    for g in ghost_names:
        s.circle(X(f'?{g}'), Y(f'?{g}'), 6, '#ffffff', stroke=draw.RED, sw=1.5)
    many = len(shown) > 80
    for k in shown:
        if many and len(back[k]) < 2:
            continue
        big = len(back[k]) >= 3
        s.text(X(k) + radius[k] + 5, Y(k), fit(k, 12, 160), 13 if big else 12, INK if big else INK2, bold=big, middle=True, halo='#ffffff')
    for g in ghost_names:
        s.text(X(f'?{g}') + 10, Y(f'?{g}'), fit(g, 12, 160), 12, draw.RED, middle=True, halo='#ffffff')
    if alone:
        y = H - 50
        s.line(40, y - 30, W - 40, y - 30, draw.GRID)
        s.text(40, y + 4, tr('孤岛'), 12.5, INK2, bold=True)
        x = 40 + width(tr('孤岛'), 12.5, True) + 20
        for k in alone:
            label = fit(k, 12, 150)
            if x + width(label, 12) + 30 > W - 40:
                s.text(x, y + 4, '…', 12, INK3)
                break
            s.circle(x + 5, y, 5, '#ffffff', stroke='#8a94a3', sw=1.5)
            s.text(x + 15, y, label, 12, INK2, middle=True)
            x += width(label, 12) + 40
    path = out / 'graph.png'
    draw.render(s, path, 1.5)
    rows = [['笔记', '字数', '指出去', '被指向']] + [[k, len(pages[k]), len(links[k]), len(back[k])] for k in sorted(pages, key=lambda k: -len(back[k]))[:40]]
    hubs = sorted(pages, key=lambda k: -len(back[k]))[:3]
    return done(f'{len(pages)} 篇笔记，{len(pairs)} 条链接，{len(sizes)} 个群', '被链接最多：' + '、'.join(f'{k}（{len(back[k])}）' for k in hubs if back[k]),
                table=rows, files=[path], pictures=[path], warnings=broken[:20] + [f'{k} 是孤岛：没有任何连接' for k in alone[:10]])


def _notes(o):
    d = o / 'n'
    d.mkdir()
    (d / '甲.md').write_text('看 [[乙]] 和 [[丙]]', encoding='utf-8')
    (d / '乙.md').write_text('回到 [[甲]]', encoding='utf-8')
    (d / '孤岛.md').write_text('没有链接', encoding='utf-8')
    return {'folder': str(d)}


PLUGINS = [
    Plugin('calc', '精确计算', '科学', '分数不丢精度，能画函数，能换单位', [
        Action('calc', '计算', [Field('text', '算式，一行一个，可以写 a = 3', 'area', '1/3 + 1/6\na = 2^10\na / 3')], calc, sample={'text': '1/3 + 1/6\na = 2^10\na / 3\nsqrt(2)'}),
        Action('plot', '画函数', [Field('expr', 'y =', value='sin(x)/x'), Field('from', '从', 'number', -10), Field('to', '到', 'number', 10)], plot, sample={'expr': 'sin(x)/x'}),
        Action('units', '换单位', [Field('value', '数值', 'number', 1), Field('from', '原单位', value='英里'), Field('to', '目标单位', value='千米')], units, sample={'value': 1, 'from': '英里', 'to': '千米'})]),
    Plugin('circuit', '电路计算', '科学', '解直流电路的电压电流，算 RC 充电', [
        Action('solve', '解电路', [Field('text', '一行一个元件：R1 a b 1k，节点 0 是地', 'area', 'V1 a 0 5\nR1 a b 1k\nR2 b 0 1k')], circuit, sample={'text': 'V1 a 0 5\nR1 a b 1k\nR2 b 0 1k'}),
        Action('rc', 'RC 充电', [Field('r', '电阻 Ω', 'number', 1000), Field('c', '电容 F', 'number', 1e-6), Field('v', '电压 V', 'number', 5)], rc, sample={'r': 1000, 'c': 1e-6, 'v': 5})]),
    Plugin('logic', '逻辑验证', '科学', '穷举所有情况，判断命题是否恒真，给出反例', [
        Action('check', '验证', [Field('text', '用 and or not -> <->', value='(p -> q) and p -> q')], logic, sample={'text': '(p -> q) and p -> q'})]),
    Plugin('physics', '物理模拟', '科学', '抛体和单摆，算数值，出动画', [
        Action('throw', '抛体', [Field('speed', '速度 m/s', 'number', 30), Field('angle', '角度', 'number', 45), Field('drag', '空气阻力系数', 'number', .02)], throw, sample={'speed': 20}),
        Action('pendulum', '单摆', [Field('length', '长度 m', 'number', 1), Field('angle', '起始角度', 'number', 40), Field('damp', '阻尼', 'number', .1)], pendulum, sample={'length': 1})]),
    Plugin('plan', '项目排期', '科学', '任务和依赖算出日期、关键路径和甘特图', [
        Action('make', '排期', [Field('text', '名字|天数|前置任务', 'area', '设计|3|\n开发|7|设计\n测试|3|开发\n文档|2|设计\n上线|1|测试,文档'), Field('start', '开始日期', value=''), Field('workdays', '只算工作日（跳过周末）', 'check', False)], plan, sample={'text': '设计|3|\n开发|7|设计\n测试|3|开发\n文档|2|设计\n上线|1|测试,文档', 'start': '2026-12-01'})]),
    Plugin('sheet', '做 Excel', '科学', '用文字写表格，生成真的 .xlsx，公式也能算', [
        Action('make', '生成', [Field('name', '表名', value='表格'), Field('text', '用 | 分列，公式写 =', 'area', '产品|数量|单价|金额\n茶|3|20|=B2*C2\n咖啡|2|30|=B3*C3\n合计|||=SUM(D2:D3)')], sheet, sample={'text': '产品|数量|单价|金额\n茶|3|20|=B2*C2\n合计|||=SUM(D2:D2)'})]),
    Plugin('notes', '笔记关系图', '科学', '分析 Markdown 笔记的 [[链接]]，找孤岛和断链', [
        Action('map', '分析', [Field('folder', '笔记文件夹', 'folder')], notes, sample={'_setup': _notes})]),
]
