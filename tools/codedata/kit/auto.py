"""Writes an analysis.py from the columns a person picked: an ordinary script, which they or the AI can read and change afterwards.
Every number in its sentences is worked out when it runs; nothing is typed in here."""
from __future__ import annotations

import json
import re


def suggest(profile: dict) -> dict:
    """What to look at when nobody has said: the money or amount column, the date, and up to three columns that divide the rows well."""
    rows = max(1, profile['rows'])
    numbers, days, groups = [], [], []
    for c in profile['columns']:
        name, unique = str(c['name']), c['unique']
        if c.get('kind') == 'number':
            whole = isinstance(c.get('min'), int) and isinstance(c.get('max'), int)
            serial = whole and unique > rows * .98 and c['max'] - c['min'] <= rows * 1.5 or re.search(r'(编号|单号|序号|电话|手机|邮编|年份|\bid\b|code|phone|zip|year)', name, re.I)
            if not serial and unique > 1:
                numbers.append((bool(re.search(r'(金额|销售额|收入|营业额|实付|总价|利润|成本|费用|amount|revenue|sales|total|paid|cost|profit)', name, re.I)), unique, name))
        elif c.get('kind') == 'date':
            days.append(name)
        elif 2 <= unique <= max(60, rows * .02) and unique < rows * .5 and c['missing'] < rows * .5:
            groups.append((0 if unique <= 30 else 1, unique, name))
    return {'value': max(numbers)[2] if numbers else '', 'date': days[0] if days else '', 'groups': [g[2] for g in sorted(groups, key=lambda g: (g[0], -g[1]))[:3]]}


ZH = {'title': '{} 分析', 'dup': '有 {} 行和别的行一模一样，当作重复录入，去掉了。', 'nodup': '没有完全重复的行。', 'miss': '{} 有 {} 行是空的或不是数字，合计里没有算它们。', 'nodate': '{} 有 {} 行认不出日期，看走势时没有算它们。', 'recheck': '每个数字都是这份脚本从原始文件算出来的，点“复核”会全部重算一遍来对。', 'far': '{} 里有 {} 个数离得特别远（最大 {}），留着没删，请看看是不是录错了。',
      'total': '{}合计', 'rows': '记录数', 'mean': '平均每条', 'median': '一半的记录不超过', 'lead': '从 {} 到 {}，{}合计 **{}**，共 {} 条。', 'lead2': '{}合计 **{}**，共 {} 条。', 'leadn': '一共 **{}** 条记录。', 'trend': '走势', 'best': '最高的是 **{}**（{}），最低的是 {}（{}）。', 'change': '最近完整的一段 {} 是 {}，比前一段{}了 {}。', 'up': '多', 'down': '少', 'line': '{}，按时间', 'part': '最后一段 {} 还没过完，图上看着低不等于变差。',
      'by': '按{}看', 'top': '**{}** 最多：{}，占 {}。前三名合起来占 {}。', 'top1': '**{}** 最多：{}，占 {}。', 'small': '其中 {} 不到 30 条记录，平均数会跳得厉害，别下结论。', 'chart': '{}：各{}', 'rest': '其余 {} 个', 'spread': '大小是怎么分布的', 'spread1': '一半的记录在 {} 到 {} 之间；最大的一成记录占了合计的 {}。', 'hist': '{} 的分布', 'count': '条数', 'file': '汇总', 'list': '、', 'cols': ('合计', '数量', '平均', '占比')}
EN = {'title': 'Analysis of {}', 'dup': '{} rows were exact copies of other rows and were dropped as entered twice.', 'nodup': 'No row is an exact copy of another.', 'miss': '{} is empty or not a number in {} rows; they are not in the totals.', 'nodate': '{} holds no readable date in {} rows; they are not in the trend.', 'recheck': 'Every figure was worked out by this script from the original file; Recheck works them all out again and compares.', 'far': '{} has {} values far from the rest (largest {}); they were kept. Check that they are not typing errors.',
      'total': 'Total {}', 'rows': 'Records', 'mean': 'Average each', 'median': 'Half are at most', 'lead': 'From {} to {}, {} adds up to **{}** over {} records.', 'lead2': '{} adds up to **{}** over {} records.', 'leadn': '**{}** records in all.', 'trend': 'Over time', 'best': 'The highest is **{}** ({}), the lowest {} ({}).', 'change': 'The last complete period, {}, is {}: {} than the one before by {}.', 'up': 'more', 'down': 'less', 'line': '{} over time', 'part': 'The last period, {}, is not over yet: a low point there does not mean a fall.',
      'by': 'By {}', 'top': '**{}** leads: {}, {} of the total. The first three together make {}.', 'top1': '**{}** leads: {}, {} of the total.', 'small': '{} have fewer than 30 records; their averages jump about, so draw no conclusion.', 'chart': '{} by {}', 'rest': '{} others', 'spread': 'How the sizes spread', 'spread1': 'Half of the records lie between {} and {}; the largest tenth make {} of the total.', 'hist': 'Spread of {}', 'count': 'Records', 'file': 'summary', 'list': ', ', 'cols': ('total', 'count', 'average', 'share')}

SCRIPT = '''"""{doc}"""
import statistics

import cd

FILE = {file}
VALUE = {value}      # {c_value}
DATE = {date}      # {c_date}
GROUPS = {groups}      # {c_groups}
W = {words}

raw = cd.read(FILE)
t = raw.unique()
cd.title(W['title'].format({name}))
cd.note(W['dup'].format(f'{{len(raw) - len(t):,}}') if len(raw) > len(t) else W['nodup'])


def value(rows):
    """What a set of rows amounts to: the sum of VALUE, or how many there are."""
    return sum(rows.numbers(VALUE)) if VALUE else len(rows)


def by(name):
    """One row a value of this column: its amount, how many records, the average, the share; largest first."""
    a, n, m, p = W['cols']
    parts = {{}}
    i, k = t.columns.index(name), t.columns.index(VALUE) if VALUE else -1
    for r in t.rows:
        s = parts.setdefault(cd.named(r[i]), [0, 0])
        s[1] += 1
        if k >= 0 and isinstance(r[k], (int, float)):
            s[0] += r[k]
    rows = [[key, round(s[0], 2) if VALUE else s[1], s[1], round(s[0] / s[1], 2) if VALUE else None, (s[0] if VALUE else s[1]) / whole if whole else 0] for key, s in parts.items()]
    return cd.Table([name, a, n, m, p], sorted(rows, key=lambda r: -r[1]))


whole = value(t)
money = cd.short(whole)
if VALUE:
    nums = sorted(t.numbers(VALUE))
    if len(t) > len(nums):
        cd.note(W['miss'].format(VALUE, f'{{len(t) - len(nums):,}}'))
days = [d for d in t.col(DATE) if hasattr(d, 'year')] if DATE else []
if DATE and len(days) < len(t):
    cd.note(W['nodate'].format(DATE, f'{{len(t) - len(days):,}}'))
span = (str(min(days))[:10], str(max(days))[:10]) if days else None
if VALUE:
    cd.say(W['lead'].format(*span, VALUE, money, f'{{len(t):,}}') if span else W['lead2'].format(VALUE, money, f'{{len(t):,}}'), evidence={{'total': whole, 'rows': len(t)}})
    cd.stats({{W['total'].format(VALUE): money, W['rows']: f'{{len(t):,}}', W['mean']: cd.short(whole / len(nums)) if nums else '—', W['median']: cd.short(statistics.median(nums)) if nums else '—'}})
else:
    cd.say(W['leadn'].format(f'{{len(t):,}}'), evidence=len(t))

if days:
    cd.head(W['trend'])
    p = t.period(DATE, '_p')
    line = {{}}
    at, k = len(p.columns) - 1, t.columns.index(VALUE) if VALUE else -1
    for r in p.rows:
        if r[at] is not None:
            line[r[at]] = line.get(r[at], 0) + (r[k] if k >= 0 and isinstance(r[k], (int, float)) else 0 if VALUE else 1)
    keys = sorted(line)
    if len(keys) > 1:
        import calendar
        last = max(days)
        ended = len(keys[-1]) == 10 or (len(keys[-1]) == 7 and last.day == calendar.monthrange(last.year, last.month)[1]) or (len(keys[-1]) == 4 and (last.month, last.day) == (12, 31))
        full = keys if ended else keys[:-1]
        top, low = max(full, key=line.get), min(full, key=line.get)
        cd.say(W['best'].format(top, cd.short(line[top]), low, cd.short(line[low])), evidence={{top: line[top], low: line[low]}})
        if len(full) > 2 and line[full[-2]]:
            now, before = line[full[-1]], line[full[-2]]
            cd.say(W['change'].format(full[-1], cd.short(now), W['up'] if now >= before else W['down'], f'{{abs(now / before - 1):.1%}}'), evidence={{full[-1]: now, full[-2]: before}})
        if not ended:
            cd.say(W['part'].format(keys[-1]))
        cd.chart(cd.line(keys, [round(line[k_], 2) for k_ in keys], W['line'].format(VALUE or W['rows'])))

for name in GROUPS:
    g = by(name)
    cd.head(W['by'].format(name))
    first = g.rows[0]
    three = sum(r[4] for r in g.rows[:3])
    cd.say((W['top'] if len(g) > 3 else W['top1']).format(first[0], cd.short(first[1]), f'{{first[4]:.1%}}', f'{{three:.1%}}'), evidence=g.head(3))
    few = [r[0] for r in g.rows if r[2] < 30]
    if few and len(few) < len(g):
        cd.say(W['small'].format(W['list'].join(map(str, few[:5]))))
    shown = [(r[0], r[1]) for r in g.rows[:12]]
    if len(g) > 13:
        shown.append((W['rest'].format(len(g) - 12), sum(r[1] for r in g.rows[12:])))
    cd.chart(cd.hbar([s[0] for s in shown], [s[1] for s in shown], W['chart'].format(VALUE or W['rows'], name), sort=False))
    keep = g.columns if VALUE else [c for c in g.columns if c != W['cols'][2] and c != W['cols'][0]]
    view = cd.Table(g.columns, [[*r[:4], f'{{r[4]:.1%}}'] for r in g.rows]).pick(*keep)
    cd.table(view, most=15)
    cd.save_xlsx(cd.Table(g.columns, g.rows).pick(*keep), f'{{name}}{{W["file"]}}')

if VALUE and len(nums) >= 20 and nums[0] < nums[-1]:
    cd.head(W['spread'])
    q = statistics.quantiles(nums, n=4)
    cd.say(W['spread1'].format(cd.short(q[0]), cd.short(q[2]), f'{{sum(nums[-max(1, len(nums) // 10):]) / whole:.0%}}' if whole else '—'), evidence={{'q1': q[0], 'q3': q[2]}})
    edge = statistics.quantiles(nums, n=100)[98]
    cd.chart(cd.histogram([v for v in nums if v <= edge], W['hist'].format(VALUE)))
    far = [v for v in nums if v > q[2] + 3 * (q[2] - q[0])]
    if far and q[2] > q[0]:
        cd.note(W['far'].format(VALUE, f'{{len(far):,}}', cd.short(far[-1])))
cd.note(W['recheck'])
'''


def script(file: str, value: str, date: str, groups: list, zh: bool) -> str:
    q = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731
    words = ZH if zh else EN
    stem = re.sub(r'\.[^.]+$', '', file.replace('\\', '/').split('/')[-1])
    return SCRIPT.format(doc='按你选的列自动写的分析，可以接着改。' if zh else 'Written from the columns you picked; change it as you like.', file=q(file), value=q(value), date=q(date), groups=q(list(groups)), name=q(stem), words=repr(words),
                         c_value='看哪个数，空的就是数条数' if zh else 'the number to look at; empty counts records', c_date='按哪一列看时间' if zh else 'the column of dates', c_groups='按哪几列分开看' if zh else 'the columns to divide by')
