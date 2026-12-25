"""What a film for a client must be: any phone's footage the right way up and in the right colours, no words outside the picture, a file every player reads,
errors in words, and the licences of what is inside next to it."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

import codecut as cut  # noqa: E402


def ff(*args) -> str:
    return subprocess.run([cut.tool('ffmpeg'), '-hide_banner', *map(str, args)], capture_output=True).stderr.decode('utf-8', 'replace')


class Titles(unittest.TestCase):
    def frame(self, **title) -> Image.Image:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 't.png'
            cut.make_title({'text': '字', 'font_size': 48, **title}, 640, 360, p)
            with Image.open(p) as im:
                return im.copy()

    def test_words_stay_inside_the_picture(self):
        long = '山野咖啡新店开业，三天半价，欢迎街坊邻居都来坐坐，第一百位客人有礼物，数量有限先到先得'
        for t in ({'text': long, 'font_size': 60, 'box': False}, {'text': long, 'font_size': 60}, {'text': 'W' * 90, 'font_size': 50, 'box': False}, {'text': '角落', 'x': 5, 'y': 355}, {'text': long * 6, 'font_size': 40}):
            box = self.frame(**t).getchannel('A').point(lambda v: 255 if v > 120 else 0).getbbox()
            self.assertTrue(box[0] >= 1 and box[1] >= 1 and box[2] <= 639 and box[3] <= 359, (t['text'][:8], box))

    def test_no_line_starts_with_a_comma(self):
        lines = cut.title_lines('一二三四五，六七八九十，甲乙丙丁戊。', cut.title_font(40), 200)
        self.assertGreater(len(lines), 2)
        self.assertFalse([x for x in lines if x[0] in '，。'])


class Films(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='成片 ')
        cls.dir = d = Path(cls.tmp.name)
        (d / '素材 一').mkdir()
        ff('-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=red:s=320x180:r=25:d=2', '-f', 'lavfi', '-i', 'sine=d=2', '-pix_fmt', 'yuv420p', d / '素材 一' / '横.mp4')
        ff('-v', 'error', '-y', '-display_rotation', '90', '-i', d / '素材 一' / '横.mp4', '-c', 'copy', d / '素材 一' / '竖.mov')
        ff('-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=gray:s=320x180:r=25:d=2', '-c:v', 'libx265', '-x265-params', 'log-level=error', '-vf', 'format=yuv420p10le,setparams=range=tv:color_trc=arib-std-b67:color_primaries=bt2020:colorspace=bt2020nc', d / '素材 一' / 'HDR.mp4')
        (d / '坏.mp4').write_bytes(b'not a film')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def render(self, *scenes, **more) -> Path:
        p = self.dir / '工程.json'
        p.write_text(json.dumps({'version': 1, 'width': 640, 'height': 360, 'fps': 25, 'scenes': [{'id': f's{i}', 'kind': 'video', 'duration': 1, **s} for i, s in enumerate(scenes)], 'audio': [], **more}, ensure_ascii=False), encoding='utf-8')
        out = self.dir / '成片.mp4'
        out.unlink(missing_ok=True)
        r = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'codecut.py'), 'render', str(p), '-o', str(out)], capture_output=True, text=True, encoding='utf-8')
        a = json.loads(r.stdout)
        if not a['ok']:
            raise cut.CutError(a['error'])
        return out

    def shot(self, film: Path, at: float) -> Image.Image:
        ff('-v', 'error', '-y', '-ss', at, '-i', film, '-frames:v', '1', self.dir / 'f.png')
        with Image.open(self.dir / 'f.png') as im:
            return im.convert('RGB')

    def test_upright_and_fitted(self):
        up = '素材 一/竖.mov'
        film = self.render({'source': up}, {'source': up, 'fit': 'blur'}, {'source': up, 'fit': 'cover'}, texts=[{'id': 't', 'kind': 'text', 'text': '字幕', 'start': 0, 'duration': 1, 'font_size': 40, 'x': 320, 'y': 320}])
        edge, middle = (20, 60), (320, 60)
        black, blur, cover = (self.shot(film, t) for t in (.5, 1.5, 2.5))
        self.assertLess(max(black.getpixel(edge)), 30, 'black bars beside an upright clip')
        self.assertGreater(black.getpixel(middle)[0], 220)
        self.assertGreater(blur.getpixel(edge)[0], 120)
        self.assertGreater(cover.getpixel(edge)[0], 220)
        red = black.getpixel(middle)
        self.assertTrue(red[1] < 25 and red[2] < 25, f'red stays red: {red}')
        info = ff('-i', film)
        self.assertRegex(info, r'h264 \(High\).*yuv420p\(tv, bt709')
        self.assertIn('aac', info)
        self.assertLess(film.read_bytes().index(b'moov'), film.read_bytes().index(b'mdat'), 'it can start playing before it has all arrived')

    def test_hdr_is_brought_down(self):
        self.assertTrue(cut.media_info(self.dir / '素材 一' / 'HDR.mp4')['hdr'])
        self.assertFalse(cut.media_info(self.dir / '素材 一' / '横.mp4')['hdr'])
        film = self.render({'source': '素材 一/HDR.mp4'})
        self.assertIn('yuv420p(tv, bt709', ff('-i', film))
        grey = self.shot(film, .5).getpixel((320, 180))
        self.assertLess(max(grey) - min(grey), 14, f'grey stays grey: {grey}')

    def test_what_is_wrong_is_said(self):
        with self.assertRaises(cut.CutError) as e:
            self.render({'source': '素材 一/横.mp4', 'duration': 9})
        said = cut.in_chinese(str(e.exception))
        self.assertIn('只有 2.00 秒', said)
        with self.assertRaises(cut.CutError) as e:
            self.render({'source': '坏.mp4'})
        self.assertIn('打不开', cut.in_chinese(str(e.exception)))
        with self.assertRaises(cut.CutError):
            self.render({'source': '素材 一/横.mp4', 'fit': 'stretch'})


@unittest.skipUnless(sys.platform == 'darwin', "Apple's font files")
class MacLetters(unittest.TestCase):
    def test_words_in_a_film_are_simplified_chinese(self):
        """Apple's collection begins with the traditional letters: commas and full stops stood in the middle of the line."""
        font = cut.title_font(40)
        self.assertEqual(font.getname()[0], 'Heiti SC')
        square = Image.new('L', (40, 60))
        ImageDraw.Draw(square).text((0, 0), '。', font=font, fill=255)
        self.assertLess(square.getbbox()[2], 22)      # on the left of its square, not in the middle


class Licences(unittest.TestCase):
    def test_what_goes_with_ffmpeg_is_there(self):
        note = (ROOT / 'tools' / 'NOTICE.md').read_text(encoding='utf-8')
        self.assertIn('ffmpeg.org/releases/ffmpeg-7.1.tar.xz', note)
        self.assertIn('Version 3, 29 June 2007', (ROOT / 'tools' / 'COPYING.GPLv3.txt').read_text(encoding='utf-8'))
        said = re.search(r'ffmpeg version (\S+)', subprocess.run([cut.tool('ffmpeg'), '-version'], capture_output=True).stdout.decode()).group(1)
        version = re.match(r'n?(\d+(?:\.\d+)+)', said).group(1)
        self.assertIn(f'ffmpeg.org/releases/ffmpeg-{version}.tar.xz', note, f'NOTICE.md does not say where the source of {said} is')


if __name__ == '__main__':
    unittest.main()
