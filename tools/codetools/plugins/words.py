"""Writing: long books, subtitles, translation checks, a voice, quizzes, sources."""
from __future__ import annotations

from collections import Counter
from html import escape
import json
import os
import sys
from pathlib import Path
import re
import subprocess
import uuid
import zipfile

from kit import Action, Field, Plugin, Stop, done, need, number, path_of, within

CHAPTER = re.compile(r'^(第[一二三四五六七八九十百千0-9]+[章回节卷].*|#+\s+.+|Chapter\s+\d+.*)$', re.M)


def _read(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ('utf-8-sig', 'gb18030'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise Stop('读不出这个文件的编码')


def _chapters(text: str) -> list:
    marks = list(CHAPTER.finditer(text))
    if not marks:
        return [('全文', text)]
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        out.append((m.group(0).lstrip('# ').strip(), text[m.end():end].strip()))
    return out


def count_words(t: str) -> int:
    return len(re.findall(r'[一-鿿]|[A-Za-z0-9]+', t))


NOT_NAMES = set('我们 你们 他们 她们 它们 大家 有人 自己 别人 众人 那人 这人 两人 二人 一人 老人 女人 男人 孩子 对方 心里 笑着 轻声 低声 大声 冷冷 淡淡 只是 于是 然后 忽然 突然 终于 不禁 连忙 赶紧 继续 回头 抬头 点头 摇头 一边 一面 接着 随后 那个 这个 什么 怎么 为什么 已经 还是 可是 但是 所以 因为 如果 只好'.split())


def _names_in(text: str) -> list:
    """People a story talks about, found by who says things: two or three characters right before 说, 道, 问 ... at least three times."""
    hits = Counter(m.group(1) for m in re.finditer(r'([一-鿿]{2,3}?)(?:笑着|轻声|低声|大声|冷冷地|淡淡地)?(?:说|道|问|答|喊|叫道|笑道)[：:“"「]', text))  # the words must follow: 泥土味道，is not someone speaking
    out = []
    for name, n in hits.most_common(40):
        if n >= 3 and name not in NOT_NAMES and not any(name in o or o in name for o in out):
            out.append(name)
    return out[:8]


def book_check(a, out):
    """What a tired editor misses: who appears where and who vanishes, dialogue share, chapters of odd length, repeated phrases, long sentences."""
    import draw

    text = _read(path_of(a, 'file'))
    chapters = _chapters(text)
    names = [n.strip() for n in re.split(r'[,，、\s]+', str(a.get('names') or '')) if n.strip()]
    guessed = False
    if not names:
        names, guessed = _names_in(text), True
    rows = [['章节', '字数', '对白', *names]]
    seen = {n: [] for n in names}
    lengths = []
    for i, (title, body) in enumerate(chapters):
        words_ = count_words(body)
        lengths.append(words_)
        talk = sum(len(m) for m in re.findall(r'[“「"]([^”」"]*)[”」"]', body))
        rows.append([title[:24], words_, f'{talk / max(1, len(re.sub(r"\s", "", body))):.0%}', *[body.count(n) for n in names]])
        for n in names:
            if n in body:
                seen[n].append(i)
    warnings = []
    for n, where in seen.items():
        if not where:
            warnings.append(f'{n} 一次都没出现')
            continue
        for x, y in zip(where, where[1:]):
            if y - x > max(4, len(chapters) // 3):
                warnings.append(f'{n} 从第 {x + 1} 章到第 {y + 1} 章之间消失了')
    mean = sum(lengths) / len(lengths)
    odd = set()
    for i, ((title, _), n) in enumerate(zip(chapters, lengths)):
        if len(chapters) > 3 and (n < mean * .4 or n > mean * 2.2):
            warnings.append(f'{title[:20]} 有 {n} 字，和平均 {mean:.0f} 字差很多')
            odd.add(i)
    grams = Counter(text[i:i + 6] for i in range(len(text) - 5) if re.fullmatch(r'[一-鿿]{6}', text[i:i + 6]))
    repeats = [(g, c) for g, c in grams.most_common(8) if c >= 4]
    if repeats:
        warnings.append(f'反复出现的句子片段：{"、".join(f"{g}（{c}）" for g, c in repeats[:5])}')
    long_ones = [s for s in re.split(r'[。！？!?\n]', text) if len(s) > 120]
    if long_ones:
        warnings.append(f'{len(long_ones)} 句超过 120 字，读起来喘不过气：{long_ones[0][:30]}…')
    lines = [f'{len(chapters)} 章，共 {sum(lengths)} 字，平均每章 {mean:.0f} 字']
    if guessed and names:
        lines.append(f'没给人物，从“某某说/道/问”里找到：{"、".join(names)}')
    pictures = []
    if len(chapters) > 1:
        p = out / 'chapters.png'
        draw.bar_chart(p, [c[0][:8] for c in chapters], lengths, title=draw.tr('每章字数'), sub=f'{draw.tr("平均")} {mean:.0f}', ylabel=draw.tr('字'),
                       highlight={i: draw.ORANGE for i in odd}, yfmt=lambda v: f'{v:g}')
        pictures.append(p)
    return done(*lines, table=rows, warnings=warnings, files=pictures, pictures=pictures)


EPUB_CSS = """body{margin:0 5%;line-height:1.8;font-family:serif;text-align:justify}h1{font-size:1.5em;margin:2.5em 0 1.5em;text-align:center;font-weight:bold}
p{text-indent:2em;margin:0 0 .6em}.cover{margin:0;padding:0;text-align:center}.cover img{max-width:100%;max-height:100%}"""


def _cover(title: str, author: str, path: Path) -> None:
    """A plain, typographic cover: the title large, the author under a rule, on a quiet colour from the title."""
    import draw
    from plugins.create import PALETTES, _word

    deep, mid, light = list(PALETTES.values())[sum(map(ord, title)) % len(PALETTES)]
    s = draw.Svg(1200, 1800, deep)
    lines = draw.wrap(title, 120, 960, True)[:4]
    size = 120 if len(lines) <= 2 else 96
    y = 620 - (len(lines) - 1) * size * .6
    for line in lines:
        s.add(_word(line, size, '#ffffff', 120, y, serif=True)[0])
        y += size * 1.25
    s.rect(120, y + 10, 160, 6, mid, r=3)
    if author:
        s.add(_word(author, 52, light, 120, y + 110, bold=False)[0])
    draw.render(s, path, 1)


def book_epub(a, out):
    """An EPUB 3 any reader opens: a cover, a table of contents (also the older NCX), indented paragraphs, chapters split at 第…章 or # headings."""
    source = path_of(a, 'file')
    text = _read(source)
    title = str(a.get('title') or source.stem)
    author = str(a.get('author') or '')
    chapters = _chapters(text)
    book = uuid.uuid4()
    from datetime import datetime, timezone

    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    cover = out / 'cover.png'
    _cover(title, author, cover)
    path = out / f'{re.sub(r"[^\w一-鿿]+", "_", title)}.epub'
    items, spine, nav, ncx = [], [], [], []
    head = lambda t: f'<?xml version="1.0" encoding="utf-8"?><!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="zh" xml:lang="zh"><head><meta charset="utf-8"/><title>{escape(t)}</title><link rel="stylesheet" href="style.css"/></head>'  # noqa: E731
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip', compress_type=zipfile.ZIP_STORED)
        z.writestr('META-INF/container.xml', '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr('OEBPS/style.css', EPUB_CSS, compress_type=zipfile.ZIP_DEFLATED)
        z.write(cover, 'OEBPS/cover.png')
        z.writestr('OEBPS/cover.xhtml', head(title) + '<body class="cover"><img src="cover.png" alt="' + escape(title) + '"/></body></html>', compress_type=zipfile.ZIP_DEFLATED)
        for i, (h, body) in enumerate(chapters, 1):
            name = f'c{i}.xhtml'
            paras = ''.join(f'<p>{escape(p.strip())}</p>' for p in body.split('\n') if p.strip())
            z.writestr(f'OEBPS/{name}', head(h) + f'<body><h1>{escape(h)}</h1>{paras}</body></html>', compress_type=zipfile.ZIP_DEFLATED)
            items.append(f'<item id="c{i}" href="{name}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{i}"/>')
            nav.append(f'<li><a href="{name}">{escape(h)}</a></li>')
            ncx.append(f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{escape(h)}</text></navLabel><content src="{name}"/></navPoint>')
        z.writestr('OEBPS/nav.xhtml', head('目录') + f'<body><nav epub:type="toc"><h1>目录</h1><ol>{"".join(nav)}</ol></nav></body></html>')
        z.writestr('OEBPS/toc.ncx', f'<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="urn:uuid:{book}"/></head><docTitle><text>{escape(title)}</text></docTitle><navMap>{"".join(ncx)}</navMap></ncx>')
        z.writestr('OEBPS/book.opf', f'<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id" xml:lang="zh">'
                   f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">urn:uuid:{book}</dc:identifier><dc:title>{escape(title)}</dc:title><dc:language>zh</dc:language>'
                   f'{f"<dc:creator>{escape(author)}</dc:creator>" if author else ""}<meta property="dcterms:modified">{stamp}</meta><meta name="cover" content="cover-image"/></metadata>'
                   '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
                   '<item id="css" href="style.css" media-type="text/css"/><item id="cover-image" href="cover.png" media-type="image/png" properties="cover-image"/>'
                   f'<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>{"".join(items)}</manifest>'
                   f'<spine toc="ncx"><itemref idref="cover"/><itemref idref="nav"/>{"".join(spine)}</spine></package>')
    words_ = sum(count_words(b) for _, b in chapters)
    return done(f'{len(chapters)} 章的电子书，{words_} 字，带封面和目录', '用 Apple 图书、Kindle（先用 Send to Kindle）、多看、微信读书都能打开', files=[path, cover], pictures=[cover])


# --- subtitles ---------------------------------------------------------------------------------------------------------

STAMP = re.compile(r'(\d+):(\d\d):(\d\d)[,.](\d{3})\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d{3})')


def _subs(text: str) -> list:
    out = []
    for block in re.split(r'\n\s*\n', text.replace('\r\n', '\n').replace('\ufeff', '').strip()):
        m = STAMP.search(block)
        if m and m.end() >= len(block.rstrip()) and not block[m.end():].strip():
            g = [int(x) for x in m.groups()]
            out.append([g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000, ''])
        elif m:
            g = [int(x) for x in m.groups()]
            start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
            end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
            body = block[m.end():].strip()
            out.append([start, end, body])
    return out


def _stamp(t: float, sep: str = ',') -> str:
    t = max(0, t)
    ms = round(t * 1000)
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}'


def _write_subs(subs: list, out: Path, stem: str) -> list:
    srt = out / f'{stem}.srt'
    srt.write_text('\n'.join(f'{i}\n{_stamp(s)} --> {_stamp(e)}\n{t}\n' for i, (s, e, t) in enumerate(subs, 1)), encoding='utf-8')
    vtt = out / f'{stem}.vtt'
    vtt.write_text('WEBVTT\n\n' + '\n'.join(f'{_stamp(s, ".")} --> {_stamp(e, ".")}\n{t}\n' for s, e, t in subs), encoding='utf-8')
    return [srt, vtt]


def _line_room(t: str) -> int:
    """How many characters fit on a subtitle line: about 16 Chinese characters, or 42 Latin ones (Netflix's guides)."""
    return 16 if re.search(r'[一-鿿]', t) else 42


def _wrap_sub(t: str) -> str:
    """One long line broken into two near the middle, at a space or a punctuation mark when there is one."""
    t = ' '.join(t.split()) if '\n' not in t else t
    room = _line_room(t)
    if '\n' in t or len(t) <= room:
        return t
    mid = len(t) // 2
    spots = [i for i, ch in enumerate(t) if ch in ' ，、,；;：:'] or [mid]
    cut = min(spots, key=lambda i: abs(i - mid))
    return t[:cut + 1].rstrip() + '\n' + t[cut + 1:].lstrip(' ，、,')


def sub_shift(a, out):
    """Moves every subtitle by some seconds, or stretches them for a video at another speed (25 to 23.976 fps is 1.0427)."""
    src = path_of(a, 'file')
    subs = _subs(_read(src))
    if not subs:
        raise Stop('里面没有字幕')
    by = number(a, 'seconds', 0)
    speed = within(a, 'speed', 1, .25, 4, '速度倍数')
    moved = [[s / speed + by, e / speed + by, t] for s, e, t in subs]
    cut = sum(1 for s, e, _ in moved if e <= 0)
    moved = [[max(0, s), e, t] for s, e, t in moved if e > 0]
    files = _write_subs(moved, out, f'{src.stem}_改')
    return done(f'{len(moved)} 条字幕，移动了 {by:g} 秒', *([f'速度 ×{speed:g}'] if speed != 1 else []), files=files,
                warnings=[f'{cut} 条移到了 0 秒以前，去掉了'] if cut else [])


def sub_check(a, out):
    """Overlaps, flashes, lines too long or too fast to read, more than two lines, empty ones: each with its number."""
    subs = _subs(_read(path_of(a, 'file')))
    if not subs:
        raise Stop('里面没有字幕')
    warnings = []
    for i, (s, e, t) in enumerate(subs, 1):
        if e <= s:
            warnings.append(f'第 {i} 条结束时间不晚于开始时间')
        if i < len(subs) and subs[i][0] < e - .001:
            warnings.append(f'第 {i} 条和下一条重叠 {e - subs[i][0]:.2f} 秒')
        elif i < len(subs) and 0 < subs[i][0] - e < .08:
            warnings.append(f'第 {i} 条和下一条只隔 {(subs[i][0] - e) * 1000:.0f} 毫秒，会闪一下')
        chars = len(re.sub(r'\s', '', t))
        speed = chars / max(.01, e - s)
        if speed > (9 if re.search(r'[一-鿿]', t) else 20):
            warnings.append(f'第 {i} 条每秒 {speed:.0f} 字，读不过来')
        if e - s < .8:
            warnings.append(f'第 {i} 条只显示 {e - s:.2f} 秒')
        lines = t.splitlines()
        if len(lines) > 2:
            warnings.append(f'第 {i} 条有 {len(lines)} 行，最多两行')
        if any(len(x) > _line_room(x) for x in lines):
            warnings.append(f'第 {i} 条一行太长（{max(len(x) for x in lines)} 字）')
        if not t.strip():
            warnings.append(f'第 {i} 条是空的')
    return done(f'{len(subs)} 条字幕，共 {subs[-1][1] / 60:.1f} 分钟，{len(warnings)} 处问题', *(['能自动修的，用“修好”处理'] if warnings else []), warnings=warnings[:60])


def sub_fix(a, out):
    """The problems check finds, fixed: overlaps cut back, flashes and too-short ones lengthened where there is room, long lines broken in two, empty ones dropped, numbers made 1, 2, 3 ..."""
    src = path_of(a, 'file')
    every = _subs(_read(src))
    subs = [[s, e, t] for s, e, t in every if t.strip()]
    if not subs:
        raise Stop('里面没有字幕')
    subs.sort(key=lambda x: x[0])
    fixed = Counter()
    if len(every) > len(subs):
        fixed['空的'] = len(every) - len(subs)
    for i, cur in enumerate(subs):
        nxt = subs[i + 1][0] if i + 1 < len(subs) else None
        if nxt is not None and cur[1] > nxt - .04:
            cur[1] = max(cur[0] + .3, nxt - .04)
            fixed['重叠'] += 1
        if cur[1] - cur[0] < .8:
            room = (nxt - .04) if nxt is not None else cur[0] + .8
            new_end = min(cur[0] + .8, room)
            if new_end > cur[1]:
                cur[1] = new_end
                fixed['太短'] += 1
        wrapped = '\n'.join(_wrap_sub(x) for x in cur[2].splitlines()) if len(cur[2].splitlines()) == 1 else cur[2]
        if wrapped != cur[2]:
            cur[2] = wrapped
            fixed['太长'] += 1
    files = _write_subs(subs, out, f'{src.stem}_修好')
    kinds = {'空的': '去掉空的：{0} 条', '重叠': '重叠的往回收：{0} 条', '太短': '太短的拉长：{0} 条', '太长': '太长的拆成两行：{0} 条'}
    lines = [kinds[k].format(v) for k, v in fixed.items()] or ['没有要修的']
    return done(f'{len(subs)} 条字幕', *lines, '原文件没有动，新文件是 SRT 和 VTT 两种', files=files)


def sub_make(a, out):
    """A script, one sentence a line, timed by how long it takes to say, long lines broken in two."""
    pace = within(a, 'pace', 4.5, 1, 15, '每秒几个字')
    t = number(a, 'start', 0)
    subs = []
    for line in (x.strip() for x in str(need(a, 'text', '台词')).splitlines() if x.strip()):
        length = max(1.0, len(re.sub(r'\s', '', line)) / pace)
        subs.append([t, t + length, _wrap_sub(line)])
        t += length + .15
    files = _write_subs(subs, out, 'subtitles')
    return done(f'{len(subs)} 条，约 {t:.0f} 秒', f'时间按每秒 {pace:g} 字估的：有配音时，用配音插件的“按句配音”能得到准确的时间', files=files)


# --- translation ------------------------------------------------------------------------------------------------------

def _flat(d, where=''):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from _flat(v, f'{where}.{k}' if where else str(k))
    elif isinstance(d, list):
        for i, v in enumerate(d):
            yield from _flat(v, f'{where}[{i}]')
    else:
        yield where, d


def _units(path: Path) -> list:
    """(where, text) pairs: line by line for text files, key by key for JSON language files."""
    raw = _read(path)
    if path.suffix.lower() == '.json':
        try:
            return [(k, str(v)) for k, v in _flat(json.loads(raw)) if isinstance(v, str)]
        except ValueError as e:
            raise Stop(f'{path.name} 不是合法的 JSON：{e}') from e
    return [(f'第 {i} 行', line) for i, line in enumerate(raw.splitlines(), 1)]


def trans_check(a, out):
    """A source and its translation compared unit by unit: missing, left untranslated, terms off the glossary, numbers,
    placeholders and tags lost, a question or exclamation that became a statement. Text files go line by line, JSON by key."""
    src_p, dst_p = path_of(a, 'source'), path_of(a, 'target')
    src, dst = _units(src_p), _units(dst_p)
    glossary = dict(x.split('=', 1) for x in str(a.get('glossary') or '').splitlines() if '=' in x)
    warnings, rows = [], [['位置', '问题', '原文', '译文']]
    by_key = src_p.suffix.lower() == '.json' and dst_p.suffix.lower() == '.json'
    if by_key:
        d = dict(dst)
        pairs = [(k, s, d.get(k)) for k, s in src]
        extra = [k for k in d if k not in dict(src)]
        for k in extra[:20]:
            rows.append([k, '译文多出来的键', '', d[k][:40]])
    else:
        if len(src) != len(dst):
            warnings.append(f'行数不同：原文 {len(src)} 行，译文 {len(dst)} 行，后面的对照可能错位')
        pairs = [(w, s, dst[i][1] if i < len(dst) else None) for i, (w, s) in enumerate(src)]

    def bad(where, what, s, d):
        rows.append([where, what, s[:40], (d or '')[:40]])

    for where, s, d in pairs:
        if not s.strip():
            continue
        if d is None or not d.strip():
            bad(where, '没有翻译', s, d)
            continue
        if d.strip() == s.strip() and re.search(r'[A-Za-z一-鿿]{3,}', s):
            bad(where, '和原文一样，可能没翻', s, d)
        for mark in re.findall(r'\{[^}]*\}|%\d*\$?[sdf]|\$\{[^}]+\}|<[^>]+>|\\n', s):
            if d.count(mark) < s.count(mark):
                bad(where, f'丢了 {mark}', s, d)
        for n in re.findall(r'\d+(?:[.,]\d+)?', s):
            if n not in d and n.replace(',', '') not in d.replace(',', ''):
                bad(where, f'数字 {n} 不见了', s, d)
        end_s, end_d = s.strip()[-1:], d.strip()[-1:]
        if end_s in '?？' and end_d not in '?？':
            bad(where, '原文是问句，译文不是', s, d)
        if end_s in '!！' and end_d not in '!！':
            bad(where, '原文有感叹号，译文没有', s, d)
        for term, want in glossary.items():
            if term.strip() in s and want.strip() not in d:
                bad(where, f'“{term.strip()}”应该译成“{want.strip()}”', s, d)
    found = len(rows) - 1
    report = out / 'translation_report.csv'
    import csv

    with open(report, 'w', newline='', encoding='utf-8-sig') as f:
        csv.writer(f).writerows(rows)
    said = f'比对了 {len(pairs)} 个键，发现 {found} 处' if by_key else f'比对了 {len(pairs)} 行，发现 {found} 处'
    return done(said, files=[report], table=rows[:61], warnings=warnings)


# --- a voice ----------------------------------------------------------------------------------------------------------

def _voices() -> list:
    if sys.platform == 'darwin':  # macOS: `say -v ?` lists "Name   lang  # sample"
        res = subprocess.run(['say', '-v', '?'], capture_output=True)
        return [x.split('  ')[0].strip() for x in res.stdout.decode('utf-8', 'replace').splitlines() if x.strip()]
    script = ("Add-Type -AssemblyName System.Speech;(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices()|"
              "%{$_.VoiceInfo.Name+'|'+$_.VoiceInfo.Culture.Name+'|'+$_.VoiceInfo.Gender}")
    res = subprocess.run(['powershell', '-NoProfile', '-Command', script], capture_output=True, creationflags=0x08000000 if os.name == 'nt' else 0)
    return [x.strip() for x in res.stdout.decode('gbk', 'replace').splitlines() if x.strip()]


def voice_list(a, out):
    found = [v.split('|') for v in _voices()]
    rows = [['语音', '语言', '声音']] + [[*v, '', ''][:3] for v in found]
    return done(f'这台电脑有 {len(found)} 个语音：把名字填进“语音名字”就用它', table=rows)


def _speak_all(texts: list, folder: Path, voice: str, rate: int, volume: int) -> list:
    """Each text to its own WAV, all in one PowerShell (Windows' own speech, offline). Paths and words go in by file, never into the script."""
    folder.mkdir(exist_ok=True)
    job = folder / 'job.txt'
    job.write_text('\n'.join(t.replace('\n', ' ') for t in texts), encoding='utf-8-sig')
    script = ("Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;if($env:LUMEN_VOICE){$s.SelectVoice($env:LUMEN_VOICE)};"
              f"$s.Rate={rate};$s.Volume={volume};$i=0;foreach($t in [IO.File]::ReadAllLines($env:LUMEN_IN)){{$s.SetOutputToWaveFile((Join-Path $env:LUMEN_OUT ('{{0:D4}}.wav' -f $i)));$s.Speak($t);$i++}};$s.Dispose()")
    res = subprocess.run(['powershell', '-NoProfile', '-Command', script], capture_output=True, creationflags=0x08000000 if os.name == 'nt' else 0, timeout=1800,
                         env={**os.environ, 'LUMEN_VOICE': voice, 'LUMEN_OUT': str(folder), 'LUMEN_IN': str(job)})
    files = [folder / f'{i:04d}.wav' for i in range(len(texts))]
    if res.returncode or not all(f.is_file() and f.stat().st_size > 100 for f in files):
        err = res.stderr.decode('gbk', 'replace')[-300:]
        if 'SelectVoice' in err or 'voice' in err.lower():
            raise Stop(f'没有这个语音：{voice}。用“有哪些语音”看名字')
        raise Stop(f'没有读成：{err}')
    job.unlink(missing_ok=True)
    return files


def voice_say(a, out):
    """Windows' own voices, offline: the whole text as one take, or sentence by sentence with subtitles timed to the real speech."""
    import wave

    text = str(need(a, 'text', '文字')).strip()
    voice = str(a.get('voice') or '')
    rate = int(within(a, 'rate', 0, -10, 10, '语速'))
    volume = int(within(a, 'volume', 100, 0, 100, '音量'))
    by_sentence = bool(a.get('sentences'))
    if sys.platform == 'darwin':
        path = out / 'voice.wav'
        source = out / 'voice.txt'
        source.write_text(text, encoding='utf-8')
        cmd = ['say', *(['-v', voice] if voice else []), '-r', str(175 + rate * 15), '--file-format=WAVE', '--data-format=LEI16@22050', '-o', str(path), '-f', str(source)]
        res = subprocess.run(cmd, capture_output=True, timeout=300)
        if res.returncode or not path.is_file():
            raise Stop(f"没有读成：{res.stderr.decode('utf-8', 'replace')[-300:]}")
        return done(f'读好了，{path.stat().st_size // 1024} KB', files=[path])
    parts = [s.strip() for s in re.findall(r'[^。！？!?；;\n]+[。！？!?；;]*', text) if s.strip()] if by_sentence else [text]
    takes = _speak_all(parts, out / 'takes', voice, rate, volume)
    path = out / 'voice.wav'
    gap = .35 if by_sentence else 0
    subs, t = [], 0.0
    with wave.open(str(path), 'wb') as dst:
        for i, (take, words) in enumerate(zip(takes, parts)):
            with wave.open(str(take), 'rb') as src:
                if i == 0:
                    dst.setparams(src.getparams())
                frames = src.readframes(src.getnframes())
                rate_hz, width, ch = src.getframerate(), src.getsampwidth(), src.getnchannels()
            dst.writeframes(frames)
            length = len(frames) / (rate_hz * width * ch)
            subs.append([t, t + length, _wrap_sub(words)])
            t += length
            if gap and i < len(takes) - 1:
                dst.writeframes(b'\x00' * int(gap * rate_hz) * width * ch)
                t += gap
    for take in takes:
        take.unlink(missing_ok=True)
    (out / 'takes').rmdir()
    files = [path]
    if by_sentence:
        files += _write_subs(subs, out, 'voice')
    from kit import ffmpeg

    ff = ffmpeg()
    if ff and a.get('mp3', True):
        mp3 = out / 'voice.mp3'
        res = subprocess.run([ff, '-y', '-loglevel', 'error', '-i', str(path), '-codec:a', 'libmp3lame', '-q:a', '3', str(mp3)], capture_output=True,
                             creationflags=0x08000000 if os.name == 'nt' else 0, timeout=600)
        if res.returncode == 0 and mp3.is_file():
            files.append(mp3)
    return done(f'读好了，{t:.1f} 秒', *([f'{len(parts)} 句，字幕时间和声音对得上'] if by_sentence else []), files=files)


# --- learning ---------------------------------------------------------------------------------------------------------

PAGE_CSS = """*{box-sizing:border-box}body{margin:0;background:#f6f7f9;color:#191919;font:17px/1.65 'Microsoft YaHei','PingFang SC',system-ui,sans-serif}
main{max-width:680px;margin:48px auto;padding:0 20px}h1{font-size:24px;margin:0 0 4px}.sub{color:#666;font-size:14px;margin-bottom:24px}
.card{background:#fff;border-radius:16px;box-shadow:0 1px 2px rgba(0,0,0,.06),0 8px 24px rgba(0,0,0,.04);padding:28px 28px 22px}
.bar{height:6px;background:#eceef2;border-radius:3px;overflow:hidden;margin:0 0 22px}.bar i{display:block;height:100%;background:#257de0;transition:width .3s}
button{font:inherit;border:1px solid #dfe3e8;background:#fff;border-radius:12px;padding:12px 16px;cursor:pointer;color:#191919}
button:hover{background:#f4f6f9}button:disabled{cursor:default}.opt{display:flex;gap:12px;width:100%;text-align:left;margin:10px 0;align-items:baseline}
.opt b{color:#9aa1ab;font-weight:600;min-width:1.2em}.right{background:#e8f6ee!important;border-color:#3aa66a!important}.wrong{background:#fdecea!important;border-color:#dc4a3d!important}
.why{margin-top:14px;padding:12px 14px;background:#f4f6f9;border-radius:10px;color:#444;font-size:15px}.muted{color:#888;font-size:14px}
.row{display:flex;gap:10px;flex-wrap:wrap;margin-top:18px}.primary{background:#257de0;border-color:#257de0;color:#fff}.primary:hover{background:#1b6bc4}
.q{font-size:20px;font-weight:600;margin:4px 0 8px;white-space:pre-wrap}.a{font-size:18px;white-space:pre-wrap;border-top:1px solid #eceef2;margin-top:18px;padding-top:18px}
.grade button{flex:1;display:flex;flex-direction:column;align-items:center;gap:2px}.grade small{color:#888;font-size:12px}
.stats{display:flex;gap:22px;color:#666;font-size:14px;margin:-8px 0 18px}.stats b{color:#191919;font-size:18px;display:block}
kbd{font:12px Consolas,monospace;border:1px solid #dfe3e8;border-bottom-width:2px;border-radius:4px;padding:0 5px;color:#666}
.primary kbd{color:#fff;border-color:rgba(255,255,255,.55)}"""


def _pairs(text: str, file: str = '') -> list:
    """Question and answer pairs from lines like 问题|答案, 问题 :: 答案, tab-separated, or a CSV/TSV file's first two columns."""
    import csv
    import io

    rows = []
    if file:
        path = Path(file)
        raw = _read(path)
        if path.suffix.lower() in ('.csv', '.tsv'):
            for r in csv.reader(io.StringIO(raw), delimiter='\t' if path.suffix.lower() == '.tsv' else ','):
                if len(r) >= 2 and r[0].strip() and r[1].strip():
                    rows.append((r[0].strip(), r[1].strip()))
            return rows
        text = raw + '\n' + str(text or '')
    for line in str(text or '').splitlines():
        for sep in ('|', ' :: ', '::', '\t'):
            if sep in line:
                q, ans = line.split(sep, 1)
                if q.strip() and ans.strip():
                    rows.append((q.strip(), ans.strip().replace('\\n', '\n')))
                break
    return rows


def _localized(page: str) -> str:
    """The page's own words in Lumen's language: L('…') calls in its script and {L:…} marks in its HTML, looked up through en.json."""
    from draw import tr

    keys = set(re.findall(r"L\('([^']+)'", page)) | set(re.findall(r'\{L:([^}]+)\}', page))
    words = {k: tr(k) for k in keys}
    page = re.sub(r'\{L:([^}]+)\}', lambda m: escape(words[m.group(1)]), page)
    lookup = ('const T=' + json.dumps(words, ensure_ascii=False).replace('</', '<\\/') +
              ';function L(k,...a){return (T[k]||k).replace(/\\{(\\d)\\}/g,(m,i)=>a[i])}\n')
    return page.replace('<script>\n', '<script>\n' + lookup, 1)


def quiz(a, out):
    """A page that asks, scores and explains by itself. A line: 问题|对的答案|错的答案|错的答案; a line starting with > explains the one before."""
    rows = []
    for line in str(need(a, 'text', '题目')).splitlines():
        if line.strip().startswith('>') and rows:
            rows[-1]['why'] = line.strip()[1:].strip()
        elif '|' in line:
            parts = [x.strip() for x in line.split('|')]
            if len(parts) < 3 or not parts[0] or not all(parts[1:]):
                raise Stop(f'这一题至少要一个对的、一个错的答案：{line.strip()}')
            rows.append({'q': parts[0], 'a': parts[1:], 'why': ''})
    if not rows:
        raise Stop('一行一题：问题|正确答案|错误答案|错误答案；下一行用 > 开头写解释')
    title = str(a.get('title') or '小测验')
    data = json.dumps(rows, ensure_ascii=False).replace('</', '<\\/')
    shuffle = 'true' if a.get('shuffle', True) not in (False, 'false', 0) else 'false'
    page = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)}</title><style>{PAGE_CSS}</style><main><h1>{escape(title)}</h1><div class="sub" id="sub"></div>'
            '<div class="bar"><i id="bar" style="width:0"></i></div><div class="card" id="box"></div></main><script>\n'
            f'const ALL={data},SHUFFLE={shuffle};\n' + r"""
const box=document.getElementById('box'),bar=document.getElementById('bar'),sub=document.getElementById('sub');
let Q,n,score,missed,locked;
function mix(a){a=a.slice();for(let i=a.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[a[i],a[j]]=[a[j],a[i]]}return a}
function esc(s){return s.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function start(list){Q=SHUFFLE?mix(list):list.slice();n=0;score=0;missed=[];show()}
function show(){bar.style.width=(n/Q.length*100)+'%';
 if(n>=Q.length){sub.textContent='';box.innerHTML='<div class="q">'+L('得分 {0} / {1}',score,Q.length)+'</div><div class="muted">'+(missed.length?L('答错的：'):L('全部答对。'))+'</div>'+
  missed.map(q=>'<div class="why"><b>'+esc(q.q)+'</b><br>'+L('正确答案：')+esc(q.a[0])+(q.why?'<br>'+esc(q.why):'')+'</div>').join('')+
  '<div class="row">'+(missed.length?'<button class="primary" onclick="start(missed.slice())">'+L('只做答错的')+'</button>':'')+'<button onclick="start(ALL)">'+L('从头再来')+'</button></div>';return}
 const q=Q[n];locked=false;sub.textContent=L('第 {0} / {1} 题',n+1,Q.length);
 const opts=mix(q.a.map((t,i)=>[t,i]));
 box.innerHTML='<div class="q">'+esc(q.q)+'</div>'+opts.map(([t,i],k)=>'<button class="opt" data-i="'+i+'"><b>'+(k+1)+'</b><span>'+esc(t)+'</span></button>').join('')+'<div id="after"></div>';
 box.querySelectorAll('.opt').forEach(b=>b.onclick=()=>pick(b,q))}
function pick(b,q){if(locked)return;locked=true;const ok=b.dataset.i==='0';if(ok)score++;else missed.push(q);
 box.querySelectorAll('.opt').forEach(x=>{x.disabled=true;if(x.dataset.i==='0')x.classList.add('right')});if(!ok)b.classList.add('wrong');
 document.getElementById('after').innerHTML=(q.why?'<div class="why">'+esc(q.why)+'</div>':'')+'<div class="row"><button class="primary" id="next">'+L('下一题')+' <kbd>Enter</kbd></button></div>';
 document.getElementById('next').onclick=()=>{n++;show()}}
document.addEventListener('keydown',e=>{const k=parseInt(e.key);if(!locked&&k>=1&&k<=9){const b=box.querySelectorAll('.opt')[k-1];if(b)b.click()}
 else if(locked&&e.key==='Enter'){const x=document.getElementById('next');if(x)x.click()}});
start(ALL);
</script></html>""")
    path = out / 'quiz.html'
    path.write_text(_localized(page), encoding='utf-8')
    explained = sum(1 for r in rows if r['why'])
    return done(f'{len(rows)} 道题，{explained} 道带解释：双击 quiz.html 就能做', '选项每次打乱；做完能只重做答错的；按 1–9 选，Enter 下一题', files=[path])


def cards(a, out):
    """Flash cards as one page that schedules itself: cards come back after 1, 3, 8 ... days by how well they were remembered."""
    rows = _pairs(a.get('text') or '', str(a.get('file') or ''))
    if not rows:
        raise Stop('一行一张卡：问题|答案（也可以用 :: 或 Tab 分开，或者给一个 CSV 文件）')
    seen, cards_ = set(), []
    for q, ans in rows:
        if q not in seen:
            seen.add(q)
            cards_.append({'q': q, 'a': ans})
    title = str(a.get('title') or '记忆卡片')
    per_day = int(within(a, 'new_per_day', 20, 1, 500, '每天新卡'))
    import hashlib

    deck_id = hashlib.blake2b(('\n'.join(c['q'] for c in cards_)).encode('utf-8'), digest_size=6).hexdigest()
    data = json.dumps(cards_, ensure_ascii=False).replace('</', '<\\/')
    page = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)}</title><style>{PAGE_CSS}</style><main><h1>{escape(title)}</h1><div class="sub">'
            '{L:进度存在这台电脑的浏览器里；换电脑前点“导出进度”。}</div><div class="stats" id="stats"></div><div class="card" id="box"></div>'
            '<div class="row"><button onclick="saveFile()">{L:导出进度}</button><label><button onclick="this.nextElementSibling.click()">{L:导入进度}</button>'
            '<input type="file" accept=".json" hidden onchange="loadFile(this.files[0])"></label></div></main><script>\n'
            f'const CARDS={data},KEY="lumen-cards:{deck_id}",PER_DAY={per_day};\n' + r"""
const box=document.getElementById('box'),stats=document.getElementById('stats');
const today=()=>Math.floor((Date.now()-new Date().getTimezoneOffset()*60000)/86400000);
let S=JSON.parse(localStorage.getItem(KEY)||'{}');S.c=S.c||{};S.newDay=S.newDay||0;S.newDone=S.newDone||0;
function st(q){return S.c[q]||(S.c[q]={ease:2.5,ivl:0,due:0,reps:0,lapses:0,seen:false})}
function save(){localStorage.setItem(KEY,JSON.stringify(S))}
function next(s,g){const n={...s,seen:true};
 if(g===1){n.reps=0;n.lapses++;n.ivl=0;n.ease=Math.max(1.3,s.ease-.2);n.due=today()}
 else if(g===2){n.ease=Math.max(1.3,s.ease-.15);if(s.reps===0){n.ivl=0;n.due=today()}else{n.ivl=Math.max(1,Math.round(s.ivl*1.2));n.due=today()+n.ivl}}
 else if(g===3){n.ivl=s.reps===0?1:s.reps===1?3:Math.round(s.ivl*s.ease);n.reps++;n.due=today()+n.ivl}
 else{n.ivl=s.reps===0?4:Math.round(Math.max(1,s.ivl)*s.ease*1.3);n.ease=s.ease+.15;n.reps++;n.due=today()+n.ivl}return n}
function days(d){return d<=0?L('今天再来'):d===1?L('1 天后'):d<30?L('{0} 天后',d):d<365?L('{0} 个月后',Math.round(d/30)):L('{0} 年后',(d/365).toFixed(1))}
let queue=[],cur=null,flipped=false;
function build(){if(S.newDay!==today()){S.newDay=today();S.newDone=0}
 const due=CARDS.filter(c=>st(c.q).seen&&st(c.q).due<=today());const fresh=CARDS.filter(c=>!st(c.q).seen).slice(0,Math.max(0,PER_DAY-S.newDone));
 queue=[...due,...fresh];show()}
function counts(){const t=today();const due=CARDS.filter(c=>st(c.q).seen&&st(c.q).due<=t).length,fresh=CARDS.filter(c=>!st(c.q).seen).length,learned=CARDS.filter(c=>st(c.q).seen&&st(c.q).ivl>=21).length;
 stats.innerHTML='<div><b>'+due+'</b>'+L('今天要复习')+'</div><div><b>'+Math.min(fresh,Math.max(0,PER_DAY-S.newDone))+'</b>'+L('今天的新卡')+'</div><div><b>'+learned+'</b>'+L('记牢了（间隔 3 周以上）')+'</div><div><b>'+CARDS.length+'</b>'+L('一共')+'</div>'}
function esc(s){return s.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function show(){counts();cur=queue.shift();flipped=false;
 if(!cur){const t=today();const nextDue=Math.min(...CARDS.map(c=>st(c.q).seen?st(c.q).due:Infinity));
  box.innerHTML='<div class="q">'+L('今天的都复习完了')+'</div><div class="muted">'+(isFinite(nextDue)?L('下一批：{0}。',days(nextDue-t)):'')+L('明天再打开这一页。')+'</div>';return}
 box.innerHTML='<div class="muted">'+(st(cur.q).seen?L('复习'):L('新卡'))+'</div><div class="q">'+esc(cur.q)+'</div><div class="row"><button class="primary" onclick="flip()">'+L('看答案')+' <kbd>'+L('空格')+'</kbd></button></div>'}
function flip(){if(!cur||flipped)return;flipped=true;const s=st(cur.q);const labels=[L('重来'),L('难'),L('记得'),L('很容易')];
 box.innerHTML='<div class="q">'+esc(cur.q)+'</div><div class="a">'+esc(cur.a)+'</div><div class="row grade">'+[1,2,3,4].map(g=>'<button onclick="grade('+g+')">'+labels[g-1]+' <kbd>'+g+'</kbd><small>'+days(next(s,g).due-today())+'</small></button>').join('')+'</div>'}
function grade(g){const s=st(cur.q);if(!s.seen)S.newDone++;S.c[cur.q]=next(s,g);save();if(S.c[cur.q].due<=today())queue.push(cur);show()}
function saveFile(){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(S)],{type:'application/json'}));a.download='progress-'+KEY.split(':')[1]+'.json';a.click()}
function loadFile(f){if(!f)return;f.text().then(t=>{S=JSON.parse(t);save();build()})}
document.addEventListener('keydown',e=>{if(e.key===' '){e.preventDefault();flip()}else if(flipped&&'1234'.includes(e.key))grade(+e.key)});
build();
</script></html>""")
    path = out / 'cards.html'
    path.write_text(_localized(page), encoding='utf-8')
    deck = out / 'cards.json'
    deck.write_text(json.dumps(cards_, ensure_ascii=False, indent=1), encoding='utf-8')
    return done(f'{len(cards_)} 张卡，每天最多 {per_day} 张新卡：双击 cards.html 开始',
                '按记得的程度排下次：重来今天再来，记得 1 天、3 天、再按倍数拉长；进度存在浏览器里，可以导出', files=[path, deck])


# --- sources -----------------------------------------------------------------------------------------------------------

def _source_text(p: Path) -> str:
    """The words of a saved source: text, Markdown, HTML (tags taken out), PDF (its text layer) or Word (.docx)."""
    suffix = p.suffix.lower()
    if suffix == '.pdf':
        from plugins.files import _pdf
        doc = _pdf(p)
        return '\n'.join(doc.getAllText(i).text() for i in range(doc.pageCount()))
    if suffix == '.docx':
        with zipfile.ZipFile(p) as z:
            xml = z.read('word/document.xml').decode('utf-8', 'replace')
        return re.sub(r'<[^>]+>', '', re.sub(r'</w:p>', '\n', xml))
    text = _read(p)
    if suffix in ('.html', '.htm'):
        import html as h
        text = h.unescape(re.sub(r'<(script|style)[^>]*>.*?</\1>|<[^>]+>', ' ', text, flags=re.S | re.I))
    return text


def _nearest(quote: str, text: str) -> tuple:
    """The stretch of text most like the quote, and how alike they are (0 to 1)."""
    import difflib

    m = difflib.SequenceMatcher(None, text, quote, autojunk=False)
    best = (0.0, '')
    for block in m.get_matching_blocks():
        if block.size < 3:
            continue
        start = max(0, block.a - block.b)
        for shift in (-4, 0, 4):
            piece = text[max(0, start + shift):start + shift + len(quote)]
            r = difflib.SequenceMatcher(None, piece, quote, autojunk=False).ratio()
            if r > best[0]:
                best = (r, piece)
    return best


def cite_check(a, out):
    """Every quoted sentence in a report looked up in the saved sources: found word for word, found with changed words (and the
    source's own wording shown), or not there at all."""
    report = _read(path_of(a, 'report'))
    folder = path_of(a, 'sources')
    sources = {}
    for p in folder.rglob('*'):
        if p.suffix.lower() in ('.txt', '.md', '.html', '.htm', '.pdf', '.docx'):
            try:
                sources[p.name] = re.sub(r'\s+', '', _source_text(p))
            except (OSError, zipfile.BadZipFile, KeyError, Stop):
                continue
    if not sources:
        raise Stop('资料文件夹里没有能读的资料（txt、md、html、pdf、docx）')
    quotes = re.findall(r'[“"「『]([^”"」』]{6,})[”"」』]', report)
    if not quotes:
        raise Stop('报告里没有用引号括起来的引文（“…”、「…」或 "…"）')
    rows, warnings = [['引文', '结果', '出处', '资料里原话']], []
    exact = near = 0
    for q in quotes:
        flat = re.sub(r'\s+', '', q)
        hit = next((n for n, t in sources.items() if flat in t), None)
        if hit:
            exact += 1
            rows.append([q[:40], '一字不差', hit, ''])
            continue
        best = max(((_nearest(flat, t), n) for n, t in sources.items()), key=lambda x: x[0][0])
        (score, piece), name = best
        if score >= .75:
            near += 1
            rows.append([q[:40], f'有改动（相似 {score:.0%}）', name, piece[:40]])
            warnings.append(f'和资料不完全一样：“{q[:30]}” 原文是 “{piece[:30]}”（{name}）')
        else:
            rows.append([q[:40], '找不到', '', ''])
            warnings.append(f'这句在资料里找不到：{q[:40]}')
    return done(f'{len(sources)} 份资料，{len(quotes)} 处引文：{exact} 处一字不差，{near} 处有改动，{len(quotes) - exact - near} 处找不到',
                table=rows, warnings=warnings)


def _sample_book(o):
    p = o / 'book.txt'
    p.write_text('第一章 出发\n张三走了。他说：天气真好啊今天。\n第二章 路上\n李四来了。天气真好啊今天。\n第三章 到达\n张三和李四。天气真好啊今天。天气真好啊今天。\n', encoding='utf-8')
    return {'file': str(p)}


def _sample_srt(o):
    p = o / 'a.srt'
    p.write_text('1\n00:00:01,000 --> 00:00:02,000\n你好\n\n2\n00:00:01,500 --> 00:00:03,000\n这一条和上一条重叠了\n', encoding='utf-8')
    return {'file': str(p), 'seconds': 2}


def _sample_trans(o):
    s, t = o / 's.txt', o / 't.txt'
    s.write_text('Press {key} to open 3 files\nHello Lumen\n', encoding='utf-8')
    t.write_text('按键打开文件\n\n', encoding='utf-8')
    return {'source': str(s), 'target': str(t), 'glossary': 'Lumen=光'}


def _sample_cite(o):
    (o / 'src').mkdir()
    (o / 'src' / 'a.txt').write_text('今年的销售额比去年高了百分之十二。', encoding='utf-8')
    r = o / 'r.md'
    r.write_text('报告说“今年的销售额比去年高了百分之十二”，又说“今年销售额比去年高了百分之十五”，还说“这句话根本没有来源”。', encoding='utf-8')
    return {'report': str(r), 'sources': str(o / 'src')}


PLUGINS = [
    Plugin('book', '写书助手', '写作', '查长篇的人物、字数、重复，做成电子书', [
        Action('check', '检查全书', [Field('file', '书稿（txt 或 md）', 'file', hint='a manuscript as .txt or .md, UTF-8 or GB18030; chapters start with 第…章/回/节, # headings or Chapter N'),
                                   Field('names', '人物（用逗号分开，可空）', value='', hint='optional: character names separated by commas; when empty, names are guessed from who 说/道/问 at least three times')], book_check,
               sample={'_setup': _sample_book, 'names': '张三,李四,王五'},
               help='An editor\'s pass over a long manuscript: words per chapter (with a chart), share of dialogue, where each character appears and where one vanishes for many chapters, chapters far shorter or longer than the rest, six-character phrases repeated 4+ times, sentences over 120 characters. It reads; it never changes the file.',
               example={'file': '书稿/长安夜雨.txt', 'names': '沈砚,苏晚'},
               output='lines (chapters, words, guessed names), a table per chapter with dialogue share and name counts, warnings, chapters.png'),
        Action('epub', '做成 EPUB', [Field('file', '书稿', 'file', hint='the manuscript, .txt or .md'), Field('title', '书名', hint='defaults to the file name'), Field('author', '作者')], book_epub,
               sample={'_setup': _sample_book, 'title': '样书'},
               help='Turns a manuscript into an EPUB 3 e-book with a typographic cover, a table of contents (and the older NCX), indented paragraphs, one file per chapter.',
               example={'file': '书稿/长安夜雨.txt', 'title': '长安夜雨', 'author': '林一'},
               output='<title>.epub and cover.png')], use='Long manuscripts: a chapter-by-chapter check (characters, length, repeats, dialogue) and an EPUB e-book with cover and contents'),
    Plugin('subtitle', '字幕工具', '写作', '整体平移、查错、从台词生成字幕', [
        Action('shift', '平移和调速', [Field('file', '字幕文件', 'file', hint='.srt or .vtt'), Field('seconds', '移动秒数', 'number', 0, hint='seconds to add, negative to make subtitles earlier', unit='s'),
                                      Field('speed', '速度倍数', 'number', 1, hint='divide all times by this, 0.25 to 4; 25 fps subtitles on a 23.976 fps video: 1.0427', low=.25, high=4)], sub_shift,
               sample={'_setup': _sample_srt},
               help='Subtitles that run early or late against the video, or drift: move all of them, or stretch them for another frame rate.',
               example={'file': '电影.srt', 'seconds': -1.5},
               output='<name>_改.srt and <name>_改.vtt; the original is not touched'),
        Action('check', '查错', [Field('file', '字幕文件', 'file', hint='.srt or .vtt')], sub_check, sample={'_setup': _sample_srt},
               help='Finds overlaps, flashes (gaps under 80 ms), subtitles shown under 0.8 s, reading speed over 9 Chinese / 20 Latin characters a second, more than two lines, lines over 16 Chinese / 42 Latin characters, empty ones. Only reports; fix repairs.',
               example={'file': '电影.srt'}, output='a line with the count and a warning per problem, each with the subtitle number'),
        Action('fix', '修好', [Field('file', '字幕文件', 'file', hint='.srt or .vtt')], sub_fix, sample={'_setup': _sample_srt},
               help='Repairs what check finds that can be repaired without listening: overlaps cut back, too-short ones lengthened into free time, long single lines broken in two, empty ones dropped, renumbered. Reading speed is left alone.',
               example={'file': '电影.srt'}, output='<name>_修好.srt and .vtt; the line says how many of each were fixed'),
        Action('make', '台词生成字幕', [Field('text', '台词，一句一行', 'area', '大家好\n今天讲一件事', hint='one subtitle a line'),
                                        Field('pace', '每秒几个字', 'number', 4.5, hint='speaking speed for timing, 1 to 15 characters a second (Chinese about 4 to 5)', low=1, high=15),
                                        Field('start', '从第几秒开始', 'number', 0, unit='s')], sub_make, sample={'text': '大家好\n今天讲一件事'},
               help='Subtitles from a script when there is no timing yet, timed by speaking speed. For timing that matches real speech, use voice say with sentences on.',
               example={'text': '欢迎来到 Lumen\n今天我们做一个小游戏', 'pace': 4.5}, output='subtitles.srt and subtitles.vtt')], use='Subtitles (.srt/.vtt): shift or retime, find problems, fix them, or make them from a script'),
    Plugin('translate', '译文检查', '写作', '查漏译、术语不一致、数字和占位符丢失', [
        Action('check', '比对', [Field('source', '原文文件', 'file', hint='the original: a text file (compared line by line) or a JSON language file (compared key by key)'),
                                Field('target', '译文文件', 'file', hint='the translation, same kind of file'),
                                Field('glossary', '术语表，一行一个：原文=译文', 'area', hint='one term a line, original=required translation')], trans_check,
               sample={'_setup': _sample_trans},
               help='Checks a translation against its source: missing or empty, left in the original language, numbers dropped, placeholders like {name} %s ${x} and tags lost, questions or exclamations that lost their mark, glossary terms not used, and for JSON files keys that are missing or extra. It does not judge the quality of the wording.',
               example={'source': 'i18n/zh.json', 'target': 'i18n/en.json', 'glossary': '灵感=Lumen'},
               output='a table of problems (where, what, source, translation) and translation_report.csv with all of them')], use='Translation QA: compare a source and its translation (text or JSON i18n files) for omissions, lost placeholders and numbers, glossary terms'),
    Plugin('voice', '配音', '写作', '用 Windows 自带的语音把文字读成 WAV，离线免费', [
        Action('say', '生成配音', [Field('text', '文字', 'area', '大家好，这是一段配音。', hint='the words to read'),
                                  Field('voice', '语音名字（可空）', hint='a name from list, e.g. Microsoft Huihui Desktop; empty uses the system default'),
                                  Field('rate', '语速 -10 到 10', 'number', 0, hint='-10 slowest to 10 fastest, 0 normal', low=-10, high=10),
                                  Field('volume', '音量 0 到 100', 'number', 100, low=0, high=100),
                                  Field('sentences', '按句配音，配字幕', 'check', False, hint='read sentence by sentence and write .srt/.vtt subtitles timed to the real speech'),
                                  Field('mp3', '也出 MP3', 'check', True)], voice_say,
               sample={'text': '你好。今天天气很好！', 'sentences': True},
               help='Reads text aloud with the voices installed in Windows, offline and free. With sentences on, each sentence is a separate take so the subtitles match the speech exactly, with a short pause between sentences.',
               example={'text': '欢迎来到 Lumen。今天我们做一个小游戏。', 'voice': 'Microsoft Huihui Desktop', 'sentences': True},
               output='voice.wav, voice.mp3 (when ffmpeg is there), and with sentences voice.srt and voice.vtt'),
        Action('list', '有哪些语音', [], voice_list, help='Lists the installed voices with language and gender, to choose one for say.', output='a table: voice name, language, gender')],
           use='Text to speech with Windows voices, offline: WAV/MP3, optionally sentence by sentence with exactly timed subtitles'),
    Plugin('learn', '学习卡片', '写作', '做能自动打分的小测验，和会按时提醒的记忆卡片', [
        Action('quiz', '做测验网页', [Field('title', '标题', value='小测验'),
                                    Field('text', '题目：问题|正确|错误|错误，下一行 > 解释', 'area', '1+1=?|2|3|4\n> 一加一等于二', hint='one question a line: question|right answer|wrong|wrong...; a following line starting with > is shown as the explanation'),
                                    Field('shuffle', '打乱题目顺序', 'check', True)], quiz,
               sample={'text': '1+1=?|2|3|4\n> 一加一等于二\n首都？|北京|上海|广州'},
               help='A self-scoring multiple-choice quiz page (works offline in any browser). Options are shuffled each time; at the end it lists the missed questions with their explanations and can redo only those.',
               example={'title': '第三章 复习', 'text': '光合作用产生什么气体？|氧气|二氧化碳|氮气\n> 植物吸收二氧化碳，放出氧气'},
               output='quiz.html; the lines say how many questions and how many have explanations'),
        Action('cards', '记忆卡片', [Field('title', '标题', value='记忆卡片'),
                                   Field('text', '卡片：问题|答案（也可以用 :: 或 Tab）', 'area', 'apple|苹果\nbook|书', hint='one card a line: front|back (or front :: back, or tab-separated); \\n in the back starts a new line'),
                                   Field('file', '或者从文件读（txt、md、csv、tsv，可空）', 'file', hint='optional: a text file with the same lines, or a CSV/TSV whose first two columns are front and back'),
                                   Field('new_per_day', '每天新卡', 'number', 20, hint='new cards introduced per day, 1 to 500', low=1, high=500)], cards,
               sample={'text': 'apple|苹果\nbook|书\ncat :: 猫'},
               help='Spaced-repetition flash cards as one self-contained page: it shows the cards due today, the person grades each (重来/难/记得/很容易) and the page schedules it (an SM-2 rule like Anki: 1 day, 3 days, then multiplied by the ease). Progress is kept in that browser and can be exported. Nothing has to be filled in by hand afterwards.',
               example={'title': 'GRE 单词', 'text': 'abate|减轻；减少\nbolster|支持；鼓励'},
               output='cards.html (the deck and its scheduler) and cards.json (the cards)')], use='Study: a self-scoring quiz page, and spaced-repetition flash cards that schedule their own reviews'),
    Plugin('cite', '引文核对', '写作', '报告里引用的每句话，到保存的资料里逐句核对', [
        Action('check', '核对', [Field('report', '报告文件', 'file', hint='the text with quotes in “…”, 「…」 or "…" (6 characters or more)'),
                                Field('sources', '资料文件夹', 'folder', hint='a folder of the saved sources: txt, md, html, pdf (with a text layer), docx')], cite_check,
               sample={'_setup': _sample_cite},
               help='Before a report goes out: every quotation is looked up in the saved sources. Each is found word for word, found with changes (the source\'s real wording is shown), or not found. Spaces are ignored; it does not check paraphrases without quotation marks.',
               example={'report': '报告/季度总结.md', 'sources': '资料'},
               output='a line with the counts, a table per quote (result, source file, the source\'s own words) and a warning for each altered or missing quote')],
           use='Fact-checking quotations in a report against saved sources (txt, md, html, pdf, docx), showing altered wording'),
]
