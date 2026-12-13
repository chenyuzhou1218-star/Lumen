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
import statistics
import zipfile
from xml.sax.saxutils import escape

from kit import Action, Field, Plugin, Stop, done, need, number, path_of, within

OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b, ast.Pow: lambda a, b: a ** b, ast.Mod: lambda a, b: a % b, ast.FloorDiv: lambda a, b: a // b}
FUNCS = {k: getattr(math, k) for k in ('sin', 'cos', 'tan', 'sqrt', 'log', 'log10', 'log2', 'exp', 'floor', 'ceil', 'radians', 'degrees', 'asin', 'acos', 'atan', 'atan2',
                                       'sinh', 'cosh', 'tanh', 'hypot', 'factorial', 'gcd', 'lcm', 'comb', 'perm')} | {'abs': abs, 'round': round, 'max': max, 'min': min, 'ln': math.log}
INT_FUNCS = {'factorial', 'gcd', 'lcm', 'comb', 'perm'}  # these stay exact on whole numbers: 30! is all of its 33 digits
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
        args = [_value(x, names) for x in node.args]
        if node.func.id in INT_FUNCS:
            if not all(isinstance(v, int) or (isinstance(v, Fraction) and v.denominator == 1) for v in args):
                raise Stop(f'{node.func.id} 只接受整数')
            if node.func.id == 'factorial' and int(args[0]) > 5000:
                raise Stop('阶乘太大了，最多 5000!')
            return FUNCS[node.func.id](*[int(v) for v in args])
        return FUNCS[node.func.id](*[float(v) for v in args])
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


def solve_eq(a, out):
    """f(x) = g(x) solved for x: every root in the range, found where the sign changes and refined by bisection to 12 digits;
    a root that touches zero without crossing is looked for at the turning points."""
    text = str(need(a, 'equation', '方程')).replace('＝', '=').replace('^', '**')
    if text.count('=') > 1:
        raise Stop('方程里只能有一个等号')
    left, _, right = text.partition('=')
    left, right = left.strip(), right.strip() or '0'
    expr = f'({left}) - ({right})'
    try:
        tree = ast.parse(expr, mode='eval')
    except SyntaxError as e:
        raise Stop(f'方程写错了：{text}') from e
    lo, hi = number(a, 'from', -100), number(a, 'to', 100)
    if hi <= lo:
        raise Stop('右端要大于左端')

    def f(x):
        try:
            v = float(_value(tree, {**NAMES, 'x': x}))
            return v if math.isfinite(v) else math.nan
        except (ValueError, ZeroDivisionError, OverflowError, TypeError, Stop):
            return math.nan

    n = 20000
    xs = [lo + (hi - lo) * i / n for i in range(n + 1)]
    ys = [f(x) for x in xs]
    good = [abs(y) for y in ys if math.isfinite(y)]
    if not good:
        raise Stop('这个范围里算不出值')
    scale = max(1.0, statistics.median(good)) if good else 1.0
    roots = []
    for (x0, y0), (x1, y1) in zip(zip(xs, ys), zip(xs[1:], ys[1:])):
        if not (math.isfinite(y0) and math.isfinite(y1)):
            continue
        if y0 == 0:
            roots.append(x0)
        elif y0 * y1 < 0 and abs(y1 - y0) < scale * 50:  # a sign change across a pole (1/x) is not a root
            a_, b_ = x0, x1
            for _ in range(80):
                m = (a_ + b_) / 2
                fm = f(m)
                if not math.isfinite(fm):
                    break
                if (f(a_) < 0) == (fm < 0):
                    a_ = m
                else:
                    b_ = m
            roots.append((a_ + b_) / 2)
    for i in range(1, n):  # touching roots: a minimum or maximum of |f| that is about zero
        y0, y1, y2 = ys[i - 1], ys[i], ys[i + 1]
        if all(map(math.isfinite, (y0, y1, y2))) and abs(y1) < 1e-9 * scale and abs(y1) <= abs(y0) and abs(y1) <= abs(y2):
            roots.append(xs[i])
    clean = []
    for r in sorted(roots):
        if not clean or abs(r - clean[-1]) > (hi - lo) / n * 2:
            clean.append(r)
    nice = [round(r) if abs(r - round(r)) < 1e-9 else r for r in clean]
    if not nice:
        return done(f'在 [{lo:g}, {hi:g}] 里没有解', '可以把范围放大再试；也可能根本没有实数解')
    shown = '，'.join(f'x = {r:.12g}' for r in nice[:30])
    check = max(abs(f(r)) for r in nice)
    return done(f'{len(nice)} 个解：{shown}', f'代回去，两边最多差 {check:.2g}', table=[['x', '左边', '右边']] +
                [[f'{r:.12g}', f'{float(_value(ast.parse(left.replace("^", "**"), mode="eval"), {**NAMES, "x": r})):.10g}',
                  f'{float(_value(ast.parse(right.replace("^", "**"), mode="eval"), {**NAMES, "x": r})):.10g}'] for r in nice[:30]])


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


UNITS = {'长度': {'米': 1, '千米': 1000, '厘米': .01, '毫米': .001, '微米': 1e-6, '纳米': 1e-9, '英寸': .0254, '英尺': .3048, '码': .9144, '英里': 1609.344, '海里': 1852, '市尺': 1 / 3, '里': 500},
         '重量': {'千克': 1, '克': .001, '毫克': 1e-6, '吨': 1000, '斤': .5, '两': .05, '磅': .45359237, '盎司': .028349523125, '克拉': .0002},
         '面积': {'平方米': 1, '平方千米': 1e6, '平方厘米': 1e-4, '亩': 2000 / 3, '公顷': 1e4, '平方英尺': .09290304, '英亩': 4046.8564224},
         '体积': {'升': 1, '毫升': .001, '立方米': 1000, '加仑': 3.785411784, '英制加仑': 4.54609, '杯': .2365882365, '汤匙': .01478676478},
         '时间': {'秒': 1, '毫秒': .001, '分': 60, '小时': 3600, '天': 86400, '周': 604800, '年': 31557600},
         '速度': {'米每秒': 1, '千米每小时': 1 / 3.6, '英里每小时': .44704, '节': 1852 / 3600, '马赫': 340.3},
         '能量': {'焦': 1, '千焦': 1000, '卡': 4.184, '千卡': 4184, '千瓦时': 3.6e6, '电子伏': 1.602176634e-19},
         '功率': {'瓦': 1, '千瓦': 1000, '马力': 735.49875, '英制马力': 745.69987},
         '压强': {'帕': 1, '千帕': 1000, '兆帕': 1e6, '巴': 1e5, '标准大气压': 101325, '毫米汞柱': 133.322387, 'psi': 6894.757293},
         '角度': {'度': 1, '弧度': 180 / math.pi, '分（角）': 1 / 60, '秒（角）': 1 / 3600, '圈': 360},
         '数据': {'比特': .125, '字节': 1, 'KB': 1024, 'MB': 1024 ** 2, 'GB': 1024 ** 3, 'TB': 1024 ** 4, 'kB（十进制）': 1000, 'MB（十进制）': 1e6, 'GB（十进制）': 1e9}}
ALIASES = {'m': '米', 'km': '千米', 'cm': '厘米', 'mm': '毫米', 'um': '微米', 'μm': '微米', 'nm': '纳米', 'in': '英寸', 'inch': '英寸', 'ft': '英尺', 'yd': '码', 'mi': '英里', 'mile': '英里', 'nmi': '海里',
           '公里': '千米', '公尺': '米', 'kg': '千克', '公斤': '千克', 'g': '克', 'mg': '毫克', 't': '吨', 'lb': '磅', 'lbs': '磅', 'oz': '盎司', 'ct': '克拉',
           'm2': '平方米', 'm²': '平方米', 'km2': '平方千米', 'km²': '平方千米', 'ha': '公顷', 'ft2': '平方英尺', 'acre': '英亩',
           'l': '升', 'L': '升', 'ml': '毫升', 'mL': '毫升', 'm3': '立方米', 'm³': '立方米', 'gal': '加仑', 'cup': '杯', 'tbsp': '汤匙',
           's': '秒', 'ms': '毫秒', 'min': '分', '分钟': '分', 'h': '小时', '时': '小时', 'd': '天', 'day': '天', 'week': '周', '星期': '周', 'yr': '年',
           'm/s': '米每秒', 'km/h': '千米每小时', '公里每小时': '千米每小时', 'mph': '英里每小时', 'kn': '节', 'knot': '节',
           'J': '焦', 'j': '焦', '焦耳': '焦', 'kJ': '千焦', 'cal': '卡', '卡路里': '卡', 'kcal': '千卡', '大卡': '千卡', 'kWh': '千瓦时', '度电': '千瓦时', 'eV': '电子伏',
           'W': '瓦', 'w': '瓦', '瓦特': '瓦', 'kW': '千瓦', 'hp': '英制马力', 'Pa': '帕', '帕斯卡': '帕', 'kPa': '千帕', 'MPa': '兆帕', 'bar': '巴', 'atm': '标准大气压', 'mmHg': '毫米汞柱',
           'deg': '度', '°': '度', 'rad': '弧度', 'B': '字节', 'bit': '比特', 'byte': '字节', '℃': '摄氏', '°C': '摄氏', 'C': '摄氏', '℉': '华氏', '°F': '华氏', 'F': '华氏', 'K': '开尔文',
           '摄氏度': '摄氏', '华氏度': '华氏'}
TEMPS = ('摄氏', '华氏', '开尔文')


def _unit(name: str) -> str:
    n = str(name).strip()
    return ALIASES.get(n, ALIASES.get(n.lower(), n))


def units(a, out):
    """A value from one unit to another (lengths, weights, areas, volumes, time, speed, energy, power, pressure, angles, data,
    temperatures), Chinese or English names, with the value in every unit of its kind."""
    v = number(a, 'value', 1)
    src, dst = _unit(need(a, 'from', '原单位')), _unit(need(a, 'to', '目标单位'))
    if src in TEMPS and dst in TEMPS:
        c = {'摄氏': v, '华氏': (v - 32) / 1.8, '开尔文': v - 273.15}[src]
        conv = {'摄氏': c, '华氏': c * 1.8 + 32, '开尔文': c + 273.15}
        if conv['开尔文'] < 0:
            raise Stop('低于绝对零度了')
        return done(f'{v:g} {src} = {conv[dst]:.6g} {dst}', table=[['单位', '数值']] + [[k, f'{x:.6g}'] for k, x in conv.items()])
    for kind, table in UNITS.items():
        if src in table and dst in table:
            base = v * table[src]
            return done(f'{v:g} {src} = {base / table[dst]:.10g} {dst}', table=[['单位', f'{v:g} {src} 是']] + [[k, f'{base / f:.6g}'] for k, f in table.items()])
    known = [k for k in (src, dst) if not any(k in t for t in UNITS.values()) and k not in TEMPS]
    if known:
        listing = '；'.join(f'{k}：{"、".join(t)}' for k, t in UNITS.items())
        raise Stop(f'不认识的单位：{"、".join(known)}。有：{listing}')
    raise Stop(f'{src} 和 {dst} 不是同一种量，换算不了')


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
    """R1 a b 4k7 · V1 a 0 5 · I1 a 0 1m; values may carry a unit (10kΩ, 5V) and 4k7 means 4.7k."""
    out = []
    scale = {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'µ': 1e-6, 'μ': 1e-6, 'm': 1e-3, 'k': 1e3, 'K': 1e3, 'M': 1e6, 'G': 1e9}
    for line in text.splitlines():
        p = line.split()
        if not p or p[0].startswith(('#', '*', ';')):
            continue
        if len(p) < 4:
            raise Stop(f'一行要写 名字 节点 节点 数值：{line.strip()}')
        raw = re.sub(r'(?i)(ohm|Ω|v|a|w)$', '', p[3])
        m = re.fullmatch(r'(-?\d+(?:\.\d+)?)([pnuµμmkKMG]?)(\d*)', raw)
        if not m:
            raise Stop(f'{p[0]} 的数值看不懂：{p[3]}')
        value = float(m.group(1) + ('.' + m.group(3) if m.group(3) else '')) * scale.get(m.group(2), 1)
        if p[0][0].upper() == 'R' and value <= 0:
            raise Stop(f'{p[0]} 的电阻要大于零')
        out.append((p[0], p[1], p[2], value))
    if not out:
        raise Stop('一行一个元件：R1 a b 1k（节点 0 是地）')
    names = [x[0] for x in out]
    twice = {n for n in names if names.count(n) > 1}
    if twice:
        raise Stop(f'元件重名了：{"、".join(sorted(twice))}')
    return out


def circuit(a, out):
    """Modified nodal analysis, the method SPICE uses: node voltages, each part's voltage, current and power, the power each
    source delivers, and resistors that would get warmer than a common 1/4 W part allows."""
    import draw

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
            raise Stop(f'{name}：这里只算电阻 R、电压源 V、电流源 I（直流）')
    x = _solve(G, b)
    volts = {n: x[at[n]] for n in nodes}
    volts['0'] = 0.0
    rows = [['元件', '两端电压', '电流', '功率']]
    warnings, delivered = [], 0.0
    for name, n1, n2, v in parts:
        dv = volts[n1] - volts[n2]
        kind = name[0].upper()
        if kind == 'R':
            i = dv / v
        elif kind == 'V':
            i = -x[len(nodes) + sources.index((name, n1, n2, v))]
        else:
            i = v
        pw = dv * i
        if kind in 'VI' and pw > 0:
            delivered += pw
        if kind == 'R' and abs(pw) > .25:
            warnings.append(f'{name} 上的功率 {draw.si(abs(pw), "W")}，超过常见 1/4 W 电阻，要用更大功率的')
        rows.append([name, draw.si(dv, 'V'), draw.si(i, 'A'), draw.si(abs(pw), 'W')])
    lines = [f'节点电压：{"，".join(f"{k} = {draw.si(v, chr(86))}" for k, v in sorted(volts.items()) if k != "0")}']
    if delivered:
        lines.append(f'电源一共送出 {draw.si(delivered, "W")}')
    return done(*lines, table=rows, warnings=warnings)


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
    """Tighter to looser: not, and, xor, or, ->, <->. A statement becomes nested tuples."""
    tokens = re.findall(r'<->|->|\(|\)|[A-Za-z_一-鿿]\w*', text)
    if ''.join(tokens) != re.sub(r'\s+', '', text):
        raise Stop('只认识 and or not xor，-> 表示推出，<-> 表示等价')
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
        if t in (')', '->', '<->', 'and', 'or', 'xor'):
            raise Stop(f'这里不该是 {t}')
        return ('var', t)

    def conj():
        left = atom()
        while peek() == 'and':
            take()
            left = ('and', left, atom())
        return left

    def excl():
        left = conj()
        while peek() == 'xor':
            take()
            left = ('xor', left, conj())
        return left

    def disj():
        left = excl()
        while peek() == 'or':
            take()
            left = ('or', left, excl())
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
    return {'and': a and b, 'or': a or b, 'xor': a != b, 'imp': (not a) or b, 'iff': a == b}[kind]


def _logic_vars(t) -> set:
    return {t[1]} if t[0] == 'var' else set().union(*[_logic_vars(x) for x in t[1:]])


def _simplest(names: list, trues: list) -> str:
    """The shortest sum of products for the true rows (Quine-McCluskey, then the fewest terms that cover every row)."""
    n = len(names)
    if not trues:
        return '恒假'
    if len(trues) == 2 ** n:
        return '恒真'
    groups = {tuple(int(b) for b in format(m, f'0{n}b')) for m in trues}
    primes = set()
    current = groups
    while current:
        merged, used = set(), set()
        cur = list(current)
        for i, a in enumerate(cur):
            for b in cur[i + 1:]:
                diff = [k for k in range(n) if a[k] != b[k]]
                if len(diff) == 1:
                    c = list(a)
                    c[diff[0]] = 2  # 2: either
                    merged.add(tuple(c))
                    used.update((a, b))
        primes |= current - used
        current = merged
    covers = lambda p, m: all(p[k] == 2 or p[k] == int(format(m, f'0{n}b')[k]) for k in range(n))  # noqa: E731
    left, chosen = set(trues), []
    while left:  # the prime that covers most of what is left, then again (greedy: close to the minimum for a reading)
        best = max(primes, key=lambda p: (sum(covers(p, m) for m in left), -sum(x != 2 for x in p)))
        chosen.append(best)
        left = {m for m in left if not covers(best, m)}

    def term(p):
        lits = [(names[k] if p[k] == 1 else f'not {names[k]}') for k in range(n) if p[k] != 2]
        return ' and '.join(lits) if lits else '真'
    return ' or '.join(f'({term(p)})' if len(chosen) > 1 and sum(x != 2 for x in p) > 1 else term(p) for p in chosen)


def logic(a, out):
    """Is a statement always true? A truth table does not guess: it checks every case, shows a counterexample, and gives the
    simplest statement that means the same."""
    text = str(need(a, 'text', '命题')).replace('∧', ' and ').replace('∨', ' or ').replace('¬', ' not ').replace('⊕', ' xor ').replace('→', '->').replace('↔', '<->')
    tree = _logic_parse(text)
    names = sorted(_logic_vars(tree))
    if len(names) > 14:
        raise Stop('变量太多了，最多 14 个')
    rows = [[*names, '结果']]
    bad = None
    trues = []
    for idx, values in enumerate(itertools.product((False, True), repeat=len(names))):
        env = dict(zip(names, values))
        v = _logic_eval(tree, env)
        if v:
            trues.append(idx)
        if len(rows) <= 64:
            rows.append(['真' if x else '假' for x in values] + ['真' if v else '假'])
        if not v and bad is None:
            bad = env
    total = 2 ** len(names)
    if bad is None:
        verdict = f'恒真：{total} 种情况全部成立'
    elif not trues:
        verdict = '恒假：没有一种情况成立'
    else:
        from draw import tr
        example = '，'.join(f'{k}={tr("真") if v else tr("假")}' for k, v in bad.items())
        verdict = f'不总成立（{len(trues)} / {total} 种情况成立），反例：{example}'
    lines = [verdict]
    if 0 < len(trues) < total and len(names) <= 8:
        lines.append(f'最简的等价写法：{_simplest(names, trues)}')
    return done(*lines, table=rows)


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
    import csv as _csv

    ics = out / 'plan.ics'
    stamp = date.today().strftime('%Y%m%dT000000Z')
    import hashlib
    events = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Lumen//CodeTools plan//ZH', 'CALSCALE:GREGORIAN']
    for k in order:
        first_day = on(finish[k] - tasks[k]['days'])
        last_day = last(k)
        summary = k + ('（关键）' if k in critical else '')
        events += ['BEGIN:VEVENT', f'UID:{hashlib.blake2b(f"{k}|{first_day}".encode(), digest_size=8).hexdigest()}@codetools', f'DTSTAMP:{stamp}', f'DTSTART;VALUE=DATE:{first_day:%Y%m%d}',
                   f'DTEND;VALUE=DATE:{last_day + timedelta(days=1):%Y%m%d}', f'SUMMARY:{summary}',
                   f'DESCRIPTION:{tasks[k]["days"]:g} 天' + (f'，等 {"、".join(tasks[k]["after"])}' if tasks[k]['after'] else ''), 'END:VEVENT']
    events.append('END:VCALENDAR')
    ics.write_text('\r\n'.join(events) + '\r\n', encoding='utf-8')
    table_csv = out / 'plan.csv'
    with open(table_csv, 'w', newline='', encoding='utf-8-sig') as f:
        _csv.writer(f).writerows(rows)
    return done(f'一共 {total:g} 个工作日，到 {final}' if workdays else f'一共 {total:g} 天，到 {final}', f'不能耽误的：{path_txt}', 'plan.ics 可以导入 Outlook、Google 日历、苹果日历',
                table=rows, files=[path, ics, table_csv], pictures=[path])


# --- a spreadsheet -----------------------------------------------------------------------------------------------------

def _col(n: int) -> str:
    out = ''
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _xl_eval(formula: str, cells: dict):
    """A formula's value, for the simple ones a table needs: + - * / ^, cell references, and SUM, AVERAGE, MIN, MAX, COUNT, ROUND, ABS
    over cells and ranges. Anything else returns None, and Excel works it out when it opens the file."""
    def ref(col: str, row: str):
        v = cells.get(f'{col}{row}')
        if isinstance(v, str) and v.startswith('='):
            v = _xl_eval(v[1:], cells)
        return v

    def rng(a, b):
        ca, ra = re.match(r'([A-Z]+)(\d+)', a).groups()
        cb, rb = re.match(r'([A-Z]+)(\d+)', b).groups()
        cols = [_col(i) for i in range(_colnum(ca), _colnum(cb) + 1)]
        vals = [ref(c, str(r)) for c in cols for r in range(int(ra), int(rb) + 1)]
        return [v for v in vals if isinstance(v, (int, float))]

    fns = {'SUM': lambda *x: sum(_flat(x)), 'AVERAGE': lambda *x: sum(_flat(x)) / len(_flat(x)), 'MIN': lambda *x: min(_flat(x)),
           'MAX': lambda *x: max(_flat(x)), 'COUNT': lambda *x: len(_flat(x)), 'ROUND': lambda v, d=0: round(v, int(d)), 'ABS': abs}
    expr = re.sub(r'\b([A-Z]+\d+):([A-Z]+\d+)\b', lambda m: f'R("{m.group(1)}","{m.group(2)}")', formula.replace('^', '**'))
    expr = re.sub(r'(?<!["\w])([A-Z]{1,3})(\d+)\b(?!["(])', lambda m: f'C("{m.group(1)}","{m.group(2)}")', expr)
    try:
        tree = ast.parse(expr, mode='eval')
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id not in fns and node.id not in ('R', 'C'):
                return None
            if isinstance(node, (ast.Attribute, ast.Subscript, ast.Lambda)):
                return None
        v = eval(compile(tree, '<formula>', 'eval'), {'__builtins__': {}}, {**fns, 'R': rng, 'C': ref})  # names checked above: only these functions
        return v if isinstance(v, (int, float)) and math.isfinite(v) else None
    except (SyntaxError, TypeError, ValueError, ZeroDivisionError, KeyError, AttributeError):
        return None


def _flat(x):
    out = []
    for v in x:
        out.extend(_flat(v) if isinstance(v, (list, tuple)) else [v] if isinstance(v, (int, float)) else [])
    return out


def _colnum(s: str) -> int:
    n = 0
    for ch in s:
        n = n * 26 + ord(ch) - 64
    return n - 1


NUMBER_FORMATS = {'¥': (164, '"¥"#,##0.00'), '$': (165, '"$"#,##0.00'), '%': (10, None), ',': (4, None), 'date': (14, None)}


def sheet(a, out):
    """A real .xlsx from a table written as text: numbers are numbers (¥12.5, 30%, 1,200 and dates too), =SUM(...) stays a formula
    with its value already worked out, the header is bold on a tint and frozen, columns are as wide as what is in them."""
    rows = [[c.strip() for c in line.split('|')] for line in str(need(a, 'text', '表格')).splitlines() if line.strip()]
    if not rows:
        raise Stop('一行一行写，列之间用 | 隔开')
    cells, kinds = {}, {}
    for r, row in enumerate(rows, 1):
        for c, v in enumerate(row):
            ref = f'{_col(c)}{r}'
            if v.startswith('='):
                cells[ref] = v
            elif m := re.fullmatch(r'([¥$])\s?(-?[\d,]+(?:\.\d+)?)', v):
                cells[ref], kinds[ref] = float(m.group(2).replace(',', '')), m.group(1)
            elif m := re.fullmatch(r'(-?\d+(?:\.\d+)?)%', v):
                cells[ref], kinds[ref] = float(m.group(1)) / 100, '%'
            elif re.fullmatch(r'-?\d{1,3}(,\d{3})+(\.\d+)?', v):
                cells[ref], kinds[ref] = float(v.replace(',', '')), ','
            elif re.fullmatch(r'-?\d+(\.\d+)?', v):
                cells[ref] = float(v) if '.' in v else int(v)
            elif m := re.fullmatch(r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?', v):
                from datetime import date as _d
                try:
                    cells[ref] = (_d(int(m.group(1)), int(m.group(2)), int(m.group(3))) - _d(1899, 12, 30)).days
                    kinds[ref] = 'date'
                except ValueError:
                    cells[ref] = v
            elif v:
                cells[ref] = v
    xml, strings, computed, unknown = [], [], 0, 0
    styles = {None: 0}
    style_list = ['<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>', '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"/>']

    def style_of(kind, bold=False):
        key = (kind, bold)
        if key not in styles:
            fmt = NUMBER_FORMATS[kind][0] if kind else 0
            style_list.append(f'<xf numFmtId="{fmt}" fontId="{1 if bold else 0}" fillId="0" borderId="{1 if bold else 0}" xfId="0" applyNumberFormat="1"' + (' applyFont="1" applyBorder="1"' if bold else '') + '/>')
            styles[key] = len(style_list) - 1
        return styles[key]

    last_row = len(rows)
    total_row = bool(rows[-1]) and str(rows[-1][0]).strip() in ('合计', '总计', '小计', 'Total', 'Sum')
    widths = {}
    for r, row in enumerate(rows, 1):
        out_cells = []
        for c, _ in enumerate(row):
            ref = f'{_col(c)}{r}'
            v = cells.get(ref)
            if v is None or v == '':
                continue
            bold = r == 1 or (total_row and r == last_row)
            kind = kinds.get(ref)
            if isinstance(v, str) and v.startswith('='):
                val = _xl_eval(v[1:], cells)
                # the format of what it refers to: a product of money is money, a sum of money is money
                near = next((kinds[x] for x in re.findall(r'[A-Z]{1,3}\d+', v) if kinds.get(x) in ('¥', '$', ',')), None)
                if near:
                    kinds[ref] = near
                s = 1 if r == 1 else style_of(near, bold) if near or bold else 0
                cached = f'<v>{val:g}</v>' if isinstance(val, (int, float)) else ''
                computed += cached != ''
                unknown += cached == ''
                out_cells.append(f'<c r="{ref}"{f" s={chr(34)}{s}{chr(34)}" if s else ""}><f>{escape(v[1:])}</f>{cached}</c>')
                shown = f'{val:,.2f}' if isinstance(val, float) else str(val)
            elif isinstance(v, (int, float)):
                s = 1 if r == 1 else style_of(kind, bold) if kind or bold else 0
                out_cells.append(f'<c r="{ref}"{f" s={chr(34)}{s}{chr(34)}" if s else ""}><v>{v}</v></c>')
                shown = f'{v:,.2f}'
            else:
                if v not in strings:
                    strings.append(v)
                s = 1 if r == 1 else style_of(None, True) if bold else 0
                out_cells.append(f'<c r="{ref}" t="s"{f" s={chr(34)}{s}{chr(34)}" if s else ""}><v>{strings.index(v)}</v></c>')
                shown = v
            w = sum(2 if '一' <= ch <= '鿿' else 1 for ch in str(shown)) + 3
            widths[c] = max(widths.get(c, 8), min(60, w))
        xml.append(f'<row r="{r}">{"".join(out_cells)}</row>')
    cols = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{widths.get(i, 10)}" customWidth="1"/>' for i in range(max(map(len, rows))))
    NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    path = out / 'table.xlsx'
    fmts = ''.join(f'<numFmt numFmtId="{fid}" formatCode="{escape(code, {chr(34): "&quot;"})}"/>' for fid, code in NUMBER_FORMATS.values() if code)
    name = escape(str(a.get('name') or '表格'))[:31]
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                   '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{name}" sheetId="1" r:id="rId1"/></sheets><calcPr fullCalcOnLoad="1"/></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{NS}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>{cols}</cols><sheetData>{"".join(xml)}</sheetData>'
                   f'<autoFilter ref="A1:{_col(max(map(len, rows)) - 1)}{last_row}"/></worksheet>' if a.get('filter', True) and last_row > 1 else
                   f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{NS}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>{cols}</cols><sheetData>{"".join(xml)}</sheetData></worksheet>')
        z.writestr('xl/sharedStrings.xml', f'<?xml version="1.0" encoding="UTF-8"?><sst xmlns="{NS}" count="{len(strings)}" uniqueCount="{len(strings)}">' + ''.join(f'<si><t xml:space="preserve">{escape(s)}</t></si>' for s in strings) + '</sst>')
        z.writestr('xl/styles.xml', f'<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="{NS}"><numFmts count="{fmts.count("<numFmt ")}">{fmts}</numFmts>'
                   '<fonts count="2"><font><sz val="11"/><name val="Microsoft YaHei"/></font><font><b/><sz val="11"/><name val="Microsoft YaHei"/></font></fonts>'
                   '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFEEF2FA"/></patternFill></fill></fills>'
                   '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left/><right/><top/><bottom style="thin"><color rgb="FFC8CED8"/></bottom><diagonal/></border></borders>'
                   f'<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="{len(style_list)}">{"".join(style_list)}</cellXfs></styleSheet>')
    lines = [f'{len(rows)} 行 {max(map(len, rows))} 列的表格']
    if computed or unknown:
        lines.append(f'{computed} 个公式已经算好值，打开就能看到')
        if unknown:
            lines.append(f'{unknown} 个公式要 Excel 打开时再算')
    return done(*lines, files=[path])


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
    return done(f'{len(pages)} 篇笔记，{len(pairs)} 条链接，{len(sizes)} 个群', f'被链接最多：{"、".join(f"{k}（{len(back[k])}）" for k in hubs if back[k])}',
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
        Action('calc', '计算', [Field('text', '算式，一行一个，可以写 a = 3', 'area', '1/3 + 1/6\na = 2^10\na / 3',
                                    hint='one expression a line; name = expr stores a value for later lines; ^ is power; functions: sin cos tan sqrt log ln log2 log10 exp abs round floor ceil hypot factorial gcd lcm comb perm sinh cosh tanh; constants pi e')], calc,
               sample={'text': '1/3 + 1/6\na = 2^10\na / 3\nsqrt(2)\nfactorial(25)\ncomb(52, 5)'},
               help='Calculates exactly: fractions stay fractions (1/3 + 1/6 = 1/2), whole numbers have every digit (factorial(30)), with variables across lines. Use it instead of doing arithmetic in your head.',
               example={'text': '单价 = 12.8\n数量 = 37\n单价 * 数量 * (1 - 15/100)'},
               output='one line per expression: the expression = the exact value ≈ the decimal'),
        Action('solve', '解方程', [Field('equation', '方程（用 x）', value='x^3 - 2*x = 5', hint='an equation in x with one =, e.g. x^2 = 2 or 1000*(1+x)^10 = 2000'),
                                   Field('from', '从', 'number', -100, hint='the range searched for roots'), Field('to', '到', 'number', 100)], solve_eq,
               sample={'equation': 'x^2 = 2', 'from': -10, 'to': 10},
               help='Solves one equation in x numerically: every real root in the range, each to 12 digits, checked by putting it back. For a rate, a break-even point, an intersection.',
               example={'equation': '10000*(1+x)^5 = 15000', 'from': 0, 'to': 1},
               output='the roots, and a table of each root with both sides'),
        Action('plot', '画函数', [Field('expr', 'y =', value='sin(x)/x', hint='a function of x; several separated by ; are drawn together'),
                                 Field('from', '从', 'number', -10), Field('to', '到', 'number', 10)], plot, sample={'expr': 'sin(x)/x'},
               help='Draws functions of x with axes, breaks at poles, and reports each one’s highest and lowest point and its zeros.',
               example={'expr': 'x^2 - 4; 2*x + 1', 'from': -5, 'to': 5}, output='plot.png, plot.svg and a line per function'),
        Action('units', '换单位', [Field('value', '数值', 'number', 1), Field('from', '原单位', value='英里', hint='Chinese or English: 米 km 英尺 斤 lb 摄氏 ℉ 千瓦时 kcal psi mph 亩 GB …'),
                                  Field('to', '目标单位', value='千米')], units, sample={'value': 1, 'from': 'mile', 'to': 'km'},
               help='Converts units of length, weight, area, volume, time, speed, energy, power, pressure, angle, data size and temperature, with the value in every unit of its kind. Not currencies (rates change daily).',
               example={'value': 75, 'from': '华氏', 'to': '摄氏'}, output='the converted value and a table of the value in every unit of that kind')],
           use='Exact maths: fractions and big integers, solving equations, plotting functions, converting units'),
    Plugin('circuit', '电路计算', '科学', '解直流电路的电压电流，算 RC 充电', [
        Action('solve', '解电路', [Field('text', '一行一个元件：R1 a b 1k，节点 0 是地', 'area', 'V1 a 0 5\nR1 a b 1k\nR2 b 0 1k',
                                      hint='one part a line: name node node value; R resistor (Ω), V voltage source (V, + on the first node), I current source (A, flowing from the first node to the second); values like 4k7, 10k, 2.2M, 5V, 20mA; node 0 is ground')],
               circuit, sample={'text': 'V1 a 0 5\nR1 a b 1k\nR2 b 0 1k'},
               help='Solves a DC resistor network (modified nodal analysis, as SPICE does): every node voltage, each part’s voltage, current and power, and resistors that would overheat a 1/4 W part. DC only: no capacitors, inductors or transistors.',
               example={'text': 'V1 in 0 12\nR1 in out 4k7\nR2 out 0 2k2'}, output='node voltages, a table per part, warnings for hot resistors'),
        Action('rc', 'RC 充电', [Field('r', '电阻 Ω', 'number', 1000, unit='Ω'), Field('c', '电容 F', 'number', 1e-6, hint='farads: 1e-6 is 1 µF', unit='F'),
                                Field('v', '电压 V', 'number', 5, unit='V')], rc, sample={'r': 1000, 'c': 1e-6, 'v': 5},
               help='A capacitor charging through a resistor: the time constant τ = RC, the voltage and current over time with 1τ and 5τ marked, the energy stored.',
               example={'r': 10000, 'c': 0.00047, 'v': 9}, output='rc.png (voltage), rc_current.png (current), lines with τ and values')],
           use='Electronics: DC circuit node voltages/currents/power, and RC charging curves'),
    Plugin('logic', '逻辑验证', '科学', '穷举所有情况，判断命题是否恒真，给出反例', [
        Action('check', '验证', [Field('text', '用 and or not xor -> <->', value='(p -> q) and p -> q',
                                      hint='variables are words; operators from tight to loose: not, and, xor, or, -> (implies), <-> (equivalent); ∧ ∨ ¬ ⊕ → ↔ also work; up to 14 variables')], logic,
               sample={'text': '(p -> q) and p -> q'},
               help='Checks a statement in propositional logic by trying every case: always true, never true, or true sometimes with a counterexample; gives the truth table and the simplest equivalent statement (up to 8 variables). To test whether two statements mean the same, check A <-> B.',
               example={'text': 'not (a and b) <-> (not a or not b)'}, output='the verdict, the simplest form, the truth table (up to 64 rows)')],
           use='Logic: is a statement always true (tautology), counterexamples, truth table, simplest equivalent form'),
    Plugin('physics', '物理模拟', '科学', '抛体和单摆，算数值，出动画', [
        Action('throw', '抛体', [Field('speed', '速度 m/s', 'number', 30, unit='m/s', low=0), Field('angle', '角度', 'number', 45, hint='launch angle in degrees, 0 to 90', unit='°', low=0, high=90),
                                Field('drag', '空气阻力系数', 'number', .02, hint='k in a = -k·|v|·v, per metre; 0 is no air, a football about 0.01, a ping-pong ball about 0.1', low=0)], throw,
               sample={'speed': 20},
               help='Simulates a thrown object with air resistance (Runge-Kutta) beside the same throw without air: range, top height, flight time, landing speed, and an animation drawn to scale.',
               example={'speed': 25, 'angle': 35, 'drag': 0.015}, output='throw.gif, throw.png (the end), lines with the numbers'),
        Action('pendulum', '单摆', [Field('length', '长度 m', 'number', 1, unit='m', low=0), Field('angle', '起始角度', 'number', 40, unit='°', low=0, high=180),
                                   Field('damp', '阻尼', 'number', .1, hint='damping per second; 0 swings forever')], pendulum, sample={'length': 1},
               help='Simulates a pendulum with the full equation (not the small-angle shortcut): the real period against the textbook formula, the swing decaying with damping, an animation beside the angle-over-time curve.',
               example={'length': 2, 'angle': 60, 'damp': 0.05}, output='pendulum.gif, pendulum.png, lines with the period')],
           use='Physics simulations: projectile with air drag, pendulum with large angles, as animations with numbers'),
    Plugin('plan', '项目排期', '科学', '任务和依赖算出日期、关键路径和甘特图', [
        Action('make', '排期', [Field('text', '名字|天数|前置任务', 'area', '设计|3|\n开发|7|设计\n测试|3|开发\n文档|2|设计\n上线|1|测试,文档',
                                    hint='one task a line: name|days|tasks it waits for (comma separated, may be empty); days may be fractions'),
                              Field('start', '开始日期', value='', hint='YYYY-MM-DD; empty means today'),
                              Field('workdays', '只算工作日（跳过周末）', 'check', False)], plan,
               sample={'text': '设计|3|\n开发|7|设计\n测试|3|开发\n文档|2|设计\n上线|1|测试,文档', 'start': '2026-12-01'},
               help='Schedules tasks with durations and dependencies (critical path method): start and end dates, the critical path, how many days each other task can slip, a Gantt chart, and a calendar file to import.',
               example={'text': '需求|2|\n设计|3|需求\n后端|8|设计\n前端|6|设计\n联调|3|后端,前端\n上线|1|联调', 'start': '2027-01-04', 'workdays': True},
               output='plan.png (Gantt), plan.ics (import into Outlook/Google/Apple calendar), plan.csv, a table with dates and slack')],
           use='Project scheduling: dates, critical path, slack, Gantt chart and a calendar file from tasks and dependencies'),
    Plugin('sheet', '做 Excel', '科学', '用文字写表格，生成真的 .xlsx，公式也能算', [
        Action('make', '生成', [Field('name', '表名', value='表格', hint='the sheet name, up to 31 characters'),
                               Field('text', '用 | 分列，公式写 =', 'area', '产品|数量|单价|金额\n茶|3|¥20|=B2*C2\n咖啡|2|¥30|=B3*C3\n合计|||=SUM(D2:D3)',
                                     hint='one row a line, cells separated by |; the first row is the header; numbers, ¥12.5 / $3 money, 15% percentages, 1,200 and 2026-12-20 dates become real values; =formulas are kept (SUM AVERAGE MIN MAX COUNT ROUND ABS and arithmetic are also pre-computed); a last row starting 合计/总计 is bold')], sheet,
               sample={'text': '产品|数量|单价|金额\n茶|3|¥20|=B2*C2\n合计|||=SUM(D2:D2)'},
               help='Makes a real Excel file from a table written as text: typed numbers, money and percent formats, dates, formulas with their values already worked out, a bold frozen header with a filter, columns as wide as their contents.',
               example={'name': '报价单', 'text': '项目|数量|单价|小计\n设计|1|¥8000|=B2*C2\n开发|20|¥1200|=B3*C3\n合计|||=SUM(D2:D3)'},
               output='table.xlsx')], use='Excel files from text tables: formats, dates, formulas with values, frozen header'),
    Plugin('notes', '笔记关系图', '科学', '分析 Markdown 笔记的 [[链接]]，找孤岛和断链', [
        Action('map', '分析', [Field('folder', '笔记文件夹', 'folder', hint='a folder of .md notes linked with [[note name]] (Obsidian, Logseq style), subfolders included')], notes,
               sample={'_setup': _notes},
               help='Maps a Markdown notes vault: which notes link to which, groups of connected notes, the most linked ones, links to notes that do not exist, and notes nothing links to.',
               example={'folder': 'D:/笔记库'}, output='graph.png, a table per note (length, links out, links in), warnings for broken links and orphans')],
           use='Markdown notes vault: link graph, hubs, broken [[links]] and orphan notes'),
]
