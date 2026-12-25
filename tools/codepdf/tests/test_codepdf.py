"""What CodePDF promises. `python -m unittest discover -s tests` with a Python that has Pillow and PySide6 (pypdf is in libs)."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'libs')]

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import aes  # noqa: E402
import codepdf as core  # noqa: E402
import more  # noqa: E402

pypdf = core.pypdf()


def seen(pdf: Path, page: int = 0, width: int = 600):
    """The page as a person sees it, or None where this Python cannot draw a PDF."""
    try:
        from PySide6.QtCore import QSize
        from PySide6.QtPdf import QPdfDocument  # noqa: F401
    except ImportError:
        return None
    doc = core.qpdf(pdf)
    s = doc.pagePointSize(page)
    im = doc.render(page, QSize(width, round(width * s.height() / s.width())))
    im = im.convertToFormat(im.Format.Format_RGBA8888)
    out = Image.frombytes('RGBA', (im.width(), im.height()), bytes(im.constBits())[:im.sizeInBytes()], 'raw', 'RGBA', im.bytesPerLine())
    back = Image.new('RGBA', out.size, 'white')
    back.alpha_composite(out)
    return back.convert('RGB')


class Case(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix='文件 ')
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def go(self, tool: str, **a) -> dict:
        r = core.run(tool, {**a, 'out': str(self.dir / '成品')})
        for f in r['files']:
            self.assertTrue(Path(f).is_file())
        return r

    def book(self, pages: int = 5, name: str = '书.pdf', rotate: int = 0) -> Path:
        w = pypdf.PdfWriter()
        for i in range(pages):
            p = w.add_blank_page(300, 400)
            if rotate:
                p.rotate(rotate)
        with open(self.dir / name, 'wb') as f:
            w.write(f)
        return self.dir / name

    def says(self, words: str, tool: str, **a):
        with self.assertRaises(core.Stop) as e:
            self.go(tool, **a)
        self.assertIn(words, str(e.exception))


class Photos(Case):
    def test_photos_go_in_as_they_are_and_the_right_way_up(self):
        """Left half red, right half blue, taken with the camera turned: the page must show red on top."""
        im = Image.new('RGB', (1200, 800), 'blue')
        im.paste('red', (0, 0, 600, 800))
        for i in range(0, 1200, 7):                      # enough detail to be a photo and not a drawing
            for j in range(0, 800, 31):
                im.putpixel((i, j), (i % 256, j % 256, 90))
        exif = im.getexif()
        exif[0x0112] = 6
        im.save(self.dir / '1.jpg', exif=exif, quality=92)
        im.save(self.dir / '2.png')
        (self.dir / '3.jpg').write_bytes(b'no picture')
        r = self.go('images', files=[str(self.dir)], size='A4', margin='0')
        self.assertIn('3.jpg', r['warnings'][0])
        book = pypdf.PdfReader(r['files'][0])
        self.assertEqual(len(book.pages), 2)
        raw = book.pages[0]['/Resources']['/XObject']['/I'].get_object()._data
        self.assertEqual(raw, (self.dir / '1.jpg').read_bytes(), 'the camera\'s own bytes, not squeezed again')
        page = seen(Path(r['files'][0]))
        if page:
            top, low = page.getpixel((300, 60)), page.getpixel((300, page.height - 60))
            self.assertGreater(top[0], 180, top)
            self.assertGreater(low[2], 180, low)
        self.says('打不开', 'images', files=[str(self.dir / '3.jpg')])


class Passwords(Case):
    def test_aes_is_aes(self):
        key, plain = bytes(range(32)), bytes.fromhex('00112233445566778899aabbccddeeff')
        want = bytes.fromhex('8ea2b7ca516745bfeafc49904b496089')            # FIPS 197, C.3
        for f in (aes._run, aes._plain):
            self.assertEqual(f('ecb', key, None, plain, True), want)
            self.assertEqual(f('ecb', key, None, want, False), plain)
            long, iv = bytes(range(256)) * 3, bytes(range(16))
            self.assertEqual(f('cbc', key[:16], iv, f('cbc', key[:16], iv, long, True), False), long)
        self.assertEqual(aes._run('cbc', key, iv, long, True), aes._plain('cbc', key, iv, long, True))

    def test_lock_and_unlock(self):
        source = self.book()
        locked = self.go('lock', file=str(source), password='山野2026', allow='read')['files'][0]
        self.assertEqual(pypdf.PdfReader(locked).trailer['/Encrypt']['/V'], 5, 'AES-256')
        self.says('有密码', 'merge', files=[str(source), locked])
        self.says('密码不对', 'unlock', file=locked, password='猜的')
        opened = self.go('unlock', file=locked, password='山野2026')['files'][0]
        self.assertEqual(len(pypdf.PdfReader(opened).pages), 5)
        self.says('至少', 'lock', file=str(source), password='1')


class Pages(Case):
    def test_merge_keeps_a_bookmark_for_each(self):
        r = self.go('merge', files=[str(self.book(2, '合同.pdf')), str(self.book(3, '附件.pdf'))])
        self.assertEqual([x.title for x in pypdf.PdfReader(r['files'][0]).outline], ['合同', '附件'])

    def test_marks_and_numbers(self):
        for turn in (0, 90):
            source = self.book(4, f'{turn}.pdf', turn)
            Image.new('RGBA', (80, 80), (220, 0, 0, 255)).save(self.dir / '章.png')
            a = self.go('stamp', file=str(source), image=str(self.dir / '章.png'), where='br', pages='2-3')['files'][0]
            b = self.go('number', file=str(source), style='pageof', skip='1', where='bc')['files'][0]
            c = self.go('stamp', file=str(source), text='内部资料', where='tile')['files'][0]
            self.assertEqual([len(pypdf.PdfReader(x).pages) for x in (a, b, c)], [4, 4, 4])
            page = seen(Path(a), 1)
            if page:
                w, h = page.size
                self.assertEqual(w > h, turn == 90)
                self.assertGreater(page.getpixel((int(w * .84), int(h * .9 if h > w else h * .85)))[0], 190)
                self.assertEqual(page.getpixel((int(w * .84), int(h * .9 if h > w else h * .85)))[1] < 90, True, 'the seal is at the lower right of the page as it is seen')
                self.assertEqual(seen(Path(a), 0).getextrema(), ((255, 255),) * 3, 'a page not named stays clean')
                foot = seen(Path(b), 1).crop((0, int(h * .85), w, h)).convert('L')
                self.assertLess(foot.getextrema()[0], 170)
                self.assertEqual(seen(Path(b), 0).convert('L').getextrema(), (255, 255), 'the cover has no number')
        self.says('水印文字', 'stamp', file=str(source))
        self.says('{n}', 'number', file=str(source), style='第几页')

    def test_hundreds_of_pages(self):
        source, t = self.book(400), time.time()
        self.assertEqual(len(self.go('split', file=str(source), mode='every', n=50)['files']), 8)
        self.go('number', file=str(source))
        self.assertLess(time.time() - t, 25)

    def test_broken_files(self):
        (self.dir / '空.pdf').write_bytes(b'')
        self.says('打不开', 'rotate', file=str(self.dir / '空.pdf'), by='90')
        self.says('页码看不懂', 'pick', file=str(self.book()), pages='9-12', do='keep')


class Letters(unittest.TestCase):
    def test_strokes_that_overlap_do_not_make_holes(self):
        """思源黑体 as a variable font draws 田 with strokes over one another; counted even-odd, the crossings came out white."""
        from PySide6.QtCore import QPointF, Qt
        more.app()
        path, k, w = more.shape('十', 40, True)
        self.assertEqual(path.fillRule(), Qt.FillRule.WindingFill)
        box = path.boundingRect()
        self.assertTrue(path.contains(QPointF(box.center().x(), box.top() + box.height() * .38)))


class OtherReader(unittest.TestCase):
    """Lumen's own Qt has no PDF module: pages are drawn by Windows (or poppler) and words read by pypdf, and nobody notices."""

    def test_the_same_pages_and_words_without_qts_pdf_module(self):



        with tempfile.TemporaryDirectory() as tmp:
            code = ("import sys, json; sys.path[:0] = [sys.argv[1], sys.argv[1] + '/libs']\n"
                    "from PySide6.QtGui import QGuiApplication, QPdfWriter, QPainter, QPageSize\nfrom PySide6.QtCore import QSize\n"
                    "app = QGuiApplication([]); w = QPdfWriter(sys.argv[2]); w.setPageSize(QPageSize(QPageSize.PageSizeId.A5)); p = QPainter(w); p.drawText(900, 900, 'Hello page'); w.newPage(); p.fillRect(0, 0, 9000, 9000, 0xff2266); p.end(); del p, w\n"
                    "import otherpdf; from pathlib import Path; d = otherpdf.Reader(Path(sys.argv[2])); im = d.render(1, QSize(300, 426))\n"
                    "print(json.dumps([d.pageCount(), round(d.pagePointSize(0).width()), 'Hello' in d.getAllText(0).text(), im.width(), im.pixelColor(60, 60).red(), otherpdf.Reader(Path(sys.argv[0])).pageCount()]))")
            job = Path(tmp) / 'job.py'
            job.write_text(code, encoding='utf-8')
            out = subprocess.run([sys.executable, str(job), str(ROOT), str(Path(tmp) / 'two.pdf')], capture_output=True, text=True, env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen', 'QT_QPA_FONTDIR': os.path.join(os.environ.get('WINDIR', ''), 'Fonts') if os.name == 'nt' else ''}, timeout=120)
            self.assertTrue(out.stdout.strip(), out.stderr[-600:])
            pages, width, words, w, red, broken = json.loads(out.stdout.strip().splitlines()[-1])
            self.assertEqual((pages, width, words, broken), (2, 420, True, 0))
            if os.name == 'nt' or shutil.which('pdftoppm'):  # nothing draws them on a Mac this way: Lumen's Qt has its PDF module there
                self.assertEqual(w, 300)
                self.assertGreater(red, 200)


class Smaller(Case):
    def test_photos_shrink_and_the_rest_stays(self):
        import random
        r = random.Random(1)
        im = Image.effect_noise((1800, 1200), 60).convert('RGB')
        d = ImageDraw.Draw(im)
        for _ in range(60):
            x, y = r.randrange(1800), r.randrange(1200)
            d.ellipse((x, y, x + 200, y + 160), fill=tuple(r.randrange(256) for _ in range(3)))
        for i in range(4):
            im.rotate(i * 90, expand=True).save(self.dir / f'{i}.jpg', quality=96)
        source = Path(self.go('images', files=[str(self.dir)])['files'][0])
        before = source.read_bytes()
        small = Path(self.go('compress', file=str(source), level='strong')['files'][0])
        self.assertLess(small.stat().st_size, len(before) * .4)
        self.assertEqual(source.read_bytes(), before)
        page = seen(small)
        if page:
            self.assertGreater(len(page.getcolors(1 << 20) or range(9999)), 1000, 'the pictures are still there')


class Scans(Case):
    def test_words_out_of_a_scan(self):
        import winocr
        if not any(x.startswith('zh') for x in winocr.languages()):
            self.skipTest('this system cannot read Chinese')
        im = Image.new('L', (1240, 1754), 250)
        font = ImageFont.truetype(next(f for f in ('C:/Windows/Fonts/NotoSansSC-VF.ttf', '/System/Library/Fonts/STHeiti Medium.ttc') if Path(f).is_file()), 46)
        d = ImageDraw.Draw(im)
        for i, line in enumerate(('山野咖啡采购合同', '甲方：山野咖啡有限公司', '合同金额 12800 元')):
            d.text((160, 220 + i * 120), line, font=font, fill=20)
        im.save(self.dir / '扫描.pdf', resolution=150)
        r = self.go('ocr', file=str(self.dir / '扫描.pdf'))
        pdf, text = (Path(f) for f in r['files'])
        self.assertIn('采购合同', text.read_text(encoding='utf-8'))
        self.assertIn('采购合同', pypdf.PdfReader(pdf).pages[0].extract_text().replace(' ', ''))
        if seen(pdf):
            a, b = (seen(p).convert('L') for p in (self.dir / '扫描.pdf', pdf))
            self.assertEqual(a.tobytes(), b.tobytes(), 'the page looks exactly as before')


if __name__ == '__main__':
    unittest.main()
