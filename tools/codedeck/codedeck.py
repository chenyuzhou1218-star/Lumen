"""CodeDeck's command line: slides and documents written as data, made into PowerPoint, Word, PDF and web pages.

    codedeck init <folder> [--doc]         slides (deck.json) or a document (doc.md)
    codedeck schema                        the guide
    codedeck build <folder>                out/deck.pptx or out/doc.docx, out/*.pdf, a web page, and a picture of every page

Everything is written directly: no Office, no extra libraries. Edge or Chrome makes the PDF and the pictures, and measures whether text fits.
Every command prints one JSON object as its last line.
"""
from __future__ import annotations

import right_python

right_python.use('PySide6', 'PIL')

import argparse
from html import escape
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'kit'))

import deckcharts  # noqa: E402
from deckpage import Stop, _data_uri, compose, deck_html, english, read_json, ready_picture  # noqa: E402
import docx  # noqa: E402
import layout  # noqa: E402
import markdown  # noqa: E402
import measure  # noqa: E402
import pdfshots  # noqa: E402
import pptx  # noqa: E402

DECK = {'title': '演示标题', 'theme': '清爽', 'slides': [
    {'kind': 'title', 'title': '演示标题', 'subtitle': '一句话说明这次要讲什么'},
    {'kind': 'points', 'title': '这一页的结论写在标题里', 'points': ['第一点', '第二点', {'text': '第三点', 'note': '需要时再加一行说明'}]},
    {'kind': 'end', 'title': '谢谢', 'subtitle': ''},
]}
DOC = '# 文档标题\n\n开头一段话，说明这份文档是做什么的。\n\n## 第一部分\n\n- 要点一\n- 要点二\n\n## 第二部分\n\n| 项目 | 说明 |\n|---|---|\n| 甲 | 第一项 |\n| 乙 | 第二项 |\n'
DECK_EN = {'title': 'Presentation title', 'theme': '清爽', 'slides': [  # the theme names are what deck.json is written with, in any language
    {'kind': 'title', 'title': 'Presentation title', 'subtitle': 'One sentence on what this talk is about'},
    {'kind': 'points', 'title': "Put this page's conclusion in its title", 'points': ['First point', 'Second point', {'text': 'Third point', 'note': 'Add a line of explanation when needed'}]},
    {'kind': 'end', 'title': 'Thank you', 'subtitle': ''},
]}
DOC_EN = '# Document title\n\nA first paragraph saying what this document is for.\n\n## First part\n\n- Point one\n- Point two\n\n## Second part\n\n| Item | Note |\n|---|---|\n| A | First |\n| B | Second |\n'


DOC_CSS = """
@page{size:A4;margin:22mm 20mm 20mm;@top-left{content:"%(head)s";font:8.5pt %(font)s;color:%(ink2)s;border-bottom:.6pt solid %(line)s;padding-bottom:5pt;margin-bottom:7mm;width:100%%;vertical-align:bottom}@bottom-center{content:counter(page) " / " counter(pages);font:8.5pt %(font)s;color:%(ink2)s}}
@page cover{@top-left{content:none;border:0}@bottom-center{content:none}}
*{box-sizing:border-box}body{margin:0;font:10.5pt/1.72 %(font)s;color:%(ink)s}main{max-width:760px;margin:0 auto;padding:48px 24px 80px}
h1{font-size:26pt;line-height:1.28;margin:0 0 14pt}h2{font-size:17pt;line-height:1.35;margin:24pt 0 7pt}h3{font-size:13.5pt;margin:17pt 0 5pt}h4{font-size:11.5pt;margin:13pt 0 4pt}h5,h6{font-size:10.5pt;color:%(ink2)s;margin:11pt 0 3pt}h1,h2,h3,h4,h5,h6{break-after:avoid}
p{margin:0 0 7pt;orphans:2;widows:2}.sub{font-size:14pt;color:%(ink2)s;margin:0 0 14pt}a{color:%(accent)s}ul,ol{margin:0 0 7pt;padding-left:1.7em}li{margin:0 0 3pt}li>ul,li>ol{margin:3pt 0 0}.task{list-style:none;margin-left:-1.35em}.box{margin-right:.45em}
table{border-collapse:collapse;width:100%%;margin:10pt 0 14pt;font-size:10pt;line-height:1.5;border-top:1pt solid %(ink)s;border-bottom:1pt solid %(ink)s}thead{display:table-header-group}tr{break-inside:avoid}th,td{border-bottom:.6pt solid %(line)s;padding:5pt 8pt;text-align:left;vertical-align:middle}
th{background:%(soft)s;font-weight:700}th.right,td.right{text-align:right}th.center,td.center{text-align:center}blockquote{margin:8pt 0 10pt;padding:1pt 0 1pt 12pt;border-left:2.4pt solid %(muted)s;color:%(ink2)s}
pre{background:#f5f6f8;padding:8pt 10pt;border-radius:3pt;font:9.5pt/1.5 Consolas,Menlo,'Noto Sans Mono CJK SC',monospace;white-space:pre-wrap;overflow-wrap:anywhere}code{font-family:Consolas,monospace;font-size:.95em;background:#f1f2f4;padding:0 .25em;border-radius:2pt}hr{border:0;border-top:.6pt solid %(line)s;margin:14pt 0}
figure{margin:10pt 0 12pt;text-align:center;break-inside:avoid}img{max-width:100%%;max-height:200mm}figcaption{font-size:9pt;color:%(ink2)s;margin-top:4pt}.missing{background:%(soft)s;color:%(ink2)s;padding:18pt}.break{break-after:page}
.cover{page:cover;min-height:240mm;display:flex;flex-direction:column;justify-content:space-between;break-after:page;padding-top:52mm}.cover h1{font-size:32pt}.cover .note{color:%(ink2)s;font-size:12pt;line-height:1.9}
.toc{break-after:page}.toc h2{margin-top:0}.toc a{display:flex;gap:6pt;color:inherit;text-decoration:none;padding:2.5pt 0}.toc a:before{content:"";order:1;flex:1;border-bottom:1.2pt dotted %(muted)s;transform:translateY(-5pt)}.toc a b{order:2;font-weight:400}.toc .l1{font-weight:700}.toc .l2{padding-left:1.6em}.toc .l3{padding-left:3.2em}
@media print{main{max-width:none;padding:0}}
"""


def say(obj: dict) -> None:
    try:  # in Lumen's language when LUMEN_LANG is not 中文 (i18n.py + en.json)
        import i18n
        obj = i18n.localize(obj)
    except ImportError:
        pass
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def cmd_init(a) -> dict:
    folder = Path(a.folder).resolve()
    if (folder / 'deck.json').exists() or (folder / 'doc.md').exists():
        raise Stop(f'{folder} 已经是项目了')
    folder.mkdir(parents=True, exist_ok=True)
    if a.doc:
        (folder / 'doc.md').write_text(DOC_EN if english() else DOC, encoding='utf-8')
        return {'ok': True, 'project': str(folder), 'script': 'doc.md'}
    (folder / 'deck.json').write_text(json.dumps(DECK_EN if english() else DECK, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'ok': True, 'project': str(folder), 'script': 'deck.json'}


def cmd_schema(_a) -> dict:
    return {'ok': True, 'guide': (ROOT / 'AI_GUIDE.md').read_text(encoding='utf-8'), 'themes': list(layout.THEMES), 'fonts': list(measure.FONTS), 'slide_kinds': list(layout.KINDS), 'chart_types': list(deckcharts.TYPES)}


FIT_JS = """() => [...document.querySelectorAll('.slide')].flatMap((slide, n) =>
  [...slide.querySelectorAll('[data-fit]')].map((b) => { const box = b.getBoundingClientRect(), kids = [...b.children].map((k) => k.getBoundingClientRect());
    return {slide: n + 1, over: Math.round(Math.max(...kids.map((k) => k.bottom)) - Math.min(...kids.map((k) => k.top)) - box.height), text: b.textContent.slice(0, 24)}; }).filter((x) => x.over > 5))"""


def _cached(html_path: Path, folder: Path, name: str, slides: list | None, width: int, height: int) -> dict | None:
    """The last run's PDF and pictures, when the page is exactly the same: starting the browser is most of the time a build takes."""
    import hashlib

    out = folder / 'out'
    mark = out / f'.{name}.shots'
    key = hashlib.sha1(f'{width}x{height}'.encode() + html_path.read_bytes()).hexdigest()
    try:
        if mark.read_text(encoding='utf-8').split('\n')[0] != key:
            return None
        info = json.loads(mark.read_text(encoding='utf-8').split('\n', 1)[1])
    except (OSError, ValueError, IndexError):
        return None
    files = [out / f'{name}.pdf', *[folder / p for p in info.get('pictures', [])]]
    if not all(p.is_file() for p in files):
        return None
    return {'pictures': info.get('pictures', []), 'warnings': info.get('warnings', [])}


def _browser_work(html_path: Path, folder: Path, name: str, slides: list | None, width: int, height: int) -> dict:
    """PDF, pictures, chart pictures for PowerPoint, and whether the text fits. Whatever goes wrong with the browser, the deck itself is still made."""
    try:
        same = _cached(html_path, folder, name, slides, width, height)
        if same is not None:
            return same
        res = _browser_run(html_path, folder, name, slides, width, height)
        if res.get('pictures') and not res.get('failed'):
            import hashlib

            key = hashlib.sha1(f'{width}x{height}'.encode() + html_path.read_bytes()).hexdigest()
            (folder / 'out' / f'.{name}.shots').write_text(key + '\n' + json.dumps({'pictures': res['pictures'], 'warnings': res.get('warnings', [])}, ensure_ascii=False), encoding='utf-8')
        return res
    except Exception as e:  # noqa: BLE001 (whatever goes wrong with it, the deck is made)
        return {'pictures': [], 'warnings': [f'PDF 和图片没有做成：{type(e).__name__}: {str(e)[:200]}'], 'failed': True}


def _browser_run(html_path: Path, folder: Path, name: str, slides: list | None, width: int, height: int) -> dict:
    from pageshot import Page

    out = folder / 'out'
    answer: dict = {'pictures': [], 'warnings': []}
    with Page(width, height, scale=1.5) as page:
        page.goto(html_path)
        if slides is None:
            page.pdf(out / f'{name}.pdf', css=True)
            return answer
        page.pdf(out / f'{name}.pdf', width='1280px', height='720px')
        for over in page.evaluate(FIT_JS):
            answer['warnings'].append(f'第 {over["slide"]} 页放不下，多了 {over["over"]} 像素：{over["text"]}')
        page.style('.play{display:none}.slide{box-shadow:none!important}')
        say({'event': 'progress', 'at': f'{len(slides)} 页的图片'})
        names = [f'page_{i + 1:02d}.png' for i in range(int(page.evaluate('document.querySelectorAll(".slide").length')))]
        page.elements('.slide', [out / n for n in names])
        answer['pictures'] = [f'out/{n}' for n in names]
    return answer


def word_count(text: str) -> int:
    return len(re.findall(r'[一-鿿]|[A-Za-z0-9]+', text))


def _notes_deck(slides: list) -> list:
    """What a second reader would say about the slides, in words."""
    out = []
    for i, s in enumerate(slides, 1):
        words = word_count(json.dumps({k: v for k, v in s.items() if k not in ('notes', 'kind', 'image')}, ensure_ascii=False))
        if s.get('kind', 'points') in ('points', 'two', 'cards', 'image') and words > 170:
            out.append(f'第 {i} 页有 {words} 个字词，太满了：一页讲一件事。')
        points = layout.many(s.get('points'))
        if len(points) > 6:
            out.append(f'第 {i} 页有 {len(points)} 条，最多 6 条。')
        if s.get('kind', 'points') not in ('title', 'end', 'big', 'quote', 'hero', 'agenda') and not layout.words(s.get('title')):
            out.append(f'第 {i} 页没有标题。')
    if len(slides) > 2 and not any(s.get('kind') == 'title' for s in slides):
        out.append('没有标题页。')
    return out


def build_deck(folder: Path, out: Path) -> dict:
    data = read_json(folder / 'deck.json')
    made = compose(folder, data)
    pages, title = made['pages'], layout.words(data.get('title')).replace('\n', ' ')
    html_path = out / 'deck.html'
    html_path.write_text(deck_html(made, title), encoding='utf-8')
    book = pptx.Book(made['theme'], made['font'], title, layout.words(data.get('company')), layout.words(data.get('author')), english())
    for i, p in enumerate(pages, 1):
        book.add(i, p['slide'].get('kind', 'points'), p['bg'], p['things'], layout.words(p['slide'].get('notes')))
    try:
        book.save(out / 'deck.pptx', len(pages))
    except PermissionError as e:
        raise Stop('deck.pptx 正开着：先在 PowerPoint 或 WPS 里关掉它，再生成一次') from e
    slides = [p['slide'] for p in pages]
    res = _browser_work(html_path, folder, 'deck', slides, 1280, 720)
    said = [f"## {'Slide ' + str(i) if english() else '第 ' + str(i) + ' 页'} {s.get('title', '')}\n\n{s['notes']}\n" for i, s in enumerate(slides, 1) if s.get('notes')]
    if said:
        (out / ('speaker-notes.md' if english() else '讲稿.md')).write_text('\n'.join(said), encoding='utf-8')
    files = ['out/deck.pptx', 'out/deck.html'] + (['out/deck.pdf'] if (out / 'deck.pdf').is_file() and not res.get('failed') else [])
    return {'ok': True, 'output': 'out/deck.pptx', 'files': files, 'pages': len(pages), 'pictures': res.get('pictures', []), 'warnings': _notes_deck(slides) + [f'第 {i} 页{w}' for i, p in enumerate(pages, 1) for w in p['warnings']] + res.get('warnings', [])}


def heading_pages(pdf: Path) -> dict:
    """{heading number: page} read from the PDF's bookmarks, for the table of contents. Empty when no reader for PDF is here."""
    libs = ROOT.parent / 'codepdf' / 'libs'
    if libs.is_dir() and str(libs) not in sys.path:
        sys.path.append(str(libs))
    try:
        from pypdf import PdfReader
        reader, out = PdfReader(str(pdf)), []

        def walk(items):
            for x in items:
                walk(x) if isinstance(x, list) else out.append(reader.get_destination_page_number(x) + 1)
        walk(reader.outline)
        return dict(enumerate(out))
    except Exception:  # noqa: BLE001 (the contents then have links and no page numbers)
        return {}


def build_doc(folder: Path, out: Path) -> dict:
    try:
        text = (folder / 'doc.md').read_text(encoding='utf-8-sig')
    except UnicodeDecodeError as e:
        raise Stop('doc.md 要存成 UTF-8 编码') from e
    info, rest = markdown.front(text)
    blocks = markdown.parse(rest)
    if not blocks:
        raise Stop('doc.md 还是空的')
    theme = layout.THEMES.get(info.get('theme') or '清爽')
    font = info.get('font') or '微软雅黑'
    if theme is None or font not in measure.FONTS:
        raise Stop(f'doc.md 开头的 theme 可以是 {", ".join(layout.THEMES)}；font 可以是 {", ".join(measure.FONTS)}')
    if layout.on(theme['bg']) == '#ffffff':         # a dark theme is for a screen; paper is white
        theme = {**theme, 'bg': '#ffffff', 'ink': '#1a1d24', 'ink2': '#5b6577', 'soft': '#f3f5f8', 'line': '#dfe4ec', 'muted': '#c3cad6'}
    tops = [b for b in blocks if b['kind'] == 'heading']
    title = info.get('title') or (markdown.plain(tops[0]['inline']) if tops else folder.name)
    warnings, pictures = [], {}
    for b in blocks:
        if b['kind'] == 'image' and b['path'] not in pictures:
            got, bad = ready_picture(folder, b['path'], 2000)
            pictures[b['path']] = got
            if bad:
                warnings.append(bad)
    heads = markdown.headings(blocks)
    wants = markdown.yes(info.get('toc', ''))
    cover = markdown.yes(info.get('cover', ''))
    css = DOC_CSS % {**theme, 'font': measure.FONTS[font][1] + ',system-ui,sans-serif', 'head': (info.get('header') or ' · '.join(x for x in (info.get('company'), title) if x)).replace('\\', '').replace('"', '\\"')}

    def page(numbers: dict) -> str:
        rows = ''.join(f'<a class="l{lv}" href="#h{k}">{escape(t)}<b>{numbers.get(k, "")}</b></a>' for k, (_i, lv, t) in enumerate(heads) if lv <= 3)
        toc = f'<nav class="toc"><h2>{"Contents" if english() else "目录"}</h2>{rows}</nav>' if rows else ''
        shown = blocks[1:] if cover and blocks[0]['kind'] == 'heading' and blocks[0]['level'] == 1 and len([1 for b in blocks if b['kind'] == 'heading' and b['level'] == 1]) == 1 else blocks
        note = ''.join(f'<div>{escape(info[k])}</div>' for k in ('company', 'author', 'version', 'date') if info.get(k))
        sub = f'<p class="sub">{escape(info["subtitle"])}</p>' if info.get('subtitle') else ''
        front = f'<section class="cover"><div><h1>{escape(title)}</h1>{sub}</div><div class="note">{note}</div></section>' if cover else ''
        body = markdown.to_html(shown, lambda p: _data_uri(pictures[p][0]) if pictures.get(p) else '', toc)
        if sub and not cover:
            body = body.replace('</h1>', '</h1>' + sub, 1)
        return f'<!doctype html><html lang="{"en" if english() else "zh-CN"}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{escape(title)}</title><style>{css}</style></head><body><main>{front}{toc if wants else ""}{body}</main></body></html>'

    html_path = out / 'doc.html'
    html_path.write_text(page({}), encoding='utf-8')
    res = _browser_work(html_path, folder, 'doc', None, 860, 1000)
    made = (out / 'doc.pdf').is_file() and not res.get('failed')
    numbers = heading_pages(out / 'doc.pdf') if made else {}
    if cover and numbers and len(numbers) > len(heads):         # the cover's title and the contents' own heading are bookmarks too
        numbers = {k: v for k, v in enumerate(list(numbers.values())[len(numbers) - len(heads):])}
    elif len(numbers) > len(heads):
        numbers = {k: v for k, v in enumerate(list(numbers.values())[len(numbers) - len(heads):])}
    if made and numbers and (wants or any(b['kind'] == 'toc' for b in blocks)):
        html_path.write_text(page(numbers), encoding='utf-8')
        again = _browser_work(html_path, folder, 'doc', None, 860, 1000)
        res = again if not again.get('failed') else res
    shots = []
    if made:
        paths, count = pdfshots.shots(out / 'doc.pdf', out, 'page_', 1240, 40)
        shots = [f'out/{p.name}' for p in paths]
        res['pages'] = count
    try:
        docx.write_docx(out / 'doc.docx', blocks, title, theme, font, info, {k: v for k, v in pictures.items() if v}, numbers, english())
    except PermissionError as e:
        raise Stop('doc.docx 正开着：先在 Word 或 WPS 里关掉它，再生成一次') from e
    return {'ok': True, 'output': 'out/doc.docx', 'files': ['out/doc.docx', 'out/doc.html'] + (['out/doc.pdf'] if made else []), 'words': word_count(rest), 'pages': res.get('pages', 0), 'pictures': shots, 'warnings': warnings + res.get('warnings', [])}


def cmd_build(a) -> dict:
    folder = Path(a.folder).resolve()
    out = folder / 'out'
    deck, doc = (folder / 'deck.json').is_file(), (folder / 'doc.md').is_file()
    if not deck and not doc:
        raise Stop(f'{folder} 里没有 deck.json 或 doc.md：先运行 init')
    out.mkdir(parents=True, exist_ok=True)
    for old in (*out.glob('page_*.png'), *out.glob('chart_*.png')):
        old.unlink()
    return build_deck(folder, out) if deck else build_doc(folder, out)


def cmd_outline(a) -> dict:
    """A plain outline into slides: # the title, ## one slide each, - its points, a line of its own a sentence to say aloud."""
    folder = Path(a.folder).resolve()
    source = Path(a.file)
    if not source.is_file():
        raise Stop(f'没有 {source}')
    slides, title = [], ''
    for line in source.read_text(encoding='utf-8-sig').splitlines():
        s = line.strip()
        if s.startswith('## '):
            slides.append({'kind': 'points', 'title': s[3:].strip(), 'points': []})
        elif s.startswith('# '):
            title = s[2:].strip()
            slides.insert(0, {'kind': 'title', 'title': title, 'subtitle': ''})
        elif s[:2] in ('- ', '* ') and slides:
            slides[-1].setdefault('points', []).append(s[2:].strip())
        elif s and slides:
            slides[-1]['notes'] = (slides[-1].get('notes', '') + ' ' + s).strip()
    if not slides:
        raise Stop('里面没有 # 标题 或 ## 页面')
    if len(slides) > 3:
        slides.insert(1, {'kind': 'agenda', 'title': 'Today' if english() else '今天讲什么', 'items': [x['title'] for x in slides[1:7]]})
    slides.append({'kind': 'end', 'title': 'Thank you' if english() else '谢谢', 'subtitle': ''})
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'deck.json').write_text(json.dumps({'title': title or source.stem, 'theme': a.theme, 'slides': slides}, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'ok': True, 'project': str(folder), 'pages': len(slides)}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog='codedeck')
    sub = p.add_subparsers(dest='cmd', required=True)
    q = sub.add_parser('outline')
    q.add_argument('folder')
    q.add_argument('file')
    q.add_argument('--theme', default='清爽')
    q.set_defaults(fn=cmd_outline)
    sub.add_parser('schema').set_defaults(fn=cmd_schema)
    q = sub.add_parser('init')
    q.add_argument('folder')
    q.add_argument('--doc', action='store_true')
    q.set_defaults(fn=cmd_init)
    q = sub.add_parser('build')
    q.add_argument('folder')
    q.set_defaults(fn=cmd_build)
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
