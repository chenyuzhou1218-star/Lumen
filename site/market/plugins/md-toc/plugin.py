"""Markdown 目录：读一个 .md 文件的标题，做出带目录的新文件。原文件不动，新文件写在结果文件夹里。"""
from __future__ import annotations

import re
from pathlib import Path

from kit import Action, Field, Plugin, Stop, done, path_of

HEADING = re.compile(r'^(#{1,6})\s+(.+?)\s*#*\s*$')
FENCE = re.compile(r'^\s*(```|~~~)')


def _anchor(text: str, seen: dict) -> str:
    """GitHub 的规则：小写、去掉标点、空格变 -，重复的加 -1、-2。"""
    slug = re.sub(r'[^\w\- ]', '', text.strip().lower()).replace(' ', '-')
    n = seen.get(slug, 0)
    seen[slug] = n + 1
    return slug if n == 0 else f'{slug}-{n}'


def toc(a: dict, out: Path) -> dict:
    src = path_of(a, 'file')
    if src.suffix.lower() not in ('.md', '.markdown'):
        raise Stop('要选一个 .md 文件')
    deepest = int(a.get('depth') or 3)
    try:
        lines = src.read_text(encoding='utf-8').splitlines()
    except UnicodeDecodeError as e:
        raise Stop('这个文件不是 UTF-8 文本') from e
    seen, items, rows, fenced = {}, [], [['级别', '标题']], False
    for line in lines:
        if FENCE.match(line):
            fenced = not fenced   # 代码块里的 # 不是标题
            continue
        m = None if fenced else HEADING.match(line)
        if m and len(m.group(1)) <= deepest:
            level, title = len(m.group(1)), m.group(2)
            items.append(f'{"  " * (level - 1)}- [{title}](#{_anchor(title, seen)})')
            rows.append([level, title])
    if not items:
        raise Stop(f'{src.name} 里没有 {deepest} 级以内的标题')
    target = out / f'{src.stem}_目录{src.suffix}'   # never the source's own name: out may be the folder the source is in
    n = 2
    while target.exists():   # the source itself, or an earlier result: neither is written over
        target = out / f'{src.stem}_目录_{n}{src.suffix}'
        n += 1
    target.write_text('## 目录\n\n' + '\n'.join(items) + '\n\n' + '\n'.join(lines) + '\n', encoding='utf-8')
    return done(f'{len(items)} 个标题，目录写在 {target.name} 的开头', f'原文件 {src.name} 没有改动', files=[target], table=rows)


def _sample(out: Path) -> dict:
    (out / '原稿').mkdir(exist_ok=True)
    p = out / '样例.md'
    p.write_text('# 开始\n\n## 安装\n\n```\n# 这不是标题\n```\n\n## 使用\n\n### 第一步\n\n# 常见问题\n', encoding='utf-8')
    return {'file': str(p)}


PLUGIN = Plugin('md-toc', 'Markdown 目录', '写作', '给 Markdown 文件做一份带目录的新文件，原文件不动', [
    Action('toc', '生成目录', [
        Field('file', 'Markdown 文件', 'file'),
        Field('depth', '到几级标题', 'choice', '3', choices=('1', '2', '3', '4', '5', '6')),
    ], toc, sample={'_setup': _sample}),
])
