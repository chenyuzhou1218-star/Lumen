"""How much room words take, so that sizes are chosen before anything is drawn and a slide fits in PowerPoint as it does in the browser.

The real font is asked when it is on this computer (Pillow reads it); without it a Chinese character is one em and a Latin one about half.
"""
from __future__ import annotations

from functools import lru_cache
import re
import sys
from pathlib import Path

LEAD = 1.32          # a line of 微软雅黑 is 1.32 em high: PowerPoint's 100 % and the page's line-height
FONTS = {            # name in deck.json -> (the font's own name, a css stack, files: regular and bold)
    '微软雅黑': ('Microsoft YaHei', "'Microsoft YaHei','PingFang SC','Noto Sans CJK SC','Noto Sans SC'", ('msyh.ttc', 'msyhbd.ttc')),
    '思源黑体': ('Noto Sans SC', "'Noto Sans SC','Source Han Sans SC','Noto Sans CJK SC','Microsoft YaHei'", ('NotoSansSC-VF.ttf',)),
    '思源宋体': ('Noto Serif SC', "'Noto Serif SC','Source Han Serif SC','Noto Serif CJK SC',SimSun", ('NotoSerifSC-VF.ttf',)),
    '等线': ('DengXian', "DengXian,'Microsoft YaHei','Noto Sans CJK SC'", ('Deng.ttf', 'Dengb.ttf')),
    '宋体': ('SimSun', "SimSun,'Noto Serif SC','Noto Serif CJK SC'", ('simsun.ttc',)),
    '楷体': ('KaiTi', "KaiTi,STKaiti,'Noto Serif SC','Noto Serif CJK SC'", ('simkai.ttf', 'STKAITI.TTF')),
    'Arial': ('Arial', "Arial,'Microsoft YaHei','Noto Sans CJK SC'", ('arial.ttf', 'arialbd.ttf')),
}
LINUX = ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc', '/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc')
NO_START = set('，。、；：？！）》」』】〉”’%,.;:?!)]}…—～·')
NO_END = set('（《「『【〈“‘([{')
TOKEN = re.compile(r'[A-Za-z0-9À-ɏ_\-./@#&$€¥£+%\'’:,]+|\s+|.', re.S)


@lru_cache(maxsize=16)
def _face(font: str, bold: bool):
    try:
        from PIL import ImageFont
    except ImportError:
        return None
    files = FONTS.get(font, FONTS['微软雅黑'])[2]
    names = [files[1], files[0]] if bold and len(files) > 1 else [files[0]]
    if sys.platform == 'win32':
        places = [Path('C:/Windows/Fonts') / n for n in names]
    elif sys.platform == 'darwin':  # Office brings Windows' fonts along; without it Arial, whose letters are as wide as 微软雅黑's
        places = [Path(f'/Applications/Microsoft {app}.app/Contents/Resources/DFonts') / n for app in ('PowerPoint', 'Word') for n in names]
        places.insert(0 if font == 'Arial' else len(places), Path('/System/Library/Fonts/Supplemental') / ('Arial Bold.ttf' if bold else 'Arial.ttf'))
    else:
        places = [Path(p) for p in LINUX]
    for path in places:
        if path.is_file():
            try:
                face = ImageFont.truetype(str(path), 200, index=2 if 'NotoSansCJK' in path.name else 0)
                if bold and 'VF' in path.name:
                    face.set_variation_by_axes([700])
                return face
            except (OSError, ValueError):
                continue
    return None


@lru_cache(maxsize=20000)
def _char(font: str, bold: bool, ch: str) -> float:
    face = _face(font, bold)
    wide = ord(ch) > 0x2E7F or ch in '“”‘’…—'
    if face is not None and not (wide and face.getname()[0] == 'Arial'):  # Arial has no Chinese letters: another font's stand there, one em wide
        try:
            return face.getlength(ch) / 200
        except (OSError, ValueError, UnicodeError):
            pass
    return 1.0 if wide else .56


def width(text: str, size: float, font: str = '微软雅黑', bold: bool = False) -> float:
    return sum(_char(font, bold, c) for c in text) * size


def lines(text: str, size: float, room: float, font: str = '微软雅黑', bold: bool = False) -> int:
    """Lines the text takes in a box this wide: Chinese breaks anywhere but before a closing mark, a Latin word stays whole."""
    count, at = 0, 0.0
    for part in str(text).split('\n'):
        count += 1
        at = 0.0
        for tok in TOKEN.findall(part):
            w = width(tok, size, font, bold)
            if at + w > room and at > 0 and not tok.isspace() and tok not in NO_START:
                count += 1
                at = 0.0
            while w > room > 0:       # one word longer than the line is cut
                count += 1
                w -= room
            at += w
    return max(1, count)


def tidy(text: str, size: float, room: float, font: str = '微软雅黑', bold: bool = True) -> str:
    """A title of two lines breaks where a person would break it: at a space, after a mark, or between Chinese and Latin, with two lines of about the same length."""
    if '\n' in text or lines(text, size, room, font, bold) != 2:
        return text
    best, at = None, None
    for i in range(1, len(text)):
        a, b = text[i - 1], text[i]
        if b in NO_START or a in NO_END:
            continue
        cost = 0 if a in '，。；：！？,;:!?、—' else .04 if a == ' ' and text[i - 2:i - 1].isascii() != b.isascii() else .08 if a == ' ' else .1 if a in '的和与及或' else .12 if (a.isascii() and a.isalnum()) != (b.isascii() and b.isalnum()) and b != ' ' else None
        if cost is None:
            continue
        one, two = width(text[:i].rstrip(), size, font, bold), width(text[i:].lstrip(), size, font, bold)
        if max(one, two) > room * .985:
            continue
        cost += abs(one - two) / (one + two)
        if best is None or cost < best:
            best, at = cost, i
    return text if at is None or best > .55 else text[:at].rstrip() + '\n' + text[at:].lstrip()


def height(paras: list, room: float, font: str = '微软雅黑') -> float:
    """The height of paragraphs set in a column this wide."""
    total = 0.0
    shown = [p for p in paras if plain(p)]
    for i, p in enumerate(shown):
        size = p.get('size', 20)
        inner = room - (indent(size) if p.get('bullet') or p.get('indent') else 0)
        total += lines(plain(p), size, inner * .985, font, bool(p.get('bold'))) * size * p.get('lead', LEAD)
        if i < len(shown) - 1:
            total += p.get('space', 0)
    return total


def indent(size: float) -> float:
    return round(size * 1.05)


def plain(p: dict) -> str:
    return ''.join(r['text'] for r in p['runs']) if p.get('runs') else str(p.get('text', ''))


def fit(paras: list, w: float, h: float, font: str = '微软雅黑', floor: float = .74) -> tuple:
    """The same paragraphs, smaller if they must be: (paragraphs, does it fit)."""
    k = 1.0
    while True:
        now = [{**p, 'size': round(p.get('size', 20) * k, 1), 'space': round(p.get('space', 0) * k, 1)} for p in paras]
        if height(now, w, font) <= h + 1:
            return now, True
        if k <= floor:
            return now, False
        k = round(k - .04, 2)
