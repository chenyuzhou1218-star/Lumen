"""What went wrong once, kept from coming back. `python -m unittest discover -s tests` with a Python that has Pillow and PySide6."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
import zipfile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

import kit  # noqa: E402
from kit import Stop  # noqa: E402
from plugins import create, dev, files, qr, science, words  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix='小插件 ')
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name) / '输入'
        self.out = Path(t.name) / '成品'
        self.dir.mkdir()
        self.out.mkdir()

    def says(self, words_: str, f, a: dict):
        with self.assertRaises(Stop) as e:
            f(a, self.out)
        self.assertIn(words_, str(e.exception))


class Dev(Case):
    def test_a_regex_that_never_ends_is_stopped(self):
        t = time.time()
        self.says('重复里套重复', dev.regex_try, {'pattern': '(a+)+$', 'text': 'a' * 32 + '!'})
        self.assertLess(time.time() - t, dev.SLOW + 4)
        r = dev.regex_try({'pattern': r'(?P<年>\d{4})-(\d\d)', 'text': '从 2026-12 到 2027-01', 'replace': r'\2/$1'}, self.out)
        self.assertEqual(r['table'][1][:3], ['2–9', '2026-12', '2026'])
        self.assertIn('替换后：从 12/2026 到 01/2027', r['lines'])

    def test_tables_in_any_encoding_and_to_excel(self):
        rows = [['编号', '日期', '金额', '备注'], ['0012', '2026-12-23', '1200.50', '好的'], ['0013', '2026/1/5', '-3', '']]
        for code, mark in (('gbk', ','), ('utf-8-sig', ';'), ('utf-16', '\t')):
            p = self.dir / '表.csv'
            with open(p, 'w', encoding=code, newline='') as f:
                csv.writer(f, delimiter=mark).writerows(rows)
            made = Path(dev.convert({'file': str(p), 'to': 'json'}, self.out)['files'][0])
            self.assertEqual(json.loads(made.read_text(encoding='utf-8'))[0]['备注'], '好的')
        book = Path(dev.convert({'file': str(p), 'to': 'xlsx'}, self.out)['files'][0])
        with zipfile.ZipFile(book) as z:
            sheet = z.read('xl/worksheets/sheet1.xml').decode()
            [ET.fromstring(z.read(n)) for n in z.namelist()]
        self.assertIn('0012</t>', sheet, 'a code keeps its zeros')
        self.assertIn('<v>1200.50</v>', sheet)
        self.assertIn('s="2"><v>46379</v>', sheet, 'a date is a date')
        self.assertEqual(dev._parse(book)[0]['编号'], '0012')

    def test_files_that_are_not_what_they_say(self):
        (self.dir / '假.xlsx').write_bytes(b'PK broken')
        (self.dir / '空.csv').write_bytes(b'')
        (self.dir / '空.db').write_bytes(b'')
        self.says('不是能打开的 Excel', dev.convert, {'file': str(self.dir / '假.xlsx'), 'to': 'csv'})
        self.says('是空的', dev.shape, {'file': str(self.dir / '空.csv')})
        self.says('不是数据库', dev.db_look, {'file': str(self.dir / '空.db')})

    def test_every_wrong_line_is_named(self):
        self.says('有 2 行看不懂：第 2 行', dev.api_test, {'requests': 'GET http://127.0.0.1:9/ 200\nGET not a url\nZ what'})


class Pictures(Case):
    def test_folders_inside_bad_files_and_same_names(self):
        (self.dir / '里面').mkdir()
        im = Image.new('RGB', (900, 600), 'red')
        exif = im.getexif()
        exif[0x0112] = 6
        im.save(self.dir / '里面' / '横.jpg', exif=exif)
        im.save(self.dir / 'a.jpg')
        im.save(self.dir / 'a.png')
        im.convert('CMYK').save(self.dir / '印刷.jpg')
        (self.dir / '坏.jpg').write_bytes((self.dir / 'a.jpg').read_bytes()[:700])
        before = {p: p.read_bytes() for p in self.dir.rglob('*.*')}
        r = files.image_batch({'folder': str(self.dir), 'width': 300, 'format': 'jpg', 'watermark': '© 水印'}, self.out)
        self.assertEqual(len(r['files']), 4)
        self.assertEqual(len(set(r['files'])), 4, 'a.jpg and a.png must not become one file')
        self.assertIn('坏.jpg', r['warnings'][0])
        with Image.open(self.out / '里面' / '横.jpg') as im:
            self.assertEqual(im.size, (300, 450))
        self.assertEqual(before, {p: p.read_bytes() for p in self.dir.rglob('*.*')}, 'the originals are never touched')
        r = files.image_sheet({'folder': str(self.dir), 'columns': 3}, self.out)
        self.assertIn('5 张图', r['lines'][0])


class Science(Case):
    def test_calc(self):
        r = science.calc({'text': 'a = 12.5\nround(a / 7, 3)\n1/0\nsqrt(-1)\n10!\n200 * 15%\n1/3 + 1/6'}, self.out)
        text = '\n'.join(r['lines'])
        for want in ('1.786', '3628800', '=  30', '=  1/2'):
            self.assertIn(want, text)
        self.assertEqual(len(r['warnings']), 2)

    def test_units_put_together(self):
        for v, a, b, want in ((72, '千米/小时', '米/秒', '= 20 '), (1, 'g/cm3', 'kg/m3', '= 1000 '), (1, '平方米', '平方厘米', '= 10000 '), (100, 'km/h', '英里每小时', '= 62.13')):
            self.assertIn(want, science.units({'value': v, 'from': a, 'to': b}, self.out)['lines'][0])
        self.says('不是同一种量', science.units, {'value': 1, 'from': '斤', 'to': '米'})


def read_back(m: list) -> str:
    """The code read from its modules, not from the program that wrote it: mask, zigzag, blocks, bytes."""
    n = len(m)
    v = (n - 17) // 4
    fmt = sum(m[r][c] << i for i, (r, c) in enumerate([(0, 8), (1, 8), (2, 8), (3, 8), (4, 8), (5, 8), (7, 8), (8, 8), (8, 7), (8, 5), (8, 4), (8, 3), (8, 2), (8, 1), (8, 0)])) ^ 0x5412
    level, mask = {1: 'L', 0: 'M', 3: 'Q', 2: 'H'}[fmt >> 13], (fmt >> 10) & 7
    used = [[False] * n for _ in range(n)]
    for r in range(n):
        for c in range(n):
            if r == 6 or c == 6 or (r < 9 and c < 9) or (r < 9 and c >= n - 8) or (r >= n - 8 and c < 9) or (v >= 7 and ((r < 6 and n - 11 <= c < n - 8) or (c < 6 and n - 11 <= r < n - 8))):
                used[r][c] = True
    pos = qr.ALIGN[v]
    for r in pos:
        for c in pos:
            if (r, c) not in ((6, 6), (6, n - 7), (n - 7, 6)):
                for i in range(-2, 3):
                    for j in range(-2, 3):
                        used[r + i][c + j] = True
    flip = [lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0, lambda r, c: (r + c) % 3 == 0, lambda r, c: (r // 2 + c // 3) % 2 == 0, lambda r, c: r * c % 2 + r * c % 3 == 0,
            lambda r, c: (r * c % 2 + r * c % 3) % 2 == 0, lambda r, c: ((r + c) % 2 + r * c % 3) % 2 == 0][mask]
    bits, c, up = [], n - 1, True
    while c > 0:
        c -= c == 6
        for r in (range(n - 1, -1, -1) if up else range(n)):
            for x in (c, c - 1):
                if not used[r][x]:
                    bits.append(m[r][x] ^ flip(r, x))
        c, up = c - 2, not up
    data = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) - 7, 8)]
    ec, groups = qr.LEVELS[level][v]
    sizes = [size for count, size in groups for _ in range(count)]
    blocks, at = [[] for _ in sizes], 0
    for i in range(max(sizes)):
        for b, size in zip(blocks, sizes):
            if i < size:
                b.append(data[at])
                at += 1
    for b in blocks:
        assert qr._rs(b, ec) == [data[at + blocks.index(b) + k * len(blocks)] for k in range(ec)]
    flat = ''.join(f'{x:08b}' for b in blocks for x in b)
    assert flat[:4] == '0100'
    k = 8 if v < 10 else 16
    size = int(flat[4:4 + k], 2)
    return bytes(int(flat[4 + k + i * 8:12 + k + i * 8], 2) for i in range(size)).decode('utf-8')


class QR(Case):
    def test_the_tables_agree_with_the_standard(self):
        for level in 'LMQH':
            for v in range(1, 41):
                ec, groups = qr.LEVELS[level][v]
                self.assertEqual(sum(n * (d + ec) for n, d in groups), qr.TOTAL[v], (level, v))
        self.assertEqual([qr.TOTAL[v] for v in (1, 7, 15, 32, 40)], [26, 196, 655, 2465, 3706])
        self.assertEqual(sum(n * d for n, d in qr.LEVELS['L'][40][1]), 2956)
        self.assertEqual((qr.ALIGN[7], qr.ALIGN[32], qr.ALIGN[40]), ([6, 22, 38], [6, 34, 60, 86, 112, 138], [6, 30, 58, 86, 114, 142, 170]))

    def test_what_is_written_can_be_read(self):
        for text, level in (('https://example.com', 'M'), ('山野咖啡 ☕ ' * 9, 'Q'), ('BEGIN:VCARD\nFN:周雨\nEND:VCARD', 'H'), ('x' * 900, 'L')):
            self.assertEqual(read_back(qr.encode(text, level)), text)

    def test_many_at_once(self):
        r = qr.batch({'text': '1号桌|https://a.b/1\n1号桌|https://a.b/2\n少了内容'}, self.out)
        self.assertEqual(sorted(p.name for p in self.out.glob('*.png')), ['1号桌.png', '1号桌_2.png'])
        self.assertIn('第 3 行', r['warnings'][0])


class Create(Case):
    def test_a_logo_uses_only_fonts_that_may_be_sold(self):
        import draw
        self.assertEqual(draw.FAMILY, 'Noto Sans SC')
        self.assertNotIn('YaHei', (ROOT / 'plugins' / 'create.py').read_text(encoding='utf-8'))
        r = create.logo({'name': '山野咖啡', 'palette': '森林'}, self.out)
        names = {Path(f).name for f in r['files']}
        self.assertLessEqual({'logo-lockup.svg', 'logo-lockup.pdf', 'logo-lockup-black.svg', 'logo-lockup-white.svg', 'logo-guide.pdf'}, names)
        for svg in self.out.glob('*.svg'):
            text = svg.read_text(encoding='utf-8')
            self.assertNotIn('<text', text, 'letters must be outlines')
            ET.fromstring(text)
        black = (self.out / 'logo-lockup-black.svg').read_text(encoding='utf-8')
        self.assertLessEqual({c for c in __import__('re').findall(r'#[0-9a-f]{6}', black)}, {'#111111', '#ffffff'})

    def test_colours_in_any_spelling(self):
        for v in ('#2F6FED', '2f6fed', 'rgb(47, 111, 237)', 'rgb（47，111，237）'):
            self.assertEqual(kit.colour(v), '#2f6fed')
        self.says('看不懂', create.palette, {'base': '蓝蓝的'})
        create.palette({'base': 'navy'}, self.out)
        self.assertEqual((self.out / 'palette.ase').read_bytes()[:4], b'ASEF')


class Words(Case):
    def test_one_sentence_is_one_finding(self):
        p = self.dir / '书.txt'
        p.write_text('第一章 雨\n' + '远处的渡口还亮着一盏灯，像是有人在等。他走了。\n' * 8, encoding='utf-8')
        said = [w for w in words.book_check({'file': str(p)}, self.out)['warnings'] if '反复' in w][0]
        self.assertEqual(said.count('（8）'), 1, said)


if __name__ == '__main__':
    unittest.main()
