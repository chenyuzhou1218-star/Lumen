"""CodeGame's command line: 3D games written as one JavaScript file, built into one web page that runs anywhere.

    codegame init <folder> [--kind 收集|守塔|跳台|跑酷]     a new game that can already be played
    codegame schema             the guide and the engine's calls
    codegame check <folder>     is game.js written correctly
    codegame build <folder>     out/index.html, with the engine and every asset inside it: double-click to play, on a computer or a phone
    codegame play <folder> [--phone]     a machine player: starts the game, presses keys (or steers with a thumb), takes pictures, reports what happened
    codegame pack <folder>      out/<title>.zip for a game site, and a cover picture

A project is a folder: project.json, game.js, assets/ (GLB models from Code3D, WAV sounds from CodeSound, pictures).
Every command prints one JSON object as its last line.
"""
from __future__ import annotations

import right_python

right_python.use('PySide6', 'PIL')

import argparse
import base64
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import wave
import zipfile

ROOT = Path(__file__).resolve().parent
KIT = ROOT / 'kit'
SETTINGS = {'name': '', 'script': 'game.js', 'title': '', 'about': '', 'lang': 'zh', 'author': ''}
# the games to begin with: (the example, its title, what it says on the opening page)
KINDS = {'收集': ('crystal_valley', '水晶谷', '天黑之前找齐所有水晶，躲开石卫士。'),
         '守塔': ('tower_guard', '守塔', '敌人一波一波来拆塔，把他们打退。'),
         '跳台': ('sky_steps', '云上石阶', '踩着石台往上跳，跳到旗子那里。'),
         '跑酷': ('night_run', '夜路', '一直往前跑，左右换道，跳过路障。')}
NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
DEFAULT_PLAY = [{'keys': [], 'seconds': 1, 'look': 'start'}, {'keys': ['KeyW'], 'seconds': 2}, {'keys': ['KeyD'], 'seconds': 1}, {'keys': ['Space'], 'seconds': .4},
                {'keys': ['KeyW', 'KeyA'], 'seconds': 2, 'look': 'moved'}]
PHONE_PLAY = [{'seconds': 1, 'look': 'phone_start'}, {'thumb': [0, 1], 'seconds': 2}, {'thumb': [.8, .4], 'keys': ['Space'], 'seconds': 1}, {'thumb': [-.5, .8], 'seconds': 1.5, 'look': 'phone'}]
MOST_ASSETS_MB = 60


class Stop(Exception):
    """An answer with ok:false."""


def say(obj: dict) -> None:
    try:  # in Lumen's language when LUMEN_LANG is not 中文 (i18n.py + en.json)
        import i18n
        obj = i18n.localize(obj)
    except ImportError:
        pass
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def folder_of(text: str) -> Path:
    folder = Path(text).resolve()
    if not (folder / 'project.json').is_file():
        raise Stop(f'{folder} 不是 CodeGame 项目：先运行 init')
    return folder


def load(folder: Path) -> dict:
    try:
        return {**SETTINGS, **json.loads((folder / 'project.json').read_text(encoding='utf-8-sig'))}
    except (OSError, ValueError) as e:
        raise Stop(f'读不了 project.json：{e}') from e


def _language() -> str:
    try:
        import i18n
        return i18n.language()
    except ImportError:
        return 'zh'


def _in_words_of(source: str, lang: str) -> str:
    """A game to begin with, in the language of the person: the words in it (const TEXT_…) and what its numbers are called."""
    if lang == 'zh':
        return source
    try:
        import i18n
        table = i18n.table(ROOT)
    except ImportError:
        return source
    out = []
    for line in source.split('\n'):
        m = re.match(r"^(const \w+ = )('[^']*'|[^;]+)(;\s*// )([^\[]*?)(\s*\[.*\])?$", line)
        if m:
            value = m[2]
            words = value[1:-1].strip()
            if m[1].startswith('const TEXT_') and words in table:
                value = value.replace(words, table[words].replace("'", '’'), 1)
            line = m[1] + value + m[3] + table.get(m[4], m[4]).replace('文字：', '') + (m[5] or '')
        out.append(line)
    return '\n'.join(out)


def cmd_init(a) -> dict:
    folder = Path(a.folder).resolve()
    if (folder / 'project.json').exists():
        raise Stop(f'{folder} 已经是项目了')
    kind = getattr(a, 'kind', '') or '收集'
    if kind not in KINDS:
        raise Stop(f'没有 {kind} 这种开头。有：{"、".join(KINDS)}')
    example, title, about = KINDS[kind]
    lang = _language()
    if lang != 'zh':
        import i18n
        table = i18n.table(ROOT)
        title, about = table.get(title, title), table.get(about, about)
    (folder / 'assets').mkdir(parents=True, exist_ok=True)
    (folder / 'project.json').write_text(json.dumps({**SETTINGS, 'name': folder.name, 'title': title, 'about': about, 'lang': lang, 'id': secrets.token_hex(4)}, ensure_ascii=False, indent=2), encoding='utf-8')
    if not (folder / 'game.js').exists():
        source = ROOT / 'examples' / example
        (folder / 'game.js').write_text(_in_words_of((source / 'game.js').read_text(encoding='utf-8'), lang), encoding='utf-8')
        for f in (source / 'assets').glob('*') if (source / 'assets').is_dir() else []:
            shutil.copyfile(f, folder / 'assets' / f.name)
    return {'ok': True, 'project': str(folder), 'script': 'game.js', 'title': title}


def cmd_schema(_a) -> dict:
    return {'ok': True, 'guide': (ROOT / 'AI_GUIDE.md').read_text(encoding='utf-8')}


def cmd_check(a) -> dict:
    folder = folder_of(a.folder)
    path = folder / load(folder)['script']
    if not path.is_file():
        raise Stop(f'没有 {path.name}')
    node = shutil.which('node')
    if node is None:
        return {'ok': True, 'lines': len(path.read_text(encoding='utf-8').splitlines()), 'warnings': ['没有 Node，只看了文件在不在；语法错误要到 play 才知道']}
    wrapped = folder / 'out' / '.check.mjs'  # await is allowed at the top of a game, as it runs inside an async function
    wrapped.parent.mkdir(exist_ok=True)
    wrapped.write_text('(async function () {\n' + path.read_text(encoding='utf-8-sig') + '\n}());\n', encoding='utf-8')
    res = subprocess.run([node, '--check', str(wrapped)], capture_output=True, creationflags=NO_WINDOW)
    wrapped.unlink(missing_ok=True)
    if res.returncode:
        text = res.stderr.decode('utf-8', 'replace')
        m = re.search(r':(\d+)\r?\n', text)
        line = int(m.group(1)) - 1 if m else None
        return {'ok': False, 'error': next((x for x in text.splitlines() if 'Error' in x), text[:300]), **({'line': line} if line else {})}
    calls = sorted(set(re.findall(r'\bG\.(\w+)', path.read_text(encoding='utf-8'))))
    known = _engine_names()
    unknown = [c for c in calls if c not in known]
    if unknown:
        return {'ok': False, 'error': f'G 里没有这些：{", ".join(unknown)}'}
    return {'ok': True, 'lines': len(path.read_text(encoding='utf-8').splitlines())}


def _engine_names() -> set:
    text = (KIT / 'engine.js').read_text(encoding='utf-8')
    body = text[text.index('const G = {'):text.index("let seed = 12345")]
    return set(re.findall(r'^    (?:async |get )?(\w+)(?::|\(|,)', body, re.M))


def _ffmpeg() -> str | None:
    found = sorted((ROOT.parent / 'codecut' / 'tools').glob('ffmpeg*.exe' if os.name == 'nt' else 'ffmpeg'))
    return str(found[0]) if found else shutil.which('ffmpeg')


def _asset(f: Path, small: Path) -> tuple[bytes, str, float]:
    """(what goes into the page, what kind it is, how long it plays). A long WAV goes in as MP3: a game's music is a tenth of the size, and every browser plays it."""
    data = f.read_bytes()
    kind = 'model/gltf-binary' if f.suffix.lower() == '.glb' else mimetypes.guess_type(f.name)[0] or 'application/octet-stream'
    if f.suffix.lower() != '.wav':
        return data, kind, 0.0
    try:
        with wave.open(str(f)) as w:
            seconds = w.getnframes() / w.getframerate()
    except (OSError, wave.Error, EOFError):
        return data, 'audio/wav', 0.0
    ffmpeg = _ffmpeg() if len(data) > 200_000 else None
    if ffmpeg:
        kept = small / f'{f.stem}-{f.stat().st_size}-{int(f.stat().st_mtime)}.mp3'
        if not kept.is_file():
            small.mkdir(parents=True, exist_ok=True)
            subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-i', str(f), '-codec:a', 'libmp3lame', '-b:a', '128k', str(kept)], capture_output=True, creationflags=NO_WINDOW)
        if kept.is_file() and kept.stat().st_size:
            return kept.read_bytes(), 'audio/mpeg', seconds
    return data, 'audio/wav', seconds


def _html(text: str) -> str:
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _head(settings: dict, title: str, assets: dict) -> str:
    """What a page is known by outside the game: a link sent to a friend, the tab, a phone's home screen."""
    icon = next((assets[n] for n in ('icon.png', 'icon.jpg', 'icon.svg') if n in assets), None)
    if icon is None:
        letter = _html(title.strip()[:1].upper() or 'G')
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="15" fill="#111113"/>'
               f'<text x="32" y="33" font-family="sans-serif" font-size="34" font-weight="700" fill="#fff" text-anchor="middle" dominant-baseline="central">{letter}</text></svg>')
        icon = 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode('utf-8')).decode('ascii')
    about, author = _html(str(settings.get('about') or '')), _html(str(settings.get('author') or ''))
    lines = [f'<link rel="icon" href="{icon}">', '<meta name="theme-color" content="#101014">', '<meta name="mobile-web-app-capable" content="yes">', '<meta name="apple-mobile-web-app-capable" content="yes">',
             f'<meta property="og:title" content="{_html(title)}">', '<meta property="og:type" content="website">']
    if about:
        lines += [f'<meta name="description" content="{about}">', f'<meta property="og:description" content="{about}">']
    if author:
        lines.append(f'<meta name="author" content="{author}">')
    return '\n'.join(lines)


def page_of(folder: Path, source: str | None = None) -> tuple[str, list]:
    """(the finished page, the names of what is in it). source: the code when it is not the file's (the window shows a game before it is saved)."""
    settings = load(folder)
    path = folder / settings['script']
    if source is None and not path.is_file():
        raise Stop(f'没有 {path.name}')
    assets, lengths = {}, {}
    total = 0
    for f in sorted((folder / 'assets').rglob('*')) if (folder / 'assets').is_dir() else []:
        if f.is_file():
            data, kind, seconds = _asset(f, folder / 'out' / 'small')
            total += len(data)
            if total > MOST_ASSETS_MB * 1024 * 1024:
                raise Stop(f'素材超过 {MOST_ASSETS_MB} MB，网页会太大')
            name = f.relative_to(folder / 'assets').as_posix()
            assets[name] = f'data:{kind};base64,{base64.b64encode(data).decode("ascii")}'
            if seconds:
                lengths[name] = round(seconds, 4)
    template = (KIT / 'page.html').read_text(encoding='utf-8')
    title = str(settings.get('title') or settings.get('name') or folder.name)
    lang = str(settings.get('lang') or 'zh')
    info = {'title': title, 'about': str(settings.get('about') or ''), 'lang': lang, 'id': str(settings.get('id') or folder.name)}
    safe = lambda v: json.dumps(v, ensure_ascii=False).replace('</', '<\\/').replace('<!--', '<\\!--')  # noqa: E731 (nothing in it can end the script it stands in)
    # every anchor is filled in one pass: a title or a game that happens to contain {{engine}} must not be filled in again
    parts = {'title': _html(title), 'lang': {'zh': 'zh-CN'}.get(lang, lang), 'head': _head(settings, title, assets), 'info': safe(info), 'lengths': safe(lengths), 'assets': safe(assets),
             'engine': (KIT / 'engine.js').read_text(encoding='utf-8'), 'game': path.read_text(encoding='utf-8-sig') if source is None else source}
    missing = [k for k in parts if '{{' + k + '}}' not in template]
    if missing:
        raise Stop('page.html 里找不到 ' + '、'.join('{{' + k + '}}' for k in missing))
    before = template[:template.index('{{game}}')]
    skipped = before.count('\n') + sum(parts[k].count('\n') for k in re.findall(r'\{\{(\w+)\}\}', before))  # the page's lines above the game's first
    parts['info'] = safe({**info, 'skipped': skipped})
    return re.sub(r'\{\{(' + '|'.join(parts) + r')\}\}', lambda m: parts[m.group(1)], template), sorted(assets)


def cmd_build(a) -> dict:
    folder = folder_of(a.folder)
    page, assets = page_of(folder)
    out = folder / 'out'
    out.mkdir(exist_ok=True)
    target = out / 'index.html'
    target.write_text(page, encoding='utf-8')
    size = target.stat().st_size / 1048576
    return {'ok': True, 'output': 'out/index.html', 'size_mb': round(size, 2), 'assets': assets,
            **({'warnings': [f'网页有 {size:.0f} MB，手机用流量打开会很慢：模型和图片小一点。']} if size > 15 else {})}


def _play(folder: Path, steps: list, phone: bool = False, cover: bool = False) -> dict:
    """The machine player is a program of its own (player.py): a game that hangs is stopped with it."""
    seconds = sum(max(.05, float(s.get('seconds', 1))) for s in steps)
    with tempfile.TemporaryDirectory(prefix='codegame-') as tmp:
        job = Path(tmp) / 'job.json'
        job.write_text(json.dumps({'page': str(folder / 'out' / 'index.html'), 'out': str(folder / 'out'), 'steps': steps, 'phone': phone, 'cover': cover}, ensure_ascii=False), encoding='utf-8')
        try:
            done = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'player.py'), str(job)], capture_output=True, timeout=seconds * 2 + 90, creationflags=NO_WINDOW,
                                  env={k: v for k, v in os.environ.items() if k not in ('QT_QPA_PLATFORM', 'QTWEBENGINE_CHROMIUM_FLAGS')})
        except subprocess.TimeoutExpired as e:
            raise Stop('游戏卡住了：机器玩家等不到它。看看有没有停不下来的循环。') from e
    for line in reversed(done.stdout.decode('utf-8', 'replace').splitlines()):
        if line.startswith('{'):
            return json.loads(line)
    raise Stop('机器玩家没有结果：' + done.stderr.decode('utf-8', 'replace')[-400:])


def cmd_play(a) -> dict:
    """Plays the built game by the steps [{'keys': ['KeyW'], 'seconds': 2, 'look': 'name'}]. Pictures are out/play_<name>.png."""
    folder = folder_of(a.folder)
    built = cmd_build(a)
    if a.steps:
        try:
            steps = json.loads(a.steps) if a.steps.lstrip().startswith('[') else json.loads(Path(a.steps).read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            raise Stop(f'读不了 steps：{e}') from e
    else:
        steps = PHONE_PLAY if a.phone else DEFAULT_PLAY
    if not isinstance(steps, list) or not steps or not all(isinstance(s, dict) for s in steps):
        raise Stop('steps 要是一个列表，每一步是 {"keys": ["KeyW"], "seconds": 2, "look": "名字"}')
    said = _play(folder, steps, a.phone)
    errors, log, pictures = said['errors'], said['played'], said['pictures']
    return {'ok': not errors, 'built': built['output'], 'played': log, 'pictures': pictures, 'warnings': _notes(log, folder / pictures[-1]) if pictures else ['游戏没有开始：读不到它的状态。'],
            **({'error': '；'.join(errors)[:900]} if errors else {})}


def cmd_pack(a) -> dict:
    """What a game site asks for: a ZIP with index.html at its root, and a cover picture beside it."""
    folder = folder_of(a.folder)
    built = cmd_build(a)
    settings = load(folder)
    title = re.sub(r'[\\/:*?"<>|\s]+', ' ', str(settings.get('title') or folder.name)).strip() or 'game'
    out = folder / 'out'
    target = out / f'{title}.zip'
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(out / 'index.html', 'index.html')
    said = _play(folder, [{'seconds': 1.2, 'look': 'cover'}], cover=True)
    if said['errors']:
        return {'ok': False, 'error': '；'.join(said['errors'])[:900]}
    cover = ''
    if said['pictures']:
        cover = 'out/cover.png'
        os.replace(folder / said['pictures'][-1], folder / cover)
    return {'ok': True, 'output': f'out/{target.name}', 'cover': cover, 'pictures': [cover] if cover else [], 'size_mb': round(target.stat().st_size / 1048576, 2), 'page_mb': built['size_mb']}


def _notes(log: list, picture: Path) -> list:
    """Measured faults."""
    out = []
    if not log:
        return ['游戏没有开始：读不到它的状态。']
    bad = [r for r in log if r.get('player') and any(v != v for v in r['player']['pos'])]
    if bad:
        out.append('玩家的位置变成了 NaN：运动计算里除了零。')
    players = [r['player'] for r in log if r.get('player')]
    if players:
        if players[-1]['moved'] < .5:
            out.append('按了方向键，玩家几乎没动。')
        if players[-1]['pos'][1] < -30:
            out.append('玩家掉到世界下面去了。')
    else:
        out.append('没有 G.walker：机器玩家看不到玩家的位置。')
    fps = [r['fps'] for r in log if r.get('fps')]
    if fps and min(fps) < 12:
        out.append(f'最低 {min(fps)} 帧（这里没有用显卡，实际电脑会快很多）：东西太多就减少 cells 或物体数量。')
    try:
        from PIL import Image

        small = Image.open(picture).convert('L').resize((32, 18))
        data = list(small.tobytes())
        mean = sum(data) / len(data)
        spread = max(data) - min(data)
        if mean < 12:
            out.append('画面几乎全黑。')
        elif spread < 8:
            out.append('画面几乎是一个颜色：相机可能没对着东西。')
    except (ImportError, OSError):
        pass
    return out


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog='codegame')
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('schema').set_defaults(fn=cmd_schema)
    for name, fn in (('init', cmd_init), ('check', cmd_check), ('build', cmd_build), ('pack', cmd_pack)):
        q = sub.add_parser(name)
        q.add_argument('folder')
        if name == 'init':
            q.add_argument('--kind', default='收集', help='、'.join(KINDS))
        q.set_defaults(fn=fn)
    q = sub.add_parser('play')
    q.add_argument('folder')
    q.add_argument('--steps', help='a JSON file of steps, or the list itself')
    q.add_argument('--phone', action='store_true', help='an upright phone, steered with a thumb')
    q.set_defaults(fn=cmd_play)
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    args = parser().parse_args(argv)
    try:
        answer = args.fn(args)
    except Stop as e:
        answer = {'ok': False, 'error': str(e)}
    except Exception as e:  # noqa: BLE001 (whatever else goes wrong still answers in JSON, so the window can say it)
        answer = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
    say(answer)
    return 0 if answer.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
