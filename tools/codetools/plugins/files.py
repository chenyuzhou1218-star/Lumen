"""The person's own files: pictures, PDFs, tidying, disk space, backups, comparing, searching. Nothing here deletes: files are moved or copied, and only after a plan was shown."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import zipfile

from PIL import Image, ImageDraw

from kit import Action, Field, Plugin, Stop, done, font, human, need, number, path_of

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
    folder = path_of(a, 'folder')
    width = int(number(a, 'width', 1600))
    fmt = str(a.get('format') or 'jpg')
    quality = int(number(a, 'quality', 85))
    mark = str(a.get('watermark') or '')
    made, before, after = [], 0, 0
    for p in images_of(folder):
        im = Image.open(p)
        if im.mode in ('RGBA', 'P') and fmt == 'jpg':
            bg = Image.new('RGB', im.size, 'white')
            bg.paste(im.convert('RGBA'), mask=im.convert('RGBA').split()[-1])
            im = bg
        if im.width > width:
            im = im.resize((width, im.height * width // im.width), Image.LANCZOS)
        if mark:
            im = im.convert('RGB')
            d = ImageDraw.Draw(im, 'RGBA')
            f = font(max(16, im.width // 36))
            w = d.textlength(mark, font=f)
            d.text((im.width - w - 18, im.height - f.size - 22), mark, font=f, fill=(255, 255, 255, 170), stroke_width=2, stroke_fill=(0, 0, 0, 100))
        target = out / f'{p.stem}.{fmt}'
        im.save(target, quality=quality) if fmt != 'png' else im.save(target, optimize=True)
        made.append(target)
        before += p.stat().st_size
        after += target.stat().st_size
    if not made:
        raise Stop('这个文件夹里没有图片')
    return done(f'{len(made)} 张，从 {human(before)} 变成 {human(after)}', f'原图没有动，新图在 {out}', files=made[:40], pictures=made[:1])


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


def pdf_text(a, out):
    source = path_of(a, 'file')
    doc = _pdf(source)
    parts = []
    for i in range(doc.pageCount()):
        parts.append(f'--- 第 {i + 1} 页 ---\n{doc.getAllText(i).text()}')
    path = out / f'{source.stem}.txt'
    path.write_text('\n\n'.join(parts), encoding='utf-8')
    chars = sum(len(p) for p in parts)
    warnings = ['几乎没有文字：这可能是扫描件'] if chars < doc.pageCount() * 40 else []
    return done(f'{doc.pageCount()} 页，{chars} 字', files=[path], warnings=warnings)


def pdf_images(a, out):
    from PySide6.QtCore import QSize

    source = path_of(a, 'file')
    doc = _pdf(source)
    width = int(number(a, 'width', 1400))
    files = []
    for i in range(min(doc.pageCount(), 300)):
        size = doc.pagePointSize(i)
        image = doc.render(i, QSize(width, int(width * size.height() / size.width())))
        p = out / f'page_{i + 1:03d}.png'
        image.save(str(p))
        files.append(p)
    return done(f'{len(files)} 页图片', files=files[:40], pictures=files[:1])


def pdf_join(a, out):
    """Pictures of a folder as one PDF, in name order."""
    items = images_of(path_of(a, 'folder'))
    if not items:
        raise Stop('这个文件夹里没有图片')
    pages = [Image.open(p).convert('RGB') for p in items]
    path = out / 'joined.pdf'
    pages[0].save(path, save_all=True, append_images=pages[1:])
    return done(f'{len(pages)} 页', files=[path])


# --- tidying ----------------------------------------------------------------------------------------------------------

def tidy_plan(a, out):
    folder = path_of(a, 'folder')
    plan = []
    for p in sorted(folder.iterdir()):
        if p.is_file():
            kind = next((k for k, v in KINDS.items() if p.suffix.lower() in v), None)
            if kind:
                plan.append([p.name, kind])
    path = out / 'plan.json'
    path.write_text(json.dumps({'folder': str(folder), 'moves': plan}, ensure_ascii=False, indent=1), encoding='utf-8')
    counts = {}
    for _, k in plan:
        counts[k] = counts.get(k, 0) + 1
    return done(f'要移动 {len(plan)} 个文件：什么都还没动。确认后点“按计划整理”', table=[['分类', '个数']] + [[k, v] for k, v in counts.items()], files=[path])


def tidy_do(a, out):
    """Moves by the plan and writes how to undo it."""
    data = json.loads(path_of(a, 'plan').read_text(encoding='utf-8'))
    folder = Path(data['folder'])
    undo = []
    for name, kind in data['moves']:
        src = folder / name
        if src.is_file():
            (folder / kind).mkdir(exist_ok=True)
            dst = folder / kind / name
            if not dst.exists():
                shutil.move(str(src), str(dst))
                undo.append([str(dst), str(src)])
    log = out / f'undo_{datetime.now():%Y%m%d_%H%M%S}.json'
    log.write_text(json.dumps(undo, ensure_ascii=False, indent=1), encoding='utf-8')
    return done(f'移动了 {len(undo)} 个文件，反悔用“撤销整理”', files=[log])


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


def dupes(a, out):
    """Files that are exactly the same, however they are named. It only reports."""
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
    rows = [['大小', '个数', '例子']] + [[human(s), len(v), str(v[0].relative_to(folder))[:60]] for s, v in found[:40]]
    report = out / 'duplicates.txt'
    report.write_text('\n\n'.join('\n'.join(str(p) for p in v) for _, v in found), encoding='utf-8')
    return done(f'{len(found)} 组重复，多占了 {human(waste)}。没有删除任何文件', table=rows, files=[report])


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
    left, right = path_of(a, 'left'), path_of(a, 'right')
    if left.is_file() and right.is_file():
        import difflib

        x = left.read_text(encoding='utf-8', errors='replace').splitlines()
        y = right.read_text(encoding='utf-8', errors='replace').splitlines()
        page = difflib.HtmlDiff(wrapcolumn=70).make_file(x, y, left.name, right.name, context=True, numlines=3)
        path = out / 'diff.html'
        path.write_text(page, encoding='utf-8')
        changed = sum(1 for line in difflib.unified_diff(x, y, lineterm='') if line[:1] in '+-' and line[:3] not in ('+++', '---'))
        return done(f'{changed} 行不同', files=[path])
    lf = {p.relative_to(left).as_posix(): p for p in walk(left)}
    rf = {p.relative_to(right).as_posix(): p for p in walk(right)}
    only_l, only_r = sorted(set(lf) - set(rf)), sorted(set(rf) - set(lf))
    diff = [k for k in sorted(set(lf) & set(rf)) if lf[k].stat().st_size != rf[k].stat().st_size or _hash(lf[k]) != _hash(rf[k])]
    rows = [['情况', '文件']] + [['只在左边', k] for k in only_l[:30]] + [['只在右边', k] for k in only_r[:30]] + [['内容不同', k] for k in diff[:30]]
    return done(f'只在左边 {len(only_l)}，只在右边 {len(only_r)}，内容不同 {len(diff)}', table=rows)


TEXT = ('.txt', '.md', '.py', '.js', '.ts', '.html', '.css', '.json', '.csv', '.c', '.cpp', '.h', '.java', '.go', '.rs', '.toml', '.yaml', '.yml', '.ini', '.log', '.srt')


def index_build(a, out):
    """A search index of a folder, kept beside the results: searching then takes no time at all."""
    folder = path_of(a, 'folder')
    db = out / 'search.db'
    con = sqlite3.connect(db)
    con.execute('DROP TABLE IF EXISTS docs')
    con.execute('CREATE VIRTUAL TABLE docs USING fts5(path, body, tokenize="trigram")')
    count = 0
    for p in walk(folder):
        if p.suffix.lower() in TEXT and p.stat().st_size < 2_000_000:
            try:
                con.execute('INSERT INTO docs VALUES (?, ?)', (str(p), p.read_text(encoding='utf-8', errors='replace')))
                count += 1
            except OSError:
                pass
    con.commit()
    con.close()
    return done(f'记下了 {count} 个文件', files=[db])


def index_find(a, out):
    db = Path(str(a.get('index') or out / 'search.db'))
    if not db.is_file():
        raise Stop('先“建立索引”')
    words = str(need(a, 'query', '要找什么')).replace('"', ' ')
    con = sqlite3.connect(db)
    if len(words) >= 3:
        rows = con.execute('SELECT path, snippet(docs, 1, "【", "】", " … ", 16) FROM docs WHERE docs MATCH ? LIMIT 40', (f'"{words}"',)).fetchall()
    else:  # a trigram index cannot look up one or two characters
        rows = [(p, b[max(0, b.find(words) - 20):b.find(words) + 40]) for p, b in con.execute('SELECT path, body FROM docs WHERE body LIKE ? LIMIT 40', (f'%{words}%',))]
    con.close()
    return done(f'找到 {len(rows)} 个文件', table=[['文件', '内容']] + [[r[0][-60:], ' '.join(r[1].split())[:90]] for r in rows])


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
        Action('batch', '批量处理', [Field('folder', '图片文件夹', 'folder'), Field('width', '最大宽度', 'number', 1600), Field('format', '格式', 'choice', 'jpg', ('jpg', 'png', 'webp')), Field('quality', '质量', 'number', 85), Field('watermark', '水印文字')], image_batch, sample={'_setup': _images, 'watermark': 'Lumen'}),
        Action('sheet', '拼成总览图', [Field('folder', '图片文件夹', 'folder'), Field('columns', '每行几张', 'number', 4), Field('fill', '放法', 'choice', '完整放入', ('完整放入', '裁成方块'))],
               image_sheet, sample={'_setup': _images})]),
    Plugin('pdf', 'PDF 工具', '文件', '提取文字，转成图片，图片合成 PDF', [
        Action('text', '提取文字', [Field('file', 'PDF 文件', 'file')], pdf_text, sample={'_setup': _pdf_sample}),
        Action('images', '每页转图片', [Field('file', 'PDF 文件', 'file'), Field('width', '宽度', 'number', 1400)], pdf_images, sample={'_setup': _pdf_sample}),
        Action('join', '图片合成 PDF', [Field('folder', '图片文件夹', 'folder')], pdf_join, sample={'_setup': _images})]),
    Plugin('tidy', '整理文件夹', '文件', '先看计划再动手，随时能撤销，绝不删除', [
        Action('plan', '看整理计划', [Field('folder', '文件夹', 'folder')], tidy_plan, sample={'_setup': _mess}),
        Action('do', '按计划整理', [Field('plan', '计划文件', 'file')], tidy_do, changes=True, sample={'_setup': _tidy_do_sample}),
        Action('undo', '撤销整理', [Field('log', '记录文件', 'file')], tidy_undo, changes=True, sample={'_setup': _tidy_undo_sample})]),
    Plugin('dupes', '找重复文件', '文件', '按内容找一模一样的文件，只报告不删除', [
        Action('find', '查找', [Field('folder', '文件夹', 'folder')], dupes, sample={'_setup': _mess})]),
    Plugin('disk', '磁盘分析', '文件', '画出一个文件夹的空间都被谁占了', [
        Action('map', '分析', [Field('folder', '文件夹', 'folder')], disk, sample={'_setup': _mess})]),
    Plugin('backup', '增量备份', '文件', '只备份变过的文件，能校验，能恢复', [
        Action('run', '备份', [Field('folder', '要备份的文件夹', 'folder'), Field('to', '存到哪里', 'folder')], backup, sample={'_setup': _mess}),
        Action('verify', '校验', [Field('to', '备份文件夹', 'folder'), Field('folder', '原备份目录', 'folder'),
                                Field('legacy', '旧版备份', 'check', False)], backup_verify, sample={'_setup': _backup_sample}),
        Action('restore', '恢复', [Field('to', '备份文件夹', 'folder'), Field('dest', '恢复到哪里', 'folder'),
                                 Field('folder', '原备份目录', 'folder'), Field('legacy', '旧版备份', 'check', False)],
               backup_restore, sample={'_setup': _backup_sample})]),
    Plugin('compare', '比较差异', '文件', '比较两个文件或两个文件夹', [
        Action('run', '比较', [Field('left', '左边', 'folder'), Field('right', '右边', 'folder')], compare, sample={'_setup': _two})]),
    Plugin('finder', '全文搜索', '文件', '给文件夹建索引，一瞬间搜到文件里的字', [
        Action('build', '建立索引', [Field('folder', '文件夹', 'folder')], index_build, sample={'_setup': _mess}),
        Action('find', '搜索', [Field('query', '要找什么'), Field('index', '索引文件（可空）')], index_find, sample={'_setup': _search_sample})]),
]
