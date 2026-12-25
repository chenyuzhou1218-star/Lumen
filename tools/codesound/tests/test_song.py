"""What a piece of music must be before anybody pays for it: in key, as long as was asked for, as loud as the platforms want, and without a crack.

    python -m unittest discover -s tests
"""
from __future__ import annotations

import array
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'kit'), str(ROOT)]

import compose  # noqa: E402
import cs  # noqa: E402
import listen  # noqa: E402
import master  # noqa: E402
import synth  # noqa: E402


def run(*args) -> dict:
    p = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'codesound.py'), *map(str, args)], capture_output=True, text=True, encoding='utf-8', timeout=180)
    return json.loads(p.stdout.strip().splitlines()[-1])


def read(path: Path) -> tuple:
    with wave.open(str(path)) as f:
        data = array.array('h')
        data.frombytes(f.readframes(f.getnframes()))
        return data[0::2], data[1::2], f.getframerate()


class Written(unittest.TestCase):
    """Only the notes: quick, so every style is looked at with many seeds."""

    def write(self, style, seconds, seed, loop=None):
        cs._fresh()
        said = cs.compose(style, seconds, seed, loop)
        return said, cs.score()

    def test_no_two_players_a_half_step_apart(self):
        for style in compose.STYLES:
            for seed in range(1, 9):
                for seconds in (15, 45, 120):
                    _, score = self.write(style, seconds, seed)
                    said = [x for x in listen.score_notes(score, synth.RANGES) if '差半音' in x or '音域' in x or '走调' in x or '空的' in x]
                    self.assertEqual(said, [], f'{style} {seconds} {seed}')

    def test_as_long_as_asked(self):
        for style in compose.STYLES:
            for seconds in (30, 60, 90, 180):
                _, score = self.write(style, seconds, 2, False)
                self.assertLess(abs(score['end_beat'] * 60 / score['tempo'] - seconds) / seconds, .06, f'{style} {seconds}')
                self.assertEqual(cs.S.length, seconds)

    def test_the_same_number_is_the_same_piece_and_another_is_not(self):
        notes = lambda s: [(t['name'], [(e['b'], e['m']) for e in t['notes']]) for t in s['tracks']]  # noqa: E731
        first, again, other = (notes(self.write('古风', 60, n)[1]) for n in (4, 4, 5))
        self.assertEqual(first, again)
        self.assertNotEqual(first, other)

    def test_a_piece_comes_home(self):
        for style, p in compose.STYLES.items():
            _, score = self.write(style, 60, 3, False)
            tune = next(t for t in score['tracks'] if t['name'] == '主旋律')['notes']
            root, intervals, _ = cs.chord_notes(p['home'])
            self.assertIn(max(tune, key=lambda e: e['b'])['m'] % 12, {(root + i) % 12 for i in intervals}, style)

    def test_a_loop_has_no_opening_and_no_end(self):
        _, score = self.write('战斗', 60, 1, True)
        names = [s['name'] for s in score['sections']]
        self.assertNotIn('前奏', names)
        self.assertNotIn('尾声', names)

    def test_every_instrument_and_drum_has_a_midi_number(self):
        import codesound

        self.assertEqual(sorted(set(synth.INSTRUMENTS) - set(codesound.PROGRAMS)), [])
        self.assertEqual(sorted(set(synth.DRUMS) - set(codesound.DRUM_NOTES)), [])

    def test_wrong_wishes_are_told_in_words(self):
        for args in (('没有的风格', 60, 1), ('古风', 2, 1)):
            with self.assertRaises(cs.SongError):
                cs._fresh()
                cs.compose(*args)


class Measured(unittest.TestCase):
    def test_loudness_is_the_standard_one(self):
        """EBU Tech 3341, case 1: a stereo sine of 1000 Hz at -23 dBFS reads -23 LUFS."""
        for sr in (22050, 44100, 48000):
            tone = [10 ** (-23 / 20) * math.sin(math.tau * 1000 * i / sr) for i in range(sr * 3)]
            self.assertAlmostEqual(master.loudness(tone, tone, sr), -23.0, delta=.15, msg=str(sr))

    def test_the_peak_between_the_samples_is_found(self):
        """A sine at a quarter of the rate, caught off its tops: the samples say -3 dB, the curve goes to 0."""
        tone = [math.sin(math.tau * i / 4 + math.pi / 4) for i in range(4000)]
        self.assertAlmostEqual(max(tone), .707, delta=.01)
        self.assertAlmostEqual(master.true_peak(tone, tone), 1.0, delta=.03)

    def test_the_limiter_holds_and_keeps_the_rest(self):
        quiet = [.2 * math.sin(i * .05) for i in range(20000)]
        loud = quiet[:]
        loud[10000:10040] = [1.8 * math.sin(i * .4) for i in range(40)]
        out, _, taken = master.limit(loud, loud, 44100, 1.0)
        self.assertLessEqual(max(map(abs, out)), master.CEILING + 1e-9)
        self.assertGreater(taken, 5)
        self.assertEqual(out[:8000], quiet[:8000])


class Rendered(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = Path(tempfile.mkdtemp(prefix='codesound-test-'))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.home, ignore_errors=True)

    def test_a_finished_piece(self):
        d = self.home / '曲 子'
        self.assertTrue(run('new', d, '--style', '摇滚', '--seconds', 8, '--seed', 2, '--level', '平台')['ok'])
        said = run('render', d)
        self.assertTrue(said['ok'], said)
        left, right, sr = read(d / 'out' / 'latest.wav')
        self.assertAlmostEqual(len(left) / sr, 8.0, delta=.02)
        self.assertAlmostEqual(said['measured']['loudness_lufs'], -14, delta=.8)
        self.assertLessEqual(said['measured']['true_peak_db'], -.9)
        self.assertLess(max(abs(v) for v in left[-200:]), 400)  # it ends in silence, not in a click
        midi = run('midi', d)
        self.assertTrue(midi['ok'], midi)
        notes = (d / midi['output']).read_bytes()
        self.assertEqual(notes[:4], b'MThd')
        self.assertIn('主旋律'.encode('utf-8'), notes)  # another program shows who plays what

    def test_a_loop_closes_and_the_sliders_count(self):
        d = self.home / 'loop'
        run('new', d, '--style', '芯片', '--seconds', 8, '--seed', 1, '--loop')
        (d / 'mix.json').write_text(json.dumps({'鼓': {'mute': True}, '和声': {'vol': .5}}, ensure_ascii=False), encoding='utf-8')
        said = run('render', d, '--stems')
        self.assertTrue(said['ok'], said)
        self.assertFalse((d / 'out' / 'stems' / '鼓.wav').exists())
        left, _, _ = read(d / 'out' / 'latest.wav')
        steps = sorted(abs(a - b) for a, b in zip(left, left[1:]))
        self.assertLessEqual(abs(left[0] - left[-1]), max(2500, steps[int(len(steps) * .999)]))

    def test_a_mistake_names_its_line(self):
        d = self.home / 'wrong'
        run('init', d)
        (d / 'song.py').write_text("import cs\ncs.song(tempo=90)\np = cs.track('没有这种琴')\n", encoding='utf-8')
        said = run('render', d)
        self.assertFalse(said['ok'])
        self.assertEqual(said.get('line'), 3)


if __name__ == '__main__':
    unittest.main()
