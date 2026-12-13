"""The person's own files: pictures, PDFs, tidying, disk space, backups, comparing, searching. Nothing here deletes: files are moved or copied, and only after a plan was shown."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import zipfile

from PIL import Image, ImageDraw

from kit import Action, Field, Plugin, Stop, done, font, human, need, number, path_of, within

KINDS = {'图片': ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.heic'), '视频': ('.mp4', '.mov', '.mkv', '.avi', '.webm'), '音频': ('.mp3', '.wav', '.flac', '.m4a', '.ogg'),
         '文档': ('.pdf', '.doc', '.docx', '.ppt', '.pptx', '.xls', '.xlsx', '.txt', '.md', '.csv'), '压缩包': ('.zip', '.rar', '.7z', '.gz', '.tar'), '程序': ('.exe', '.msi')}
SKIP = {'.git', 'node_modules', '__pycache__', '.venv', 'venv'}


def walk(folder: Path):
    for base, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for n in names:
            yield Path(base) / n


# --- pictures --------------------------------------------------------------------------------------------------------

def images_of(folder: Path) -> list:
    return [p for p in sorted(folder.iterdir()) if p.suffix.lower() in KINDS['图片'] and p.is_file()]


def image_batch(a, out):
    """Pictures shrunk, converted, sharpened, renamed and watermarked into a new folder; the originals are never touched.
    Location and camera data (EXIF) are dropped unless asked to keep them, after the picture has been turned upright."""
    from PIL import ImageDraw, ImageFilter

    folder = path_of(a, 'folder')
    items = images_of(folder)
    if not items:
        raise Stop('这个文件夹里没有图片')
    width = int(within(a, 'width', 1600, 16, 20000, '最大宽度'))
    height = int(within(a, 'height', 0, 0, 20000, '最大高度'))
    fmt = str(a.get('format') or 'jpg')
    if fmt not in ('jpg', 'png', 'webp', '保持'):
        raise Stop('格式有：jpg、png、webp、保持')
    quality = int(within(a, 'quality', 85, 30, 100, '质量'))
    mark = str(a.get('watermark') or '')
    where = str(a.get('position') or '右下')
    strength = within(a, 'opacity', 60, 5, 100, '水印浓度') / 100
    pattern = str(a.get('rename') or '{name}')
    keep_exif = bool(a.get('keep_exif'))
    rows, made, before, after = [['原图', '新图', '尺寸', '大小']], [], 0, 0
    for n, p in enumerate(items, 1):
        try:
            src = Image.open(p)
            exif = src.info.get('exif') if keep_exif else None
            im = _open_upright(p)
        except OSError:
            rows.append([p.name, '打不开', '', ''])
            continue
        ext = (p.suffix.lower().lstrip('.') if fmt == '保持' else fmt).replace('jpeg', 'jpg')
        if ext == 'jpg' and im.mode in ('RGBA', 'LA', 'P'):
            rgba = im.convert('RGBA')
            bg = Image.new('RGB', im.size, 'white')
            bg.paste(rgba, mask=rgba.getchannel('A'))
            im = bg
        k = min(1.0, width / im.width, (height / im.height) if height else 1.0)
        if k < 1:
            im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
        if a.get('sharpen'):
            im = im.filter(ImageFilter.UnsharpMask(radius=1.2, percent=70, threshold=2))
        if mark:
            layer = Image.new('RGBA', im.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(layer)
            f = font(max(14, min(im.size) // 22))
            tw, th = d.textlength(mark, font=f), f.size
            pad = max(12, min(im.size) // 40)
            alpha = int(255 * strength)
            if where == '平铺':
                for yy in range(0, im.height + th, int(th * 5)):
                    for xx in range(-int(tw), im.width, int(tw * 2.2)):
                        d.text((xx + (yy // int(th * 5)) % 2 * tw * 1.1, yy), mark, font=f, fill=(255, 255, 255, alpha), stroke_width=1, stroke_fill=(0, 0, 0, alpha // 3))
            else:
                x, y = {'右下': (im.width - tw - pad, im.height - th - pad * 1.4), '左下': (pad, im.height - th - pad * 1.4),
                        '右上': (im.width - tw - pad, pad), '中间': ((im.width - tw) / 2, (im.height - th) / 2)}.get(where, (im.width - tw - pad, im.height - th - pad * 1.4))
                d.text((x, y), mark, font=f, fill=(255, 255, 255, alpha), stroke_width=2, stroke_fill=(0, 0, 0, alpha // 2))
            im = Image.alpha_composite(im.convert('RGBA'), layer)
            if ext == 'jpg':
                im = im.convert('RGB')
        try:
            name = pattern.format(name=p.stem, n=n)
        except (KeyError, ValueError, IndexError) as e:
            raise Stop(f'改名写法不对：{pattern}（可以用 {{name}} 原名、{{n}} 序号、{{n:03}} 三位序号）') from e
        target = out / f'{name}.{ext}'
        options = {'quality': quality} if ext in ('jpg', 'webp') else {'optimize': True}
        if ext == 'jpg':
            options['progressive'] = True
        if exif and ext in ('jpg', 'webp'):
            options['exif'] = exif
        im.save(target, **options)
        made.append(target)
        before += p.stat().st_size
        after += target.stat().st_size
        rows.append([p.name, target.name, f'{im.width}×{im.height}', f'{human(p.stat().st_size)} → {human(target.stat().st_size)}'])
    if not made:
        raise Stop('这些图片都打不开')
    lines = [f'{len(made)} 张，从 {human(before)} 变成 {human(after)}', f'原图没有动，新图在 {out}']
    if not keep_exif:
        lines.append('拍摄地点等 EXIF 信息去掉了（照片已按拍摄方向转正）')
    return done(*lines, table=rows[:61], files=made[:40], pictures=made[:1])


def _open_upright(p: Path):
    """A picture the way the camera held it (phones store most photos sideways with a note saying which way is up)."""
    from PIL import ImageOps

    im = Image.open(p)
    try:
        im = ImageOps.exif_transpose(im)
    except (OSError, ValueError, SyntaxError):
        pass
    return im


def image_sheet(a, out):
    """All the pictures of a folder on contact sheets: each whole in its own cell, with its name, size in pixels and on disk."""
    import draw
    from draw import INK, INK2, INK3, Svg, fit, tr

    folder = path_of(a, 'folder')
    items = images_of(folder)
    if not items:
        raise Stop('这个文件夹里没有图片')
    cols = max(2, min(8, int(number(a, 'columns', 4))))
    cover = str(a.get('fill') or '') in ('裁成方块', 'cover')
    per_page = cols * 6
    cell, gap, label = 280, 16, 46
    W = 40 * 2 + cols * cell + (cols - 1) * gap
    pages, warnings = [], []
    total = sum(p.stat().st_size for p in items)
    for start in range(0, len(items), per_page):
        chunk = items[start:start + per_page]
        rows = (len(chunk) + cols - 1) // cols
        H = 120 + rows * (cell + label + gap) + 24
        s = Svg(W, H)
        s.text(40, 50, fit(folder.name or str(folder), 20, W - 300, True), 20, INK, bold=True)
        sub = f'{len(items)} ' + tr('张') + f'  ·  {human(total)}'
        if len(items) > per_page:
            sub += '  ·  ' + tr(f'第 {start // per_page + 1} / {(len(items) + per_page - 1) // per_page} 页')
        s.text(40, 76, sub, 12.5, INK2)
        spots = []
        for i, p in enumerate(chunk):
            x, y = 40 + (i % cols) * (cell + gap), 104 + (i // cols) * (cell + label + gap)
            s.rect(x, y, cell, cell, '#f3f4f6', r=10)
            try:
                with _open_upright(p) as im:
                    dims = f'{im.width}×{im.height}'
            except OSError:
                dims = tr('打不开')
            s.text(x + 2, y + cell + 20, fit(p.name, 12.5, cell - 4), 12.5, INK)
            s.text(x + 2, y + cell + 38, f'{dims}  ·  {human(p.stat().st_size)}', 11, INK3)
            spots.append((p, x, y))
        sheet = draw.image(s, 1)
        for p, x, y in spots:
            try:
                im = _open_upright(p).convert('RGBA')
            except OSError:
                warnings.append(f'打不开：{p.name}')
                continue
            if cover:
                side = min(im.size)
                im = im.crop(((im.width - side) // 2, (im.height - side) // 2, (im.width + side) // 2, (im.height + side) // 2))
                im = im.resize((cell, cell), Image.LANCZOS)
            else:
                im.thumbnail((cell - 20, cell - 20), Image.LANCZOS)
            from PIL import ImageDraw
            mask = Image.new('L', (im.width * 2, im.height * 2), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width * 2 - 1, im.height * 2 - 1), radius=12 if cover else 6, fill=255)
            mask = mask.resize(im.size, Image.LANCZOS)
            im.putalpha(_mul(im.getchannel('A'), mask))
            sheet.alpha_composite(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2))
        path = out / (f'sheet_{start // per_page + 1}.jpg' if len(items) > per_page else 'sheet.jpg')
        sheet.convert('RGB').save(path, quality=92)
        pages.append(path)
    return done(f'{len(items)} 张图，{len(pages)} 页总览', files=pages, pictures=pages[:3], warnings=warnings)


def _mul(a, b):
    from PIL import ImageChops
    return ImageChops.multiply(a, b)


# --- PDF -------------------------------------------------------------------------------------------------------------

def _pdf(path: Path):
    from PySide6.QtPdf import QPdfDocument

    import draw
    draw.qt()  # a QGuiApplication: a bare QCoreApplication here would leave the pictures drawn later in the same run without fonts
    doc = QPdfDocument()
    doc.load(str(path))
    if doc.pageCount() < 1:
        raise Stop('打不开这个 PDF（可能有密码）')
    return doc


def _pages(spec: str, count: int) -> list:
    """1-3,5,8- as page numbers 1..count."""
    spec = str(spec or '').replace('，', ',').replace(' ', '')
    if not spec:
        return list(range(1, count + 1))
    out = []
    for part in spec.split(','):
        m = re.fullmatch(r'(\d*)-(\d*)|(\d+)', part)
        if not m:
            raise Stop(f'页码写成 1-3,5,8- 这样：{part}')
        if m.group(3):
            lo = hi = int(m.group(3))
        else:
            lo, hi = int(m.group(1) or 1), int(m.group(2) or count)
        out += [p for p in range(lo, hi + 1) if 1 <= p <= count]
    if not out:
        raise Stop(f'这些页码不在 1 到 {count} 之间：{spec}')
    return list(dict.fromkeys(out))


def pdf_text(a, out):
    source = path_of(a, 'file')
    doc = _pdf(source)
    pages = _pages(a.get('pages'), doc.pageCount())
    parts, empty = [], []
    for i in pages:
        text = doc.getAllText(i - 1).text()
        if len(text.strip()) < 20:
            empty.append(i)
        parts.append(f'--- 第 {i} 页 ---\n{text}')
    path = out / f'{source.stem}.txt'
    path.write_text('\n\n'.join(parts), encoding='utf-8')
    chars = sum(len(p) for p in parts)
    warnings = []
    if len(empty) == len(pages):
        warnings.append('几乎没有文字层：这多半是扫描件，要先做文字识别（OCR）')
    elif empty:
        warnings.append(f'这些页几乎没有文字（可能是图片）：{"、".join(map(str, empty[:20]))}')
    return done(f'{len(pages)} 页，{chars} 字', files=[path], warnings=warnings)


def pdf_images(a, out):
    from PySide6.QtCore import QSize

    source = path_of(a, 'file')
    doc = _pdf(source)
    dpi = within(a, 'dpi', 150, 36, 600, '清晰度 dpi')
    pages = _pages(a.get('pages'), doc.pageCount())[:500]
    fmt = 'jpg' if str(a.get('format') or 'png') == 'jpg' else 'png'
    files = []
    for i in pages:
        size = doc.pagePointSize(i - 1)
        w, h = round(size.width() / 72 * dpi), round(size.height() / 72 * dpi)
        image = doc.render(i - 1, QSize(w, h))
        p = out / f'page_{i:03d}.{fmt}'
        image.save(str(p), quality=90) if fmt == 'jpg' else image.save(str(p))
        files.append(p)
    return done(f'{len(files)} 页图片，{dpi:g} dpi', files=files[:40], pictures=files[:1])


def pdf_join(a, out):
    """Pictures of a folder as one PDF, in name order: each page the picture's own size, or A4 with the picture fitted inside margins."""
    items = images_of(path_of(a, 'folder'))
    if not items:
        raise Stop('这个文件夹里没有图片')
    page = str(a.get('page') or '跟图片一样')
    margin = within(a, 'margin', 10, 0, 50, '边距 mm')
    pages = []
    for p in items:
        im = _open_upright(p).convert('RGB')
        if page == '跟图片一样':
            pages.append(im)
            continue
        dpi = 150
        w, h = (round(210 / 25.4 * dpi), round(297 / 25.4 * dpi))
        if page == 'A4 横' or (page == 'A4 自动' and im.width > im.height):
            w, h = h, w
        m = round(margin / 25.4 * dpi)
        canvas = Image.new('RGB', (w, h), 'white')
        k = min((w - 2 * m) / im.width, (h - 2 * m) / im.height)
        fitted = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
        canvas.paste(fitted, ((w - fitted.width) // 2, (h - fitted.height) // 2))
        pages.append(canvas)
    path = out / 'joined.pdf'
    pages[0].save(path, save_all=True, append_images=pages[1:], resolution=150.0 if page != '跟图片一样' else 72.0)
    return done(f'{len(pages)} 页，{human(path.stat().st_size)}', files=[path])


# --- tidying ----------------------------------------------------------------------------------------------------------

def tidy_plan(a, out):
    """Where each file of a folder would go: into a folder per kind (图片, 视频 ...) or per year and month it was last changed.
    Nothing moves yet."""
    folder = path_of(a, 'folder')
    by = str(a.get('by') or '按类型')
    plan = []
    for p in sorted(folder.iterdir()):
        if not p.is_file() or p.name.startswith('.') or p.name in ('desktop.ini', 'Thumbs.db'):
            continue
        if by == '按年月':
            t = datetime.fromtimestamp(p.stat().st_mtime)
            plan.append([p.name, f'{t:%Y}/{t:%m}'])
        else:
            kind = next((k for k, v in KINDS.items() if p.suffix.lower() in v), None)
            if kind:
                plan.append([p.name, kind])
            elif a.get('others'):
                plan.append([p.name, '其他'])
    path = out / 'plan.json'
    path.write_text(json.dumps({'folder': str(folder), 'moves': plan}, ensure_ascii=False, indent=1), encoding='utf-8')
    counts = {}
    for _, k in plan:
        counts[k] = counts.get(k, 0) + 1
    return done(f'要移动 {len(plan)} 个文件：什么都还没动。确认后点“按计划整理”', table=[['放到', '个数', '例子']] +
                [[k, v, next(n for n, kk in plan if kk == k)[:40]] for k, v in sorted(counts.items())], files=[path])


def tidy_do(a, out):
    """Moves by the plan and writes how to undo it. A name already taken in the target gets (2), (3) ... never overwritten."""
    data = json.loads(path_of(a, 'plan').read_text(encoding='utf-8'))
    folder = Path(data['folder'])
    undo, renamed, missing = [], 0, 0
    for name, kind in data['moves']:
        src = folder / name
        if not src.is_file():
            missing += 1
            continue
        target_dir = folder / kind
        target_dir.mkdir(parents=True, exist_ok=True)
        dst = target_dir / name
        k = 2
        while dst.exists():
            dst = target_dir / f'{Path(name).stem} ({k}){Path(name).suffix}'
            k += 1
        if dst.name != name:
            renamed += 1
        shutil.move(str(src), str(dst))
        undo.append([str(dst), str(src)])
    log = out / f'undo_{datetime.now():%Y%m%d_%H%M%S}.json'
    log.write_text(json.dumps(undo, ensure_ascii=False, indent=1), encoding='utf-8')
    lines = [f'移动了 {len(undo)} 个文件，反悔用“撤销整理”']
    if renamed:
        lines.append(f'{renamed} 个同名的加了 (2) 这样的编号，没有覆盖任何文件')
    if missing:
        lines.append(f'{missing} 个文件在计划之后不见了，跳过')
    return done(*lines, files=[log])


def tidy_undo(a, out):
    pairs = json.loads(path_of(a, 'log').read_text(encoding='utf-8'))
    back = 0
    for dst, src in pairs:
        if Path(dst).is_file() and not Path(src).exists():
            shutil.move(dst, src)
            back += 1
    return done(f'放回了 {back} 个文件')


def _hash(p: Path) -> str:
    h = hashlib.blake2b(digest_size=16)
    with open(p, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _dhash(p: Path) -> int | None:
    """A 64-bit difference hash of a picture: near-identical photos (resized, recompressed) differ in only a few bits."""
    try:
        im = _open_upright(p).convert('L').resize((9, 8), Image.LANCZOS)
    except OSError:
        return None
    px = list(im.getdata())
    bits = 0
    for r in range(8):
        for c in range(8):
            bits = bits << 1 | (px[r * 9 + c] > px[r * 9 + c + 1])
    return bits


def dupes(a, out):
    """Files that are exactly the same, however they are named; and, if asked, photos that look the same (resized, recompressed,
    a little edited). It only reports: nothing is deleted."""
    import draw
    from draw import INK, INK2, Svg, fit, tr

    folder = path_of(a, 'folder')
    sizes = {}
    for p in walk(folder):
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if size > 0:
            sizes.setdefault(size, []).append(p)
    groups = {}
    for size, items in sizes.items():
        if len(items) > 1:
            for p in items:
                try:
                    groups.setdefault((size, _hash(p)), []).append(p)
                except OSError:
                    pass
    found = [(k[0], v) for k, v in groups.items() if len(v) > 1]
    found.sort(key=lambda x: -x[0] * (len(x[1]) - 1))
    waste = sum(size * (len(v) - 1) for size, v in found)
    rows = [['类型', '大小', '个数', '例子']] + [['一模一样', human(s), len(v), str(v[0].relative_to(folder))[:60]] for s, v in found[:40]]
    similar = []
    if a.get('similar'):
        same = {p for _, v in found for p in v[1:]}
        pics = [p for p in walk(folder) if p.suffix.lower() in KINDS['图片'] and p not in same][:3000]
        hashes = [(p, h) for p in pics if (h := _dhash(p)) is not None]
        used = set()
        for i, (p, h) in enumerate(hashes):
            if p in used:
                continue
            group = [p] + [q for q, g in hashes[i + 1:] if q not in used and bin(h ^ g).count('1') <= 6]
            if len(group) > 1:
                used.update(group)
                similar.append(group)
        rows += [['看起来一样', human(sum(x.stat().st_size for x in g)), len(g), str(g[0].relative_to(folder))[:60]] for g in similar[:40]]
    report = out / 'duplicates.txt'
    report.write_text('\n\n'.join('\n'.join(str(p) for p in v) for _, v in found) + ('\n\n# 看起来一样的图片\n\n' + '\n\n'.join('\n'.join(map(str, g)) for g in similar) if similar else ''),
                      encoding='utf-8')
    pictures = []
    if similar:  # what the person must see before deciding: the look-alike photos side by side
        show = similar[:6]
        W, cell = 1100, 160
        s = Svg(W, 90 + len(show) * (cell + 50))
        s.text(32, 46, tr('看起来一样的图片'), 20, INK, bold=True)
        for r, g in enumerate(show):
            for c, p in enumerate(g[:6]):
                s.text(32 + c * (cell + 14), 96 + r * (cell + 50) + cell + 18, fit(p.name, 11.5, cell), 11.5, INK2)
        sheet = draw.image(s, 1).convert('RGB')
        for r, g in enumerate(show):
            for c, p in enumerate(g[:6]):
                im = _open_upright(p).convert('RGB')
                im.thumbnail((cell, cell), Image.LANCZOS)
                sheet.paste(im, (32 + c * (cell + 14) + (cell - im.width) // 2, 80 + r * (cell + 50) + (cell - im.height) // 2))
        pic = out / 'similar.jpg'
        sheet.save(pic, quality=90)
        pictures.append(pic)
    lines = [f'{len(found)} 组重复，多占了 {human(waste)}。没有删除任何文件']
    if a.get('similar'):
        lines.append(f'{len(similar)} 组看起来一样的图片（尺寸或压缩不同），留哪张要人来定')
    return done(*lines, table=rows, files=[report, *pictures], pictures=pictures)


def _scan(folder: Path):
    """Every file under folder, two levels deep in the totals: (top name, second name or None, size, path). Junctions and
    links are not followed (a link to another drive is not space used here); folders that cannot be read are counted."""
    stack = [(folder, None, None)]
    unread = 0
    while stack:
        here, top, second = stack.pop()
        try:
            entries = list(os.scandir(here))
        except OSError:
            unread += 1
            continue
        for e in entries:
            try:
                if e.is_symlink() or (getattr(e, 'is_junction', None) and e.is_junction()):
                    continue
                if top is None:  # in the folder itself
                    where = (e.name, None)
                elif second is None:  # in one of its folders
                    where = (top, e.name)
                else:
                    where = (top, second)
                if e.is_dir(follow_symlinks=False):
                    stack.append((Path(e.path), *where))
                else:
                    yield where[0], where[1], e.stat(follow_symlinks=False).st_size, e.path, False
            except OSError:
                unread += 1
    yield None, None, unread, None, None


def squarify(items: list, x: float, y: float, w: float, h: float) -> list:
    """Rectangles as near to square as they can be, biggest first (Bruls, Huizing and van Wijk). items: [(value, key)]."""
    items = [(v, k) for v, k in items if v > 0]
    total = sum(v for v, _ in items)
    if not items or w <= 0 or h <= 0:
        return []
    scale = w * h / total
    rest = [(v * scale, k) for v, k in sorted(items, key=lambda i: -i[0])]
    out = []

    def worst(row, side):
        s = sum(r for r, _ in row)
        return max(max(side * side * r / (s * s), s * s / (side * side * r)) for r, _ in row)

    while rest:
        side = min(w, h)
        row = [rest.pop(0)]
        while rest and worst(row + [rest[0]], side) <= worst(row, side):
            row.append(rest.pop(0))
        s = sum(r for r, _ in row)
        if w >= h:  # a column on the left
            cw = s / h
            yy = y
            for r, k in row:
                out.append((k, x, yy, cw, r / cw))
                yy += r / cw
            x, w = x + cw, w - cw
        else:  # a row on top
            rh = s / w
            xx = x
            for r, k in row:
                out.append((k, xx, y, r / rh, rh))
                xx += r / rh
            y, h = y + rh, h - rh
    return out


def disk(a, out):
    """Where the space went: a two-level map of a folder (folders and what is in them), the kinds of file, the biggest files."""
    import draw
    from draw import INK, INK2, INK3, Svg, fit, tr, width

    folder = path_of(a, 'folder')
    if not folder.is_dir():
        raise Stop(f'这不是文件夹：{folder}')
    top, second, kinds, big = {}, {}, {}, []
    is_dir_top = set()
    count, unread = 0, 0
    for t, s, size, path, _ in _scan(folder):
        if t is None:
            unread = size
            continue
        count += 1
        top[t] = top.get(t, 0) + size
        if s is not None:
            is_dir_top.add(t)
            second[(t, s)] = second.get((t, s), 0) + size
        ext = os.path.splitext(path)[1].lower() or tr('无扩展名')
        kinds[ext] = kinds.get(ext, 0) + size
        big.append((size, path))
    total = sum(top.values())
    if not total:
        raise Stop('这个文件夹是空的')
    big = sorted(big, key=lambda x: -x[0])[:12]
    W, H = 1280, 800
    s = Svg(W, H)
    s.text(32, 44, tr('空间都被谁占了'), 20, INK, bold=True)
    s.text(32, 70, f'{fit(str(folder), 12.5, 640)}   ·   {human(total)}   ·   {count:,} ' + tr('个文件'), 12.5, INK2)
    mx, my, mw, mh = 32, 96, 860, H - 96 - 32
    # the big folders keep their own colour; the rest share a grey
    order = sorted(top.items(), key=lambda kv: -kv[1])
    colour = {}
    for k, (name, size) in enumerate(order):
        colour[name] = draw.SERIES[k] if k < 8 and size / total >= .01 else '#8a94a3'
    rects = squarify([(v, k) for k, v in order], mx, my, mw, mh)
    gap = 2
    for name, x, y, w, h in rects:
        hue = colour[name]
        x, y, w, h = x + gap / 2, y + gap / 2, w - gap, h - gap
        s.rect(x, y, w, h, draw.tint(hue, .16), r=3)
        head = 26 if h > 60 and w > 70 else 0
        label = f'{name}{"/" if name in is_dir_top else ""}'
        if head:
            both = w > width(label, 13, True) + width(human(top[name]), 12) + 30
            s.text(x + 9, y + 18, label if both else fit(label, 13, w - 18, True), 13, INK, bold=True)
            if both:
                s.text(x + w - 9, y + 18, human(top[name]), 12, INK2, anchor='end')
        elif w > 44 and h > 20:
            s.text(x + 6, y + min(h / 2, 16) + 4, fit(label, 11.5, w - 10), 11.5, INK)
        if name in is_dir_top and head and h - head > 24 and w > 30:
            inner = [(v, k[1]) for k, v in second.items() if k[0] == name]
            loose = top[name] - sum(v for v, _ in inner)
            for k2, x2, y2, w2, h2 in squarify(inner, x + 4, y + head, w - 8, h - head - 4):
                share = second.get((name, k2), 0) / max(1, top[name])
                if min(w2, h2) < 5:  # too thin to be anything but noise: the folder's own tint shows there
                    continue
                fill = draw.tint(hue, .28 + .34 * min(1.0, share * 2))
                s.rect(x2 + 1, y2 + 1, w2 - 2, h2 - 2, fill, r=2)
                if w2 > 58 and h2 > 34:
                    s.text(x2 + 7, y2 + 17, fit(k2, 12, w2 - 14), 12, INK)
                    s.text(x2 + 7, y2 + 32, human(second[(name, k2)]), 11, INK2)
                elif w2 > 40 and h2 > 18:
                    s.text(x2 + 5, y2 + h2 / 2 + 4, fit(k2, 11, w2 - 8), 11, INK)
    # beside the map: kinds of file and the biggest files
    px = mx + mw + 32
    pw = W - px - 32
    s.text(px, 112, tr('按类型'), 14, INK, bold=True)
    y = 132
    top_kinds = sorted(kinds.items(), key=lambda kv: -kv[1])[:8]
    most = top_kinds[0][1] if top_kinds else 1
    for ext, size in top_kinds:
        s.text(px, y + 12, fit(ext, 12, 64), 12, INK)
        bw = max(2, (pw - 140) * size / most)
        s.rect(px + 72, y + 3, bw, 12, draw.BLUE, r=3)
        s.text(px + 72 + bw + 8, y + 13, f'{human(size)}', 11.5, INK2)
        y += 26
    y += 20
    s.text(px, y, tr('最大的文件'), 14, INK, bold=True)
    y += 22
    for size, path in big[:9]:
        rel = os.path.relpath(path, folder)
        s.text(px, y + 12, fit(os.path.basename(rel), 12, pw - 80), 12, INK)
        s.text(px + pw, y + 12, human(size), 11.5, INK2, anchor='end')
        s.text(px, y + 28, fit(os.path.dirname(rel) or '.', 11, pw), 11, INK3)
        y += 40
    path = out / 'disk.png'
    draw.render(s, path, 1.5)
    rows = [['最大的文件', '大小']] + [[os.path.relpath(p, folder)[:70], human(sz)] for sz, p in big]
    warnings = [f'{unread} 处读不了（没有权限），没算进去'] if unread else []
    by_top = '、'.join(f'{k} {human(v)}' for k, v in order[:5])
    return done(f'一共 {human(total)}，{count} 个文件', f'最大的：{by_top}', table=rows, files=[path], pictures=[path], warnings=warnings)


# --- backup -----------------------------------------------------------------------------------------------------------

def _backup_index(path: Path) -> dict:
    if not path.is_file():
        return {"version": 2, "sources": {}}
    index = json.loads(path.read_text(encoding="utf-8"))
    return index if index.get("version") == 2 else {"version": 2, "sources": {}, "legacy": index}


def _source_key(folder: Path) -> str:
    return os.path.normcase(str(folder.resolve()))


def _backup_entries(target: Path, args: dict) -> dict:
    index = _backup_index(target / "backup_index.json")
    sources = index["sources"]
    if args.get("legacy") and "legacy" in index:
        return index["legacy"]
    if args.get("folder"):
        entry = sources.get(_source_key(Path(args["folder"])))
        if entry is None:
            raise ValueError("找不到这个原目录的备份")
        return entry
    if "legacy" in index and not sources:
        return index["legacy"]
    if len(sources) == 1 and "legacy" not in index:
        return next(iter(sources.values()))
    raise ValueError("请选择原备份目录，或选择旧版备份")


def _backup_zip(target: Path, name: str) -> Path:
    path = target / name
    if Path(name).name != name or not path.is_file():
        raise ValueError(f"找不到备份压缩包：{name}")
    return path


def backup(a, out):
    """Archive changed files and publish the index only after the new archive is complete."""
    folder = path_of(a, 'folder').resolve()
    target = Path(str(a.get('to') or out)).resolve()
    if folder == target:
        raise ValueError("请选择另一个文件夹存放备份")
    target.mkdir(parents=True, exist_ok=True)
    index_path = target / 'backup_index.json'
    with closing(sqlite3.connect(target / ".backup-lock.sqlite3", timeout=20)) as guard:
        guard.execute("BEGIN IMMEDIATE")
        index = _backup_index(index_path)
        entries = index["sources"].setdefault(_source_key(folder), {})
        fd, name = tempfile.mkstemp(prefix=f"{folder.name}_{datetime.now():%Y%m%d_%H%M%S}_", suffix=".zip", dir=target)
        os.close(fd)
        archive = Path(name)
        changed = []
        saved = False
        try:
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as packed:
                for p in walk(folder):
                    if target.is_relative_to(folder) and p.is_relative_to(target):
                        continue
                    rel = p.relative_to(folder).as_posix()
                    try:
                        digest = _hash(p)
                    except OSError:
                        continue
                    previous = entries.get(rel) or {}
                    if previous.get("hash") != digest or not (target / previous.get("in", "")).is_file():
                        packed.write(p, rel)
                        changed.append(rel)
            if not changed:
                return done("没有变化，不用备份")
            with zipfile.ZipFile(archive) as packed:
                for rel in changed:
                    with packed.open(rel) as src:
                        digest = hashlib.file_digest(src, lambda: hashlib.blake2b(digest_size=16)).hexdigest()
                    entries[rel] = {"hash": digest, "in": archive.name}
            with tempfile.NamedTemporaryFile(dir=target, suffix=".tmp", mode="w", encoding="utf-8", delete=False) as temp:
                scratch = Path(temp.name)
                json.dump(index, temp, ensure_ascii=False, indent=0)
            try:
                scratch.replace(index_path)
            finally:
                scratch.unlink(missing_ok=True)
            saved = True
        finally:
            if not saved:
                archive.unlink(missing_ok=True)
    return done(f"{len(changed)} 个文件进了新备份，一共记录 {len(entries)} 个，{human(archive.stat().st_size)}",
                files=[archive, index_path])


def backup_verify(a, out):
    target = path_of(a, 'to')
    index = _backup_entries(target, a)
    bad = []
    for rel, e in index.items():
        try:
            with zipfile.ZipFile(_backup_zip(target, e["in"])) as f:
                h = hashlib.blake2b(f.read(rel), digest_size=16).hexdigest()
        except (OSError, ValueError, KeyError, zipfile.BadZipFile):
            bad.append(rel)
            continue
        if h != e['hash']:
            bad.append(rel)
    return done(f'查了 {len(index)} 个文件，{len(bad)} 个有问题', warnings=[f'坏了：{b}' for b in bad[:30]])


def backup_restore(a, out):
    target = path_of(a, 'to')
    index = _backup_entries(target, a)
    dest = Path(str(a.get("dest") or out / "restored")).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".lumen-restore-", dir=dest.parent) as tmp:
        stage = Path(tmp)
        restore = []
        for i, (rel, entry) in enumerate(index.items()):
            path = (dest / rel).resolve()
            if path == dest or not path.is_relative_to(dest) or path.exists() and not path.is_file():
                raise ValueError(f"不能恢复到这个位置：{path}")
            incoming = stage / f"file-{i}"
            with zipfile.ZipFile(_backup_zip(target, entry["in"])) as packed, packed.open(rel) as src, incoming.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            if _hash(incoming) != entry["hash"]:
                raise ValueError(f"备份内容校验失败：{rel}")
            restore.append((path, incoming))
        applied = []
        try:
            for i, (path, incoming) in enumerate(restore):
                path.parent.mkdir(parents=True, exist_ok=True)
                previous = stage / f"previous-{i}" if path.is_file() else None
                if previous is not None:
                    shutil.copy2(path, previous)
                incoming.replace(path)
                applied.append((path, previous))
        except OSError:
            for path, previous in reversed(applied):
                if previous is not None:
                    previous.replace(path)
                else:
                    path.unlink(missing_ok=True)
            raise
    return done(f"恢复了 {len(index)} 个文件到 {dest}")


# --- comparing and finding ---------------------------------------------------------------------------------------------

def compare(a, out):
    """Two files: the lines that differ, side by side in a page. Two folders: what is only on one side, what changed, and what
    was moved or renamed (the same content under another path)."""
    left, right = path_of(a, 'left'), path_of(a, 'right')
    if left.is_file() and right.is_file():
        import difflib

        x = left.read_text(encoding='utf-8', errors='replace').splitlines()
        y = right.read_text(encoding='utf-8', errors='replace').splitlines()
        page = difflib.HtmlDiff(wrapcolumn=80).make_file(x, y, left.name, right.name, context=True, numlines=3)
        page = page.replace('<head>', '<head><style>body{font:13px/1.5 Consolas,"Microsoft YaHei",monospace}table.diff{border-collapse:collapse}td{padding:1px 6px}'
                                      '.diff_add{background:#e6f6ec}.diff_chg{background:#fff4d6}.diff_sub{background:#fdecea}.diff_header{color:#999}</style>', 1)
        path = out / 'diff.html'
        path.write_text(page, encoding='utf-8')
        added = sum(1 for line in difflib.unified_diff(x, y, lineterm='') if line.startswith('+') and not line.startswith('+++'))
        removed = sum(1 for line in difflib.unified_diff(x, y, lineterm='') if line.startswith('-') and not line.startswith('---'))
        ratio = difflib.SequenceMatcher(None, x, y, autojunk=False).ratio()
        return done(f'多了 {added} 行，少了 {removed} 行，相似 {ratio:.0%}', '左右对照在 diff.html，双击用浏览器看', files=[path])
    if left.is_file() != right.is_file():
        raise Stop('要么两个都是文件，要么两个都是文件夹')
    lf = {p.relative_to(left).as_posix(): p for p in walk(left)}
    rf = {p.relative_to(right).as_posix(): p for p in walk(right)}
    only_l, only_r = sorted(set(lf) - set(rf)), sorted(set(rf) - set(lf))
    diff = [k for k in sorted(set(lf) & set(rf)) if lf[k].stat().st_size != rf[k].stat().st_size or _hash(lf[k]) != _hash(rf[k])]
    # moved: a file only on the left whose content is only on the right under another name
    rh = {}
    for k in only_r:
        try:
            rh.setdefault((rf[k].stat().st_size, _hash(rf[k])), []).append(k)
        except OSError:
            pass
    moved = []
    for k in only_l:
        try:
            key = (lf[k].stat().st_size, _hash(lf[k]))
        except OSError:
            continue
        if rh.get(key):
            moved.append((k, rh[key].pop(0)))
    gone = {k for k, _ in moved}
    came = {k for _, k in moved}
    only_l = [k for k in only_l if k not in gone]
    only_r = [k for k in only_r if k not in came]
    rows = [['情况', '左边', '右边']] + [['移动或改名', k, v] for k, v in moved[:30]] + [['只在左边', k, ''] for k in only_l[:30]] + \
        [['只在右边', '', k] for k in only_r[:30]] + [['内容不同', k, human(rf[k].stat().st_size - lf[k].stat().st_size) if rf[k].stat().st_size >= lf[k].stat().st_size else '-' + human(lf[k].stat().st_size - rf[k].stat().st_size)] for k in diff[:30]]
    report = out / 'compare.csv'
    import csv
    with open(report, 'w', newline='', encoding='utf-8-sig') as f:
        csv.writer(f).writerows([['情况', '左边', '右边']] + [['移动或改名', k, v] for k, v in moved] + [['只在左边', k, ''] for k in only_l] + [['只在右边', '', k] for k in only_r] + [['内容不同', k, k] for k in diff])
    same = len(set(lf) & set(rf)) - len(diff)
    return done(f'一样 {same}，内容不同 {len(diff)}，移动或改名 {len(moved)}，只在左边 {len(only_l)}，只在右边 {len(only_r)}', table=rows, files=[report])


TEXT = ('.txt', '.md', '.py', '.js', '.ts', '.html', '.css', '.json', '.csv', '.c', '.cpp', '.h', '.java', '.go', '.rs', '.toml', '.yaml', '.yml', '.ini', '.log', '.srt')


def _doc_text(p: Path) -> str | None:
    """The words of a file worth searching: text files as they are, Word, Excel and PDF by their text."""
    suffix = p.suffix.lower()
    try:
        if suffix in TEXT:
            return p.read_text(encoding='utf-8', errors='replace')
        if suffix in ('.docx', '.xlsx', '.pptx'):
            with zipfile.ZipFile(p) as z:
                names = [n for n in z.namelist() if n.startswith(('word/document', 'xl/sharedStrings', 'ppt/slides/slide'))]
                return re.sub(r'<[^>]+>', ' ', ' '.join(z.read(n).decode('utf-8', 'replace') for n in names))
        if suffix == '.pdf':
            doc = _pdf(p)
            return '\n'.join(doc.getAllText(i).text() for i in range(min(doc.pageCount(), 500)))
    except (OSError, zipfile.BadZipFile, Stop, KeyError):
        return None
    return None


def index_build(a, out):
    """A search index of a folder: text and code files, Word, Excel, PowerPoint and PDF. Built again later, only what changed is read."""
    folder = path_of(a, 'folder')
    db = Path(str(a.get('index') or out / 'search.db'))
    con = sqlite3.connect(db)
    con.execute('CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(path, body, tokenize="trigram")')
    con.execute('CREATE TABLE IF NOT EXISTS seen(path TEXT PRIMARY KEY, mtime REAL, size INTEGER)')
    known = {p: (m, s) for p, m, s in con.execute('SELECT path, mtime, size FROM seen')}
    present, added, updated, skipped = set(), 0, 0, 0
    for p in walk(folder):
        suffix = p.suffix.lower()
        if suffix not in TEXT and suffix not in ('.docx', '.xlsx', '.pptx', '.pdf'):
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        if st.st_size > 30_000_000:
            skipped += 1
            continue
        key = str(p)
        present.add(key)
        if known.get(key) == (st.st_mtime, st.st_size):
            continue
        body = _doc_text(p)
        if body is None:
            skipped += 1
            continue
        con.execute('DELETE FROM docs WHERE path = ?', (key,))
        con.execute('INSERT INTO docs VALUES (?, ?)', (key, body))
        con.execute('INSERT OR REPLACE INTO seen VALUES (?, ?, ?)', (key, st.st_mtime, st.st_size))
        if key in known:
            updated += 1
        else:
            added += 1
    gone = [k for k in known if k not in present and Path(k).is_relative_to(folder)]
    for k in gone:
        con.execute('DELETE FROM docs WHERE path = ?', (k,))
        con.execute('DELETE FROM seen WHERE path = ?', (k,))
    con.commit()
    total = con.execute('SELECT COUNT(*) FROM seen').fetchone()[0]
    con.close()
    return done(f'索引里有 {total} 个文件：新加 {added}，更新 {updated}，去掉 {len(gone)}', *([f'{skipped} 个读不了或太大（30 MB 以上），跳过'] if skipped else []), files=[db])


def index_find(a, out):
    """Words looked up in the index: every word must be there (in any order); "quoted words" must be there together. Best matches first."""
    db = Path(str(a.get('index') or out / 'search.db'))
    if not db.is_file():
        raise Stop('先“建立索引”，或者在“索引文件”填上次建的 search.db')
    query = str(need(a, 'query', '要找什么')).strip()
    phrases = re.findall(r'"([^"]+)"|“([^”]+)”', query)
    rest = re.sub(r'"[^"]+"|“[^”]+”', ' ', query).split()
    terms = [p[0] or p[1] for p in phrases] + rest
    con = sqlite3.connect(db)
    long_ = [t for t in terms if len(t) >= 3]
    short = [t for t in terms if len(t) < 3]  # a trigram index cannot look up one or two characters by itself
    if long_:
        match = ' AND '.join('"' + t.replace('"', ' ') + '"' for t in long_)
        sql = 'SELECT path, snippet(docs, 1, "【", "】", " … ", 18), body FROM docs WHERE docs MATCH ? ORDER BY bm25(docs) LIMIT 200'
        rows = con.execute(sql, (match,)).fetchall()
    else:
        rows = [(p, None, b) for p, b in con.execute('SELECT path, body FROM docs WHERE body LIKE ? LIMIT 2000', (f'%{short[0]}%',))]
    con.close()
    hits = []
    for path, snip, body in rows:
        if all(t in body for t in short):
            if snip is None:
                at = body.find(short[0])
                snip = body[max(0, at - 24):at] + '【' + short[0] + '】' + body[at + len(short[0]):at + len(short[0]) + 40]
            hits.append((path, sum(body.count(t) for t in terms), snip))
    if not long_:
        hits.sort(key=lambda h: -h[1])
    return done(f'找到 {len(hits)} 个文件', table=[['文件', '次数', '内容']] + [[h[0][-60:], h[1], ' '.join(h[2].split())[:100]] for h in hits[:60]])


def _images(o):
    d = o / 'pics'
    d.mkdir()
    for i, c in enumerate(('#2f6fed', '#e8702a', '#1baf7a')):
        Image.new('RGB', (2400, 1500), c).save(d / f'p{i}.png')
    return {'folder': str(d)}


def _pdf_sample(o):
    p = o / 'a.pdf'
    from PySide6.QtCore import QCoreApplication, QRectF
    from PySide6.QtGui import QFont, QPainter, QPageSize, QPdfWriter
    from PySide6.QtWidgets import QApplication

    if QCoreApplication.instance() is None:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        QApplication._kept = QApplication([])
    w = QPdfWriter(str(p))
    w.setPageSize(QPageSize(QPageSize.A4))
    painter = QPainter(w)
    painter.setFont(QFont('Arial', 12))
    painter.drawText(QRectF(200, 200, 8000, 1000), 'Hello from a PDF page')
    painter.end()
    return {'file': str(p)}


def _mess(o):
    d = o / 'mess'
    d.mkdir()
    for n in ('a.png', 'b.mp4', 'c.docx', 'd.zip', 'keep.xyz'):
        (d / n).write_bytes(b'x' * 50)
    (d / 'copy.png').write_bytes(b'x' * 50)
    return {'folder': str(d)}


def _tidy_do_sample(o):
    s = _mess(o)
    plan = tidy_plan(s, o)
    return {'plan': plan['files'][0]}


def _tidy_undo_sample(o):
    s = _tidy_do_sample(o)
    res = tidy_do(s, o)
    return {'log': res['files'][0]}


def _backup_sample(o):
    s = _mess(o)
    backup({**s, 'to': str(o / 'b')}, o)
    return {'to': str(o / 'b')}


def _two(o):
    l, r = o / 'l', o / 'r'
    l.mkdir()
    r.mkdir()
    (l / 'same.txt').write_text('x')
    (r / 'same.txt').write_text('x')
    (l / 'diff.txt').write_text('a')
    (r / 'diff.txt').write_text('bb')
    (l / 'only.txt').write_text('z')
    return {'left': str(l), 'right': str(r)}


def _search_sample(o):
    d = o / 'docs'
    d.mkdir()
    (d / 'a.md').write_text('今天天气很好，适合写代码', encoding='utf-8')
    index_build({'folder': str(d)}, o)
    return {'query': '适合写代码'}


PLUGINS = [
    Plugin('images', '批量修图', '文件', '一次缩小、转格式、加水印，或拼成一页。原图不动', [
        Action('batch', '批量处理', [Field('folder', '图片文件夹', 'folder', hint='a folder of pictures (jpg, png, webp, gif, bmp); subfolders are not included'),
                                    Field('width', '最大宽度', 'number', 1600, hint='pictures wider than this are shrunk, 16 to 20000 px; smaller ones keep their size', unit='px', low=16, high=20000),
                                    Field('height', '最大高度（0 不限）', 'number', 0, unit='px', low=0, high=20000),
                                    Field('format', '格式', 'choice', 'jpg', ('jpg', 'png', 'webp', '保持'), hint='output format; 保持 keeps each file’s own'),
                                    Field('quality', '质量', 'number', 85, hint='jpg/webp quality 30 to 100; 80-90 is usually invisible loss', low=30, high=100),
                                    Field('watermark', '水印文字', hint='optional text drawn on every picture'),
                                    Field('position', '水印位置', 'choice', '右下', ('右下', '左下', '右上', '中间', '平铺'), hint='平铺 repeats it across the picture'),
                                    Field('opacity', '水印浓度 %', 'number', 60, low=5, high=100),
                                    Field('rename', '改名（可空）', value='{name}', hint='new names: {name} original name, {n} running number, {n:03} as 001'),
                                    Field('sharpen', '轻微锐化', 'check', False), Field('keep_exif', '保留拍摄信息（含地点）', 'check', False)], image_batch,
               sample={'_setup': _images, 'watermark': 'Lumen', 'rename': 'photo_{n:03}'},
               help='Prepares a folder of pictures for the web, a chat or a shop: shrinks, converts, sharpens, renames and watermarks them into a new folder. Originals are never touched; EXIF data with the GPS location is removed by default.',
               example={'folder': '照片/旅行', 'width': 2000, 'format': 'webp', 'watermark': '© 林一', 'position': '平铺', 'opacity': 25},
               output='the new pictures in the results folder, a table per file (new name, size, bytes before → after)'),
        Action('sheet', '拼成总览图', [Field('folder', '图片文件夹', 'folder'), Field('columns', '每行几张', 'number', 4, hint='2 to 8', low=2, high=8),
                                      Field('fill', '放法', 'choice', '完整放入', ('完整放入', '裁成方块'))], image_sheet, sample={'_setup': _images},
               help='A contact sheet: every picture of a folder in a grid with its name, pixel size and file size, several numbered sheets for big folders.',
               example={'folder': '照片/旅行', 'columns': 5}, output='sheet.jpg (or sheet_1.jpg, sheet_2.jpg …)')], use='Batch picture work: resize, convert, watermark, rename, strip location data; contact sheets'),
    Plugin('pdf', 'PDF 工具', '文件', '提取文字，转成图片，图片合成 PDF', [
        Action('text', '提取文字', [Field('file', 'PDF 文件', 'file'), Field('pages', '页码（可空）', hint='pages like 1-3,5,8- ; empty means all')], pdf_text, sample={'_setup': _pdf_sample},
               help='The text layer of a PDF as a .txt, page by page. A scanned PDF has no text layer: it says so (it does not do OCR). To merge, split, compress or rotate PDFs use CodePDF, not this.',
               example={'file': '合同.pdf', 'pages': '1-5'}, output='<name>.txt with --- 第 N 页 --- markers'),
        Action('images', '每页转图片', [Field('file', 'PDF 文件', 'file'), Field('dpi', '清晰度 dpi', 'number', 150, hint='72 screen, 150 reading, 300 print; 36 to 600', low=36, high=600),
                                       Field('pages', '页码（可空）'), Field('format', '格式', 'choice', 'png', ('png', 'jpg'))], pdf_images, sample={'_setup': _pdf_sample},
               help='Renders PDF pages as pictures at a chosen resolution, for slides, chats or thumbnails.', example={'file': '方案.pdf', 'dpi': 200, 'pages': '1,3'},
               output='page_001.png …'),
        Action('join', '图片合成 PDF', [Field('folder', '图片文件夹', 'folder', hint='pictures in file-name order become pages'),
                                        Field('page', '页面', 'choice', '跟图片一样', ('跟图片一样', 'A4 竖', 'A4 横', 'A4 自动'), hint='A4 自动 turns each page to fit its picture'),
                                        Field('margin', '边距 mm', 'number', 10, low=0, high=50)], pdf_join, sample={'_setup': _images, 'page': 'A4 自动'},
               help='Turns a folder of pictures (scans, phone photos of documents) into one PDF, each picture turned upright and fitted on A4 if asked.',
               example={'folder': '扫描件', 'page': 'A4 竖', 'margin': 8}, output='joined.pdf')], use='PDF: extract text, render pages as images, combine pictures into a PDF (merging/splitting PDFs is CodePDF)'),
    Plugin('tidy', '整理文件夹', '文件', '先看计划再动手，随时能撤销，绝不删除', [
        Action('plan', '看整理计划', [Field('folder', '文件夹', 'folder', hint='only the files directly in it; subfolders stay as they are'),
                                     Field('by', '怎么分', 'choice', '按类型', ('按类型', '按年月'), hint='按类型 into 图片/视频/音频/文档/压缩包/程序, 按年月 into YYYY/MM by last change'),
                                     Field('others', '不认识的也挪进“其他”', 'check', False)], tidy_plan, sample={'_setup': _mess},
               help='Step 1 of tidying a messy folder (Downloads, Desktop): writes a plan of where each file would go. Nothing moves. Show the plan to the person; only then run do with the plan file.',
               example={'folder': 'C:/Users/me/Downloads', 'by': '按类型'}, output='plan.json and a table of target folders with counts'),
        Action('do', '按计划整理', [Field('plan', '计划文件', 'file', hint='the plan.json written by plan')], tidy_do, changes=True, sample={'_setup': _tidy_do_sample},
               help='Step 2: moves the files as the plan says (never deletes, never overwrites: a taken name gets (2)). Only after the person approved the plan. Writes an undo file.',
               example={'plan': 'plan.json'}, output='undo_<time>.json for undo'),
        Action('undo', '撤销整理', [Field('log', '记录文件', 'file', hint='the undo_<time>.json written by do')], tidy_undo, changes=True, sample={'_setup': _tidy_undo_sample},
               help='Puts every file moved by do back where it was.', example={'log': 'undo_20261212_101500.json'}, output='how many files went back')],
           use='Tidy a messy folder into folders by type or by month: a plan first, then the moves, always undoable, never deleting'),
    Plugin('dupes', '找重复文件', '文件', '按内容找一模一样的文件，只报告不删除', [
        Action('find', '查找', [Field('folder', '文件夹', 'folder', hint='searched with all subfolders (.git, node_modules, .venv skipped)'),
                               Field('similar', '也找看起来一样的照片', 'check', False, hint='also group pictures that look the same though resized or recompressed (difference hash, up to 3000 pictures)')], dupes,
               sample={'_setup': _mess},
               help='Finds duplicate files by content (whatever their names) and how much space they waste; optionally photos that look the same. It only reports, never deletes: tell the person which to remove.',
               example={'folder': 'D:/照片', 'similar': True}, output='a table of groups, duplicates.txt listing every group, similar.jpg showing look-alike photos side by side')],
           use='Duplicate files by content and look-alike photos, with the space wasted; reports only'),
    Plugin('disk', '磁盘分析', '文件', '画出一个文件夹的空间都被谁占了', [
        Action('map', '分析', [Field('folder', '文件夹', 'folder', hint='any folder or drive; links and junctions are not followed')], disk, sample={'_setup': _mess},
               help='Where the space of a folder went: a two-level treemap of folders and what is inside them, the space by file type, and the biggest files. Counts node_modules, .venv and .git too.',
               example={'folder': 'D:/'}, output='disk.png, a table of the biggest files, lines with the total and the biggest folders')],
           use='Disk space: what takes the space in a folder, as a treemap with the biggest files and types'),
    Plugin('backup', '增量备份', '文件', '只备份变过的文件，能校验，能恢复', [
        Action('run', '备份', [Field('folder', '要备份的文件夹', 'folder'), Field('to', '存到哪里', 'folder', hint='another folder or drive; never inside the folder being backed up')], backup,
               sample={'_setup': _mess},
               help='Backs up a folder incrementally: each run adds a zip with only the files that changed since the last run, and an index that knows every file’s latest copy.',
               example={'folder': 'D:/书稿', 'to': 'E:/备份'}, output='a new zip and backup_index.json in the target'),
        Action('verify', '校验', [Field('to', '备份文件夹', 'folder'), Field('folder', '原备份目录', 'folder', hint='which source folder’s backup to check, when one target holds several'),
                                Field('legacy', '旧版备份', 'check', False)], backup_verify, sample={'_setup': _backup_sample},
               help='Checks that every file in a backup can still be read and matches its hash.', example={'to': 'E:/备份'}, output='how many files were checked and which are damaged'),
        Action('restore', '恢复', [Field('to', '备份文件夹', 'folder'), Field('dest', '恢复到哪里', 'folder', hint='where to put the files; existing files there are replaced only after every file checked out'),
                                 Field('folder', '原备份目录', 'folder'), Field('legacy', '旧版备份', 'check', False)], backup_restore, sample={'_setup': _backup_sample},
               help='Restores the latest copy of every backed-up file into a folder, each checked against its hash before anything is replaced.',
               example={'to': 'E:/备份', 'dest': 'D:/书稿-恢复'}, output='how many files were restored and where')],
           use='Incremental backups of a folder: back up only what changed, verify, restore'),
    Plugin('compare', '比较差异', '文件', '比较两个文件或两个文件夹', [
        Action('run', '比较', [Field('left', '左边', 'folder', hint='a file or a folder (the older one)'), Field('right', '右边', 'folder', hint='a file or a folder of the same kind (the newer one)')], compare,
               sample={'_setup': _two},
               help='Two text files: the changed lines side by side in a page. Two folders: what is only on one side, what changed, and what was moved or renamed (same content, other path).',
               example={'left': 'D:/项目-周一', 'right': 'D:/项目-周五'}, output='files: diff.html; folders: a table and compare.csv')], use='Compare two files (side-by-side diff) or two folders (added, removed, changed, moved)'),
    Plugin('finder', '全文搜索', '文件', '给文件夹建索引，一瞬间搜到文件里的字', [
        Action('build', '建立索引', [Field('folder', '文件夹', 'folder', hint='indexed with subfolders: text, code, Markdown, Word, Excel, PowerPoint, PDF'),
                                    Field('index', '索引文件（可空，接着上次的）', hint='an existing search.db to update; only changed files are read again')], index_build,
               sample={'_setup': _mess},
               help='Builds (or updates) a full-text index of a folder so words inside files can be found in an instant later.',
               example={'folder': 'D:/资料'}, output='search.db and counts of added, updated and removed files'),
        Action('find', '搜索', [Field('query', '要找什么', hint='words that must all be in the file, any order; "quoted words" must appear together'),
                               Field('index', '索引文件（可空）', hint='the search.db from build; empty uses the one in the results folder')], index_find, sample={'_setup': _search_sample},
               help='Searches the index: files containing all the words, best matches first, with the passage around them.',
               example={'query': '报销 "发票抬头"', 'index': 'search.db'}, output='a table: file, how often, the passage with the words in 【】')],
           use='Full-text search inside a folder’s files, Word/Excel/PDF included'),
]
