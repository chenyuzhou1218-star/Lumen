"""The tools that draw on pages or read them: photos to PDF without squeezing them again, watermark and seal, page numbers, passwords, words out of scans."""
from __future__ import annotations

import io
from pathlib import Path
import re
import zlib

from words import t

FONT = 'Noto Sans SC'
NUMBERED = {'plain': '{n}', 'of': '{n} / {total}', 'page': '第 {n} 页', 'pageof': '第 {n} 页，共 {total} 页', 'dash': '- {n} -', 'en': 'Page {n} of {total}'}
PLACES = ('bc', 'br', 'bl', 'tc', 'tr', 'tl')


class Pages:
    """A PDF of pictures written straight to disk, one page at a time: three hundred photos do not have to fit in memory."""

    def __init__(self, path: Path, title: str):
        self.f, self.at, self.pages, self.title = open(path, 'wb'), {}, [], title
        self.f.write(b'%PDF-1.7\n%\xe2\xe3\xcf\xd3\n')
        self.next = 3

    def put(self, n: int, body: bytes) -> None:
        self.at[n] = self.f.tell()
        self.f.write(b'%d 0 obj\n' % n + body + b'\nendobj\n')

    def add(self, data: bytes, size: tuple, space: str, filt: str, matrix: tuple, page: tuple) -> None:
        img, content, obj = self.next, self.next + 1, self.next + 2
        self.next += 3
        self.put(img, f'<< /Type /XObject /Subtype /Image /Width {size[0]} /Height {size[1]} /ColorSpace /{space} /BitsPerComponent 8 /Filter /{filt} /Length {len(data)} >>\nstream\n'.encode() + data + b'\nendstream')
        c = ('q ' + ' '.join(f'{v:.4f}' for v in matrix) + ' cm /I Do Q').encode()
        self.put(content, f'<< /Length {len(c)} >>\nstream\n'.encode() + c + b'\nendstream')
        self.put(obj, f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page[0]:.2f} {page[1]:.2f}] /Resources << /XObject << /I {img} 0 R >> >> /Contents {content} 0 R >>'.encode())
        self.pages.append(obj)

    def close(self) -> None:
        self.put(2, f'<< /Type /Pages /Count {len(self.pages)} /Kids [{" ".join(f"{p} 0 R" for p in self.pages)}] >>'.encode())
        self.put(1, b'<< /Type /Catalog /Pages 2 0 R >>')
        info = self.next
        self.put(info, b'<< /Title <' + ('\ufeff' + self.title).encode('utf-16-be').hex().encode() + b'> /Producer (CodePDF) >>')
        start = self.f.tell()
        self.f.write(f'xref\n0 {info + 1}\n0000000000 65535 f \n'.encode() + b''.join(b'%010d 00000 n \n' % self.at[i] for i in range(1, info + 1)))
        self.f.write(f'trailer\n<< /Size {info + 1} /Root 1 0 R /Info {info} 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode())
        self.f.close()


def photo(p: Path, size: tuple | None, margin: float, dpi: int) -> tuple:
    """What Pages.add needs for one picture. A camera's JPEG goes in as it is, turned by the page and not squeezed again, unless it holds more dots than print can use."""
    from PIL import Image, ImageOps

    with Image.open(p) as im:
        im.load()
        turn = im.getexif().get(0x0112, 1)
        w, h = im.size
        seen = (h, w) if turn in (5, 6, 7, 8) else (w, h)
        if size:
            pw, ph = size if seen[0] <= seen[1] else size[::-1]
            edge = margin * min(pw, ph)
            k = min((pw - 2 * edge) / seen[0], (ph - 2 * edge) / seen[1])
        else:                                                      # the page is as large as the photo at 150 dots an inch
            k, pw, ph = 72 / 150, seen[0] * 72 / 150, seen[1] * 72 / 150
        sw, sh = seen[0] * k, seen[1] * k
        x, y = (pw - sw) / 2, (ph - sh) / 2
        dense = 72 / k
        if im.format == 'JPEG' and im.mode in ('RGB', 'L') and turn in (1, 3, 6, 8) and dense <= dpi * 1.25 and not im.info.get('progressive') and 'icc_profile' not in im.info:
            m = {1: (sw, 0, 0, sh, x, y), 3: (-sw, 0, 0, -sh, x + sw, y + sh), 6: (0, -sh, sw, 0, x, y + sh), 8: (0, sh, -sw, 0, x + sw, y)}[turn]
            return p.read_bytes(), (w, h), 'DeviceRGB' if im.mode == 'RGB' else 'DeviceGray', 'DCTDecode', m, (pw, ph)
        im = ImageOps.exif_transpose(im)
        if im.info.get('icc_profile') and im.mode in ('RGB', 'CMYK'):
            from PIL import ImageCms
            try:
                im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(im.info['icc_profile'])), ImageCms.createProfile('sRGB'), outputMode='RGB')
            except (ImageCms.PyCMSError, OSError, ValueError):
                pass
        if im.mode in ('RGBA', 'LA', 'P', 'PA'):
            im = im.convert('RGBA')
            flat = Image.new('RGB', im.size, 'white')
            flat.paste(im, mask=im.getchannel('A'))
            im = flat
        im = im if im.mode in ('RGB', 'L') else im.convert('L' if im.mode in ('1', 'I', 'I;16', 'F') else 'RGB')
        if dense > dpi * 1.25:
            im = im.resize((max(1, round(im.width * dpi / dense)), max(1, round(im.height * dpi / dense))), Image.LANCZOS)
        few = len(im.getcolors(4096) or []) if im.width * im.height < 6_000_000 else 0
        space = 'DeviceRGB' if im.mode == 'RGB' else 'DeviceGray'
        if few:                                                    # a screenshot or a drawing: kept exact, and smaller that way too
            return zlib.compress(im.tobytes(), 6), im.size, space, 'FlateDecode', (sw, 0, 0, sh, x, y), (pw, ph)
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=90, optimize=True)
        return buf.getvalue(), im.size, space, 'DCTDecode', (sw, 0, 0, sh, x, y), (pw, ph)


# ---- drawing over pages: Qt makes a PDF of what goes on top, letters as outlines, and pypdf lays it over -----------------------

def app():
    global _APP
    import os
    from PySide6.QtGui import QFontDatabase, QGuiApplication

    if QGuiApplication.instance() is None:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        _APP = QGuiApplication([])
    for name in ('NotoSansSC-VF.ttf', 'msyh.ttc'):
        f = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / name
        if f.is_file() and QGuiApplication.platformName() == 'offscreen':
            QFontDatabase.addApplicationFont(str(f))


def upright(page) -> tuple:
    """(width, height, matrix) of a page as it is seen: the matrix takes a point of that view into the page's own space, whatever way it is turned."""
    box, turn = page.cropbox, int(page.get('/Rotate', 0) or 0) % 360
    w, h, x, y = float(box.width), float(box.height), float(box.left), float(box.bottom)
    m = {90: (0, 1, -1, 0, x + w, y), 180: (-1, 0, 0, -1, x + w, y + h), 270: (0, -1, 1, 0, x, y + h)}.get(turn, (1, 0, 0, 1, x, y))
    return (h, w, m) if turn in (90, 270) else (w, h, m)


def lay(writer, page, ops: str, kind: str, name: str, ref) -> None:
    """More drawing on top of a page: its own content is kept as it is, unread, and closed off so that nothing of it leaks into ours."""
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject

    def part(text: str):
        o = DecodedStreamObject()
        o.set_data(text.encode())
        return writer._add_object(o)
    before = page.get('/Contents')
    old = list(before.get_object()) if before is not None and isinstance(before.get_object(), list) else [before] if before is not None else []
    if old:
        old = [writer._add_object(o) if not hasattr(o, 'idnum') else o for o in old]
    page[NameObject('/Contents')] = ArrayObject([part('q'), *old, part('Q ' + ops)])
    res = page.get('/Resources')
    res = DictionaryObject(res.get_object()) if res is not None else DictionaryObject()
    group = res.get('/' + kind)
    group = DictionaryObject(group.get_object()) if group is not None else DictionaryObject()
    group[NameObject('/' + name)] = ref
    res[NameObject('/' + kind)] = group
    page[NameObject('/Resources')] = res


def over(reader, writer, chosen: list, draw, same: bool = False) -> None:
    """draw(painter, width, height, place in chosen) for each chosen page, in points from the top left, laid over the page as it is seen.
    same: every page gets the same thing, so it is drawn once for each size of page."""
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter

    app()
    views = [upright(writer.pages[i]) for i in chosen]
    key = lambda k: (round(views[k][0], 1), round(views[k][1], 1)) if same else k  # noqa: E731
    order: list = []
    for k in range(len(chosen)):
        if key(k) not in order:
            order.append(key(k))
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pdf = QPdfWriter(buf)
    pdf.setResolution(1440)                                        # 20 dots a point
    painter = None
    for q in order:
        k = next(k for k in range(len(chosen)) if key(k) == q)
        w, h, _m = views[k]
        pdf.setPageSize(QPageSize(QSizeF(w, h), QPageSize.Unit.Point, '', QPageSize.SizeMatchPolicy.ExactMatch))
        pdf.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Point)
        if painter is None:
            painter = QPainter(pdf)
        else:
            pdf.newPage()
        painter.save()
        painter.scale(20, 20)
        draw(painter, w, h, k)
        painter.restore()
    painter.end()
    buf.close()
    top, forms = PdfReader(io.BytesIO(bytes(data.data()))), {}
    for q, layer in zip(order, top.pages):
        form = DecodedStreamObject()
        form.set_data(layer.get_contents().get_data())
        lw, lh = float(layer.mediabox.width), float(layer.mediabox.height)
        form.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Form'), NameObject('/BBox'): ArrayObject([FloatObject(0), FloatObject(0), FloatObject(lw), FloatObject(lh)]),
                     NameObject('/Resources'): (layer.get('/Resources') or DictionaryObject()).get_object().clone(writer)})
        forms[q] = (writer._add_object(form.flate_encode()), lw, lh)
    for k, i in enumerate(chosen):
        ref, lw, lh = forms[key(k)]
        w, h, m = views[k]
        kx, ky = w / lw, h / lh
        lay(writer, writer.pages[i], f'q {m[0] * kx:.6f} {m[1] * kx:.6f} {m[2] * ky:.6f} {m[3] * ky:.6f} {m[4]:.4f} {m[5]:.4f} cm /CpdfOver{len(chosen)}x{k} Do Q', 'XObject', f'CpdfOver{len(chosen)}x{k}', ref)


_SHAPES: dict = {}


def shape(text: str, size: float, bold: bool) -> tuple:
    """(the words as one outline, how many of its units make a point, their width in points), made once for a watermark that is drawn two hundred times."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont, QFontMetricsF, QPainterPath

    key = (text, round(size, 2), bold)
    if key not in _SHAPES:
        f = QFont(FONT)
        f.setFamilies([FONT, 'Noto Sans CJK SC', 'Microsoft YaHei'])
        f.setPointSizeF(size * 10)
        f.setBold(bold)
        m, path = QFontMetricsF(f), QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)                  # this font's strokes lie over one another
        k = m.fontDpi() / 72 * 10
        path.addText(0, 0, f, text)
        if len(_SHAPES) > 2000:
            _SHAPES.clear()
        _SHAPES[key] = (path, k, m.horizontalAdvance(text) / k)
    return _SHAPES[key]


def letters(painter, text: str, size: float, x: float, y: float, colour: str, bold=False, align='l') -> float:
    """Words as outlines, their baseline at y: they look the same on every computer. Returns the width."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor

    path, k, w = shape(text, size, bold)
    painter.save()
    painter.translate(x - (w if align == 'r' else w / 2 if align == 'c' else 0), y)
    painter.scale(1 / k, 1 / k)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colour))
    painter.drawPath(path)
    painter.restore()
    return w


def stamp(reader, writer, chosen: list, text: str, picture: Path | None, where: str, opacity: float, size: float, colour: str) -> None:
    """A watermark in words, or a picture (a logo, a seal) on the chosen pages."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage

    app()
    img = QImage(str(picture)) if picture else None

    def draw(p, w, h, _k):
        p.setOpacity(opacity)
        if img is not None:
            iw = w * size / 100
            ih = iw * img.height() / max(1, img.width())
            edge = w * .06
            x = {'l': edge, 'r': w - iw - edge}.get(where[-1:], (w - iw) / 2)
            y = {'t': edge, 'b': h - ih - edge}.get(where[:1], (h - ih) / 2)
            p.drawImage(QRectF(x, y, iw, ih), img)
            return
        if where == 'tile':
            step = max(size * 7, 120)
            p.translate(w / 2, h / 2)
            p.rotate(-30)
            r = int((w + h) / step) + 1
            wide = shape(text, size, False)[2]
            for j in range(-r, r + 1):
                for i in range(-r, r + 1):
                    letters(p, text, size, i * (wide + size * 4) + (j % 2) * (wide / 2 + size * 2), j * step, colour, align='c')
        elif where in ('', 'c', 'mid'):
            p.translate(w / 2, h / 2)
            p.rotate(-35)
            big = size
            wide = shape(text, big, True)[2]
            if wide > w * 1.05:
                big *= w * 1.05 / wide
            letters(p, text, big, 0, big * .36, colour, True, 'c')
        else:
            edge = w * .06
            letters(p, text, size, {'l': edge, 'r': w - edge}.get(where[-1:], w / 2), edge + size * .8 if where[0] == 't' else h - edge, colour, align={'l': 'l', 'r': 'r'}.get(where[-1:], 'c'))
    over(reader, writer, chosen, draw, same=True)


def number(reader, writer, chosen: list, pattern: str, where: str, start: int, size: float, colour: str) -> None:
    total = start + len(chosen) - 1

    def draw(p, w, h, k):
        said = pattern.replace('{n}', str(start + k)).replace('{total}', str(total))
        edge = 42
        letters(p, said, size, {'l': edge, 'r': w - edge}.get(where[-1:], w / 2), 30 + size * .4 if where[0] == 't' else h - 26, colour, align={'l': 'l', 'r': 'r'}.get(where[-1:], 'c'))
    over(reader, writer, chosen, draw)


# ---- compress: every picture once, four at a time ------------------------------------------------------------------------------

def shrink(writer, quality: int, most: int) -> int:
    """JPEG pictures saved again, no larger than `most` dots on the long side. One is only changed when that makes it clearly smaller."""
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image
    from pypdf.generic import NameObject, NumberObject, StreamObject

    jobs = []
    for obj in writer._objects:
        if isinstance(obj, StreamObject) and obj.get('/Subtype') == '/Image' and obj.get('/BitsPerComponent', 8) == 8 and '/Decode' not in obj:
            filt = obj.get('/Filter')
            filt = filt[0] if isinstance(filt, list) and len(filt) == 1 else filt
            if filt == '/DCTDecode' or filt == '/FlateDecode' and obj.get('/ColorSpace') in ('/DeviceRGB', '/DeviceGray') and int(obj.get('/Width', 0)) * int(obj.get('/Height', 0)) > 40_000:
                jobs.append((obj, filt))

    def one(job):
        obj, filt = job
        try:
            if filt == '/DCTDecode':
                raw = obj._data
                im = Image.open(io.BytesIO(raw))
                if im.mode not in ('RGB', 'L') or min(im.size) < 48:
                    return None
                if max(im.size) > most:
                    im.draft(im.mode, tuple(max(1, round(v * most / max(im.size))) for v in im.size))
            else:
                raw = obj._data
                w, h = int(obj['/Width']), int(obj['/Height'])
                im = Image.frombytes('RGB' if obj['/ColorSpace'] == '/DeviceRGB' else 'L', (w, h), obj.get_data())
                if im.getcolors(256) is not None:
                    return None                                    # a drawing: a photo's compression would smear it
            if max(im.size) > most:
                k = most / max(im.size)
                im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, 'JPEG', quality=quality, optimize=True, progressive=True)
            return (im.size, im.mode, buf.getvalue()) if buf.tell() < len(raw) * .92 else None
        except Exception:  # noqa: BLE001 (an odd picture stays as it was)
            return None
    n = 0
    with ThreadPoolExecutor(4) as ex:
        for (obj, _f), got in zip(jobs, ex.map(one, jobs)):
            if got:
                (w, h), mode, data = got
                obj._data = data
                if hasattr(obj, 'decoded_self'):
                    obj.decoded_self = None
                obj[NameObject('/Width')], obj[NameObject('/Height')] = NumberObject(w), NumberObject(h)
                obj[NameObject('/Filter')] = NameObject('/DCTDecode')
                obj[NameObject('/ColorSpace')] = NameObject('/DeviceRGB' if mode == 'RGB' else '/DeviceGray')
                obj.pop('/DecodeParms', None)
                n += 1
    return n


# ---- scans: the words found go under the picture, unseen, so that the page can be searched and copied from --------------------------

SPLIT = {'氵昷': '温', '氵显': '湿', '亻介': '价', '讠己': '记', '钅肖': '销', '一顼': '一项'}


def joined(text: str) -> str:
    """Windows puts a space between any two characters it reads; Chinese has none."""
    s = re.sub(r'(?<=[⺀-鿿＀-￯、-〿“”‘’]) (?=\S)|(?<=\S) (?=[⺀-鿿＀-￯、-〿“”‘’])', '', text)
    for a, b in SPLIT.items():
        s = s.replace(a, b)
    return re.sub(r'(?<=\d) ?([．：]) ?(?=\d)', lambda m: {'．': '.', '：': ':'}[m.group(1)], s)


def unseen(writer, found: list) -> int:
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject

    n = lambda v: NameObject('/' + v)  # noqa: E731
    down = writer._add_object(DictionaryObject({n('Type'): n('Font'), n('Subtype'): n('CIDFontType0'), n('BaseFont'): n('STSong-Light'), n('DW'): NumberObject(1000),
        n('CIDSystemInfo'): DictionaryObject({n('Registry'): TextStringObject('Adobe'), n('Ordering'): TextStringObject('GB1'), n('Supplement'): NumberObject(4)}),
        n('FontDescriptor'): writer._add_object(DictionaryObject({n('Type'): n('FontDescriptor'), n('FontName'): n('STSong-Light'), n('Flags'): NumberObject(6), n('FontBBox'): ArrayObject([NumberObject(v) for v in (-25, -254, 1000, 880)]),
                                                                  n('ItalicAngle'): NumberObject(0), n('Ascent'): NumberObject(880), n('Descent'): NumberObject(-120), n('CapHeight'): NumberObject(880), n('StemV'): NumberObject(93)}))}))
    font = writer._add_object(DictionaryObject({n('Type'): n('Font'), n('Subtype'): n('Type0'), n('BaseFont'): n('STSong-Light'), n('Encoding'): n('UniGB-UTF16-H'), n('DescendantFonts'): ArrayObject([down])}))
    count = 0
    for i, lines in found:
        page = writer.pages[i]
        w, h, m = upright(page)
        ops = ['q ' + ' '.join(f'{v:.4f}' for v in m) + ' cm BT 3 Tr']
        for text, x0, y0, x1, y1 in lines:
            said = joined(text)
            if not said:
                continue
            count += len(re.findall(r'[一-鿿]|[A-Za-z0-9]+', said))
            size = max(3.0, (y1 - y0) * h * .92)
            ops.append(f'/OcrF {size:.2f} Tf {max(5, (x1 - x0) * w / (len(said) * size) * 100):.1f} Tz 1 0 0 1 {x0 * w:.2f} {(1 - y1) * h + size * .12:.2f} Tm <{said.encode("utf-16-be").hex()}> Tj')
        lay(writer, page, '\n'.join(ops) + '\nET Q', 'Font', 'OcrF', font)
    return count
