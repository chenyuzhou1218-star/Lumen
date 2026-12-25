"""What CodeDeck promises: files other programs open, pictures that are not stretched, titles that are titles, charts that are charts, and plain words when
something is wrong. No browser is needed: `python -m unittest discover -s tests` with any Python that has Pillow."""
from __future__ import annotations

import io
import json
from pathlib import Path
import posixpath
import re
import sys
import tempfile
import unittest
import zipfile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'kit'), str(ROOT)]

from PIL import Image  # noqa: E402

import deckcharts  # noqa: E402
import deckpage  # noqa: E402
import docx  # noqa: E402
import layout  # noqa: E402
import markdown  # noqa: E402
import measure  # noqa: E402
import pptx  # noqa: E402
import samples  # noqa: E402

P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def whole(test: unittest.TestCase, path: Path) -> dict:
    """Every part is XML that parses, every relationship leads somewhere, every part has a type. Returns {name: root}."""
    roots = {}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        test.assertEqual(len(names), len(z.namelist()), 'a part is in the file twice')
        for n in names:
            if n.endswith(('.xml', '.rels')):
                roots[n] = ET.fromstring(z.read(n))
        types = roots['[Content_Types].xml']
        plain = {e.get('Extension') for e in types if e.tag.endswith('Default')}
        named = {e.get('PartName').lstrip('/') for e in types if e.tag.endswith('Override')}
        test.assertLessEqual(named, names, 'a type for a part that is not there')
        for n in names - {'[Content_Types].xml'}:
            test.assertTrue(n in named or n.rsplit('.', 1)[-1] in plain, f'{n} has no type')
        for n, root in roots.items():
            if n.endswith('.rels'):
                base = posixpath.dirname(posixpath.dirname(n))
                for r in root:
                    if r.get('TargetMode') != 'External':
                        test.assertIn(posixpath.normpath(posixpath.join(base, r.get('Target'))).lstrip('/'), names, f'{n} points nowhere')
    return roots


class Deck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='演示 ')
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def make(self, slides: list, **more) -> tuple:
        made = deckpage.compose(self.dir, {'title': '标题', 'slides': slides, **more})
        book = pptx.Book(made['theme'], made['font'], '标题')
        for i, p in enumerate(made['pages'], 1):
            book.add(i, p['slide'].get('kind', 'points'), p['bg'], p['things'], p['slide'].get('notes', ''))
        path = self.dir / '成品.pptx'
        book.save(path, len(made['pages']))
        return made, whole(self, path), path

    def test_every_kind_in_every_theme(self):
        for theme in layout.THEMES:
            made, roots, _path = self.make([{'kind': k, **samples.ZH[k], 'notes': '要说的话'} for k in layout.KINDS], theme=theme)
            self.assertEqual(len(made['pages']), len(layout.KINDS))
            self.assertFalse([p['warnings'] for p in made['pages'] if any('放不下' in w for w in p['warnings'])], theme)
            html = deckpage.deck_html(made, '标题')
            self.assertEqual(html.count('<section'), len(layout.KINDS))
            self.assertIn('要说的话', ''.join(ET.tostring(roots['ppt/notesSlides/notesSlide1.xml'], 'unicode')))

    def test_the_title_is_the_title(self):
        """Outline view, screen readers and a changed layout all need the title in the title's own place."""
        for kind in layout.KINDS:
            _m, roots, _p = self.make([{'kind': kind, **samples.ZH[kind]}])
            holders = [ph.get('type') for ph in roots['ppt/slides/slide1.xml'].iter(P + 'ph')]
            self.assertTrue({'title', 'ctrTitle'} & set(holders), kind)

    def test_a_chart_stays_a_chart(self):
        for kind in deckcharts.TYPES:
            values = [3, 5, 2] if kind in ('donut', 'pie', 'waterfall') else {'去年': [3, 5, 2], '今年': [4, 6, 3]}
            _m, roots, path = self.make([{'kind': 'chart', 'title': '图', 'chart': {'type': kind, 'labels': ['一', '二', '三'], 'values': values, 'unit': '%'}}])
            self.assertIn('ppt/charts/chart1.xml', roots, kind)
            with zipfile.ZipFile(path) as z:
                self.assertFalse([n for n in z.namelist() if n.startswith('ppt/media/')], 'a chart must not be a picture')
                with zipfile.ZipFile(io.BytesIO(z.read('ppt/embeddings/Microsoft_Excel_Sheet1.xlsx'))) as book:
                    self.assertIn('三', book.read('xl/worksheets/sheet1.xml').decode())

    def test_pictures_are_cropped_not_stretched(self):
        Image.new('RGB', (400, 100), 'red').save(self.dir / '宽.png')
        _m, roots, _p = self.make([{'kind': 'image', 'title': '图', 'image': '宽.png'}])
        pic = next(roots['ppt/slides/slide1.xml'].iter(P + 'pic'))
        crop, ext = next(pic.iter(A + 'srcRect')), next(pic.iter(A + 'ext'))
        shown = 400 * (1 - (int(crop.get('l')) + int(crop.get('r'))) / 100000) / 100
        self.assertAlmostEqual(shown, int(ext.get('cx')) / int(ext.get('cy')), delta=.02)

    def test_any_picture_a_person_has(self):
        im = Image.new('RGB', (300, 200), 'green')
        exif = im.getexif()
        exif[0x0112] = 6
        im.save(self.dir / '躺着.jpg', exif=exif)
        im.save(self.dir / '新.webp')
        im.convert('CMYK').save(self.dir / '印刷.jpg')
        (self.dir / '坏.jpg').write_bytes(b'not a picture')
        made, _r, path = self.make([{'kind': 'image', 'title': n, 'image': n} for n in ('躺着.jpg', '新.webp', '印刷.jpg', '坏.jpg', '没有.png')])
        with zipfile.ZipFile(path) as z:
            media = [n for n in z.namelist() if n.startswith('ppt/media/')]
            self.assertEqual(len(media), 3)
            self.assertTrue(all(n.endswith(('.jpg', '.png')) for n in media))
            self.assertTrue(all(Image.open(io.BytesIO(z.read(n))).mode == 'RGB' for n in media))
        self.assertEqual(next(t['pixels'] for t in made['pages'][0]['things'] if t['kind'] == 'image'), (200, 300))
        self.assertIn('打不开', made['pages'][3]['warnings'][0])
        self.assertIn('缺图片', made['pages'][4]['warnings'][0])

    def test_long_words_get_smaller_and_are_never_cut_quietly(self):
        long = '我们在十二个城市做了三个月的试点，发现复购率最高的不是价格最低的门店，而是配送最准时的门店'
        made, _r, _p = self.make([{'kind': 'points', 'title': long, 'points': [long] * 6}])
        title = next(t for t in made['pages'][0]['things'] if t.get('role') == 'title')
        self.assertLessEqual(measure.height(title['paras'], title['w']), title['h'] + 1)
        self.assertFalse(made['pages'][0]['warnings'])
        made, _r, _p = self.make([{'kind': 'points', 'title': '太多', 'points': [long * 3] * 8}])
        self.assertIn('放不下', made['pages'][0]['warnings'][0])

    def test_a_long_table_goes_on(self):
        rows = [['日期', '金额']] + [[f'第 {i} 天', f'{i * 37:,}'] for i in range(30)] + [['合计', '16,095']]
        made, _r, _p = self.make([{'kind': 'table', 'title': '流水', 'rows': rows}])
        self.assertEqual(len(made['pages']), 3)
        tables = [t for p in made['pages'] for t in p['things'] if t['kind'] == 'table']
        self.assertEqual(sum(len(t['rows']) - 1 for t in tables), 31)
        self.assertTrue(all(t['rows'][0] == ['日期', '金额'] and t['right'] == [False, True] for t in tables))
        self.assertTrue(tables[-1]['total'])

    def test_wrong_input_is_said_in_words(self):
        for slides, words in (([{'kind': 'chart', 'chart': {'labels': ['一', '二'], 'values': [1]}}], '对不上'), ([{'kind': 'chart', 'chart': {'labels': ['一'], 'values': ['很多']}}], '不是数字'), ([{'kind': 'nope'}], 'nope'), ([], '还没有页面')):
            with self.assertRaises(deckpage.Stop) as e:
                deckpage.compose(self.dir, {'slides': slides})
            self.assertIn(words, str(e.exception))
        (self.dir / 'deck.json').write_text('{"title": "a",\n "slides": [}', encoding='utf-8')
        with self.assertRaises(deckpage.Stop) as e:
            deckpage.read_json(self.dir / 'deck.json')
        self.assertIn('第 2 行', str(e.exception))

    def test_the_window_draws_what_it_can(self):
        """One wrong page must not blank the others while a person is typing."""
        r = deckpage.preview(self.dir, json.dumps({'slides': [{'kind': 'title', 'title': '好的'}, {'kind': 'chart', 'title': '坏的', 'chart': {}}, {'kind': 'numbers', 'title': '写错', 'numbers': 'x'}]}))
        self.assertEqual([s['from'] for s in r['slides']], [0, 1, 2])
        self.assertIn('这一页还画不出来', r['slides'][1]['html'])
        self.assertFalse(deckpage.preview(self.dir, '{')['slides'])

    def test_marks_and_odd_characters(self):
        _m, roots, _p = self.make([{'kind': 'points', 'title': 'A & B <c> "引号"', 'points': ['**重点** 和 [链接](https://example.com/?a=1&b=2)', '控制符\x0b在这里', '表情 🎉']}])
        rel = [r for r in roots['ppt/slides/_rels/slide1.xml.rels'] if r.get('TargetMode') == 'External']
        self.assertEqual(rel[0].get('Target'), 'https://example.com/?a=1&b=2')

    def test_titles_break_where_a_person_would(self):
        self.assertEqual(measure.tidy('山野咖啡 2026 年度经营汇报', 58, 640), '山野咖啡 2026\n年度经营汇报')
        self.assertEqual(measure.tidy('短标题', 58, 640), '短标题')


class Document(unittest.TestCase):
    def test_markdown(self):
        b = markdown.parse('1. 甲\n2. 乙\n   - 小一\n   - 小二\n3. 丙\n\n1. 另一个\n\n- [x] 做完\n- [ ] 没做\n\n见[网站](https://a.b/c)，**很*重*要**，`代码`。')
        self.assertEqual([(i['level'], i['ordered']) for i in b[0]['items']], [(0, True), (0, True), (1, False), (1, False), (0, True)])
        self.assertEqual(b[1]['items'][0]['at'], 1)
        self.assertEqual([i['task'] for i in b[2]['items']], [True, False])
        self.assertEqual([p['link'] for p in b[3]['inline'] if p.get('link')], ['https://a.b/c'])
        self.assertTrue(any(p.get('bold') and p.get('italic') for p in b[3]['inline']))
        self.assertEqual(markdown.parse('| a | b |\n|---|--:|\n| 1 | 2 | 3 |\n| 4 |')[0]['align'], ['left', 'right'])

    def test_word_file(self):
        info, text = markdown.front('---\ntitle: 手册\nauthor: 周雨\ncover: 是\ntoc: 是\n---\n# 手册\n\n## 一\n\n1. 甲\n2. 乙\n\n字\n\n1. 从头\n\n### 二\n\n| 甲 | 乙 |\n|---|---|\n| 1 | 2 |\n\n[网站](https://example.com)\n')
        blocks = markdown.parse(text)
        with tempfile.TemporaryDirectory(prefix='文档 ') as d:
            path = Path(d) / '手册.docx'
            docx.write_docx(path, blocks, '手册', layout.THEMES['清爽'], '微软雅黑', info, {}, {0: 3, 1: 4})
            roots = whole(self, path)
        doc = roots['word/document.xml']
        styles = [s.get(W + 'val') for s in doc.iter(W + 'pStyle')]
        self.assertIn('Heading1', styles)
        self.assertIn('TOC2', styles)
        self.assertEqual(len({n.get(W + 'val') for n in doc.iter(W + 'numId')}), 2, 'the second list must start again at 1')
        self.assertTrue(list(doc.iter(W + 'tblHeader')))
        known = {s.get(W + 'styleId') for s in roots['word/styles.xml'].iter(W + 'style')}
        self.assertLessEqual(set(styles), known)
        self.assertIn('15', [c.get(W + 'val') for c in roots['word/settings.xml'].iter(W + 'compatSetting')], 'Word would say 兼容模式')


if __name__ == '__main__':
    unittest.main()
