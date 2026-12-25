"""From a page to something that can stand on the internet: every page of the site, pictures as files, what search engines and shared links look for,
and a list of what is still missing, in words."""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
from pathlib import Path
import re
import shutil
import zipfile

import codepage as core

DATA = re.compile(r'data:image/(png|jpeg|jpg|webp|gif);base64,([A-Za-z0-9+/=]+)')


def pages_of(folder: Path) -> dict:
    """{'index': the first page, 'about': pages/about.json, ...}"""
    pages = {'index': core.load(folder)}
    for f in sorted((folder / 'pages').glob('*.json')) if (folder / 'pages').is_dir() else []:
        name = re.sub(r'[^\w-]', '', f.stem, flags=re.A)
        if not name or name == 'index':
            raise core.Stop(f'pages/{f.name}：文件名只能用英文字母、数字和横线，它就是网址里的名字')
        try:
            data = json.loads(f.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError) as e:
            raise core.Stop(f'读不了 {f}：{e}') from e
        if not isinstance(data.get('blocks'), list):
            raise core.Stop(f'pages/{f.name} 里要有 blocks 列表')
        base = pages['index']  # what a page does not say it has from the first one: colours, language, number
        pages[name] = {**core.blank(f.stem), **{k: base[k] for k in ('lang', 'icp', 'icon') if base.get(k)}, **data, 'theme': {**base['theme'], **(data.get('theme') or {})}}
        if base.get('url') and not data.get('url'):
            pages[name]['url'] = base['url'].rstrip('/') + f'/{name}.html'
    return pages


def _picture_fields(node: dict):
    """(where a picture's address stands, its key): fields for pictures, and the first part of a line in lists with pictures."""
    item = core.BY_ID[node['type']]
    for f in item.get('fields', []):
        value = (node.get('values') or {}).get(f['key'], f.get('value', ''))
        if f.get('type') == 'image' or (f.get('type') == 'lines' and str(f.get('value', '')).startswith('@')):
            yield f, value


def _smaller(path: Path) -> tuple:
    """A picture's bytes and kind, no wider than a screen shows and no heavier than it needs to be."""
    data, kind = path.read_bytes(), mimetypes.guess_type(path.name)[0] or 'image/png'
    if kind not in ('image/jpeg', 'image/png', 'image/webp', 'image/bmp') or len(data) < 300_000:
        return data, kind
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage, QImageReader

    reader = QImageReader(str(path))
    reader.setAutoTransform(True)  # a phone's photo says which way up it is
    image = reader.read()
    if image.isNull():
        return data, kind
    if max(image.width(), image.height()) > 1920:
        image = image.scaled(1920, 1920, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    see = image.hasAlphaChannel() and any(image.pixelColor(x * (image.width() - 1) // 24, y * (image.height() - 1) // 24).alpha() < 250 for x in range(25) for y in range(25))
    room = QBuffer()
    room.open(QIODevice.OpenModeFlag.WriteOnly)
    (image if see else image.convertToFormat(QImage.Format.Format_RGB32)).save(room, 'PNG' if see else 'JPEG', -1 if see else 84)
    smaller = bytes(room.data())
    return (smaller, 'image/png' if see else 'image/jpeg') if smaller and len(smaller) < len(data) else (data, kind)


def with_pictures(page: dict, folder: Path) -> dict:
    """The page with every picture that is a file in the project put inside it, so that one file is the whole page."""
    page = json.loads(json.dumps(page))
    done: dict = {}

    def inside(value: str) -> str:
        value = value.strip()
        if not value or value.startswith(('@', 'data:', 'http:', 'https:', '//', '#')):
            return value
        path = (folder / value).resolve()
        if folder.resolve() not in path.parents or not path.is_file():
            raise core.Stop(f'没有这张图片：{value}（放进项目文件夹里）')
        if path not in done:
            data, kind = _smaller(path)
            done[path] = f'data:{kind};base64,' + base64.b64encode(data).decode('ascii')
        return done[path]

    for node in core.walk(page['blocks']):
        for f, value in list(_picture_fields(node)):
            if f['key'] not in (node.get('values') or {}):
                continue
            node['values'][f['key']] = inside(str(value)) if f['type'] == 'image' else '\n'.join('|'.join([inside(line.split('|')[0]), *line.split('|')[1:]]) for line in str(value).split('\n'))
    for key in ('share', 'icon'):
        if page.get(key):
            page[key] = inside(str(page[key]))
    return page


# --- before going live --------------------------------------------------------------------------------------------------

def _samples() -> dict:
    """(component, field) -> words that came with it or with a template."""
    known: dict = {}
    for item in core.BY_ID.values():
        for f in item.get('fields', []):
            known.setdefault((item['id'], f['key']), set()).add(str(f.get('value', '')).strip())
    for start in core.LIB['starts']:
        for b in start['blocks']:
            for k, v in b['values'].items():
                known.setdefault((b['type'], k), set()).add(str(v).strip())
    return known


def _contrast(a: str, b: str) -> float:
    def light(hexed: str) -> float:
        m = re.fullmatch(r'#?([0-9a-fA-F]{6})', str(hexed or '').strip())
        if not m:
            return 1.0
        c = [int(m[1][i:i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in c]
        return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]

    x, y = sorted((light(a), light(b)), reverse=True)
    return (x + .05) / (y + .05)


def launch_notes(page: dict) -> list:
    """[{text, id}]: what a visitor would stumble over. id is the block it is about, or ''."""
    out: list = []
    if not str(page.get('title') or '').strip() or page.get('title') == '我的网页':
        out.append({'text': '网页标题还没写：浏览器标签和搜索结果里显示的就是它。', 'id': ''})
    if not str(page.get('description') or '').strip():
        out.append({'text': '网页简介还没写：搜索结果和分享出去的链接里，这段话会是空的。', 'id': ''})
    known = _samples()
    old, drawn, forms, links, contacts = [], [], [], [], []
    for n in core.walk(page['blocks']):
        item = core.BY_ID[n['type']]
        name, values = item['name'], {**{f['key']: f.get('value', '') for f in item.get('fields', [])}, **(n.get('values') or {})}
        same = [f for f in item.get('fields', []) if f['type'] in ('text', 'area', 'lines') and not re.fullmatch(r'links|l\d|copy', f['key']) and len(re.findall(r'[一-鿿]', str(values[f['key']]))) > 5 and str(values[f['key']]).strip() in known[(n['type'], f['key'])]]
        if same:
            first = re.split(r'[\n|]', str(values[same[0]['key']]))
            old.append((name, next((w for w in first if len(re.findall(r'[一-鿿]', w)) > 1), first[0])[:16], n.get('id', '')))
        if any('@' + k[1:] in str(values.get(f['key'], '')) for f in item.get('fields', []) for k in core.LIB['placeholders']):
            drawn.append((name, n.get('id', '')))
        html = core.node_html({**n, 'children': []}) if not item.get('slides') else ''
        for form in re.findall(r"<form[^>]*action='([^']*)'", html):
            if form.strip() in ('', '#'):
                forms.append((name, n.get('id', '')))
            elif 'example.com' in form:
                contacts.append((name, n.get('id', '')))
        dead = [re.sub(r'<[^>]+>', '', t).strip() for t in re.findall(r"<a[^>]*href=['\"]#?['\"][^>]*>(.*?)</a>", html, re.S)]
        dead = [t for t in dead if t and t != str(values.get('brand') or '').strip()]  # a name at the top that leads to the top is as it should be
        if dead:
            links.append((name, '、'.join(dead)[:24], n.get('id', '')))
        if re.search(r'@example\.com|010-1234|某某', html) and (name, n.get('id', '')) not in contacts:
            contacts.append((name, n.get('id', '')))
    for name, words, i in old[:8]:
        out.append({'text': f'“{name}”里还有示例文字：{words}…', 'id': i})
    if len(old) > 8:
        out.append({'text': f'还有 {len(old) - 8} 个组件留着示例文字。', 'id': old[8][2]})
    for name, i in forms:
        out.append({'text': f'“{name}”没有提交地址，按了按钮什么也不会发生：填 mailto:你的邮箱、表单服务的地址，或者点“写后端”。', 'id': i})
    for name, words, i in links[:6]:
        out.append({'text': f'“{name}”里有链接没有去处：{words}', 'id': i})
    for name, i in contacts[:4]:
        out.append({'text': f'“{name}”里的电话、地址或邮箱还是示例。', 'id': i})
    if drawn:
        out.append({'text': f'还有 {len(drawn)} 个组件用着示意图，换成自己的照片更可信。', 'id': drawn[0][1]})
    t = page['theme']
    if _contrast(t['ink'], t['bg']) < 4.5 or _contrast(t['ink'], t['soft']) < 4.5:
        out.append({'text': '文字和背景的颜色太接近，很多人会看不清。', 'id': ''})
    return out


# --- a folder for a web server --------------------------------------------------------------------------------------------

def site(folder: Path, pages: dict) -> dict:
    """out/site and out/site.zip: every page, its pictures as files with names that change when they do, robots.txt, sitemap.xml, a page for wrong addresses, and a picture for shared links."""
    home = folder / 'out' / 'site'
    if home.is_dir():
        shutil.rmtree(home)
    (home / 'images').mkdir(parents=True)
    first = pages['index']
    url = str(first.get('url') or '').strip().rstrip('/')

    def taken_out(html: str) -> str:
        def file_of(m) -> str:
            data = base64.b64decode(m[2])
            name = hashlib.sha1(data).hexdigest()[:12] + '.' + {'jpeg': 'jpg'}.get(m[1], m[1])
            (home / 'images' / name).write_bytes(data)
            return f'images/{name}'
        return DATA.sub(file_of, html)

    notes = []
    made = {name: with_pictures(page, folder) for name, page in pages.items()}
    if not first.get('share'):
        try:
            from pageshot import Page

            with Page(1200, 630) as shot:
                shot.goto(folder / 'out' / 'index.html')
                shot.screenshot(home / 'share.png')
            from PySide6.QtGui import QImage

            QImage(str(home / 'share.png')).convertToFormat(QImage.Format.Format_RGB32).save(str(home / 'share.jpg'), 'JPEG', 86)
            (home / 'share.png').unlink()
        except (RuntimeError, OSError):
            notes.append('分享图没有做成，分享出去的链接没有配图。')
    for name, page in made.items():
        if not page.get('share') and (home / 'share.jpg').is_file() and url:
            page['share'] = f'{url}/share.jpg'
        html = taken_out(core.document(page))
        if url:  # a shared link's picture has to be a whole address
            html = html.replace('property="og:image" content="images/', f'property="og:image" content="{url}/images/')
        (home / f'{name}.html').write_text(html, encoding='utf-8')
    lost = {**first, 'description': '', 'share': '', 'url': '', 'blocks': [b for b in first['blocks'] if core.GROUP.get(b['type']) == 'nav'][:1]}
    middle = {'zh': ('没有这一页', '地址可能写错了，或者这一页已经搬走。', '回首页'), 'en': ('Page not found', 'The address may be wrong, or the page has moved.', 'Home')}
    words = middle.get(str(first.get('lang') or 'zh')[:2], middle['en'])
    page404 = core.document({**lost, 'title': words[0]})
    page404 = page404.replace('<main id="cp-main">', f'<main id="cp-main"><section style="min-height:60vh;display:grid;place-content:center;text-align:center;padding:40px 20px"><h1 style="font-size:32px;margin:0">{words[0]}</h1><p style="opacity:.7;margin:12px 0 22px">{words[1]}</p><p style="margin:0"><a href="/">{words[2]}</a></p></section>', 1)
    page404 = re.sub(r"href=(['\"])#(?=[A-Za-z])", r'href=\1/#', page404)
    (home / '404.html').write_text(taken_out(page404), encoding='utf-8')
    (home / 'robots.txt').write_text('User-agent: *\nAllow: /\n' + (f'Sitemap: {url}/sitemap.xml\n' if url else ''), encoding='utf-8')
    if url:
        places = [url + ('/' if name == 'index' else f'/{name}.html') for name in pages]
        (home / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + ''.join(f'<url><loc>{core.esc(p)}</loc></url>\n' for p in places) + '</urlset>\n', encoding='utf-8')
    else:
        notes.append('还没填网址：分享图和 sitemap.xml 要有网址才能用，填好再导一次。')
    if not any((home / 'images').iterdir()):
        (home / 'images').rmdir()
    target = folder / 'out' / 'site.zip'
    files = sorted(f for f in home.rglob('*') if f.is_file())
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.relative_to(home).as_posix())
    return {'site': 'out/site', 'zip': 'out/site.zip', 'files': [f.relative_to(home).as_posix() for f in files][:40], 'zip_kb': round(target.stat().st_size / 1024, 1), **({'site_notes': notes} if notes else {})}
