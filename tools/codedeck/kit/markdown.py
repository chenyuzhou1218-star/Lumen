"""A document is written in Markdown: headings, lists in lists, tables, pictures, quotes, code, links. This reads it into blocks for Word and for
the web page. Lines between --- at the very top are the document's own settings (title, author, date, cover, toc, ...)."""
from __future__ import annotations

from html import escape
import re

INLINE = re.compile(r'''(?P<tick>`+)(?P<code>.+?)(?P=tick)
    |!?\[(?P<lt>[^\]]*)\]\((?P<lu>[^)\s]+)(?:\s+"[^"]*")?\)
    |(?P<b>\*\*|__)(?P<bt>(?=\S).+?(?<=\S))(?P=b)
    |~~(?P<st>.+?)~~
    |(?<![A-Za-z0-9*])\*(?P<it>[^*\s](?:[^*]*[^*\s])?)\*(?![A-Za-z0-9*])
    |(?<![A-Za-z0-9_])_(?P<ut>[^_\s](?:[^_]*[^_\s])?)_(?![A-Za-z0-9_])
    |<(?P<au>https?://[^>\s]+)>
    |(?P<url>https?://[A-Za-z0-9\-._~:/?\#\[\]@!$&'()*+,;=%]+[A-Za-z0-9/])
    |(?P<br><br\s*/?>)
    |\\(?P<esc>[\\`*_{}\[\]()\#+\-.!|~>])''', re.X)
ITEM = re.compile(r'^(\s*)([-*+•]|\d{1,3}[.)、])\s+(.*)$')
TASK = re.compile(r'^\[([ xX])\]\s+')
START = re.compile(r'^(#{1,6}\s|```|~~~|>|\||!\[[^\]]*\]\([^)]+\)\s*$|<!--)')
YES = {'true', 'yes', 'on', '1', '是', '要', '有'}


def inline(text: str, **style) -> list:
    out, at = [], 0
    for m in INLINE.finditer(text):
        if m.start() > at:
            out.append({'text': text[at:m.start()], **style})
        g = m.groupdict()
        if g['code'] is not None:
            out.append({'text': g['code'].strip() or g['code'], **style, 'code': True})
        elif g['lu']:
            out += [{**p, 'link': g['lu']} for p in inline(g['lt'] or g['lu'], **style)]
        elif g['bt']:
            out += inline(g['bt'], **{**style, 'bold': True})
        elif g['st']:
            out += inline(g['st'], **{**style, 'strike': True})
        elif g['it'] or g['ut']:
            out += inline(g['it'] or g['ut'], **{**style, 'italic': True})
        elif g['au'] or g['url']:
            out.append({'text': g['au'] or g['url'], **style, 'link': g['au'] or g['url']})
        elif g['br']:
            out.append({'text': '\n', **style})
        else:
            out.append({'text': g['esc'], **style})
        at = m.end()
    if at < len(text):
        out.append({'text': text[at:], **style})
    return [p for p in out if p['text']] or [{'text': ''}]


def plain(pieces: list) -> str:
    return ''.join(p['text'] for p in pieces)


def _cells(line: str) -> list:
    s = line.strip()
    s = s[1:] if s.startswith('|') else s
    s = s[:-1] if s.endswith('|') and not s.endswith('\\|') else s
    return [c.strip().replace('\\|', '|') for c in re.split(r'(?<!\\)\|', s)]


def front(text: str) -> tuple:
    """(settings, the rest): the lines between --- and --- at the top, one `name: value` each."""
    lines = text.replace('\r\n', '\n').split('\n')
    if lines and lines[0].strip() == '---':
        for i in range(1, min(len(lines), 40)):
            if lines[i].strip() == '---':
                info = {}
                for line in lines[1:i]:
                    if ':' in line or '：' in line:
                        k, v = re.split(r'[:：]', line, maxsplit=1)
                        info[k.strip().lower()] = v.strip().strip('"\'')
                return info, '\n'.join(lines[i + 1:])
    return {}, text


def yes(v) -> bool:
    return str(v).strip().lower() in YES


def parse(text: str) -> list:
    lines = text.replace('\r\n', '\n').replace('\t', '    ').split('\n')
    blocks: list = []
    i, n = 0, len(lines)
    while i < n:
        line, s = lines[i], lines[i].strip()
        if not s:
            i += 1
        elif s[:3] in ('```', '~~~'):
            fence, lang = s[:3], s[3:].strip()
            i += 1
            code = []
            while i < n and not lines[i].strip().startswith(fence):
                code.append(lines[i])
                i += 1
            i += 1
            blocks.append({'kind': 'code', 'text': '\n'.join(code), 'lang': lang})
        elif re.match(r'^#{1,6}\s', s):
            level = len(s) - len(s.lstrip('#'))
            blocks.append({'kind': 'heading', 'level': level, 'inline': inline(s[level:].strip().rstrip('#').strip())})
            i += 1
        elif re.match(r'^([-*_])(\s*\1){2,}$', s):
            blocks.append({'kind': 'rule'})
            i += 1
        elif s in ('<!-- 换页 -->', '<!-- pagebreak -->', '<!-- page break -->'):
            blocks.append({'kind': 'pagebreak'})
            i += 1
        elif s.lower() in ('[toc]', '[[toc]]', '[目录]'):
            blocks.append({'kind': 'toc'})
            i += 1
        elif s.startswith('<!--'):
            while i < n and '-->' not in lines[i]:
                i += 1
            i += 1
        elif m := re.match(r'^!\[([^\]]*)\]\(([^)\s]+)(?:\s+"([^"]*)")?\)$', s):
            blocks.append({'kind': 'image', 'alt': m.group(1), 'path': m.group(2), 'caption': m.group(3) if m.group(3) is not None else m.group(1)})
            i += 1
        elif '|' in s and i + 1 < n and '-' in lines[i + 1] and re.match(r'^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$', lines[i + 1].strip()):
            align = [{'::': 'center', ' :': 'right'}.get((c[0] if c[0] == ':' else ' ') + (c[-1] if c[-1] == ':' else ' '), 'left') for c in _cells(lines[i + 1]) if c]
            rows = [[inline(c) for c in _cells(s)]]
            i += 2
            while i < n and lines[i].strip() and '|' in lines[i]:
                rows.append([inline(c) for c in _cells(lines[i])])
                i += 1
            cols = len(rows[0])
            rows = [(r + [[{'text': ''}]] * cols)[:cols] for r in rows]
            blocks.append({'kind': 'table', 'rows': rows, 'align': (align + ['left'] * cols)[:cols]})
        elif s.startswith('>'):
            part = [[]]
            while i < n and lines[i].strip().startswith('>'):
                q = lines[i].strip().lstrip('>').strip()
                if q:
                    part[-1].append(q)
                elif part[-1]:
                    part.append([])
                i += 1
            blocks += [{'kind': 'quote', 'inline': inline(' '.join(p))} for p in part if p]
        elif ITEM.match(line):
            first = ITEM.match(line)
            items, depth = [], [len(first.group(1))]
            base = first.group(2)[0].isdigit()
            while i < n:
                m = ITEM.match(lines[i])
                if m:
                    gap, ordered = len(m.group(1)), m.group(2)[0].isdigit()
                    while len(depth) > 1 and gap < depth[-1]:
                        depth.pop()
                    if gap > depth[-1] + 1:
                        depth.append(gap)
                    level = min(len(depth) - 1, 3)
                    if level == 0 and ordered != base:      # 1. after - : another list
                        break
                    body = m.group(3)
                    task = TASK.match(body)
                    items.append({'inline': inline(TASK.sub('', body)), 'level': level, 'ordered': ordered, 'task': None if not task else task.group(1) != ' ', 'at': int(re.sub(r'\D', '', m.group(2))) if ordered else 0})
                    i += 1
                elif not lines[i].strip():
                    j = i
                    while j < n and not lines[j].strip():
                        j += 1
                    after = ITEM.match(lines[j]) if j < n else None
                    if after and (len(after.group(1)) > depth[0] + 1 or after.group(2)[0].isdigit() == base and (not base or int(re.sub(r'\D', '', after.group(2))) != 1)):
                        i = j
                    else:
                        break
                elif lines[i].startswith(' ' * (depth[-1] + 1)) and items and not START.match(lines[i].strip()):
                    items[-1]['inline'] += inline(('' if _tight(plain(items[-1]['inline']), lines[i].strip()) else ' ') + lines[i].strip())
                    i += 1
                else:
                    break
            blocks.append({'kind': 'list', 'ordered': base, 'items': items})
        else:
            part = ''
            while i < n and lines[i].strip() and not START.match(lines[i].strip()) and not (part and ITEM.match(lines[i]) and not lines[i].strip()[0].isdigit()):
                t = lines[i].strip()
                hard = lines[i].endswith('  ') or t.endswith('\\')
                part += ('' if not part or part.endswith('\n') or _tight(part, t) else ' ') + (t.rstrip('\\') + '\n' if hard else t)
                i += 1
            if not part:  # a line that looked like the start of something and was not
                part = s
                i += 1
            blocks.append({'kind': 'para', 'inline': inline(part.rstrip('\n'))})
    return blocks


def _tight(a: str, b: str) -> bool:
    """Two lines of one Chinese paragraph join without a space."""
    return bool(a and b) and (ord(a[-1]) > 0x2E7F or ord(b[0]) > 0x2E7F)


def headings(blocks: list) -> list:
    """[(block number, level from 1, words)]: one # is the title and is left out; several are chapters."""
    tops = [i for i, b in enumerate(blocks) if b['kind'] == 'heading' and b['level'] == 1]
    lone = tops[0] if len(tops) == 1 else None
    return [(i, max(1, b['level'] - (1 if lone is not None else 0)), plain(b['inline'])) for i, b in enumerate(blocks) if b['kind'] == 'heading' and i != lone]


def _html_inline(pieces: list) -> str:
    out = ''
    for p in pieces:
        t = escape(p['text']).replace('\n', '<br>')
        for key, tag in (('code', 'code'), ('bold', 'strong'), ('italic', 'em'), ('strike', 's')):
            if p.get(key):
                t = f'<{tag}>{t}</{tag}>'
        out += f'<a href="{escape(p["link"])}">{t}</a>' if p.get('link') else t
    return out


def _html_list(items: list) -> str:
    out, open_ = '', []
    for it in items:
        tag = 'ol' if it['ordered'] else 'ul'
        while len(open_) > it['level'] + 1:
            out += f'</li></{open_.pop()}>'
        if len(open_) == it['level'] + 1:
            out += '</li>'
            if open_[-1] != tag:
                out += f'</{open_.pop()}>'
        while len(open_) < it['level'] + 1:
            start = f' start="{it["at"]}"' if tag == 'ol' and it['at'] > 1 else ''
            out += f'<{tag}{start}>'
            open_.append(tag)
        box = '' if it['task'] is None else '<span class="box">☑</span>' if it['task'] else '<span class="box">☐</span>'
        out += f'<li{" class=task" if box else ""}>{box}{_html_inline(it["inline"])}'
    while open_:
        out += f'</li></{open_.pop()}>'
    return out


def to_html(blocks: list, picture=lambda path: '../' + path, toc: str = '') -> str:
    ids = {i: (level, k) for k, (i, level, _t) in enumerate(headings(blocks))}
    out = []
    for i, b in enumerate(blocks):
        kind = b['kind']
        if kind == 'heading':
            if i in ids:
                level, k = ids[i]
                out.append(f'<h{min(level + 1, 6)} id="h{k}">{_html_inline(b["inline"])}</h{min(level + 1, 6)}>')
            else:
                out.append(f'<h1>{_html_inline(b["inline"])}</h1>')
        elif kind == 'para':
            out.append(f'<p>{_html_inline(b["inline"])}</p>')
        elif kind == 'quote':
            out.append(f'<blockquote>{_html_inline(b["inline"])}</blockquote>')
        elif kind == 'list':
            out.append(_html_list(b['items']))
        elif kind == 'code':
            out.append(f'<pre>{escape(b["text"])}</pre>')
        elif kind == 'table':
            cell = lambda tag, c, k: f'<{tag} class="{b["align"][k]}">{_html_inline(c)}</{tag}>'  # noqa: E731
            head = ''.join(cell('th', c, k) for k, c in enumerate(b['rows'][0]))
            body = ''.join('<tr>' + ''.join(cell('td', c, k) for k, c in enumerate(r)) + '</tr>' for r in b['rows'][1:])
            out.append(f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>')
        elif kind == 'rule':
            out.append('<hr>')
        elif kind == 'pagebreak':
            out.append('<div class="break"></div>')
        elif kind == 'toc':
            out.append(toc)
        elif kind == 'image':
            src = picture(b['path'])
            note = f'<figcaption>{escape(b["caption"])}</figcaption>' if b.get('caption') else ''
            out.append(f'<figure><img src="{escape(src)}" alt="{escape(b["alt"])}">{note}</figure>' if src else f'<figure class="missing">缺图片：{escape(b["path"])}</figure>')
    return '\n'.join(out)
