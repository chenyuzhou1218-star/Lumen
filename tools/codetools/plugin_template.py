"""A plugin of your own, for CodeTools and Lumen. Copy this file into your plugin folder (Lumen: 插件 → 自制插件 → 打开插件文件夹,
or <Lumen's data>/plugins), give it a name of its own (not starting with _), change it, and it appears under 我的插件.

USER_PLUGINS.md (beside codetools.py) explains every part. In short: one PLUGIN, one or more Actions, each with its Fields, the
function that does the work, and a sample it is tried on. The sample is real: `codetools try <this file>` runs it, and Lumen
installs nothing that has not run on its sample.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from kit import Action, Field, Plugin, done, human, path_of


def count(a: dict, out: Path) -> dict:
    """a: what was filled in, by the keys of the Fields. out: a folder for anything this action makes."""
    folder = path_of(a, 'folder')                       # says 要填 / 没有这个 in words when it is empty or missing
    deep = bool(a.get('deep'))
    files = [p for p in (folder.rglob('*') if deep else folder.iterdir()) if p.is_file()]
    kinds = Counter(p.suffix.lower() or '(无)' for p in files)
    sizes = Counter()
    for p in files:
        sizes[p.suffix.lower() or '(无)'] += p.stat().st_size
    rows = [['类型', '个数', '大小']] + [[k, n, human(sizes[k])] for k, n in kinds.most_common()]
    report = out / '文件类型.csv'
    report.write_text('\n'.join(','.join(str(c) for c in r) for r in rows), encoding='utf-8-sig')
    return done(f'{len(files)} 个文件，{len(kinds)} 种类型', files=[report], table=rows)


def _sample(out: Path) -> dict:
    """The sample makes its own files, inside its own folder: trying a plugin never touches your files."""
    folder = out / '样例'
    folder.mkdir(exist_ok=True)
    for name in ('a.txt', 'b.txt', 'c.jpg', 'd.png', 'e'):
        (folder / name).write_text('样例', encoding='utf-8')
    return {'folder': str(folder)}


PLUGIN = Plugin('count-kinds', '文件类型统计', '我的插件', '数一数文件夹里每种文件有几个、占多大', [
    Action('count', '统计', [
        Field('folder', '文件夹', 'folder'),
        Field('deep', '包括子文件夹', 'check', True),
    ], count, sample={'_setup': _sample}),
])
