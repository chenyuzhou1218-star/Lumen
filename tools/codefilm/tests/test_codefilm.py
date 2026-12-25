"""What CodeFilm promises when the pictures are the person's own: any photo and any phone clip fits the frame, words wrap, wrong files are named.
No Blender is needed for these: `python -m unittest discover -s tests`"""
from __future__ import annotations

import argparse
import array
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

import codefilm as film  # noqa: E402


def ff(*args) -> str:
    return subprocess.run([film.ffmpeg(), '-hide_banner', *map(str, args)], capture_output=True).stderr.decode('utf-8', 'replace')


class Films(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix='短片 ', ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.dir = d = Path(t.name)
        im = Image.new('RGB', (400, 300), 'blue')
        exif = im.getexif()
        exif[0x0112] = 6
        im.save(d / '躺着.jpg', exif=exif)
        im.resize((640, 360)).save(d / '横.png')
        (d / '坏.jpg').write_bytes(b'x')
        ff('-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=red:s=180x320:r=30:d=2', '-pix_fmt', 'yuv420p', d / '竖.mp4')
        ff('-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=d=2', d / '录音.wav')

    def build(self, **data) -> dict:
        (self.dir / 'film.json').write_text(json.dumps({'music': None, 'voice': {'on': False}, **data}, ensure_ascii=False), encoding='utf-8')
        return film.cmd_build(argparse.Namespace(folder=str(self.dir), quality='draft'))

    def test_own_photos_clips_and_recording(self):
        shots = [{'picture': '躺着.jpg', 'seconds': 2}, {'video': '竖.mp4', 'seconds': 9, 'text': '一段很长的字幕，要自己换行，不能跑到画面外面去，一个字都不能少'}, {'picture': '横.png', 'seconds': 2, 'audio': '录音.wav', 'say': '你好'}]
        for shape, size in (('16:9', '1280x720'), ('9:16', '720x1280')):
            a = self.build(title='片名很长很长很长很长很长很长的一部片子', shape=shape, shots=shots)
            self.assertTrue(a['ok'])
            self.assertEqual(a['size'], size)
            info = ff('-i', self.dir / 'out' / 'film.mp4')
            self.assertIn(size, info)
            self.assertIn('yuv420p(tv, bt709', info)
            self.assertIn('Audio: aac', info)
            self.assertEqual(a['narration_lines'], 1)
            self.assertFalse([w for w in a['warnings'] if '系统自带的声音' in w], 'the recording is the person\'s own')
            hours, minutes, seconds = info.split('Duration: ')[1].split(',')[0].split(':')
            self.assertAlmostEqual(float(seconds), a['seconds'], delta=.3)
            self.assertLess(a['seconds'], 12, 'a clip of 2 seconds is not stretched to 9')

    def test_what_is_wrong_is_named(self):
        for shots, words in (([], '至少要一个镜头'), ([{}], '第 1 个镜头是空的'), ([{'picture': '没有.jpg'}], '没有.jpg'), ([{'picture': '坏.jpg'}], '打不开'), ([{'video': '坏.jpg'}], '打不开'), ([{'video': '竖.mp4', 'trim': 5}], '只有 2.0 秒'),
                             ([{'picture': '横.png', 'audio': '没有.wav'}], '录音不见了'), ([{'picture': '横.png', 'move': '飞'}], 'move')):
            with self.assertRaises(film.Stop, msg=words) as e:
                self.build(shots=shots)
            self.assertIn(words, str(e.exception))

    def test_a_film_shorter_than_the_shortest_tune_gets_its_beginning(self):
        """CodeSound writes pieces of 8 to 900 seconds; asked for 4, it refused, and the film was not made (2026-12-25)."""
        import re
        from unittest import mock

        asked = []

        def tool(name, what, project, *_more, **_how):
            if what == 'init':
                Path(project).mkdir(parents=True, exist_ok=True)
                (Path(project) / 'project.json').write_text('{}', encoding='utf-8')
            else:
                asked.append(float(re.search(r'seconds=([\d.]+)', (Path(project) / 'song.py').read_text(encoding='utf-8'))[1]))
            return {'ok': True}

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(film, '_tool', tool), mock.patch.object(film, 'seconds_of', lambda _wav: 9.0):
            for seconds in (4.0, 30.0, 2000.0):
                film.music({'music': {'style': '古风', 'seed': 1}}, seconds, Path(tmp), Path(tmp), lambda _t: None)
        self.assertTrue(asked and all(8 <= s <= 900 for s in asked), asked)

    def test_a_card_keeps_every_word_inside(self):
        p = film.card('一个很长很长很长很长很长很长很长很长很长的片名', '下面的小字也可以很长很长很长很长很长很长很长很长很长很长很长很长', (720, 1280), self.dir / 'c.png')
        with Image.open(p) as im:
            box = im.convert('L').point(lambda v: 255 if v > 150 else 0).getbbox()
        self.assertTrue(box[0] > 20 and box[2] < 700, box)



@unittest.skipUnless(sys.platform == 'darwin', "the Mac's own voices")
class MacVoices(unittest.TestCase):
    def test_every_sentence_is_heard_whatever_language_the_mac_speaks(self):
        with tempfile.TemporaryDirectory(prefix='配音 ') as tmp:
            ask = dict(list=False, text_file=None, voice='', sentences=True, mp3=False, name='旁白')
            done = film.cmd_voice(argparse.Namespace(folder=tmp, text='山河依旧。Welcome home! おはよう。', rate=0, volume=100, **ask))
            quiet = film.cmd_voice(argparse.Namespace(folder=tmp, text='山河依旧。', rate=0, volume=10, **ask))
            loud = {}
            for n, answer in enumerate((done, quiet)):
                with wave.open(answer['files'][0], 'rb') as f:
                    hz, samples = f.getframerate(), array.array('h', f.readframes(f.getnframes()))
                for i, line in enumerate(film_times(Path(answer['files'][1]).read_text(encoding='utf-8'))):
                    part = samples[int(line[0] * hz):int(line[1] * hz)]
                    loud[n, i] = len(part) / hz, max(map(abs, part))
            self.assertEqual(len(loud), 4)
            for (n, i), (seconds, peak) in loud.items():
                self.assertGreater(seconds, .4, (n, i))
                self.assertGreater(peak, 2000 if n == 0 else 100, (n, i))
            self.assertLess(loud[1, 0][1], loud[0, 0][1] / 5)
            self.assertEqual(sorted(p.suffix for p in Path(tmp).iterdir()), ['.srt', '.srt', '.vtt', '.vtt', '.wav', '.wav'], 'nothing is left lying about')

    def test_names(self):
        names = [v['name'] for v in film.voices()]
        self.assertGreater(len(names), 20)
        self.assertFalse([n for n in names if '#' in n or '_' in n])
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(film.Stop):
            film.cmd_voice(argparse.Namespace(folder=tmp, text='a', rate=0, volume=100, list=False, text_file=None, voice='Nobody', sentences=False, mp3=False, name=''))


def film_times(srt: str) -> list:
    at = lambda t: sum(float(x) * k for x, k in zip(t.replace(',', '.').split(':'), (3600, 60, 1)))  # noqa: E731
    return [tuple(map(at, line.split(' --> '))) for line in srt.splitlines() if ' --> ' in line]


if __name__ == '__main__':
    unittest.main()
