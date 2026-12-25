"""Subtitle files (.srt / .vtt) on their own, beside the timeline: move or retime them, find what is wrong, fix it, or time a script.
Came from CodeTools' 字幕工具 (2026-12-20). Nothing here changes the file it reads: results are new files, an .srt and a .vtt.

    codecut srt shift FILE [--seconds -1.5] [--speed 1.0427] [-o OUT.srt]
    codecut srt check FILE
    codecut srt fix FILE [-o OUT.srt]
    codecut srt make SCRIPT.txt [--pace 4.5] [--start 0] [-o OUT.srt]     (or --text "one line\\nanother")

`codecut subtitles PROJECT FILE` then puts a file's lines on the timeline as titles.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

STAMP = re.compile(r'(\d+):(\d\d):(\d\d)[,.](\d{3})\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d{3})')
HAN = re.compile(r'[一-鿿]')


class SubError(Exception):
    pass


def read(path: Path) -> str:
    if not path.is_file():
        raise SubError(f'No such file: {path}')
    raw = path.read_bytes()
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return raw.decode('gb18030', 'replace')  # subtitles saved by older Chinese tools


def parse(text: str) -> list:
    """[[start, end, text], ...] in seconds, from .srt or .vtt."""
    out = []
    for block in re.split(r'\n\s*\n', text.replace('\r\n', '\n').replace('\ufeff', '').strip()):
        m = STAMP.search(block)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        out.append([g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000, block[m.end():].strip()])
    return out


def stamp(t: float, sep: str = ',') -> str:
    ms = round(max(0, t) * 1000)
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}'


def fresh(path: Path) -> Path:
    """The path, or the first free one beside it: an earlier result is never overwritten."""
    n, cand = 2, path
    while cand.exists() or cand.with_suffix('.vtt').exists():
        cand = path.with_name(f'{path.stem}-{n}{path.suffix}')
        n += 1
    return cand


def write(subs: list, srt: Path) -> list:
    srt = fresh(srt.with_suffix('.srt'))
    srt.parent.mkdir(parents=True, exist_ok=True)
    srt.write_text('\n'.join(f'{i}\n{stamp(s)} --> {stamp(e)}\n{t}\n' for i, (s, e, t) in enumerate(subs, 1)), encoding='utf-8')
    vtt = srt.with_suffix('.vtt')
    vtt.write_text('WEBVTT\n\n' + '\n'.join(f'{stamp(s, ".")} --> {stamp(e, ".")}\n{t}\n' for s, e, t in subs), encoding='utf-8')
    return [str(srt), str(vtt)]


def line_room(t: str) -> int:
    """How many characters fit on a subtitle line: about 16 Chinese ones, or 42 Latin ones (Netflix's guides)."""
    return 16 if HAN.search(t) else 42


def wrap(t: str) -> str:
    """One long line broken into two near the middle, at a space or a punctuation mark when there is one."""
    t = ' '.join(t.split()) if '\n' not in t else t
    if '\n' in t or len(t) <= line_room(t):
        return t
    mid = len(t) // 2
    spots = [i for i, ch in enumerate(t) if ch in ' ，、,；;：:'] or [mid]
    cut = min(spots, key=lambda i: abs(i - mid))
    return t[:cut + 1].rstrip() + '\n' + t[cut + 1:].lstrip(' ，、,')


def _cues(path: Path) -> list:
    subs = parse(read(path))
    if not subs:
        raise SubError(f'No subtitles in {path.name}.')
    return subs


def shift(path: Path, seconds: float = 0, speed: float = 1, output: Path | None = None) -> dict:
    """Every cue moved by some seconds, or stretched for a video at another speed (25 fps subtitles on 23.976 fps video: 1.0427)."""
    if not .25 <= speed <= 4:
        raise SubError('speed must be between 0.25 and 4.')
    moved = [[s / speed + seconds, e / speed + seconds, t] for s, e, t in _cues(path)]
    dropped = sum(1 for _, e, _ in moved if e <= 0)
    moved = [[max(0, s), e, t] for s, e, t in moved if e > 0]
    if not moved:
        raise SubError('Every subtitle would end before 0 s.')
    files = write(moved, output or path.with_name(f'{path.stem}_shifted.srt'))
    return {'ok': True, 'cues': len(moved), 'moved_by': seconds, 'speed': speed, 'dropped_before_zero': dropped, 'files': files}


def problems(subs: list) -> list:
    """Overlaps, flashes, cues too short or too fast to read, more than two lines, lines too long, empty ones: each with its number."""
    found = []
    for i, (s, e, t) in enumerate(subs, 1):
        nxt = subs[i][0] if i < len(subs) else None
        if e <= s:
            found.append({'cue': i, 'problem': 'ends before it starts'})
        if nxt is not None and nxt < e - .001:
            found.append({'cue': i, 'problem': 'overlaps the next', 'seconds': round(e - nxt, 3)})
        elif nxt is not None and 0 < nxt - e < .08:
            found.append({'cue': i, 'problem': 'flashes: under 80 ms before the next', 'seconds': round(nxt - e, 3)})
        chars = len(re.sub(r'\s', '', t))
        rate = chars / max(.01, e - s)
        if rate > (9 if HAN.search(t) else 20):
            found.append({'cue': i, 'problem': 'too fast to read', 'chars_per_second': round(rate, 1)})
        if e - s < .8:
            found.append({'cue': i, 'problem': 'shown under 0.8 s', 'seconds': round(e - s, 3)})
        lines = t.splitlines()
        if len(lines) > 2:
            found.append({'cue': i, 'problem': 'more than two lines', 'lines': len(lines)})
        if any(len(x) > line_room(x) for x in lines):
            found.append({'cue': i, 'problem': 'a line is too long', 'chars': max(len(x) for x in lines)})
        if not t.strip():
            found.append({'cue': i, 'problem': 'empty'})
    return found


def check(path: Path) -> dict:
    subs = _cues(path)
    found = problems(subs)
    return {'ok': True, 'cues': len(subs), 'minutes': round(subs[-1][1] / 60, 2), 'problems': found[:200], 'problem_count': len(found),
            'fixable': 'srt fix repairs overlaps, short cues, long lines and empty ones; reading speed needs shorter text' if found else ''}


def fix(path: Path, output: Path | None = None) -> dict:
    """What check finds that can be repaired without listening: overlaps cut back, too-short cues lengthened into free time, long single
    lines broken in two, empty cues dropped, numbers made 1, 2, 3 ... Reading speed is left alone."""
    every = _cues(path)
    subs = sorted(([s, e, t] for s, e, t in every if t.strip()), key=lambda x: x[0])
    if not subs:
        raise SubError(f'Every subtitle in {path.name} is empty.')
    fixed = Counter()
    if len(every) > len(subs):
        fixed['empty_removed'] = len(every) - len(subs)
    for i, cur in enumerate(subs):
        nxt = subs[i + 1][0] if i + 1 < len(subs) else None
        if nxt is not None and cur[1] > nxt - .04:
            cur[1] = max(cur[0] + .3, nxt - .04)
            fixed['overlaps_cut'] += 1
        if cur[1] - cur[0] < .8:
            room = (nxt - .04) if nxt is not None else cur[0] + .8
            end = min(cur[0] + .8, room)
            if end > cur[1]:
                cur[1] = end
                fixed['short_lengthened'] += 1
        if len(cur[2].splitlines()) == 1:
            wrapped = wrap(cur[2])
            if wrapped != cur[2]:
                cur[2] = wrapped
                fixed['long_lines_split'] += 1
    files = write(subs, output or path.with_name(f'{path.stem}_fixed.srt'))
    return {'ok': True, 'cues': len(subs), 'fixed': dict(fixed), 'left': len(problems(subs)), 'files': files}


def make(text: str, pace: float = 4.5, start: float = 0, output: Path | None = None) -> dict:
    """A script, one subtitle a line, timed by how long it takes to say (pace: characters a second, Chinese about 4 to 5)."""
    if not 1 <= pace <= 15:
        raise SubError('pace must be between 1 and 15 characters a second.')
    lines = [x.strip() for x in str(text or '').splitlines() if x.strip()]
    if not lines:
        raise SubError('The script is empty: one subtitle a line.')
    t, subs = max(0.0, start), []
    for line in lines:
        length = max(1.0, len(re.sub(r'\s', '', line)) / pace)
        subs.append([t, t + length, wrap(line)])
        t += length + .15
    files = write(subs, output or Path('subtitles.srt'))
    return {'ok': True, 'cues': len(subs), 'seconds': round(t, 2), 'files': files,
            'note': f'timed at {pace:g} characters a second; for timing that matches real speech, read it with CodeFilm voice (sentences) instead'}


def command(args) -> dict:
    """codecut srt <what> ...: the parser's arguments to one of the functions above."""
    out = Path(args.output).resolve() if getattr(args, 'output', None) else None
    try:
        if args.what == 'make':
            text = args.text if args.text is not None else read(Path(args.file).resolve()) if args.file else ''
            return make(text, args.pace, args.start, out)
        if not args.file:
            raise SubError(f'srt {args.what} needs a subtitle file.')
        path = Path(args.file).resolve()
        if args.what == 'shift':
            return shift(path, args.seconds, args.speed, out)
        if args.what == 'check':
            return check(path)
        return fix(path, out)
    except SubError as e:
        return {'ok': False, 'error': str(e)}
