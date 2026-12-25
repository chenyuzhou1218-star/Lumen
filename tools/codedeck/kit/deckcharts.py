"""A slide's chart. `ready` reads what was written (and says plainly what is wrong with it); `svg` draws it for the page and the PDF.
pptx.py writes the same thing as a real PowerPoint chart: same scale, same colours, same plot area, its numbers in a small workbook inside the file."""
from __future__ import annotations

from html import escape
import math
import re

import measure

TYPES = ('bar', 'stack', 'percent', 'hbar', 'line', 'area', 'donut', 'pie', 'waterfall')
AX, LABEL = 15, 15.5      # sizes of the words on the axes and on the bars


class Bad(ValueError):
    """What is wrong with the chart, in words."""


def number(v, where: str) -> float | None:
    if v is None or v == '':
        return None
    if isinstance(v, bool):
        raise Bad(f'{where}：{v} 不是数字')
    if isinstance(v, (int, float)):
        if not math.isfinite(v):
            raise Bad(f'{where}：{v} 不是数字')
        return float(v)
    s = re.sub(r'[,\s¥￥$€£%％]', '', str(v)).replace('−', '-').replace('–', '-')
    try:
        return float(s)
    except ValueError:
        raise Bad(f'{where}：“{v}”不是数字') from None


def nice_step(span: float, count: int = 5) -> float:
    if span <= 0:
        return 1.0
    raw = span / count
    power = 10 ** math.floor(math.log10(raw))
    return next((m * power for m in (1, 2, 2.5, 5) if raw <= m * power), 10 * power)


def scale(values: list, zero: bool) -> tuple:
    lo, hi = min(values), max(values)
    if zero or (lo > 0 and lo < hi * .5):
        lo, hi = min(0, lo), max(0, hi)
    if lo == hi:
        hi = lo + (abs(lo) or 1)
    step = nice_step(hi - lo, 4)
    low, high = math.floor(lo / step + 1e-9) * step, math.ceil(hi / step - 1e-9) * step
    return round(low, 10), round(high, 10), step


def ready(spec, theme: dict) -> dict:
    if not isinstance(spec, dict) or not spec:
        raise Bad('没有写 chart：要有 type、labels、values')
    kind = spec.get('type', 'bar')
    if kind not in TYPES:
        raise Bad(f'没有 {kind} 这种图。有：{"、".join(TYPES)}')
    labels = [str(x) for x in (spec.get('labels') or [])]
    raw = spec.get('values')
    if isinstance(raw, list) and raw and all(isinstance(x, dict) and 'values' in x for x in raw):
        raw = {str(x.get('name', '')): x['values'] for x in raw}
    if not labels or not raw:
        raise Bad('图表没有数据：labels 和 values 都要写')
    series = {str(k): v for k, v in raw.items()} if isinstance(raw, dict) else {str(spec.get('name') or spec.get('title') or ''): raw}
    for name, values in series.items():
        if not isinstance(values, (list, tuple)):
            raise Bad(f'values 里的“{name}”要写成一串数字')
        if len(values) != len(labels):
            raise Bad(f'标签有 {len(labels)} 个，{"“" + name + "”的" if name else ""}数值有 {len(values)} 个，对不上')
        series[name] = [number(v, f'{name or "数值"} {labels[i]}') for i, v in enumerate(values)]
    flat = [v for s in series.values() for v in s if v is not None]
    if not flat:
        raise Bad('图表里一个数字都没有')
    places = max((len(f'{v:.4f}'.rstrip('0').split('.')[1]) for v in flat), default=0)
    out = {'type': kind, 'labels': labels, 'series': series, 'unit': str(spec.get('unit') or ''), 'places': min(2, places), 'title': str(spec.get('title') or '')}
    colors = list(theme['series'])
    names = list(series)
    if kind in ('donut', 'pie'):
        if len(names) > 1:
            raise Bad('环形图只能放一组数')
        pairs = sorted(((labels[i], v) for i, v in enumerate(series[names[0]]) if v), key=lambda p: -p[1])
        if any(v < 0 for _n, v in pairs):
            raise Bad('环形图里不能有负数')
        if not pairs:
            raise Bad('环形图里全是 0')
        if len(pairs) > 6:
            pairs = pairs[:5] + [(str(spec.get('rest') or ('其他' if any(ord(c) > 0x2E7F for c in ''.join(labels)) else 'Other')), sum(v for _n, v in pairs[5:]))]
        total = sum(v for _n, v in pairs)
        share = [v / total * 100 for _n, v in pairs]
        whole = [math.floor(x) for x in share]                      # rounded so that the parts still add up to 100
        for i in sorted(range(len(share)), key=lambda i: whole[i] - share[i])[:100 - sum(whole)]:
            whole[i] += 1
        out['parts'] = [(n, v, f'{w}%' if x >= 1 else '<1%', colors[i]) for i, ((n, v), w, x) in enumerate(zip(pairs, whole, share))]
        out['labels'], out['series'] = [n for n, _v in pairs], {names[0]: [v for _n, v in pairs]}
        return out
    if kind == 'waterfall':
        if len(names) > 1:
            raise Bad('瀑布图只能放一组数')
        values = [v or 0 for v in series[names[0]]]
        totals = {str(x) for x in (spec.get('totals') or [labels[0], labels[-1]])}
        base, up, down, whole, at = [], [], [], [], 0.0
        for name, v in zip(labels, values):
            if name in totals:
                at = v if v else at
                base.append(0.0); up.append(None); down.append(None); whole.append(at)
            else:
                base.append(min(at, at + v)); whole.append(None)
                up.append(v if v >= 0 else None); down.append(-v if v < 0 else None)
                at += v
        out['steps'] = {'base': base, 'whole': whole, 'up': up, 'down': down, 'shown': [w if w is not None else v for w, v in zip(whole, values)]}
        out['colors'] = [theme['ink2'], theme['accent'], theme['series'][4] if theme['series'][4] != theme['accent'] else theme['series'][2]]
        tops = [b + (w or 0) + (u or 0) + (d or 0) for b, w, u, d in zip(base, whole, up, down)]
        out['scale'] = scale([0, *tops], True)
        out['show'] = True
        return out
    if len(names) > 6:
        keep = sorted(names, key=lambda k: -sum(abs(v or 0) for v in series[k]))[:5]
        rest = [k for k in names if k not in keep]
        series = {**{k: series[k] for k in names if k in keep}, '其他': [sum(series[k][i] or 0 for k in rest) for i in range(len(labels))]}
        out['series'], names = series, list(series)
    out['colors'] = [theme['accent']] if len(names) == 1 else [theme['muted'], theme['accent']] if len(names) == 2 and kind != 'percent' and kind != 'stack' else colors[:len(names)]
    out['mark'] = [i for i, x in enumerate(labels) if x in {str(h) for h in (spec.get('highlight') if isinstance(spec.get('highlight'), list) else [spec.get('highlight')])}]
    out['muted'] = theme['muted']
    if kind == 'percent':
        for i in range(len(labels)):
            if any((series[n][i] or 0) < 0 for n in names):
                raise Bad('百分比堆叠图里不能有负数')
        out['scale'] = (0, 100, 25)
    elif kind == 'stack':
        out['scale'] = scale([0] + [sum(max(0, series[n][i] or 0) for n in names) for i in range(len(labels))] + [sum(min(0, series[n][i] or 0) for n in names) for i in range(len(labels))], True)
    else:
        out['scale'] = scale(flat, kind in ('bar', 'hbar', 'area'))
    count = len(labels) * (len(names) if kind in ('bar', 'hbar') else 1)
    out['show'] = {'bar': count <= 14, 'hbar': count <= 24, 'stack': len(labels) <= 10, 'percent': len(labels) <= 10}.get(kind, False)
    return out


def words(c: dict, v: float, unit: bool = True) -> str:
    return f'{v:,.{c["places"]}f}' + (c['unit'] if unit and len(c['unit']) <= 3 else '')


def frame(c: dict, w: float, h: float, font: str) -> dict:
    """Where the plot sits in the box. PowerPoint is told the same place."""
    names = list(c['series'])
    legend = len(names) > 1 or c['type'] == 'waterfall' and False
    top = (38 if legend else 8) + (22 if c['show'] and c['type'] != 'hbar' else 6)
    lo, hi, step = c['scale']
    if c['type'] == 'hbar':
        side = min(w * .36, max(measure.width(x, AX + 1, font) for x in c['labels']) + 16)
        return {'legend': legend, 'left': side, 'right': w - 84, 'top': top - 6, 'bottom': h - 6}
    axis = not (c['show'] and c['type'] in ('bar', 'waterfall'))
    side = max(measure.width(words({**c, 'places': 0 if float(step).is_integer() else c['places']}, v, c['type'] == 'percent'), AX, font) for v in (lo, hi)) + 14 if axis else 2
    return {'legend': legend, 'left': side + (12 if c['type'] == 'percent' else 0), 'right': w - (70 if c['type'] in ('line', 'area') else 4), 'top': top, 'bottom': h - 34, 'axis': axis}


def _bar(x, y, w, h, fill, up=True, r=3) -> str:
    r = min(r, w / 2, h)
    if h <= .5:
        return ''
    d = (f'M{x:.1f} {y + h:.1f}V{y + r:.1f}Q{x:.1f} {y:.1f} {x + r:.1f} {y:.1f}H{x + w - r:.1f}Q{x + w:.1f} {y:.1f} {x + w:.1f} {y + r:.1f}V{y + h:.1f}Z' if up and r > 0
         else f'M{x:.1f} {y:.1f}H{x + w:.1f}V{y + h:.1f}H{x:.1f}Z')
    return f'<path d="{d}" fill="{fill}"/>'


def svg(c: dict, theme: dict, w: float, h: float, font: str) -> str:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}" role="img">']
    ink, ink2, grid = theme['ink'], theme['ink2'], theme['line']

    def text(x, y, value, size=AX, fill=ink2, anchor='start', weight=400):
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{escape(str(value))}</text>')

    if c['type'] in ('donut', 'pie'):
        r = min(w, h) / 2 - 4
        inner = r * .62 if c['type'] == 'donut' else 0
        cx, cy, a = w / 2, h / 2, -math.pi / 2
        total = sum(p[1] for p in c['parts'])
        if len(c['parts']) == 1:
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{(r + inner) / 2}" fill="none" stroke="{c["parts"][0][3]}" stroke-width="{r - inner}"/>')
        for name, v, share, color in c['parts'] if len(c['parts']) > 1 else []:
            b = a + v / total * 2 * math.pi
            big = 1 if b - a > math.pi else 0
            p = lambda rad, t: f'{cx + rad * math.cos(t):.2f} {cy + rad * math.sin(t):.2f}'  # noqa: E731
            d = f'M{p(r, a)}A{r:.2f} {r:.2f} 0 {big} 1 {p(r, b)}' + (f'L{p(inner, b)}A{inner:.2f} {inner:.2f} 0 {big} 0 {p(inner, a)}Z' if inner else f'L{cx} {cy}Z')
            out.append(f'<path d="{d}" fill="{color}" stroke="{theme["bg"]}" stroke-width="2.5"><title>{escape(name)} {share}</title></path>')
            a = b
        return ''.join(out) + '</svg>'
    f = frame(c, w, h, font)
    left, right, top, bottom = f['left'], f['right'], f['top'], f['bottom']
    names, labels, n = list(c['series']), c['labels'], len(c['labels'])
    lo, hi, step = c['scale']
    if f['legend']:
        x = 2.0
        for name, color in zip(names, c['colors']):
            out.append(f'<rect x="{x:.1f}" y="6" width="13" height="13" rx="3" fill="{color}"/>')
            text(x + 20, 18, name, AX, ink)
            x += 20 + measure.width(name, AX, font) + 24
    if c['type'] == 'hbar':
        band = (bottom - top) / n
        size = min(30, band * .66 / len(names))
        for i, label in enumerate(labels):
            mid = top + band * (i + .5)
            text(left - 12, mid + 5.5, label, AX + 1, ink, 'end')
            for k, name in enumerate(names):
                v = c['series'][name][i]
                if v is None:
                    continue
                y = mid - size * len(names) / 2 + k * size
                zero = left + (0 - lo) / (hi - lo) * (right - left)
                end = left + (v - lo) / (hi - lo) * (right - left)
                color = c['muted'] if c['mark'] and i not in c['mark'] and len(names) == 1 else c['colors'][k]
                out.append(f'<rect x="{min(zero, end):.1f}" y="{y + 1:.1f}" width="{max(1, abs(end - zero)):.1f}" height="{size - 2:.1f}" rx="3" fill="{color}"><title>{escape(label)}：{words(c, v)}</title></rect>')
                if c['show']:
                    text(max(zero, end) + 8, y + size / 2 + 5.5, words(c, v), LABEL, ink, 'start', 600)
        return ''.join(out) + '</svg>'
    y_of = lambda v: bottom - (v - lo) / (hi - lo) * (bottom - top)  # noqa: E731
    if f['axis']:
        v = lo
        while v <= hi + step * .01:
            out.append(f'<line x1="{left:.1f}" x2="{right:.1f}" y1="{y_of(v):.1f}" y2="{y_of(v):.1f}" stroke="{grid}"/>')
            text(left - 10, y_of(v) + 5, words({**c, 'places': 0 if float(step).is_integer() else c['places']}, v, c['type'] == 'percent') + ('%' if c['type'] == 'percent' and c['unit'] != '%' else ''), AX, ink2, 'end')
            v += step
    lined = c['type'] in ('line', 'area')
    band = (right - left) / (max(1, n - 1) if lined else n)
    x_of = (lambda i: left + band * i) if lined and n > 1 else (lambda i: left + band * (i + .5))
    every = max(1, math.ceil((max(measure.width(x, AX, font) for x in labels) + 8) / band))
    for i, label in enumerate(labels):
        if i % every == 0:
            text(x_of(i), bottom + 24, label, AX, ink2, 'middle')
    if c['type'] == 'waterfall':
        size, s = min(84, band * .62), c['steps']
        for i in range(n):
            for part, color in zip(('whole', 'up', 'down'), c['colors']):
                v = s[part][i]
                if v is not None:
                    a, b = y_of(s['base'][i] + max(0, v)), y_of(s['base'][i] + min(0, v))
                    out.append(_bar(x_of(i) - size / 2, a, size, max(1, b - a), color, r=0))
                    text(x_of(i), a - 8, ('+' if part == 'up' and v else '−' if part == 'down' else '') + words(c, abs(v)), LABEL, ink, 'middle', 600)
            if i + 1 < n:
                level = s['base'][i] + (s['whole'][i] or s['up'][i] or 0) if s['down'][i] is None else s['base'][i]
                out.append(f'<line x1="{x_of(i) + size / 2:.1f}" x2="{x_of(i + 1) - size / 2:.1f}" y1="{y_of(level):.1f}" y2="{y_of(level):.1f}" stroke="{ink2}" stroke-dasharray="3 3"/>')
    elif c['type'] == 'bar':
        size = min(84, band * .64 / len(names))
        for i in range(n):
            for k, name in enumerate(names):
                v = c['series'][name][i]
                if v is None:
                    continue
                x = x_of(i) - size * len(names) / 2 + k * size
                a, b = y_of(max(0, v)), y_of(min(0, v))
                color = c['muted'] if c['mark'] and i not in c['mark'] and len(names) == 1 else c['colors'][k]
                out.append(_bar(x + 1, a, size - 2, max(1, b - a), color, v >= 0, 0))
                if c['show']:
                    text(x + size / 2, a - 8 if v >= 0 else b + 19, words(c, v), LABEL if len(names) == 1 else LABEL - 2, ink, 'middle', 600)
        out.append(f'<line x1="{left:.1f}" x2="{right:.1f}" y1="{y_of(0):.1f}" y2="{y_of(0):.1f}" stroke="{ink2}" stroke-width="1"/>')
    elif c['type'] in ('stack', 'percent'):
        size = min(96, band * .62)
        for i in range(n):
            whole = sum(c['series'][k][i] or 0 for k in names) or 1
            up = down = 0.0
            for k, name in enumerate(names):
                v = (c['series'][name][i] or 0) / (whole / 100 if c['type'] == 'percent' else 1)
                if not v:
                    continue
                a, b = (y_of(up + v), y_of(up)) if v >= 0 else (y_of(down), y_of(down + v))
                up, down = (up + v, down) if v >= 0 else (up, down + v)
                out.append(_bar(x_of(i) - size / 2, a, size, b - a, c['colors'][k], r=0))
                if c['show'] and b - a > 20:
                    from layout import on
                    text(x_of(i), (a + b) / 2 + 5, f'{v:.0f}%' if c['type'] == 'percent' else words(c, v, False), LABEL - 2, on(c['colors'][k]), 'middle', 600)
    else:
        for k, name in enumerate(names):
            pts = [(x_of(i), y_of(v)) for i, v in enumerate(c['series'][name]) if v is not None]
            if not pts:
                continue
            d = 'M' + 'L'.join(f'{x:.1f} {y:.1f}' for x, y in pts)
            if c['type'] == 'area':
                out.append(f'<path d="{d}L{pts[-1][0]:.1f} {y_of(max(lo, 0)):.1f}L{pts[0][0]:.1f} {y_of(max(lo, 0)):.1f}Z" fill="{c["colors"][k]}" fill-opacity=".18"/>')
            out.append(f'<path d="{d}" fill="none" stroke="{c["colors"][k]}" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>')
            last = next(v for v in reversed(c['series'][name]) if v is not None)
            out.append(f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="5" fill="{c["colors"][k]}"/>')
            text(pts[-1][0] + 11, pts[-1][1] + 5.5, words(c, last), LABEL, ink, 'start', 600)
    return ''.join(out) + '</svg>'
