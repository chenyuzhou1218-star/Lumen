"""What CodeLab promises: it reads the logs people have, says what is wrong with a run, and never touches one it did not start.
`python -m unittest discover -s tests`"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import codelab as lab  # noqa: E402
import curves  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix='日志 ')
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        for name, now in (('HOME', self.dir / 'home'), ('RUNS', self.dir / 'home' / 'runs.json')):   # never the person's own list of runs
            self.addCleanup(setattr, lab, name, getattr(lab, name))
            setattr(lab, name, now)

    def log(self, text: str, name='训练.log') -> Path:
        p = self.dir / name
        p.write_text(text, encoding='utf-8')
        return p

    def watch(self, text: str, name='训练.log') -> dict:
        return lab.cmd_watch(argparse.Namespace(log=str(self.log(text, name)), name=None))


class Reading(Case):
    def test_the_logs_people_have(self):
        for text, name in (('\n'.join(f'step={i} loss: {3 / (i + 1):.4f} lr=3e-4' for i in range(30)), 'a.log'), ('\n'.join(json.dumps({'step': i, 'loss': 3 / (i + 1)}) for i in range(30)), 'b.jsonl'),
                           ('step,loss\n' + '\n'.join(f'{i},{3 / (i + 1):.4f}' for i in range(30)), 'c.csv'), ('\n'.join(f'epoch 1/3: {i}%|###| {i}/100 [00:0{i % 6}<00:20, loss={3 / (i + 1):.4f}]' for i in range(1, 30)), 'd.txt')):
            got = {m['name']: m for m in self.watch(text, name)['metrics']}
            self.assertIn('loss', got, name)
            self.assertAlmostEqual(got['loss']['last'], .1 if name != 'd.txt' else .1, places=1, msg=name)

    def test_what_is_wrong_is_said(self):
        r = random.Random(1)
        over = self.watch('\n'.join(f'step={i} loss: {2 * math.exp(-i / 200) + .1 + r.gauss(0, .01):.4f} val_loss: {2 * math.exp(-i / 200) + .4 + max(0, i - 500) * 8e-4:.4f}' for i in range(0, 1500, 5)))
        self.assertTrue(any('过拟合' in w for w in over['warnings']), over['warnings'])
        nan = self.watch('\n'.join(f'step={i} loss: {"nan" if i > 40 else 1.5}' for i in range(80)))
        self.assertTrue(any('NaN' in w or 'nan' in w.lower() for w in nan['warnings']), nan['warnings'])
        self.assertTrue(any('没有认出' in w for w in self.watch('hello\nworld')['warnings']))
        self.watch('')


class Drawing(Case):
    def test_curves(self):
        r = random.Random(2)
        pts = [(i, 2 * math.exp(-i / 300) + .2 + r.gauss(0, .05)) for i in range(2000)]
        svg = curves.panel('loss', {'loss': pts, 'val_loss': pts[::50] + [(2000, float('nan'))]})
        ET.fromstring(svg)
        self.assertNotIn('nan', svg)
        self.assertLess(len(svg), 60_000, 'thousands of points are thinned')
        self.assertIn('一直是 3e-4', curves.panel('lr', {'lr': [(i, 3e-4) for i in range(50)]}))
        self.assertIn('对数刻度', curves.panel('x', {'x': [(i, 10 ** (-i / 20)) for i in range(120)]}))
        soft = curves.smooth(pts, 80)
        self.assertLess(abs(soft[-1][1] - .2), .03, 'the end of the trend is not the last wild value')
        ET.fromstring(curves.panel('空', {'x': [(1, float('inf'))]}))

    def test_report(self):
        p = self.log('\n'.join(f'step={i} loss: {3 / (i + 1):.4f} acc: {i / 100:.2f}' for i in range(90)))
        before = p.read_bytes()
        a = lab.cmd_report(argparse.Namespace(log=str(p), output=None, title=''))
        page = Path(a['output']).read_text(encoding='utf-8')
        self.assertEqual(page.count('<svg'), 2)
        self.assertIn('最好在第几步', page)
        rows = (Path(a['output']).parent / 'metrics.csv').read_text(encoding='utf-8-sig').splitlines()
        self.assertEqual((rows[0], len(rows)), ('step,acc,loss', 91))
        self.assertEqual(p.read_bytes(), before)


class Hands(Case):
    def test_a_run_it_did_not_start_is_not_stopped(self):
        other = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        self.addCleanup(other.kill)
        lab.keep_runs({'别人的': {'log': 'x', 'pid': other.pid}})
        try:
            r = lab.cmd_stop(argparse.Namespace(name='别人的'))
            self.assertFalse(r.get('ok'))
        except lab.Stop:
            pass
        self.assertIsNone(other.poll(), 'it is still running')


if __name__ == '__main__':
    unittest.main()
