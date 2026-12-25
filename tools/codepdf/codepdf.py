"""CodePDF: the common things people do with PDFs. Photos to PDF, merge, split, compress, change the page size, rotate, keep or delete pages,
take the text out, turn pages into pictures.

    codepdf.py schema                          what each tool asks for (for AI)
    codepdf.py run <tool> --args '{...}' [--out folder]
    codepdf.py                                 the window

Tools: images, merge, split, compress, size, rotate, pick, text, pictures. Every command prints one JSON object as its last line.
Nothing here changes or deletes the original: results are new files in a CodePDF folder next to it (or --out).
"""
from __future__ import annotations

import right_python

right_python.use('PIL')

import argparse  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'libs'))  # pypdf, installed here (python -m pip install --target libs pypdf)

from words import t  # noqa: E402

PAGE_SIZES = {'A4': (595.276, 841.89), 'A3': (841.89, 1190.55), 'A5': (419.53, 595.276), 'Letter': (612.0, 792.0)}
IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff')
TOOLS = ('images', 'merge', 'split', 'compress', 'size', 'rotate', 'pick', 'text', 'pictures')
_APP = None  # the Qt that reads text and draws pages, when no window made one


class Stop(Exception):
    """Something the person can fix, in words."""


def human(n: float) -> str:
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024:
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024
    return f'{n:.1f} TB'


def has_pypdf() -> bool:
    import importlib.util
    return importlib.util.find_spec('pypdf') is not None


def pypdf():
    try:
        import pypdf as lib
        import aes
        aes.install()
    except ImportError as e:
        raise Stop(t('err.lib')) from e
    return lib


def need_file(p, kind: str = 'pdf') -> Path:
    if not p:
        raise Stop(t('err.nofile'))
    path = Path(str(p)).expanduser()
    if not path.is_file():
        raise Stop(t('err.missing', path))
    return path


def reader(path: Path, password: str = ''):
    lib = pypdf()
    try:
        r = lib.PdfReader(str(path))
        if r.is_encrypted and not r.decrypt(password):
            raise Stop(t('err.password.bad' if password else 'err.password', path.name))
        len(r.pages)
    except Stop:
        raise
    except Exception as e:  # noqa: BLE001 (a broken file can fail in many ways; the person needs one sentence)
        raise Stop(t('err.open', path.name)) from e
    return r


def pages_of(text: str, count: int) -> list[int]:
    """'1-3,5,8-' -> zero-based page numbers in the order written; empty means every page."""
    text = (text or '').replace('，', ',').replace('－', '-').replace('—', '-').replace(' ', '')
    if not text:
        return list(range(count))
    out: list[int] = []
    for part in text.split(','):
        if not part:
            continue
        try:
            if '-' in part:
                a, b = part.split('-', 1)
                lo, hi = int(a or 1), int(b or count)
            else:
                lo = hi = int(part)
        except ValueError as e:
            raise Stop(t('err.pages', text, count)) from e
        if lo < 1 or hi > count or lo > hi:
            raise Stop(t('err.pages', text, count))
        out.extend(range(lo - 1, hi))
    if not out:
        raise Stop(t('err.pages', text, count))
    return out


def out_folder(a: dict, source: Path | None) -> Path:
    if a.get('out'):
        folder = Path(str(a['out'])).expanduser()
    else:
        folder = (source.parent if source else Path.home() / 'Documents') / 'CodePDF'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def fresh(folder: Path, stem: str, suffix: str = '.pdf') -> Path:
    path = folder / f'{stem}{suffix}'
    n = 2
    while path.exists():
        path = folder / f'{stem}-{n}{suffix}'
        n += 1
    return path


def listed(a: dict, key: str) -> list:
    value = a.get(key) or []
    if isinstance(value, str):
        value = [v for v in value.replace('\r', '').split('\n') if v.strip()]
    return list(value)


def pictures_in(paths: list) -> list:
    """The paths as given, a folder standing for its pictures in name order (scans, phone photos of a document)."""
    out = []
    for p in paths:
        folder = Path(str(p)).expanduser()
        if folder.is_dir():
            order = lambda f: [(not x.isdigit(), int(x) if x.isdigit() else x) for x in re.split(r'(\d+)', f.relative_to(folder).as_posix().lower()) if x]  # noqa: E731
            found = sorted((f for f in folder.rglob('*') if f.is_file() and f.suffix.lower() in IMAGE_EXT and not f.name.startswith('.')), key=order)  # folders inside too, 2 before 10
            if not found:
                raise Stop(t('err.nopic', folder))
            out.extend(found)
        else:
            out.append(p)
    return out


def elsewhere(tool: str, a: dict) -> dict | None:
    """Lumen's own Python can have a PySide6 without QtPdf (6.12 has none): then this one tool runs in a Python that has it, the
    way right_python.py hands a whole tool over. None when this Python can do it itself."""
    import importlib.util
    import os
    import subprocess
    import tempfile

    try:
        if importlib.util.find_spec('PySide6.QtPdf') is not None:
            return None
    except ImportError:
        pass
    if os.environ.get('LUMEN_PY_FORWARDED') == '1' or os.environ.get('CODEPDF_OWN') == '1':
        return None  # qpdf() below has another reader
    venv = ROOT.parents[1] / '.venv'
    for cand in (os.environ.get('CODECUT_PYTHON'), venv / 'Scripts' / 'python.exe', venv / 'bin' / 'python',
                 Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Python' / 'Python312' / 'python.exe'):
        if not cand or not Path(cand).is_file() or Path(cand).resolve() == Path(sys.executable).resolve():
            continue
        quiet = 0x08000000 if os.name == 'nt' else 0
        if subprocess.run([str(cand), '-c', 'import PySide6.QtPdf'], capture_output=True, creationflags=quiet).returncode:
            continue
        with tempfile.TemporaryDirectory() as work:
            job = Path(work) / 'args.json'
            job.write_text(json.dumps(a, ensure_ascii=False), encoding='utf-8')
            res = subprocess.run([str(cand), str(ROOT / 'codepdf.py'), 'run', tool, '--args-file', str(job)], capture_output=True, creationflags=quiet,
                                 env={**os.environ, 'LUMEN_PY_FORWARDED': '1', 'PYTHONIOENCODING': 'utf-8'})
        for line in reversed(res.stdout.decode('utf-8', 'replace').strip().splitlines()):
            try:
                return json.loads(line)
            except ValueError:
                continue
        raise Stop(res.stderr.decode('utf-8', 'replace')[-400:] or t('err.qt'))
    return None  # nobody here has it: qpdf() below has another reader


def qpdf(path: Path):
    """The PDF opened by Qt's PDF engine (pdfium), which reads the text layer and draws pages: pypdf does neither well."""
    global _APP
    import os

    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.instance() is None:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        _APP = QGuiApplication([])
    try:
        if os.environ.get('CODEPDF_OWN') == '1':  # the tests look at the other way too
            raise ImportError
        from PySide6.QtPdf import QPdfDocument
        doc = QPdfDocument()
        doc.load(str(path))
    except ImportError:  # Lumen's own Qt has no PDF module
        import otherpdf
        doc = otherpdf.Reader(path)
    if doc.pageCount() < 1:
        raise Stop(t('err.open', path.name))
    return doc


def fresh_folder(folder: Path, stem: str) -> Path:
    path = folder / stem
    n = 2
    while path.exists():
        path = folder / f'{stem}-{n}'
        n += 1
    path.mkdir(parents=True)
    return path


def done(*lines, files=(), **more) -> dict:
    return {'ok': True, 'lines': [str(x) for x in lines], 'files': [str(f) for f in files], **more}


# --- the tools -------------------------------------------------------------------------------------------------------

def do_images(a: dict) -> dict:
    import more

    paths = [need_file(p) for p in pictures_in(listed(a, 'files'))]
    if not paths:
        raise Stop(t('err.noimg'))
    size = PAGE_SIZES.get(a.get('size') or 'A4')
    margin = {'0': 0, '1': 0.04, '2': 0.08}.get(str(a.get('margin', '1')), 0.04)
    folder = out_folder(a, paths[0])
    target = fresh(folder, paths[0].stem if len(paths) == 1 else 'photos')
    part, bad = target.with_suffix('.part'), []
    pages = more.Pages(part, target.stem)
    try:
        from concurrent.futures import ThreadPoolExecutor

        def one(p):
            try:
                return more.photo(p, size, margin, 300)
            except Exception:  # noqa: BLE001 (one bad photo does not cost the other two hundred)
                return None
        with ThreadPoolExecutor(3) as ex:
            for i in range(0, len(paths), 12):          # a dozen at a time in memory
                for p, got in zip(paths[i:i + 12], ex.map(one, paths[i:i + 12])):
                    if got is None:
                        bad.append(p.name)
                    else:
                        pages.add(*got)
        pages.close()
        if not pages.pages:
            raise Stop(t('err.img', '、'.join(bad[:5])))
        part.replace(target)
    finally:
        if not pages.f.closed:
            pages.f.close()
        part.unlink(missing_ok=True)
    return done(t('done.img', n=len(pages.pages)), files=[target], warnings=[t('warn.badimg', n=len(bad), names='、'.join(bad[:8]))] if bad else [])


def do_merge(a: dict) -> dict:
    lib = pypdf()
    paths = [need_file(p) for p in listed(a, 'files')]
    if len(paths) < 2:
        raise Stop(t('err.two'))
    writer = lib.PdfWriter()
    total = 0
    for p in paths:
        r = reader(p)
        total += len(r.pages)
        writer.append(r, outline_item=p.stem)        # each file is a bookmark of the whole
    target = fresh(out_folder(a, paths[0]), 'merged')
    with open(target, 'wb') as f:
        writer.write(f)
    return done(t('done.merge', n=len(paths), pages=total), files=[target])


def do_split(a: dict) -> dict:
    lib = pypdf()
    source = need_file(a.get('file'))
    r = reader(source)
    count = len(r.pages)
    mode = a.get('mode') or 'each'
    groups: list[list[int]] = []
    if mode == 'ranges':
        for part in str(a.get('ranges') or '').replace('，', ',').split(','):
            if part.strip():
                groups.append(pages_of(part, count))
        if not groups:
            raise Stop(t('err.pages', a.get('ranges') or '', count))
    elif mode == 'every':
        try:
            n = int(a.get('n') or 1)
        except (TypeError, ValueError) as e:
            raise Stop(t('err.n')) from e
        if n < 1:
            raise Stop(t('err.n'))
        groups = [list(range(i, min(i + n, count))) for i in range(0, count, n)]
    else:
        groups = [[i] for i in range(count)]
    folder = out_folder(a, source) / source.stem
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    width = len(str(len(groups)))
    for k, group in enumerate(groups, 1):
        writer = lib.PdfWriter()
        for i in group:
            writer.add_page(r.pages[i])
        target = fresh(folder, f'{source.stem}-{k:0{width}d}')
        with open(target, 'wb') as f:
            writer.write(f)
        files.append(target)
    return done(t('done.split', n=len(files)), files=files[:40])


def do_compress(a: dict) -> dict:
    import more

    lib = pypdf()
    source = need_file(a.get('file'))
    quality, most = {'light': (85, 3000), 'strong': (45, 1100)}.get(str(a.get('level') or 'mid'), (68, 1700))
    writer = lib.PdfWriter(clone_from=reader(source))
    for page in writer.pages:
        try:
            page.compress_content_streams()
        except Exception:  # noqa: BLE001 (a page whose text cannot be repacked still goes through)
            pass
    more.shrink(writer, quality, most)
    try:
        writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
    except Exception:  # noqa: BLE001 (older pypdf: skip)
        pass
    target = fresh(out_folder(a, source), f'{source.stem}-small')
    with open(target, 'wb') as f:
        writer.write(f)
    before, after = source.stat().st_size, target.stat().st_size
    if after >= before:
        target.write_bytes(source.read_bytes())  # never hand back something bigger than what came in
        after = before
    pct = round(100 * (before - after) / before) if before else 0
    line = t('done.compress', before=human(before), after=human(after), pct=pct) if after < before else t('done.compress.same', before=human(before), after=human(after))
    return done(line, files=[target])


def do_size(a: dict) -> dict:
    lib = pypdf()
    from pypdf import PageObject, Transformation

    source = need_file(a.get('file'))
    name = a.get('to') if a.get('to') in PAGE_SIZES else 'A4'
    r = reader(source)
    scratch = lib.PdfWriter(clone_from=r)  # pages that belong to a writer: a page read from a file cannot be changed in place any more
    writer = lib.PdfWriter()
    for page in scratch.pages:
        page.transfer_rotation_to_content()
        pw, ph = float(page.mediabox.width), float(page.mediabox.height)
        w, h = PAGE_SIZES[name]
        if pw > ph:
            w, h = h, w
        scale = min(w / pw, h / ph)
        blank = PageObject.create_blank_page(scratch, w, h)
        move = Transformation().scale(scale, scale).translate((w - pw * scale) / 2 - float(page.mediabox.left) * scale,
                                                              (h - ph * scale) / 2 - float(page.mediabox.bottom) * scale)
        blank.merge_transformed_page(page, move)
        writer.add_page(blank)
    target = fresh(out_folder(a, source), f'{source.stem}-{name}')
    with open(target, 'wb') as f:
        writer.write(f)
    return done(t('done.size', pages=len(r.pages), to=name), files=[target])


def do_rotate(a: dict) -> dict:
    lib = pypdf()
    source = need_file(a.get('file'))
    r = reader(source)
    chosen = set(pages_of(str(a.get('pages') or ''), len(r.pages)))
    angle = {'180': 180, '270': 270}.get(str(a.get('by') or '90'), 90)
    writer = lib.PdfWriter()
    for i, page in enumerate(r.pages):
        if i in chosen:
            page.rotate(angle)
        writer.add_page(page)
    target = fresh(out_folder(a, source), f'{source.stem}-rotated')
    with open(target, 'wb') as f:
        writer.write(f)
    return done(t('done.rotate', n=len(chosen)), files=[target])


def do_pick(a: dict) -> dict:
    lib = pypdf()
    source = need_file(a.get('file'))
    r = reader(source)
    count = len(r.pages)
    chosen = pages_of(str(a.get('pages') or ''), count)
    if a.get('do') == 'drop':
        gone = set(chosen)
        chosen = [i for i in range(count) if i not in gone]
    if not chosen:
        raise Stop(t('err.empty'))
    writer = lib.PdfWriter()
    for i in chosen:
        writer.add_page(r.pages[i])
    target = fresh(out_folder(a, source), f'{source.stem}-pages')
    with open(target, 'wb') as f:
        writer.write(f)
    return done(t('done.pick', n=len(chosen)), files=[target])


def do_text(a: dict) -> dict:
    """The text layer, page by page, as a .txt. A scan has none: said, not guessed (there is no OCR here)."""
    source = need_file(a.get('file'))
    other = elsewhere('text', a)
    if other is not None:
        return other
    doc = qpdf(source)
    pages = pages_of(str(a.get('pages') or ''), doc.pageCount())
    parts, empty, chars = [], [], 0
    for i in pages:
        text = doc.getAllText(i).text()
        chars += len(text.strip())
        if len(text.strip()) < 20:
            empty.append(i + 1)
        parts.append(f"--- {t('text.page', i + 1)} ---\n{text}")
    target = fresh(out_folder(a, source), source.stem, '.txt')
    target.write_text('\n\n'.join(parts), encoding='utf-8')
    warnings = []
    if len(empty) == len(pages):
        warnings.append(t('warn.scan'))
    elif empty:
        warnings.append(t('warn.empty', ', '.join(map(str, empty[:20]))))
    return done(t('done.text', pages=len(pages), chars=chars), files=[target], warnings=warnings)


def do_pictures(a: dict) -> dict:
    """Each chosen page drawn as a PNG or JPG at a resolution: for slides, chats, thumbnails."""
    source = need_file(a.get('file'))
    try:
        dpi = float(a.get('dpi') or 150)
    except (TypeError, ValueError) as e:
        raise Stop(t('err.dpi')) from e
    if not 36 <= dpi <= 600:
        raise Stop(t('err.dpi'))
    other = elsewhere('pictures', a)
    if other is not None:
        return other
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QColor, QImage, QPainter

    doc = qpdf(source)
    pages = pages_of(str(a.get('pages') or ''), doc.pageCount())[:500]
    fmt = 'jpg' if str(a.get('format') or 'png').lower() in ('jpg', 'jpeg') else 'png'
    folder = fresh_folder(out_folder(a, source), f'{source.stem}-pages')
    files = []
    for i in pages:
        size = doc.pagePointSize(i)
        w, h = max(1, round(size.width() / 72 * dpi)), max(1, round(size.height() / 72 * dpi))
        drawn = doc.render(i, QSize(w, h))
        page = QImage(drawn.size(), QImage.Format_RGB32)  # on white: a page drawn on nothing would be black in a JPG
        page.fill(QColor('white'))
        painter = QPainter(page)
        painter.drawImage(0, 0, drawn)
        painter.end()
        target = folder / f'page_{i + 1:03d}.{fmt}'
        page.save(str(target), quality=90) if fmt == 'jpg' else page.save(str(target))
        files.append(target)
    return done(t('done.pics', n=len(files), dpi=f'{dpi:g}'), files=files[:40], folder=str(folder))


def chosen(a: dict, count: int) -> list:
    return pages_of(str(a.get('pages') or ''), count)


def save(writer, a: dict, source: Path, tail: str) -> Path:
    target = fresh(out_folder(a, source), f'{source.stem}-{tail}')
    with open(target, 'wb') as f:
        writer.write(f)
    return target


def amount(a: dict, key: str, normal: float, low: float, high: float) -> float:
    try:
        return max(low, min(high, float(a.get(key) if a.get(key) not in (None, '') else normal)))
    except (TypeError, ValueError) as e:
        raise Stop(t('err.number', a.get(key))) from e


def do_stamp(a: dict) -> dict:
    import more

    source = need_file(a.get('file'))
    text, picture = str(a.get('text') or '').strip(), a.get('image')
    if not text and not picture:
        raise Stop(t('err.stamp'))
    if picture:
        from PIL import Image
        try:
            with Image.open(need_file(picture)) as im:
                im.verify()
        except Stop:
            raise
        except Exception as e:  # noqa: BLE001
            raise Stop(t('err.img', Path(str(picture)).name)) from e
    r = reader(source)
    writer = pypdf().PdfWriter(clone_from=r)
    pages = chosen(a, len(r.pages))
    where = str(a.get('where') or 'mid')
    size = amount(a, 'size', 28 if picture else 16 if where == 'tile' else 60 if where == 'mid' else 12, 4, 200)
    more.stamp(r, writer, pages, text, Path(str(picture)) if picture else None, 'c' if picture and where in ('mid', 'tile') else where, amount(a, 'opacity', 100 if picture else 18, 2, 100) / 100, size, str(a.get('colour') or '#6b7280'))
    return done(t('done.stamp', n=len(pages)), files=[save(writer, a, source, 'marked')])


def do_number(a: dict) -> dict:
    import more

    source = need_file(a.get('file'))
    r = reader(source)
    writer = pypdf().PdfWriter(clone_from=r)
    pages = chosen(a, len(r.pages))
    if str(a.get('skip') or '') in ('1', 'true', 'True'):
        pages = [p for p in pages if p != 0]
    if not pages:
        raise Stop(t('err.pages', a.get('pages') or '', len(r.pages)))
    pattern = more.NUMBERED.get(str(a.get('style') or 'of'), str(a.get('style') or ''))
    if '{n}' not in pattern:
        raise Stop(t('err.pattern'))
    where = str(a.get('where') or 'bc')
    more.number(r, writer, pages, pattern, where if where in more.PLACES else 'bc', int(amount(a, 'start', 1, 0, 99999)), amount(a, 'size', 10, 5, 40), str(a.get('colour') or '#4b5563'))
    return done(t('done.number', n=len(pages)), files=[save(writer, a, source, 'numbered')])


def do_lock(a: dict) -> dict:
    source = need_file(a.get('file'))
    password = str(a.get('password') or '')
    if len(password) < 4:
        raise Stop(t('err.short'))
    writer = pypdf().PdfWriter(clone_from=reader(source))
    import secrets
    from pypdf.constants import UserAccessPermissions as U
    may = U.all() if str(a.get('allow') or 'all') == 'all' else U.PRINT | U.PRINT_TO_REPRESENTATION | U.EXTRACT_TEXT_AND_GRAPHICS
    writer.encrypt(password, secrets.token_urlsafe(24) if may != U.all() else password, algorithm='AES-256', permissions_flag=may)
    target = save(writer, a, source, 'locked')
    reader(target, password)                       # opened again with the password, before anyone relies on it
    return done(t('done.lock'), t('done.lock.note'), files=[target])


def do_unlock(a: dict) -> dict:
    source = need_file(a.get('file'))
    r = reader(source, str(a.get('password') or ''))
    if not r.is_encrypted:
        return done(t('done.unlock.none'), files=[])
    writer = pypdf().PdfWriter(clone_from=r)
    return done(t('done.unlock'), files=[save(writer, a, source, 'open')])


def do_ocr(a: dict) -> dict:
    """Words out of a scan: a PDF that looks the same and can be searched and copied from, and a text file."""
    import more
    import winocr

    source = need_file(a.get('file'))
    if not winocr.available():
        raise Stop(t('err.ocr.system'))
    have = winocr.languages()
    lang = str(a.get('lang') or 'zh')
    if not any(x.lower().startswith(lang[:2].lower()) for x in have):
        raise Stop(t('err.ocr.lang.mac' if sys.platform == 'darwin' else 'err.ocr.lang', lang, '、'.join(have) or '—'))
    r = reader(source)
    pages = chosen(a, len(r.pages))
    writer = pypdf().PdfWriter(clone_from=r)
    plain = source
    if r.is_encrypted:
        raise Stop(t('err.password', source.name))
    try:
        found = winocr.read(plain, pages, lang)
    except Exception as e:  # noqa: BLE001
        raise Stop(t('err.ocr', str(e)[:160])) from e
    count = more.unseen(writer, found)
    target = save(writer, a, source, 'ocr')
    words_file = fresh(target.parent, f'{source.stem}-ocr', '.txt')
    words_file.write_text('\n\n'.join(f'--- {i + 1} ---\n' + '\n'.join(more.joined(x[0]) for x in lines) for i, lines in found), encoding='utf-8')
    empty = [str(i + 1) for i, lines in found if not lines]
    return done(t('done.ocr', pages=len(found), n=count), files=[target, words_file], warnings=[t('warn.ocr')] + ([t('warn.ocr.empty', '、'.join(empty[:10]))] if empty else []))


RUN = {'images': do_images, 'merge': do_merge, 'split': do_split, 'compress': do_compress, 'size': do_size, 'rotate': do_rotate, 'pick': do_pick,
       'text': do_text, 'pictures': do_pictures, 'stamp': do_stamp, 'number': do_number, 'lock': do_lock, 'unlock': do_unlock, 'ocr': do_ocr}
SCHEMA = {
    'images': {'files': 'list of photo paths in page order; a folder stands for its pictures in name order', 'size': 'A4|A3|A5|Letter|fit', 'margin': '0|1|2'},
    'merge': {'files': 'list of PDF paths, in order'},
    'split': {'file': 'PDF path', 'mode': 'each|every|ranges', 'n': 'pages per file (every)', 'ranges': 'e.g. 1-3,4-6 (ranges)'},
    'compress': {'file': 'PDF path', 'level': 'light|mid|strong'},
    'size': {'file': 'PDF path', 'to': 'A4|A3|A5|Letter'},
    'rotate': {'file': 'PDF path', 'by': '90|180|270', 'pages': 'e.g. 1-3,5 (empty = all)'},
    'pick': {'file': 'PDF path', 'do': 'keep|drop', 'pages': 'e.g. 1-3,5'},
    'text': {'file': 'PDF path', 'pages': 'e.g. 1-3,5 (empty = all)'},
    'pictures': {'file': 'PDF path', 'dpi': '36..600: 72 screen, 150 reading, 300 print', 'format': 'png|jpg', 'pages': 'e.g. 1-3,5 (empty = all)'},
    'stamp': {'file': 'PDF path', 'text': 'watermark words', 'image': 'or a picture (logo, seal; PNG with a clear ground)', 'where': 'mid|tile|tl|tc|tr|bl|bc|br', 'opacity': '2..100 percent', 'size': 'points for words, percent of the page width for a picture', 'colour': '#6b7280', 'pages': '1-3,5 (empty = all)'},
    'number': {'file': 'PDF path', 'style': 'plain|of|page|pageof|dash|en, or your own with {n} and {total}', 'where': 'bc|br|bl|tc|tr|tl', 'start': 'first number', 'skip': '1 leaves the first page (a cover) without', 'size': 'points', 'pages': '1-3,5 (empty = all)'},
    'lock': {'file': 'PDF path', 'password': 'at least 4 characters', 'allow': 'all|read (read: no changing in programs that respect it)'},
    'unlock': {'file': 'PDF path', 'password': 'the password that opens it'},
    'ocr': {'file': 'PDF path (a scan)', 'lang': 'zh|en|ja|... what this computer can read', 'pages': '1-3,5 (empty = all)'},
}


def run(tool: str, args: dict) -> dict:
    if tool not in RUN:
        raise Stop(t('err.unknown', tool))
    return RUN[tool](args)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        import editor
        return editor.main()
    p = argparse.ArgumentParser(prog='codepdf')
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('schema')
    q = sub.add_parser('run')
    q.add_argument('tool')
    q.add_argument('--args', default='{}')
    q.add_argument('--args-file')
    q.add_argument('--out')
    args = p.parse_args(argv)
    try:
        if args.cmd == 'schema':
            answer = {'ok': True, 'guide': (ROOT / 'AI_GUIDE.md').read_text(encoding='utf-8'), 'tools': SCHEMA}
        else:
            raw = Path(args.args_file).read_text(encoding='utf-8-sig') if args.args_file else args.args
            try:
                values = json.loads(raw or '{}')
            except ValueError as e:
                raise Stop(f'--args: {e}') from e
            if args.out:
                values['out'] = args.out
            answer = run(args.tool, values)
    except Stop as e:
        answer = {'ok': False, 'error': str(e)}
    except Exception as e:  # noqa: BLE001 (whatever else goes wrong still answers in JSON, so the window can say it)
        answer = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
    print(json.dumps(answer, ensure_ascii=False, default=str), flush=True)
    return 0 if answer.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
