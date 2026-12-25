"""A game somebody can be given: it starts, it can be walked in, it ends, it fits on a phone, and nothing in its title or its code breaks the page.

    python -m unittest discover -s tests
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import codegame as core  # noqa: E402


def run(*args) -> dict:
    p = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'codegame.py'), *map(str, args)], capture_output=True, text=True, encoding='utf-8', timeout=170)
    return json.loads(p.stdout.strip().splitlines()[-1])


class Games(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = Path(tempfile.mkdtemp(prefix='codegame-test-'))
        for kind in core.KINDS:
            assert run('init', cls.home / kind, '--kind', kind)['ok']

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.home, ignore_errors=True)

    def test_every_beginning_is_written_correctly(self):
        for kind in core.KINDS:
            said = run('check', self.home / kind)
            self.assertTrue(said['ok'], (kind, said))

    def test_every_beginning_plays(self):
        steps = {'收集': [{'seconds': .5}, {'keys': ['KeyW'], 'seconds': 1.5}], '守塔': [{'keys': ['KeyA'], 'seconds': 1.5}, {'keys': ['Space'], 'seconds': .4}],
                 '跳台': [{'keys': ['KeyW'], 'seconds': .3}, {'keys': ['Space'], 'seconds': .4}], '跑酷': [{'seconds': 1}, {'keys': ['KeyA'], 'seconds': .5}]}
        with ThreadPoolExecutor(2) as pool:
            said = dict(zip(steps, pool.map(lambda k: run('play', self.home / k, '--steps', json.dumps(steps[k])), steps)))
        for kind, answer in said.items():
            self.assertTrue(answer['ok'], (kind, answer))
            self.assertTrue((self.home / kind / answer['pictures'][-1]).is_file())
        for kind in ('收集', '守塔', '跳台'):
            self.assertGreater(said[kind]['played'][-1]['player']['moved'], .8, kind)
        self.assertGreater(said['跑酷']['played'][-1]['watched']['far'], 12)
        self.assertEqual(said['跑酷']['played'][-1]['watched']['lane'], -1)

    def test_a_thumb_an_end_and_the_best_score(self):
        """On a phone, as a person: the opening page, the thumb, the end, the button that starts again."""
        folder = self.home / '收集'
        run('build', folder)
        out = folder / 'out'
        steps = [{'seconds': .4}, {'run': "document.querySelector('.go').click()", 'thumb': [0, 1], 'seconds': 1.5},
                 {'run': "G.end('完了', {win: false, score: 7})", 'seconds': 2.5}, {'run': "G.watch('page', document.querySelector('#shade').innerText); G.watch('best', G.load('best'))", 'seconds': .1}]
        job = folder / 'job.json'
        job.write_text(json.dumps({'page': str(out / 'index.html'), 'out': str(out), 'steps': steps, 'phone': True, 'person': True}), encoding='utf-8')
        p = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'player.py'), str(job)], capture_output=True, text=True, encoding='utf-8', timeout=120)
        said = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertEqual(said['errors'], [])
        self.assertGreater(said['played'][1]['player']['moved'], 1)
        self.assertEqual(said['played'][2]['ended'], '完了')
        self.assertIn('再玩一次', said['played'][3]['watched']['page'])
        self.assertEqual(said['played'][3]['watched']['best'], 7)

    def test_nothing_in_a_title_breaks_the_page(self):
        folder = self.home / 'title'
        run('init', folder)
        project = json.loads((folder / 'project.json').read_text(encoding='utf-8'))
        project.update(title='</script><b>{{engine}}</b> "小" & 大', about='<!-- </title>')
        (folder / 'project.json').write_text(json.dumps(project), encoding='utf-8')
        self.assertTrue(run('build', folder)['ok'])
        page = (folder / 'out' / 'index.html').read_text(encoding='utf-8')
        self.assertEqual(page.count('</script>'), page.count('<script>'))
        self.assertIn('<title>&lt;/script&gt;&lt;b&gt;{{engine}}&lt;/b&gt; &quot;小&quot; &amp; 大</title>', page)
        answer = run('play', folder, '--steps', '[{"seconds": 0.5}]')
        self.assertTrue(answer['ok'], answer)

    def test_a_mistake_is_told_with_its_line(self):
        folder = self.home / 'wrong'
        run('init', folder)
        (folder / 'game.js').write_text("G.sky({});\nconst a = ;\n", encoding='utf-8')
        said = run('check', folder)
        self.assertFalse(said['ok'])
        if shutil.which('node'):
            self.assertEqual(said.get('line'), 2)
        (folder / 'game.js').write_text("G.ground({});\nG.update(() => { nothing.here(); });\n", encoding='utf-8')
        said = run('play', folder, '--steps', '[{"seconds": 0.5}]')
        self.assertFalse(said['ok'])
        self.assertIn('nothing is not defined（game.js 第 2 行）', said['error'])

    def test_music_goes_in_small_and_the_zip_is_what_sites_want(self):
        folder = self.home / '跑酷'
        with wave.open(str(folder / 'assets' / 'theme.wav'), 'wb') as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(44100)
            w.writeframes(b''.join(struct.pack('<hh', *[int(9000 * math.sin(i * .05))] * 2) for i in range(44100 * 3)))
        said = run('pack', folder)
        self.assertTrue(said['ok'], said)
        with zipfile.ZipFile(folder / said['output']) as z:
            self.assertEqual(z.namelist(), ['index.html'])
            page = z.read('index.html').decode('utf-8')
        self.assertTrue((folder / said['cover']).is_file())
        self.assertIn('window.__LENGTHS = {"theme.wav": 3.0}', page)
        if core._ffmpeg():
            self.assertIn('data:audio/mpeg', page)
            self.assertLess(len(page), 400_000)

    def test_the_words_of_the_frame_are_there_in_every_language(self):
        engine = (ROOT / 'kit' / 'engine.js').read_text(encoding='utf-8')
        block = engine[engine.index('const WORDS = {'):engine.index('const W = Object')]
        lists = {m[1]: m[2] for m in re.finditer(r"^    (\w\w): \[(.*)\],$", block, re.M)}
        self.assertEqual(sorted(lists), ['de', 'en', 'es', 'fr', 'it', 'pt', 'zh'])
        self.assertEqual({len(re.findall(r"'[^']*'", v)) for v in lists.values()}, {20})


if __name__ == '__main__':
    unittest.main()
