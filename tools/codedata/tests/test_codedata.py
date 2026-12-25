"""What CodeData promises: any table people have is read, large ones quickly, and every figure in a report is the data's own.
`python -m unittest discover -s tests` (no browser is needed)."""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'kit'))

import auto  # noqa: E402
import cd  # noqa: E402
import charts  # noqa: E402
import tables  # noqa: E402

HEAD = ['订单号', '日期', '城市', '金额', '备注']


def rows(n: int) -> list:
    return [[f'D{i:06d}', f'2026-{i % 11 + 1:02d}-{i % 28 + 1:02d}', ('上海', '北京', '')[i % 3], f'{(i * 37) % 900 + 10.5:.2f}' if i % 50 else f'￥{i + 1:,}.00', ''] for i in range(n)]


class Case(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix='数据 ')
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def write(self, name: str, data: list, code='utf-8-sig', mark=',') -> Path:
        p = self.dir / name
        with open(p, 'w', encoding=code, newline='') as f:
            csv.writer(f, delimiter=mark).writerows(data)
        return p

    def run_tool(self, *args, lang='zh') -> dict:
        p = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'codedata.py'), *map(str, args)], capture_output=True, text=True, encoding='utf-8', env={**os.environ, 'LUMEN_LANG': lang}, timeout=120)
        return json.loads(p.stdout.strip().splitlines()[-1])


class Tables(Case):
    def test_any_encoding_any_separator(self):
        for code, mark in (('gbk', ';'), ('utf-16', '\t'), ('utf-8', ','), ('utf-8-sig', '|')):
            t = tables.read(self.write('表.csv', [HEAD] + rows(60)[1:], code, mark))
            self.assertEqual(t.columns, HEAD, code)
            self.assertAlmostEqual(t.rows[0][3], 47.5)
            self.assertEqual(str(t.rows[0][1]), '2026-02-02')

    def test_a_large_table_is_looked_at_in_seconds(self):
        """Every far value once worked out the median of the whole column again: 100 seconds on 100,000 rows."""
        t = tables.Table(['值'], [[i % 100 if i % 25 else 5000 + i] for i in range(100_000)])
        start = time.time()
        info = tables.profile(t)
        self.assertLess(time.time() - start, 6)
        self.assertEqual(info['columns'][0]['far_values'], 4000)

    def test_bad_files_are_said_in_words(self):
        for name, data in (('空.csv', b''), ('假.xlsx', b'PK no'), ('旧.xls', b'x')):
            (self.dir / name).write_bytes(data)
            with self.assertRaises(tables.DataError, msg=name):
                tables.read(self.dir / name)
        t = tables.read(self.write('不齐.csv', [['a', 'b'], ['1'], ['1', '2', '3']]))
        self.assertEqual((len(t.columns), t.rows[1][2], t.rows[0][1]), (3, 3, None), 'a longer row keeps its cells')

    def test_a_month_of_what_is_no_date_is_empty(self):
        t = tables.read(self.write('日.csv', [['日期', 'x'], ['2026-03-05', '1'], ['不知道', '2']]))
        self.assertEqual(t.month('日期').col('月份'), ['2026-03', None])


class Charts(unittest.TestCase):
    def test_figures_are_written_as_the_reader_does(self):
        os.environ['LUMEN_LANG'] = 'zh'
        self.assertEqual([charts.short(v) for v in (3753977.7, 128000000, 9999, 0.1234567, 12345)], ['375.4万', '1.28亿', '9,999', '0.1235', '1.23万'])
        os.environ['LUMEN_LANG'] = 'en'
        self.assertEqual([charts.short(v) for v in (3753977.7, 12345)], ['3.75M', '12.35K'])
        os.environ['LUMEN_LANG'] = 'zh'
        svg = charts.hbar(['甲', None], [3753977.7, 5], '标题', unit='元')
        self.assertNotIn('None', svg)
        import re
        right = [float(x) + charts._width_of(t, 12) for x, t in re.findall(r'<text x="([0-9.]+)"[^>]*text-anchor="start"[^>]*>([^<]*万元)<', svg)]
        self.assertTrue(right and max(right) <= 720, 'the figure at the tip must not be cut off')


class Report(Case):
    def test_a_report_from_columns_alone(self):
        data = rows(900)
        source = self.write('订单.csv', [HEAD] + data + data[:7])
        before = source.read_bytes()
        self.run_tool('init', self.dir)
        r = self.run_tool('auto', self.dir, '--no-pictures')
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['picked'], {'file': '订单.csv', 'value': '金额', 'date': '日期', 'by': ['城市']})
        page = (self.dir / 'out' / 'report.html').read_text(encoding='utf-8')
        total = sum(float(x[3].replace('￥', '').replace(',', '')) for x in data)
        self.assertIn(charts.short(total), page)
        self.assertIn('有 7 行和别的行一模一样', page)
        for wrong in ('None', '\\1', '**', 'nan'):
            self.assertNotIn(wrong, page.split('<main>')[1])
        self.assertEqual(source.read_bytes(), before, 'the user\'s file stays as it was')
        with zipfile.ZipFile(self.dir / 'out' / '城市汇总.xlsx') as z:
            [ET.fromstring(z.read(n)) for n in z.namelist() if n.endswith(('.xml', '.rels'))]
        self.assertTrue(self.run_tool('recheck', self.dir)['ok'])

    def test_other_choices_and_english(self):
        self.write('订单.csv', [HEAD] + rows(300))
        self.run_tool('init', self.dir)
        r = self.run_tool('auto', self.dir, '--value', '', '--date', '', '--by', '城市', '--no-pictures', lang='en')
        self.assertTrue(r['ok'], r)
        page = (self.dir / 'out' / 'report.html').read_text(encoding='utf-8')
        self.assertIn('300</b> records in all', page)
        self.assertIn('没有这些列', self.run_tool('auto', self.dir, '--by', '不存在')['error'])

    def test_a_script_written_by_hand_is_kept(self):
        self.write('订单.csv', [HEAD] + rows(40))
        self.run_tool('init', self.dir)
        (self.dir / 'analysis.py').write_text('# 我自己写的', encoding='utf-8')
        self.run_tool('auto', self.dir, '--no-pictures')
        self.assertEqual((self.dir / 'analysis_旧.py').read_text(encoding='utf-8'), '# 我自己写的')

    def test_what_is_suggested(self):
        t = tables.read(self.write('a.csv', [['客户编号', '年份', '利润', '数量', '地区']] + [[i, 2026, i * 3 % 71, i % 5, 'ABC'[i % 3]] for i in range(200)]))
        self.assertEqual(auto.suggest(tables.profile(t)), {'value': '利润', 'date': '', 'groups': ['地区']})


if __name__ == '__main__':
    unittest.main()
