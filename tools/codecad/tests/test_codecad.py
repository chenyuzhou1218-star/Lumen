"""What CodeCAD promises: closed solids of the sizes asked for, and files that a slicer, a workshop and another CAD program can use.
Needs Blender, as CodeCAD does: `python -m unittest discover -s tests`. One Blender run makes every part below."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]

import codecad  # noqa: E402
import stepcheck  # noqa: E402

PART = '''
import cad
plate = cad.rounded_plate(80, 50, 8, 6).at(0, 0, 4)
sunk = cad.hole(3.4, head=6.5, head_depth=3)
cad.part('板', plate - sunk.at(30, 15, 8) - sunk.at(-30, 15, 8) - cad.cylinder(12, 60) + cad.label('山野 M3', 8, 1.2).at(0, -18, 7.9), x=80, y=50)
cad.part('cone', (cad.box(30, 30, 10) - cad.cylinder(5, 40) - cad.cone(5, 10, 3).at(0, 0, 3.5)).on_bed(), x=30, y=30, z=10)
cad.part('hollow', cad.box(20, 20, 20).at(0, 0, 10) - cad.box(10, 10, 10).at(0, 0, 10))
cad.part('two', cad.box(5, 5, 5).at(0, 0, 2.5) + cad.box(5, 5, 5).at(20, 0, 2.5))
cad.part('wrong', cad.box(10, 10, 10).at(0, 0, 5), x=12)
'''


@unittest.skipIf(codecad.find_blender() is None, 'no Blender on this computer')
class Parts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='零件 ')
        cls.dir = Path(cls.tmp.name) / '项目'
        shutil.copytree(ROOT / 'examples' / 'phone_stand', cls.dir, ignore=shutil.ignore_patterns('out'))
        (cls.dir / 'part.py').write_text(PART, encoding='utf-8')
        p = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'codecad.py'), 'build', str(cls.dir)], capture_output=True, text=True, encoding='utf-8')
        cls.answer = json.loads(p.stdout.strip().splitlines()[-1])
        cls.out = cls.dir / 'out'
        cls.part = {x['name']: x for x in cls.answer.get('parts', [])}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_part_is_a_closed_solid(self):
        self.assertTrue(self.answer['ok'], self.answer)
        self.assertEqual({n: p['open_edges'] for n, p in self.part.items()}, dict.fromkeys(self.part, 0))
        self.assertEqual([p['separate_pieces'] for p in self.part.values()], [1, 1, 2, 2, 1])
        said = '\n'.join(self.answer['warnings'])
        self.assertIn('wrong 的 x 方向要 12 mm，实际量出来 10.0 mm', said)

    def test_step_is_a_true_solid_with_round_holes(self):
        for name, rounds in (('板', 5), ('cone', 2), ('hollow', 0), ('two', 0), ('wrong', 0)):
            volume, kinds, bad = stepcheck.check(self.out / f'{name}.step')
            self.assertEqual(bad, [], name)
            self.assertAlmostEqual(volume, self.part[name]['volume_cm3'], delta=max(.004, volume * .002), msg=name)
            self.assertEqual(kinds.get('CYLINDRICAL_SURFACE', 0) + kinds.get('CONICAL_SURFACE', 0), rounds, name)
        text = (self.out / 'hollow.step').read_text(encoding='ascii')
        self.assertIn('BREP_WITH_VOIDS', text)
        self.assertIn('\\X2\\677F\\X0\\', (self.out / '板.step').read_text(encoding='ascii'), 'a Chinese name in the standard\'s own spelling')

    def test_3mf(self):
        with zipfile.ZipFile(self.out / '板.3mf') as z:
            root = ET.fromstring(z.read('3D/3dmodel.model'))
            ET.fromstring(z.read('_rels/.rels'))
        self.assertEqual(root.get('unit'), 'millimeter')
        ns = '{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}'
        self.assertEqual(len(list(root.iter(ns + 'triangle'))), self.part['板']['triangles'])
        xs = [float(v.get('x')) for v in root.iter(ns + 'vertex')]
        self.assertAlmostEqual(max(xs) - min(xs), 80, places=2)

    def test_drawing_and_dxf(self):
        svg = (self.out / '板-drawing.svg').read_text(encoding='utf-8')
        ET.fromstring(svg)
        for want in ('>80<', '>50<', '2×Ø6.5', 'Ø12', '主视图', '1:1'):
            self.assertIn(want, svg)
        self.assertGreater((self.out / '板-drawing.pdf').stat().st_size, 2000)
        rows = (self.out / '板-top.dxf').read_text(encoding='ascii').split('\n')
        self.assertEqual(rows[-3:], ['0', 'EOF', ''])
        self.assertGreaterEqual(rows.count('CIRCLE'), 3)

    def test_an_error_names_the_line(self):
        (self.dir / 'part.py').write_text('import cad\n\ncad.box(1, 2)\n', encoding='utf-8')
        p = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'codecad.py'), 'build', str(self.dir)], capture_output=True, text=True, encoding='utf-8')
        a = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertEqual((a['ok'], a['line']), (False, 3))


class Letters(unittest.TestCase):
    def test_outlines_are_whole_letters(self):
        import glyphs
        got = glyphs.outlines('十O ')
        if not got:
            self.skipTest('思源黑体 is not on this computer')
        self.assertEqual((len(got['十']['rings']), len(got['O']['rings']), len(got[' ']['rings'])), (1, 2, 0), 'strokes that overlap are one outline')


if __name__ == '__main__':
    unittest.main()
