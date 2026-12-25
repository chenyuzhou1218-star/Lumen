"""What goes on the internet: every page of a site, pictures as files, a head a search engine can read, and a true list of what is missing."""
from __future__ import annotations

import base64
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import codepage as core  # noqa: E402
import publish  # noqa: E402

DOT = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')


class Site(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix='codepage-'))
        self.addCleanup(shutil.rmtree, self.home, True)
        core.cmd_init(type('A', (), {'folder': str(self.home), 'template': '餐厅小店'}))
        self.page = json.loads((self.home / 'page.json').read_text(encoding='utf-8'))

    def write(self, **changes):
        self.page.update(changes)
        (self.home / 'page.json').write_text(json.dumps(self.page, ensure_ascii=False), encoding='utf-8')

    def build(self, **more):
        return core.cmd_build(type('A', (), {'folder': str(self.home), 'pictures': False, 'site': False, **more}))

    def test_a_site_of_two_pages(self):
        (self.home / 'pages').mkdir()
        (self.home / 'photo.png').write_bytes(DOT)
        self.page['blocks'][1]['values']['pic'] = 'photo.png'
        self.write(url='https://shop.example.com/', icp='某ICP备12345678号')
        (self.home / 'pages' / 'about.json').write_text(json.dumps({'title': '关于', 'blocks': [{'id': 'a', 'type': 'heading-sub', 'values': {'title': '关于我们'}}]}, ensure_ascii=False), encoding='utf-8')
        said = self.build(site=True)
        self.assertEqual(said['pages'], ['index.html', 'about.html'])
        with zipfile.ZipFile(self.home / said['zip']) as z:
            names = z.namelist()
            first, about, wrong = (z.read(n).decode('utf-8') for n in ('index.html', 'about.html', '404.html'))
            self.assertIn('https://shop.example.com/about.html', z.read('sitemap.xml').decode('utf-8'))
        self.assertTrue({'robots.txt', 'share.jpg', '404.html'} <= set(names), names)
        self.assertEqual(len([n for n in names if n.startswith('images/')]), 1)  # the photo, once, and as a file
        self.assertNotIn('data:image/png', first)
        self.assertIn('<meta property="og:image" content="https://shop.example.com/share.jpg">', first)
        self.assertIn('<link rel="canonical" href="https://shop.example.com/about.html">', about)
        self.assertIn('某ICP备12345678号', about)  # what holds for the site holds for every page
        self.assertIn('没有这一页', wrong)
        self.assertNotRegex(wrong, r"href=.#menu")

    def test_the_head_and_the_landmarks(self):
        self.build()
        html = (self.home / 'out' / 'index.html').read_text(encoding='utf-8')
        for piece in ('<meta name="description" content="城东', '<meta property="og:title" content="山野餐桌">', '<link rel="icon" href="data:image/svg', 'href="#cp-main">跳到正文', '<main id="cp-main">', 'id="menu"', 'loading="lazy"'):
            self.assertIn(piece, html)
        self.assertLess(html.index('<nav'), html.index('<main'))
        self.assertGreater(html.index('<footer'), html.index('</main>'))
        self.assertEqual(len(re.findall('<h1', html)), 1)

    def test_the_words_of_the_components_follow_the_language(self):
        self.write(lang='de')
        self.build()
        html = (self.home / 'out' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('<html lang="de">', html)
        self.assertIn('Datum<input', html)
        self.assertIn('Zum Inhalt springen', html)

    def test_what_is_missing_is_told_and_goes_away(self):
        notes = ' '.join(n['text'] for n in publish.launch_notes(core.load(self.home)))
        for word in ('示例文字', '还是示例', '示意图'):
            self.assertIn(word, notes)
        mine = core.blank('我的面包店')
        mine.update(description='城东的面包店', blocks=[{'id': 'a', 'type': 'heading-sub', 'values': {'title': '每天六点出炉', 'text': '卖完就关门。'}}, {'id': 'b', 'type': 'form-newsletter', 'values': {'title': '新面包通知', 'text': '一个月一封。', 'hint': '邮箱', 'button': '订阅', 'url': '#'}}])
        left = publish.launch_notes(mine)
        self.assertEqual([n['id'] for n in left], ['b'], left)
        self.assertIn('没有提交地址', left[0]['text'])
        mine['blocks'][1]['values']['url'] = 'https://forms.example.org/x'
        self.assertEqual(publish.launch_notes(mine), [])

    def test_a_picture_that_is_not_there_is_told(self):
        self.page['blocks'][1]['values']['pic'] = 'photos/none.jpg'
        self.write()
        with self.assertRaisesRegex(core.Stop, '没有这张图片：photos/none.jpg'):
            self.build()


if __name__ == '__main__':
    unittest.main()
