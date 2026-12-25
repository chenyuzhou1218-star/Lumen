"""For programmers: APIs, databases, logs, regular expressions, data formats, timing."""
from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import statistics
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request

from kit import Action, Field, Plugin, Stop, done, need, number, path_of, read_text, within

# --- API tests ---------------------------------------------------------------------------------------------------------


def _requests(text: str) -> list:
    """Requests written one after another:

        POST https://api.example.com/login 200
          H Content-Type: application/json
          B {"user": "a", "pass": "b"}
          J data.token exists
          S token = data.token
          T 800
        GET https://api.example.com/me 200 "name"
          H Authorization: Bearer {{token}}
    """
    out, wrong = [], []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        m = re.match(r'^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(\S+)(?:\s+(\d{3}))?(?:\s+"(.*)")?\s*$', line, re.I)
        if m:
            out.append({'method': m.group(1).upper(), 'url': m.group(2), 'status': int(m.group(3)) if m.group(3) else None,
                        'contains': [m.group(4)] if m.group(4) else [], 'headers': {}, 'body': None, 'json': [], 'save': [], 'ms': None})
            continue
        if not out:
            wrong.append(f'第 {n} 行：最前面要是请求，像 GET https://… 200（现在是 {line[:50]}）')
            continue
        kind, _, rest = line.partition(' ')
        r = out[-1]
        kind = kind.upper().rstrip(':')
        if kind == 'H' and ':' in rest:
            k, v = rest.split(':', 1)
            r['headers'][k.strip()] = v.strip()
        elif kind == 'B':
            r['body'] = rest
        elif kind == 'E':
            r['contains'].append(rest.strip().strip('"'))
        elif kind == 'J':
            r['json'].append(rest.strip())
        elif kind == 'S' and '=' in rest:
            name, path = rest.split('=', 1)
            r['save'].append((name.strip(), path.strip()))
        elif kind == 'T':
            r['ms'] = float(re.sub(r'[^\d.]', '', rest) or 0) or None
        else:
            wrong.append(f'第 {n} 行：{line[:50]}')
    if wrong:
        raise Stop(f'有 {len(wrong)} 行看不懂：{"；".join(wrong[:6])}。一个请求是“GET 地址 状态码”，下面可以跟 H 请求头、B 请求体、E 要包含的字、J JSON 检查、S 存变量、T 最多毫秒')
    return out


def _dig(data, path: str):
    """data.items[0].id from parsed JSON; KeyError when it is not there."""
    cur = data
    for part in re.findall(r'[^.\[\]]+|\[\d+\]', path):
        if part.startswith('['):
            cur = cur[int(part[1:-1])]
        else:
            if not isinstance(cur, dict) or part not in cur:
                raise KeyError(path)
            cur = cur[part]
    return cur


def _check_json(data, rule: str):
    """path exists | path == value | path != value | path > n | path < n | path contains text. Returns a problem or None."""
    m = re.match(r'^(\S+)\s+(exists|==|!=|>=|<=|>|<|contains)\s*(.*)$', rule)
    if not m:
        return f'看不懂 JSON 检查：{rule}'
    path, op, want = m.groups()
    try:
        got = _dig(data, path)
    except (KeyError, IndexError, TypeError):
        return f'{path} 不存在'
    if op == 'exists':
        return None
    try:
        expect = json.loads(want)
    except ValueError:
        expect = want.strip('"')
    ok = {'==': lambda: got == expect, '!=': lambda: got != expect, '>': lambda: got > expect, '<': lambda: got < expect,
          '>=': lambda: got >= expect, '<=': lambda: got <= expect, 'contains': lambda: str(expect) in json.dumps(got, ensure_ascii=False)}[op]
    try:
        return None if ok() else f'{path} 是 {json.dumps(got, ensure_ascii=False)[:60]}，要 {op} {want}'
    except TypeError:
        return f'{path} 是 {json.dumps(got, ensure_ascii=False)[:60]}，不能和 {want} 比'


def api_test(a, out):
    """Requests in order, each with what it must return; values saved from one answer go into the next as {{name}}."""
    plan = _requests(str(need(a, 'requests', '请求')))
    if not plan:
        raise Stop('一行一个请求：GET 地址 200 "要包含的字"')
    timeout = within(a, 'timeout', 15, 1, 300, '超时秒数')
    names: dict = {}
    rows, bad, log = [['请求', '状态', '毫秒', '结果']], [], []
    put = lambda s: re.sub(r'\{\{(\w+)\}\}', lambda m: str(names.get(m.group(1), m.group(0))), s)  # noqa: E731
    for r in plan:
        url = put(r['url'])
        headers = {'User-Agent': 'CodeTools', **{k: put(v) for k, v in r['headers'].items()}}
        body = put(r['body']).encode('utf-8') if r['body'] is not None else None
        if body is not None and not any(k.lower() == 'content-type' for k in headers):
            headers['Content-Type'] = 'application/json' if body.strip()[:1] in (b'{', b'[') else 'text/plain; charset=utf-8'
        started = time.perf_counter()
        try:
            req = urllib.request.Request(url, data=body, method=r['method'], headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status, text = resp.status, resp.read(2_000_000).decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            status, text = e.code, e.read(200_000).decode('utf-8', 'replace')
        except (urllib.error.URLError, OSError, ValueError) as e:
            status, text = 0, str(getattr(e, 'reason', e))
        ms = (time.perf_counter() - started) * 1000
        problems = []
        if status == 0:
            problems.append(f'连不上：{text[:80]}')
        if r['status'] is not None and status != r['status']:
            problems.append(f'状态 {status}，要 {r["status"]}')
        for word in r['contains']:
            if put(word) not in text:
                problems.append(f'返回里没有“{put(word)}”')
        if r['ms'] is not None and ms > r['ms']:
            problems.append(f'用了 {ms:.0f} 毫秒，要在 {r["ms"]:g} 以内')
        if r['json'] or r['save']:
            try:
                data = json.loads(text)
            except ValueError:
                data = None
                problems.append('返回的不是 JSON')
            if data is not None:
                problems += [p for p in (_check_json(data, put(rule)) for rule in r['json']) if p]
                for name, path in r['save']:
                    try:
                        names[name] = _dig(data, path)
                    except (KeyError, IndexError, TypeError):
                        problems.append(f'存不了 {name}：{path} 不存在')
        rows.append([f'{r["method"]} {url}'[:70], status, f'{ms:.0f}', '通过' if not problems else '不对'])
        bad += [f'{r["method"]} {url}：{p}' for p in problems]
        log.append({'request': f'{r["method"]} {url}', 'status': status, 'ms': round(ms), 'problems': problems, 'answer': text[:2000]})
    report = out / 'api_report.json'
    report.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding='utf-8')
    passed = sum(1 for x in log if not x['problems'])
    return done(f'{len(plan)} 个请求，{passed} 个通过，{len(plan) - passed} 个不对', f'最慢 {max(x["ms"] for x in log)} 毫秒；每个返回的前 2000 字在 api_report.json',
                table=rows, warnings=bad, files=[report])


def _server(o):
    """A little server on this computer, for the sample: GET /ok, POST /login returns a token, GET /me wants it."""
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def _send(self, code, body, kind='application/json'):
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.end_headers()
            self.wfile.write(body.encode('utf-8'))

        def do_GET(self):
            if self.path == '/ok':
                self._send(200, 'hello world', 'text/plain')
            elif self.path == '/me':
                good = self.headers.get('Authorization') == 'Bearer t123'
                self._send(200 if good else 401, json.dumps({'name': 'Lumen'} if good else {'error': 'no token'}))
            else:
                self._send(404, '{}')

        def do_POST(self):
            self.rfile.read(int(self.headers.get('Content-Length') or 0))
            self._send(200, json.dumps({'data': {'token': 't123', 'expires': 3600}}))

        def log_message(self, *x):
            pass

    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    p = s.server_address[1]
    return {'requests': f'GET http://127.0.0.1:{p}/ok 200 "hello"\nPOST http://127.0.0.1:{p}/login 200\n  B {{"user": "a"}}\n  J data.expires > 60\n  S token = data.token\n'
                        f'GET http://127.0.0.1:{p}/me 200\n  H Authorization: Bearer {{{{token}}}}\n  J name == "Lumen"\nGET http://127.0.0.1:{p}/nope 404'}


# --- SQLite ------------------------------------------------------------------------------------------------------------

def _ro(path: Path):
    if not path.stat().st_size:
        raise Stop(f'{path.name} 是空的，不是数据库')
    try:
        con = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
        con.execute('SELECT name FROM sqlite_master LIMIT 1')
        return con
    except sqlite3.DatabaseError as e:
        raise Stop(f'这不是能打开的 SQLite 数据库：{e}') from e


def db_look(a, out):
    """Every table: rows, columns with their types, the primary key, what it points to, its indexes."""
    path = path_of(a, 'file')
    con = _ro(path)
    rows = [['表', '行数', '列（类型）', '主键', '指向', '索引']]
    for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        cols = con.execute(f'PRAGMA table_info("{name}")').fetchall()
        fks = con.execute(f'PRAGMA foreign_key_list("{name}")').fetchall()
        idx = [r[1] for r in con.execute(f'PRAGMA index_list("{name}")').fetchall() if not r[1].startswith('sqlite_autoindex')]
        rows.append([name, con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0], '、'.join(f'{c[1]}（{c[2] or "?"}）' for c in cols)[:120],
                     '、'.join(c[1] for c in cols if c[5]) or '—', '、'.join(f'{f[3]}→{f[2]}.{f[4]}' for f in fks) or '—', '、'.join(idx) or '—'])
    views = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='view'")]
    con.close()
    size = path.stat().st_size
    from kit import human
    return done(f'{len(rows) - 1} 张表', *([f'{len(views)} 个视图：{"、".join(views[:8])}'] if views else []), f'文件 {human(size)}，只读打开，没有改动', table=rows)


def db_query(a, out):
    """Read only: the file is opened so that nothing can change it. Results to CSV, with the time it took and how SQLite ran it."""
    sql = str(need(a, 'sql', '查询')).strip().rstrip(';')
    con = _ro(path_of(a, 'file'))
    limit = int(within(a, 'limit', 5000, 1, 1_000_000, '最多几行'))
    try:
        plan = [r[-1] for r in con.execute('EXPLAIN QUERY PLAN ' + sql).fetchall()]
    except sqlite3.Error:
        plan = []
    started = time.perf_counter()
    try:
        cur = con.execute(sql)
    except sqlite3.Error as e:
        raise Stop('这里只能查，不能改：数据库是只读打开的' if 'readonly' in str(e) else f'查询有错：{e}') from e
    head = [d[0] for d in cur.description or []]
    data = cur.fetchmany(limit)
    more = cur.fetchone() is not None
    ms = (time.perf_counter() - started) * 1000
    con.close()
    path = out / 'result.csv'
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(head)
        w.writerows(data)
    lines = [f'{len(data)} 行，{ms:.0f} 毫秒']
    if more:
        lines.append('还有更多行没有取出来：提高“最多几行”')
    scans = [p for p in plan if p.startswith('SCAN') and 'INDEX' not in p]
    if scans:
        lines.append(f'整表扫描：{"；".join(scans[:3])}，表大了会慢，考虑加索引')
    return done(*lines, table=[head] + [list(r) for r in data[:30]], files=[path])


def _db(o):
    p = o / 'a.db'
    con = sqlite3.connect(p)
    con.executescript("CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT NOT NULL);"
                      "CREATE TABLE orders(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), total REAL, at TEXT);"
                      "CREATE INDEX orders_user ON orders(user_id);"
                      "INSERT INTO users VALUES (1,'甲'),(2,'乙');"
                      "INSERT INTO orders VALUES (1,1,12.5,'2026-12-01'),(2,1,8,'2026-12-02'),(3,2,30,'2026-12-02');")
    con.commit()
    con.close()
    return {'file': str(p)}


# --- logs ----------------------------------------------------------------------------------------------------------------

LEVEL = re.compile(r'\b(ERROR|FATAL|CRITICAL|Exception|Traceback|错误|失败|WARN(?:ING)?|警告)\b', re.I)
STAMP = re.compile(r'(\d{4}-\d\d-\d\d[ T]\d\d)')


def _shape(line: str) -> str:
    """The same mistake as one kind, however often it happened: numbers, ids and paths taken out."""
    s = re.sub(r'0x[0-9a-fA-F]+|\b[0-9a-f]{8,}\b|\d+', '#', line)
    s = re.sub(r'[A-Za-z]:[\\/][^\s"\']+|/[^\s"\']+/[^\s"\']+', '<路径>', s)
    s = re.sub(r'"[^"]{20,}"', '"…"', s)
    return re.sub(r'^\W*#[-#:. T#,/]*', '', s).strip()[:120]


def log_read(a, out):
    """Problems in a log grouped into kinds (a Python traceback counts as one, under its last line), when each kind first and last
    happened, and errors per hour or per day. JSON-lines logs are read by their level and message fields."""
    import draw
    from datetime import datetime, timedelta

    text = path_of(a, 'file').read_bytes().decode('utf-8', 'replace')
    lines = text.splitlines()
    kinds: dict = {}
    hours: dict = {}
    events = []  # (stamp or '', line that names the problem, level word)
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith('{') and '"' in line:
            try:
                obj = json.loads(line)
                lv = str(obj.get('level') or obj.get('severity') or obj.get('lvl') or '')
                if lv.upper() in ('ERROR', 'FATAL', 'CRITICAL', 'WARN', 'WARNING'):
                    events.append((str(obj.get('time') or obj.get('timestamp') or obj.get('ts') or ''), f'{lv.upper()} {obj.get("msg") or obj.get("message") or ""}', lv))
                i += 1
                continue
            except ValueError:
                pass
        if line.startswith('Traceback'):
            stamp = STAMP.search(lines[i - 1]) if i else None
            j = i + 1
            while j < len(lines) and (lines[j].startswith((' ', '\t')) or not lines[j].strip()):
                j += 1
            last = lines[j] if j < len(lines) else line
            events.append((stamp.group(1) if stamp else '', last, 'Traceback'))
            i = j + 1
            continue
        if LEVEL.search(line):
            s = STAMP.search(line)
            events.append((s.group(1) if s else '', line, LEVEL.search(line).group(1)))
        i += 1
    for stamp, line, lv in events:
        k = _shape(line)
        e = kinds.setdefault(k, {'n': 0, 'first': stamp, 'last': stamp, 'example': line.strip()[:200], 'level': lv})
        e['n'] += 1
        if stamp:
            e['first'] = e['first'] or stamp
            e['last'] = stamp
        m = STAMP.search(stamp) if stamp else None
        if m:
            hours[m.group(1).replace('T', ' ')] = hours.get(m.group(1).replace('T', ' '), 0) + 1
    order = sorted(kinds.items(), key=lambda kv: -kv[1]['n'])
    rows = [['次数', '级别', '第一次', '最后一次', '错误']] + [[e['n'], e['level'].upper()[:9], e['first'][5:] or '—', e['last'][5:] or '—', k] for k, e in order[:30]]
    pictures = []
    if hours:
        first = datetime.strptime(min(hours), '%Y-%m-%d %H')
        final = datetime.strptime(max(hours), '%Y-%m-%d %H')
        span = int((final - first).total_seconds() // 3600) + 1
        by_day = span > 24 * 14
        counts: dict = {}
        for k, v in hours.items():
            at = datetime.strptime(k, '%Y-%m-%d %H')
            key = at.replace(hour=0) if by_day else at
            counts[key] = counts.get(key, 0) + v
        step = timedelta(days=1) if by_day else timedelta(hours=1)
        keys, at = [], first.replace(hour=0) if by_day else first
        while at <= final:
            keys.append(at)
            at += step
        values = [counts.get(k, 0) for k in keys]
        peak = max(range(len(values)), key=lambda i: values[i])
        slot = 820 / max(1, len(keys))
        if by_day:
            every = next(n for n in (1, 2, 7, 14, 28, 10 ** 6) if n * slot >= 56)
            labels = [k.strftime('%m-%d') if i % every == 0 else '' for i, k in enumerate(keys)]
        else:
            every = next(n for n in (1, 2, 3, 6, 12, 24) if n * slot >= 84)
            labels = [(k.strftime('%m-%d %H:00') if k.hour == 0 or i == 0 else k.strftime('%H:00')) if k.hour % every == 0 or i == 0 else '' for i, k in enumerate(keys)]
        p = out / 'errors.png'
        draw.bar_chart(p, labels, values, title=draw.tr('每天的问题数') if by_day else draw.tr('每小时的问题数'),
                       sub=f'{draw.tr("最多")} {values[peak]}：{keys[peak].strftime("%Y-%m-%d" if by_day else "%Y-%m-%d %H:00")}',
                       ylabel=draw.tr('条'), highlight={peak: draw.ORANGE}, yfmt=lambda v: f'{v:g}', every=1)
        pictures.append(p)
    report = out / 'problems.csv'
    with open(report, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['次数', '级别', '第一次', '最后一次', '错误', '例子'])
        w.writerows([[e['n'], e['level'], e['first'], e['last'], k, e['example']] for k, e in order])
    top = order[0] if order else None
    return done(f'{len(lines)} 行，{len(events)} 处问题，{len(kinds)} 种', *([f'最多的一种（{top[1]["n"]} 次）：{top[1]["example"][:100]}'] if top else []),
                table=rows, pictures=pictures, files=[*pictures, report])


def _log(o):
    p = o / 'a.log'
    body = [f'2026-01-0{1 + i % 3} 1{i % 4}:00:00 ERROR failed to open D:\\data\\f{i}.txt code {i}' for i in range(20)]
    body += ['2026-01-01 10:00:00 INFO ok', '2026-01-02 10:00:00 WARNING low memory 12 MB', '2026-01-02 11:00:00 ERROR request failed',
             'Traceback (most recent call last):', '  File "app.py", line 3, in <module>', '    run()', 'ZeroDivisionError: division by zero',
             '{"time": "2026-01-03T12:00:00", "level": "error", "msg": "payment timeout 3000 ms"}']
    p.write_text('\n'.join(body) + '\n', encoding='utf-8')
    return {'file': str(p)}


# --- regular expressions ------------------------------------------------------------------------------------------------

FLAGS = {'忽略大小写': re.I, '多行（^$ 按行）': re.M, '点也匹配换行': re.S}


def _flags(a) -> int:
    f = 0
    for name, bit in FLAGS.items():
        if a.get({'忽略大小写': 'ignore_case', '多行（^$ 按行）': 'multiline', '点也匹配换行': 'dotall'}[name]):
            f |= bit
    return f


SLOW = 5  # seconds a pattern may take


def regex_try(a, out):
    """Every match with its position and groups (named ones by name), the text with the matches marked, and the replacement."""
    pattern, text = str(need(a, 'pattern', '正则')), str(a.get('text') or '')
    try:
        rx = re.compile(pattern, _flags(a))
    except re.error as e:
        raise Stop(f'正则写错了，第 {e.pos} 个字符：{e.msg}') from e
    job = {'pattern': pattern, 'flags': _flags(a), 'text': text, 'replace': None if a.get('replace') in (None, '') else str(a['replace'])}
    try:  # in a process of its own: a pattern that backtracks for ever cannot be stopped from inside
        p = subprocess.run([sys.executable, '-I', '-X', 'utf8', str(Path(__file__).resolve().parents[1] / 'regexwork.py')], input=json.dumps(job), capture_output=True, text=True, encoding='utf-8', timeout=SLOW)
    except subprocess.TimeoutExpired as e:
        raise Stop(f'这个正则在这段文字上 {SLOW} 秒都没算完，已经停下。多半是“重复里套重复”，比如 (a+)+ 或 (.*)*：文字一长，要试的走法成倍地涨，放到网站上会把服务器卡死。把里面那层重复去掉，或者改成更具体的写法') from e
    try:
        r = json.loads(p.stdout)
    except ValueError as e:
        raise Stop(f'没有算出来：{p.stderr[-200:]}') from e
    if r.get('error'):
        raise Stop(f'替换写错了：{r["error"]}（引用分组用 \\1 或 \\g<名字>）')
    rows, extra = r['rows'], []
    if len(rows) > 1:
        extra.append(f'标出来：{r["marked"]}')
    if job['replace'] is not None:
        extra.append(f'替换后：{r["replaced"]}')
    lit = f"r'{pattern}'" if "'" not in pattern and not pattern.endswith('\\') else repr(pattern)  # as one would type it
    code = f're.findall({lit}, text' + (f', {"|".join("re." + n for n, b in (("I", re.I), ("M", re.M), ("S", re.S)) if _flags(a) & b)}' if _flags(a) else '') + ')'
    return done(f'{len(rows) - 1} 处匹配', *extra, f'Python：{code}', table=rows)


def _explain(items, depth: int, rows: list) -> None:
    from re import _constants as C

    def put(text):
        rows.append(['　' * depth + text])

    lit = ''
    for op, av in list(items) + [(None, None)]:
        if op is C.LITERAL:
            lit += chr(av)
            continue
        if lit:
            put(f'文字“{lit}”')
            lit = ''
        if op is None:
            break
        if op is C.NOT_LITERAL:
            put(f'除了“{chr(av)}”以外的一个字符')
        elif op is C.ANY:
            put('任意一个字符（换行除外，除非开了“点也匹配换行”）')
        elif op is C.IN:
            neg = any(x[0] is C.NEGATE for x in av)
            parts = []
            for kind, v in av:
                if kind is C.RANGE:
                    parts.append(f'{chr(v[0])} 到 {chr(v[1])}')
                elif kind is C.LITERAL:
                    parts.append(f'“{chr(v)}”')
                elif kind is C.CATEGORY:
                    parts.append(CATS.get(str(v), str(v)))
            put(f'不是这些的一个字符：{"、".join(parts)}' if neg else f'其中一个：{"、".join(parts)}')
        elif op in (C.MAX_REPEAT, C.MIN_REPEAT, getattr(C, 'POSSESSIVE_REPEAT', None)):
            lo, hi, sub = av
            hi_s = '不限' if hi == C.MAXREPEAT else str(hi)
            times = {(0, '不限'): '重复零次或更多', (1, '不限'): '重复一次或更多', (0, '1'): '可有可无'}.get(
                (lo, hi_s), f'重复 {lo} 次' if str(lo) == hi_s else f'重复 {lo} 到 {hi_s} 次')
            put(f'下面这个，{times}' + ('，尽量少' if op is C.MIN_REPEAT else ''))
            _explain(sub, depth + 1, rows)
        elif op is C.SUBPATTERN:
            group = av[0]
            put('分组（不记住）' if group is None else f'第 {group} 组')
            _explain(av[-1], depth + 1, rows)
        elif op is C.BRANCH:
            put('下面几种之一：')
            for k, b in enumerate(av[1], 1):
                rows.append(['　' * (depth + 1) + f'第 {k} 种'])
                _explain(b, depth + 2, rows)
        elif op is C.AT:
            put(ATS.get(str(av), str(av)))
        elif op is C.CATEGORY:
            put(CATS.get(str(av), str(av)))
        elif op is C.GROUPREF:
            put(f'和第 {av} 组一样的文字')
        elif op in (C.ASSERT, C.ASSERT_NOT):
            put({(1, False): '后面要紧跟着（只看不吃）：', (1, True): '后面不能紧跟着（只看不吃）：',
                 (-1, False): '前面要紧挨着（只看不吃）：', (-1, True): '前面不能紧挨着（只看不吃）：'}[(1 if av[0] == 1 else -1, op is C.ASSERT_NOT)])
            _explain(av[1], depth + 1, rows)
        else:
            put(str(op).lower())


CATS = {'CATEGORY_DIGIT': '一个数字', 'CATEGORY_NOT_DIGIT': '一个非数字', 'CATEGORY_WORD': '一个字母、数字、下划线或汉字', 'CATEGORY_NOT_WORD': '一个非单词字符',
        'CATEGORY_SPACE': '一个空白', 'CATEGORY_NOT_SPACE': '一个非空白'}
ATS = {'AT_BEGINNING': '开头（开了多行就是每行开头）', 'AT_END': '结尾（开了多行就是每行结尾）', 'AT_BOUNDARY': '单词边界', 'AT_NON_BOUNDARY': '不是单词边界',
       'AT_BEGINNING_STRING': '整段文字的开头', 'AT_END_STRING': '整段文字的结尾'}


def regex_explain(a, out):
    """The pattern as Python's own parser reads it, piece by piece, nested as it nests."""
    from re import _parser

    pattern = str(need(a, 'pattern', '正则'))
    try:
        tree = _parser.parse(pattern, _flags(a))
    except re.error as e:
        raise Stop(f'正则写错了，第 {e.pos} 个字符：{e.msg}') from e
    rows = [['意思']]
    _explain(tree, 0, rows)
    return done(f'{len(rows) - 1} 段，按 Python 的读法', table=rows)


# --- data formats ---------------------------------------------------------------------------------------------------------

def _xlsx_rows(path: Path) -> list:
    """The first sheet of an .xlsx as rows of cells (shared strings and numbers), without any library."""
    import zipfile
    from xml.etree import ElementTree as ET

    ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise Stop(f'{path.name} 不是能打开的 Excel 文件（.xls 要先另存成 .xlsx）') from e
    with z:
        if 'xl/workbook.xml' not in z.namelist():
            raise Stop(f'{path.name} 里没有工作表，不是 Excel 文件')
        shared = []
        if 'xl/sharedStrings.xml' in z.namelist():
            for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', ns):
                shared.append(''.join(t.text or '' for t in si.iter('{%s}t' % ns['m'])))
        sheets = sorted((n for n in z.namelist() if re.match(r'xl/worksheets/[^/]+\.xml$', n)), key=lambda n: (len(n), n))
        root = ET.fromstring(z.read(sheets[0]))
    out = []
    for row in root.iter('{%s}row' % ns['m']):
        cells = {}
        for c in row.findall('m:c', ns):
            ref = re.match(r'([A-Z]+)', c.get('r', 'A')).group(1)
            col = 0
            for ch in ref:
                col = col * 26 + ord(ch) - 64
            v = c.find('m:v', ns)
            t = c.get('t')
            if t == 's' and v is not None:
                val = shared[int(v.text)]
            elif t == 'inlineStr':
                val = ''.join(x.text or '' for x in c.iter('{%s}t' % ns['m']))
            elif v is not None:
                val = float(v.text) if re.fullmatch(r'-?\d+(\.\d+)?([eE][-+]?\d+)?', v.text or '') else v.text
                val = int(val) if isinstance(val, float) and val.is_integer() else val
            else:
                val = ''
            cells[col - 1] = val
        if cells:
            out.append([cells.get(i, '') for i in range(max(cells) + 1)])
    return out


def _parse(path: Path):
    kind = path.suffix.lower().lstrip('.')
    if kind == 'xlsx':
        rows = _xlsx_rows(path)
        if not rows:
            return []
        head = [str(h) for h in rows[0]]
        return [dict(zip(head, r)) for r in rows[1:]]
    text = read_text(path)
    if kind == 'json':
        return json.loads(text)
    if kind == 'jsonl':
        return [json.loads(x) for x in text.splitlines() if x.strip()]
    if kind == 'toml':
        return tomllib.loads(text)
    if kind in ('csv', 'tsv'):
        first = text.split('\n', 1)[0]
        mark = '\t' if kind == 'tsv' else max(',;\t|', key=first.count)  # Excel in Europe writes ; and some systems tabs
        rows = [r for r in csv.reader(io.StringIO(text, newline=''), delimiter=mark) if any(c.strip() for c in r)]
        head = [h.strip() or f'列{i + 1}' for i, h in enumerate(rows[0])]
        head = [h if h not in head[:i] else f'{h}_{i + 1}' for i, h in enumerate(head)]
        wide = max(map(len, rows))
        head += [f'列{i + 1}' for i in range(len(head), wide)]
        return [dict(zip(head, r + [''] * (wide - len(r)))) for r in rows[1:]]
    raise Stop(f'不认识 .{kind}：能读 json、jsonl、csv、tsv、toml、xlsx')


def _table_of(data) -> list:
    rows = data if isinstance(data, list) else next((v for v in data.values() if isinstance(v, list)), None) if isinstance(data, dict) else None
    if not rows or not all(isinstance(r, dict) for r in rows):
        raise Stop('要转成表格，内容得是一列“同样字段的记录”（JSON 列表，或含有这样一个列表）')
    return rows


def _toml(data) -> str:
    def val(v):
        return json.dumps(v, ensure_ascii=False)

    if not isinstance(data, dict):
        data = {'rows': data}
    body = [f'{k} = {val(v)}' for k, v in data.items() if not isinstance(v, dict) and not (isinstance(v, list) and v and all(isinstance(x, dict) for x in v))]
    for k, v in data.items():
        if isinstance(v, dict):
            body += ['', f'[{k}]'] + [f'{x} = {val(y)}' for x, y in v.items() if not isinstance(y, dict)]
            for x, y in v.items():
                if isinstance(y, dict):
                    body += ['', f'[{k}.{x}]'] + [f'{p} = {val(q)}' for p, q in y.items()]
        elif isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            for item in v:
                body += ['', f'[[{k}]]'] + [f'{x} = {val(y)}' for x, y in item.items()]
    return '\n'.join(body).strip() + '\n'


def convert(a, out):
    """JSON, JSON lines, CSV, TSV, TOML and Excel into one another, checked on the way in."""
    source = path_of(a, 'file')
    kind = source.suffix.lower().lstrip('.')
    to = str(a.get('to') or 'json')
    try:
        data = _parse(source)
    except (ValueError, tomllib.TOMLDecodeError) as e:
        raise Stop(f'这个 {kind} 写错了：{e}') from e
    path = out / f'{source.stem}.{to}'
    if to == 'json':
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    elif to == 'jsonl':
        rows = data if isinstance(data, list) else [data]
        path.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n', encoding='utf-8')
    elif to in ('csv', 'tsv'):
        rows = _table_of(data)
        head = list(dict.fromkeys(k for r in rows for k in r))
        with open(path, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.DictWriter(f, head, delimiter='\t' if to == 'tsv' else ',')
            w.writeheader()
            w.writerows([{k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in r.items()} for r in rows])
    elif to == 'toml':
        path.write_text(_toml(data), encoding='utf-8')
    elif to == 'xlsx':
        import xlsxout
        rows = _table_of(data)
        head = list(dict.fromkeys(k for r in rows for k in r))
        if len(rows) > 1_048_575:
            raise Stop(f'Excel 一张表最多 1048576 行，这里有 {len(rows)} 行')
        xlsxout.write(path, [head] + [[json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in (r.get(k) for k in head)] for r in rows])
    else:
        raise Stop('能转成 json、jsonl、csv、tsv、toml、xlsx')
    count = len(data) if isinstance(data, list) else 1
    return done(f'{kind} 转成了 {to}，{count} 条', files=[path])


def _json(o):
    p = o / 'a.json'
    p.write_text('[{"名字": "甲", "数": 1, "城市": "上海"}, {"名字": "乙", "数": 2, "城市": null}, {"名字": "丙", "数": 2.5, "城市": "成都"}]', encoding='utf-8')
    return {'file': str(p), 'to': 'csv'}


def shape(a, out):
    """What a data file is made of: for a table, each column's type, how many are empty, distinct values, the range of
    numbers and examples; for nested JSON, every path with its type."""
    path = path_of(a, 'file')
    try:
        data = _parse(path)
    except (ValueError, tomllib.TOMLDecodeError) as e:
        raise Stop(f'读不了：{e}') from e
    try:
        table = _table_of(data)
    except Stop:
        table = None
    if table:
        cols = list(dict.fromkeys(k for r in table for k in r))
        rows = [['字段', '类型', '空的', '不同的值', '范围', '例子']]
        for c in cols:
            vals = [r.get(c) for r in table]
            filled = [v for v in vals if v not in (None, '')]
            nums = []
            for v in filled:
                try:
                    nums.append(float(v))
                except (TypeError, ValueError):
                    pass
            kind = '数字' if filled and len(nums) == len(filled) else '文字' if not any(isinstance(v, (dict, list)) for v in filled) else '嵌套'
            span = f'{min(nums):g} – {max(nums):g}，平均 {statistics.mean(nums):.4g}' if kind == '数字' and nums else ''
            rows.append([c, kind, len(vals) - len(filled), len({json.dumps(v, ensure_ascii=False) for v in filled}), span,
                         '、'.join(dict.fromkeys(str(v)[:16] for v in filled))[:40]])
        return done(f'{len(table)} 条记录，{len(cols)} 个字段', table=rows)
    rows = [['路径', '类型', '例子']]

    def walk(v, where):
        if len(rows) > 120:
            return
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, f'{where}.{k}' if where else k)
        elif isinstance(v, list):
            rows.append([where or '根', f'列表（{len(v)} 项）', ''])
            if v:
                walk(v[0], where + '[]')
        else:
            rows.append([where, type(v).__name__, str(v)[:40]])

    walk(data, '')
    return done(f'{len(rows) - 1} 个字段', table=rows)


# --- timing ----------------------------------------------------------------------------------------------------------------

def bench(a, out):
    """Commands timed side by side, as a benchmark should: one warm-up run each, then rounds in turn on the same machine;
    the median, the spread and how many times slower than the fastest, with a chart."""
    import draw

    commands = [c.strip() for c in str(need(a, 'commands', '命令')).splitlines() if c.strip()]
    rounds = int(within(a, 'rounds', 5, 1, 100, '跑几次'))
    limit = within(a, 'timeout', 600, 1, 3600, '每次最多秒数')
    times = {c: [] for c in commands}

    def once(c):
        start = time.perf_counter()
        try:
            res = subprocess.run(c, shell=True, capture_output=True, timeout=limit, creationflags=0x08000000 if os.name == 'nt' else 0)
        except subprocess.TimeoutExpired as e:
            raise Stop(f'这条命令超过 {limit:g} 秒：{c}') from e
        if res.returncode:
            raise Stop(f'这条命令失败了（退出码 {res.returncode}）：{c}：{res.stderr.decode("utf-8", "replace")[-300:].strip()}')
        return time.perf_counter() - start

    for c in commands:
        once(c)  # warm-up: caches, disk, the interpreter starting the first time
    for _ in range(rounds):
        for c in commands:
            times[c].append(once(c))
    med = {c: statistics.median(v) for c, v in times.items()}
    best = min(med.values())
    rows = [['命令', '中位数（秒）', '最快', '最慢', '波动', '倍数']]
    order = sorted(commands, key=lambda c: med[c])
    for c in order:
        v = times[c]
        spread = (statistics.stdev(v) / statistics.mean(v)) if len(v) > 1 and statistics.mean(v) else 0
        rows.append([c[:60], f'{med[c]:.4f}', f'{min(v):.4f}', f'{max(v):.4f}', f'±{spread:.0%}', f'{med[c] / best:.2f}×'])
    pictures = []
    if len(commands) > 1:
        p = out / 'bench.png'
        draw.bar_chart(p, [c[:22] for c in order], [med[c] for c in order], title=draw.tr('中位数耗时'), sub=f'{rounds} {draw.tr("轮")}',
                       ylabel=draw.tr('秒'), highlight={0: draw.GREEN}, h=380)
        pictures.append(p)
    noisy = [c for c in commands if len(times[c]) > 2 and statistics.stdev(times[c]) / statistics.mean(times[c]) > .15]
    warnings = [f'波动超过 15%，多跑几轮或关掉别的程序再比：{c[:50]}' for c in noisy]
    fastest = order[0]
    lines = [f'{len(commands)} 条命令，先各热身一次，再各跑 {rounds} 次']
    if len(commands) > 1:
        lines.append(f'最快：{fastest[:60]}；最慢的要用它 {med[order[-1]] / best:.2f} 倍的时间')
    return done(*lines, table=rows, warnings=warnings, files=pictures, pictures=pictures)


PLUGINS = [
    Plugin('apitest', '接口测试', '开发', '一行一个请求，查状态码和返回内容', [
        Action('run', '运行', [Field('requests', '请求：GET 地址 200 "要包含的字"；下面缩进写 H 头、B 内容、J 检查、S 存变量、T 毫秒', 'area', 'GET https://example.com 200 "Example"',
                                    hint='one request a line: METHOD url [status] ["text it must contain"]; indented lines under it: H Name: value (header), B body (JSON or text), E text it must contain, J path op value (op: exists == != > < >= <= contains), S name = path (save a value for later requests as {{name}}), T ms (time limit)'),
                              Field('timeout', '超时秒数', 'number', 15, hint='seconds to wait for each answer, 1 to 300', unit='s', low=1, high=300)], api_test,
               sample={'_setup': _server},
               help='Checks an HTTP API: requests in order with headers and bodies, the status, words or JSON values each answer must have, a time limit, and values carried from one answer into the next (log in, then use the token). It makes real requests: only to addresses the person names.',
               example={'requests': 'POST https://api.example.com/login 200\n  B {"user": "demo", "pass": "demo"}\n  S token = data.token\nGET https://api.example.com/me 200\n  H Authorization: Bearer {{token}}\n  J name exists\n  T 800'},
               output='a table (request, status, ms, pass), a warning per failed check, api_report.json with every answer’s first 2000 characters')],
           use='HTTP API tests: requests with headers/bodies, status and JSON checks, time limits, variables between steps'),
    Plugin('sqlite', '数据库查看', '开发', '只读打开 SQLite，看表、查询、导出 CSV', [
        Action('look', '看结构', [Field('file', '数据库文件', 'file', hint='a SQLite file (.db, .sqlite, .sqlite3)')], db_look, sample={'_setup': _db},
               help='What is in a SQLite database: every table with its row count, columns and types, primary key, foreign keys and indexes, plus the views. Opened read-only.',
               example={'file': 'data/app.db'}, output='a table, one row per table'),
        Action('query', '查询', [Field('file', '数据库文件', 'file'), Field('sql', 'SQL', 'area', 'SELECT * FROM t LIMIT 20', hint='one SQL statement; the file is opened read-only, so writes fail'),
                                Field('limit', '最多几行', 'number', 5000, hint='rows to fetch at most, 1 to 1,000,000', low=1, high=1_000_000)], db_query,
               sample={'_setup': _db, 'sql': 'SELECT u.name, SUM(o.total) FROM users u JOIN orders o ON o.user_id = u.id GROUP BY u.name'},
               help='Runs a read-only SQL query on a SQLite file and saves the result as CSV; reports the time and warns when SQLite scans a whole table (a missing index).',
               example={'file': 'data/app.db', 'sql': 'SELECT city, COUNT(*) FROM users GROUP BY city ORDER BY 2 DESC'},
               output='the first 30 rows as a table, result.csv with all fetched rows, time and query-plan notes')],
           use='SQLite databases, read-only: tables, columns, keys and indexes; queries to CSV with timing and plan hints'),
    Plugin('logs', '日志分析', '开发', '把几万行日志归成几种错误，按时间画出来', [
        Action('read', '分析', [Field('file', '日志文件', 'file', hint='a text log (any format with ERROR/WARN words and timestamps like 2026-01-02 13:45) or JSON lines with a level field')],
               log_read, sample={'_setup': _log},
               help='Groups the problems in a big log into kinds (numbers, ids and paths taken out, a Python traceback counted once under its last line), with counts, first and last time, and a chart of problems per hour or day.',
               example={'file': 'logs/server.log'},
               output='a table of kinds (count, level, first, last), errors.png, problems.csv with an example line of each kind')],
           use='Log analysis: group thousands of error lines into kinds, when they happened, a timeline chart'),
    Plugin('regex', '正则表达式', '开发', '试正则，看匹配和替换，逐段解释', [
        Action('try', '试一试', [Field('pattern', '正则', value=r'(?P<from>\d+)-(?P<to>\d+)', hint='Python regex syntax'),
                                Field('text', '文字', 'area', '10-20 和 30-40'), Field('replace', '替换成（可空）', hint='replacement; \\1 or \\g<name> or $1 refer to groups'),
                                Field('ignore_case', '忽略大小写', 'check', False), Field('multiline', '多行（^$ 按行）', 'check', False), Field('dotall', '点也匹配换行', 'check', False)], regex_try,
               sample={'pattern': r'(?P<from>\d+)-(?P<to>\d+)', 'text': '10-20 和 30-40', 'replace': r'\2-\1'},
               help='Tests a regular expression on some text: each match with position and groups (named groups by name), the text with matches marked, the replacement result, and the Python call to use.',
               example={'pattern': r'(\d{4})-(\d{2})-(\d{2})', 'text': '会议在 2026-12-20 和 2027-01-08', 'replace': r'\2/\3/\1'},
               output='a table of matches, the marked text, the replaced text, a one-line Python call'),
        Action('explain', '解释', [Field('pattern', '正则', value=r'^\d{3}[a-z]+$'), Field('ignore_case', '忽略大小写', 'check', False),
                                  Field('multiline', '多行（^$ 按行）', 'check', False), Field('dotall', '点也匹配换行', 'check', False)], regex_explain,
               sample={'pattern': r'^(?:\+86)?1[3-9]\d{9}$'},
               help='Explains a regular expression piece by piece in plain Chinese, nested as it nests, read by Python’s own parser (so what it says is what Python does).',
               example={'pattern': r'^[\w.]+@[\w-]+\.\w{2,}$'}, output='a table, one row per piece, indented by depth')],
           use='Regular expressions: test matches/groups/replacements, and explain a pattern in plain words'),
    Plugin('dataconv', '数据格式转换', '开发', 'JSON、CSV、TOML 互转，看 JSON 的结构', [
        Action('convert', '转换', [Field('file', '文件', 'file', hint='.json, .jsonl, .csv, .tsv, .toml or .xlsx (first sheet)'),
                                  Field('to', '转成', 'choice', 'json', ('json', 'jsonl', 'csv', 'tsv', 'toml', 'xlsx'), hint='target format; csv/tsv/xlsx need a list of records')], convert,
               sample={'_setup': _json},
               help='Converts data between JSON, JSON lines, CSV, TSV, TOML and Excel, checking the input parses first. Nested values go into CSV cells as JSON.',
               example={'file': 'export/users.xlsx', 'to': 'json'}, output='<name>.<to> beside the results'),
        Action('shape', '看结构', [Field('file', '数据文件', 'file', hint='.json, .jsonl, .csv, .tsv, .toml or .xlsx')], shape, sample={'_setup': _json},
               help='Describes a data file without reading it by eye: for a table, each column’s type, empty count, distinct values, number range and mean, examples; for nested JSON, every path and its type.',
               example={'file': 'export/users.csv'}, output='a table of columns (or paths)')],
           use='Data files: convert JSON/JSONL/CSV/TSV/TOML/XLSX, and profile columns (types, empties, ranges)'),
    Plugin('bench', '性能对比', '开发', '把几条命令各跑几次，比出谁快', [
        Action('run', '开始', [Field('commands', '命令，一行一条', 'area', 'python -c "sum(range(10**6))"', hint='shell commands, one a line; each must exit with code 0'),
                              Field('rounds', '跑几次', 'number', 5, hint='timed runs per command after one warm-up, 1 to 100', low=1, high=100),
                              Field('timeout', '每次最多秒数', 'number', 600, unit='s', low=1, high=3600)], bench,
               sample={'commands': 'cmd /c echo a\ncmd /c dir >nul' if os.name == 'nt' else 'echo a\nls >/dev/null', 'rounds': 2},
               help='Compares how fast commands run: one warm-up each, then rounds in turn; median, fastest, slowest, spread and how many times slower than the fastest, with a chart. Warns when results are too noisy to trust. Runs the commands for real.',
               example={'commands': 'python sort_a.py data.txt\npython sort_b.py data.txt', 'rounds': 10},
               output='a table per command, bench.png, warnings for noisy ones')],
           use='Benchmark shell commands against each other: median, spread, relative speed, chart'),
]
