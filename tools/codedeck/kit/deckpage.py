"""deck.json into slides drawn as a web page: what `build` turns into files, and what the window shows while one types (no browser, nothing written
but the made-ready pictures in out/.pictures)."""
from __future__ import annotations

import base64
from html import escape
import json
import mimetypes
from pathlib import Path
import re

import deckcharts
import layout
import measure


class Stop(Exception):
    """An answer with ok:false."""


def english() -> bool:
    """Whether what is written for the person (a new deck, the speaker notes) is in English: LUMEN_LANG, else the window's preference."""
    try:
        import i18n
        return i18n.language() != 'zh'
    except ImportError:
        return False


# ---- pictures, made ready for every reader ------------------------------------------------------------------------------------

def ready_picture(folder: Path, name: str, most: int = 2400) -> tuple:
    """(a JPEG or PNG every program reads, its size): turned the way the camera was held, RGB, not larger than a slide can show. None when it is no picture."""
    import hashlib
    from PIL import Image, ImageOps

    src = Path(name) if Path(name).is_absolute() else folder / name
    if not name or not src.is_file():
        return None, f'缺图片：{name}'
    stat = src.stat()
    key = hashlib.sha1(f'{src.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{most}'.encode()).hexdigest()[:16]
    store = folder / 'out' / '.pictures'
    for old in store.glob(f'{key}.*'):
        with Image.open(old) as im:
            return (old, im.size), ''
    try:
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im)
            clear = im.mode in ('RGBA', 'LA', 'PA') or 'transparency' in im.info
            im = im.convert('RGBA' if clear else 'RGB')
            im.thumbnail((most, most), Image.LANCZOS)
            clear = clear and im.getchannel('A').getextrema()[0] < 255
            store.mkdir(parents=True, exist_ok=True)
            made = store / f'{key}.{"png" if clear or src.suffix.lower() == ".png" and im.width * im.height < 900_000 else "jpg"}'
            (im if clear else im.convert('RGB')).save(made, quality=90, optimize=made.suffix == '.png')
            return (made, im.size), ''
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        return None, f'这张图片打不开：{name}（{type(e).__name__}）'


def _data_uri(path: Path) -> str:
    kind = mimetypes.guess_type(path.name)[0] or 'image/png'
    return f'data:{kind};base64,{base64.b64encode(path.read_bytes()).decode("ascii")}'


# ---- the slides as a page -----------------------------------------------------------------------------------------------------

def _runs_html(p: dict, accent: str) -> str:
    out = ''
    for r in p.get('runs') or [{'text': str(p.get('text', ''))}]:
        style = (f'color:{r["color"]};' if r.get('color') else '') + ('font-weight:700;' if r.get('bold') else '')
        t = escape(r['text']).replace('\n', '<br>')
        out += f'<a href="{escape(r["link"])}" style="color:{accent}">{t}</a>' if r.get('link') else f'<span style="{style}">{t}</span>' if style else t
    return out


def _thing_html(t: dict, index: int, theme: dict, css: str, uri) -> str:
    box = f'left:{t["x"]:.1f}px;top:{t["y"]:.1f}px;width:{t["w"]:.1f}px;height:{t["h"]:.1f}px'
    kind = t['kind']
    if kind in ('rect', 'ellipse'):
        fill = t.get('fill') or 'none'
        if t.get('alpha'):
            fill = f'linear-gradient(rgba(0,0,0,{t["alpha"][0]}),rgba(0,0,0,{t["alpha"][1]}))'
        edge = f';border:{t.get("width", 1)}px solid {t["stroke"]}' if t.get('stroke') else ''
        return f'<div style="{box};background:{fill};border-radius:{"50%" if kind == "ellipse" else str(t.get("radius", 0)) + "px"}{edge}"></div>'
    if kind == 'line':
        w = t.get('width', 1)
        return f'<div style="left:{t["x"]:.1f}px;top:{t["y"] - (w / 2 if t["h"] < 1 else 0):.1f}px;width:{max(t["w"], w):.1f}px;height:{max(t["h"], w):.1f}px;background:{t["color"]}"></div>'
    if kind == 'path':
        return f'<svg style="{box}" viewBox="0 0 1000 1000" preserveAspectRatio="none"><path d="{t["d"]}" fill="{t["fill"]}"/></svg>'
    if kind == 'text':
        paras = ''
        for i, p in enumerate(t['paras']):
            size = p.get('size', 20)
            tag = 'h2' if t.get('role') == 'title' and i == 0 else 'p'
            style = f'font-size:{size}px;line-height:{p.get("lead", measure.LEAD)};color:{p.get("color", "#000")};text-align:{p.get("align", "left")};margin:0 0 {p.get("space", 0) if i < len(t["paras"]) - 1 else 0}px;font-weight:{700 if p.get("bold") else 400}'
            if p.get('bullet') or p.get('indent'):
                style += f';padding-left:{measure.indent(size)}px'
            mark = f'<span class="dot" style="color:{p.get("mark") or theme["accent"]}">•</span>' if p.get('bullet') else ''
            paras += f'<{tag} style="{style}">{mark}{_runs_html(p, theme["accent"])}</{tag}>'
        align = {'middle': 'center', 'bottom': 'flex-end'}.get(t.get('valign'), 'flex-start')
        return f'<div class="text" data-fit="{index}" style="{box};justify-content:{align}">{paras}</div>'
    if kind == 'image':
        if not t.get('file'):
            return f'<div class="missing" style="{box};background:{theme["soft"]};color:{theme["ink2"]};border-radius:{t.get("radius", 0)}px">{escape(t.get("path") or "图片")}</div>'
        fit = 'contain;object-position:left center' if t.get('fit') == 'logo' else 'cover'
        return f'<img style="{box};object-fit:{fit};border-radius:{"50%" if t.get("shape") == "circle" else str(t.get("radius", 0)) + "px"}" src="{uri(t["file"])}" alt="{escape(t.get("alt", ""))}">'
    if kind == 'chart':
        return f'<div class="chart" role="img" aria-label="{escape(t.get("alt", ""))}" style="{box}">{deckcharts.svg(t["chart"], theme, t["w"], t["h"], css)}</div>'
    if kind == 'table':
        cols = ''.join(f'<col style="width:{w:.1f}px">' for w in t['widths'])
        rows = ''
        for ri, row in enumerate(t['rows']):
            strong = ri == 0 or ri in t['total'] or ri in t['mark']
            edge = theme['ink'] if ri == 0 or ri + 1 in t['total'] else theme['line']
            style = f'height:{t["heights"][ri]:.1f}px;background:{theme["soft"] if ri in t["total"] or ri in t["mark"] else "none"}'
            rows += f'<tr style="{style}">' + ''.join(f'<{"th" if ri == 0 else "td"} style="text-align:{"right" if t["right"][c] else "left"};font-weight:{700 if strong else 400};color:{theme["ink2"] if ri == 0 else theme["ink"]};border-bottom:{1.5 if edge == theme["ink"] else 1}px solid {edge}">{escape(v)}</{"th" if ri == 0 else "td"}>' for c, v in enumerate(row)) + '</tr>'
        return f'<div class="text" data-fit="{index}" style="{box}"><table style="font-size:{t["size"]}px"><colgroup>{cols}</colgroup>{rows}</table></div>'
    return ''


SHOW_JS = """
(function(){var s=[].slice.call(document.querySelectorAll('.slide')),at=0,on=false,b=document.body;
function fit(){var k=Math.min(innerWidth/1280,innerHeight/720);b.style.setProperty('--k',k)}
function go(n){at=Math.max(0,Math.min(s.length-1,n));s.forEach(function(x,i){x.classList.toggle('now',i===at)});if(on)try{history.replaceState(null,'','#'+(at+1))}catch(e){}}
function start(){on=true;b.classList.add('show');fit();go(at);var r=document.documentElement.requestFullscreen;if(r)r.call(document.documentElement).catch(function(){})}
function stop(){if(!on)return;on=false;b.classList.remove('show');if(document.fullscreenElement)document.exitFullscreen();s[at].scrollIntoView()}
addEventListener('resize',fit);document.addEventListener('fullscreenchange',function(){if(!document.fullscreenElement)stop()});
document.querySelector('.play').onclick=start;
addEventListener('keydown',function(e){var k=e.key;if(!on){if(k==='f'||k==='F'||k==='F5'){e.preventDefault();start()}return}
if(['ArrowRight','ArrowDown','PageDown',' ','Enter'].indexOf(k)>=0){e.preventDefault();go(at+1)}else if(['ArrowLeft','ArrowUp','PageUp','Backspace'].indexOf(k)>=0){e.preventDefault();go(at-1)}else if(k==='Home')go(0);else if(k==='End')go(s.length-1);else if(k==='Escape')stop()});
addEventListener('click',function(e){if(on&&!e.target.closest('a')&&!e.target.closest('.play'))go(at+(e.clientX<innerWidth*.25?-1:1))});
var x0=null;addEventListener('touchstart',function(e){x0=e.touches[0].clientX});addEventListener('touchend',function(e){if(on&&x0!==null){var d=e.changedTouches[0].clientX-x0;if(Math.abs(d)>40)go(at+(d<0?1:-1))}x0=null})})()"""


SLIDE_CSS = """
.slide{position:relative;width:1280px;height:720px;overflow:hidden;line-height:1.32}.slide *{box-sizing:border-box}.slide>*{position:absolute}.text{display:flex;flex-direction:column}.text p,.text h2{position:relative;overflow-wrap:break-word;white-space:pre-wrap;flex:none}
.dot{position:absolute;left:0;font-family:Arial}.slide table{border-collapse:collapse;table-layout:fixed;width:100%;line-height:1.32}.slide td,.slide th{padding:0 14px;vertical-align:middle;overflow-wrap:break-word}.missing{display:flex;align-items:center;justify-content:center;font-size:16px}"""


def slide_css(font: str) -> str:
    return f'.slide{{font-family:{font},system-ui,sans-serif}}{SLIDE_CSS}'


def deck_html(made: dict, title: str) -> str:
    font = made['css']
    pages = ''.join(section(p, made['theme'], made['font']) for p in made['pages'])
    style = slide_css(font) + f"""
    @page{{size:1280px 720px;margin:0}}html,body{{margin:0;background:#e9eaee}}body{{font-family:{font},system-ui,sans-serif;padding:28px 0}}
    .slide{{margin:0 auto 24px;break-after:page;box-shadow:0 1px 3px rgba(0,0,0,.08),0 8px 24px rgba(0,0,0,.06)}}
    .play{{position:fixed;right:20px;top:16px;z-index:9;border:0;border-radius:9px;background:#111;color:#fff;font:600 14px/1 {font},sans-serif;padding:11px 16px;cursor:pointer}}
    .show{{padding:0;background:#000;overflow:hidden}}.show .play{{display:none}}.show .slide{{display:none;margin:0;box-shadow:none;position:fixed;left:50%;top:50%;transform:translate(-50%,-50%) scale(var(--k,1))}}.show .slide.now{{display:block}}
    @media print{{html,body{{background:none;padding:0}}.slide{{margin:0;box-shadow:none}}.play{{display:none}}}}
    """
    en = english()
    return (f'<!doctype html><html lang="{"en" if en else "zh-CN"}"><head><meta charset="utf-8"><meta name="viewport" content="width=1280"><title>{escape(title)}</title><style>{style}</style></head><body>'
            f'<button class="play" title="F">{"Present" if en else "放映"}</button>{pages}<script>{SHOW_JS}</script></body></html>')


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except json.JSONDecodeError as e:
        lines = e.doc.split('\n')
        near = lines[e.lineno - 1].strip()[:40] if e.lineno <= len(lines) else ''
        raise Stop(f'{path.name} 第 {e.lineno} 行写错了（{e.msg}）：{near}。常见的原因是少了或多了逗号、引号。') from e
    except UnicodeDecodeError as e:
        raise Stop(f'{path.name} 要存成 UTF-8 编码') from e
    if not isinstance(data, dict):
        raise Stop(f'{path.name} 最外层要是 {{ }}')
    return data


def _pages(data: dict, soft: bool = False) -> list:
    """[(which slide it came from, the slide)]: each checked, a long table carried on to the next page."""
    slides = data.get('slides')
    if not slides and soft:
        return []
    if not isinstance(slides, list) or not slides:
        raise Stop('deck.json 里还没有页面：slides 要是一串 {"kind": ..., "title": ...}')
    out = []
    for i, s in enumerate(slides, 1):
        if not isinstance(s, dict):
            raise Stop(f'第 {i} 页写错了：要是 {{"kind": ..., "title": ...}}')
        kind = s.get('kind', 'points')
        if kind not in layout.KINDS:
            raise Stop(f'第 {i} 页：没有 {kind} 这种页面。有：{", ".join(layout.KINDS)}')
        rows = [r for r in layout.many(s.get('rows')) if layout.many(r)]
        if kind == 'table' and len(rows) > 14 and s.get('split', True):
            body, each = rows[1:], 12
            count = -(-len(body) // each)
            each = -(-len(body) // count)
            for k in range(count):
                out.append((i - 1, {**s, 'title': f"{s.get('title', '')}{f'（{k + 1}/{count}）'}", 'rows': [rows[0]] + body[k * each:(k + 1) * each], 'notes': s.get('notes') if k == 0 else ''}))
        else:
            out.append((i - 1, s))
    return out


def look_of(data: dict) -> tuple:
    """(theme with the deck's own colour in it, font)."""
    theme = layout.THEMES.get(data.get('theme') or '清爽')
    if theme is None:
        raise Stop(f'没有 {data.get("theme")} 这个主题：有 {", ".join(layout.THEMES)}')
    accent = data.get('accent') or (data.get('colors') or {}).get('accent') if isinstance(data.get('colors') or {}, dict) else data.get('accent')
    if accent:
        accent = str(accent).lower()
        if not re.fullmatch(r'#[0-9a-f]{6}', accent):
            raise Stop(f'主色要写成 #2458e6 这样，现在是 {accent}')
        light = layout.on(theme['bg']) != '#ffffff'
        theme = {**theme, 'accent': accent, 'series': (accent, *theme['series'][1:]), 'muted': layout.mix(theme['bg'], accent, .3), 'dark': layout.mix(accent, '#0b0f18', .72) if light else theme['dark'], 'soft': layout.mix(theme['bg'], accent, .06)}
    font = data.get('font') or '微软雅黑'
    if font not in measure.FONTS:
        raise Stop(f'没有 {font} 这个字体可选：有 {", ".join(measure.FONTS)}')
    return theme, font


def compose(folder: Path, data: dict, soft: bool = False) -> dict:
    """Every page placed: {theme, font, pages: [{slide, from, bg, things, warnings}]}. soft: a page that is wrong says so on itself, the rest are drawn."""
    theme, font = look_of(data)
    pages, part, sections = [], '', 0
    ctx = {'font': font, 'deck': layout.words(data.get('title')), 'company': layout.words(data.get('company')), 'logo': layout.words(data.get('logo')), 'numbers': data.get('numbers', True) is not False,
           'footer': layout.words(data.get('footer', data.get('title'))).replace('\n', ' '), 'by': ' · '.join(x for x in (layout.words(data.get('author')), layout.words(data.get('date'))) if x)}
    for i, (origin, s) in enumerate(_pages(data, soft), 1):
        said = []
        try:
            kind = s.get('kind', 'points')
            if kind == 'section':
                sections += 1
                part = layout.words(s.get('title'))
            if kind == 'chart':
                s = {**s, 'chart': deckcharts.ready(s.get('chart'), theme)}
            bg, things, over = layout.place(s, theme, {**ctx, 'number': i, 'part': part, 'section': sections})
        except (deckcharts.Bad, Stop, ValueError, TypeError, AttributeError, KeyError) as e:
            why = f'图表：{e}' if isinstance(e, deckcharts.Bad) else str(e) if isinstance(e, Stop) else f'有一项写法不对（{type(e).__name__}: {str(e)[:80]}）'
            if not soft:
                raise Stop(f'第 {i} 页的{why}' if isinstance(e, deckcharts.Bad) else f'第 {i} 页{why}') from e
            page = layout.Page(theme, font)
            page.text(140, 280, 1000, 160, [page.p('这一页还画不出来', 30, bold=True, align='center', space=14), page.p(why, 20, theme['ink2'], align='center')], 'middle')
            bg, things, over = theme['bg'], page.things, []
        for t in things:
            if t['kind'] == 'image' and t.get('path'):
                got, bad = ready_picture(folder, t['path'])
                if got:
                    t['file'], t['pixels'] = got
                else:
                    said.append(bad)
        said += [f'字太多，缩小了还是放不下：{x}…' for x in over]
        pages.append({'slide': s, 'from': origin, 'bg': bg, 'things': things, 'warnings': said})
    return {'theme': theme, 'font': font, 'css': measure.FONTS[font][1], 'pages': pages}


def section(page: dict, theme: dict, font: str, uri=None) -> str:
    return f'<section class="slide" style="background:{page["bg"]}">{"".join(_thing_html(t, i, theme, font, uri or _data_uri) for i, t in enumerate(page["things"]))}</section>'


def preview(folder: Path, text: str) -> dict:
    """What the window draws while one types: each slide's html, pictures by their address on disk."""
    try:
        made = compose(folder, json.loads(text), soft=True)
    except (Stop, ValueError) as e:
        return {'error': str(e), 'slides': []}
    uri = lambda p: Path(p).resolve().as_uri()  # noqa: E731
    return {'css': slide_css(made['css']), 'slides': [{'from': p['from'], 'html': section(p, made['theme'], made['font'], uri), 'warnings': p['warnings']} for p in made['pages']]}
