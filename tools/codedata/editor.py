"""CodeData's window. It is app_window.py with what is particular to CodeData: pick a file and the columns to look at, and the report is written."""
from __future__ import annotations

from pathlib import Path
import sys

import right_python

right_python.use('PySide6')

from app_window import Action, Config, Project, launch  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'kit'))

DATA = ('.csv', '.tsv', '.xlsx', '.json', '.txt')


class DataProject(Project):
    def __init__(self, *a, **k):
        self.looked: dict = {}
        super().__init__(*a, **k)

    def api_files(self) -> dict:
        """The data files in the project, and when the report was last made."""
        if self.folder is None:
            return {'files': []}
        report = self.folder / 'out' / 'report.html'
        return {'files': [f.name for f in sorted(self.folder.iterdir()) if f.is_file() and f.suffix.lower() in DATA and f.name != 'project.json'],
                'report': f'{report.resolve().as_uri()}?v={report.stat().st_mtime_ns}' if report.is_file() else ''}

    def api_columns(self, file: str) -> dict:
        """What each column holds, what is wrong with the data, and which columns are the likely ones."""
        import auto
        import tables

        path = self.folder / file
        try:
            key = (str(path), path.stat().st_mtime_ns)
            if key not in self.looked:
                t = tables.read(path)
                info = tables.profile(t)
                show = lambda v: '' if v is None else f'{v:,.6g}' if isinstance(v, float) else str(v)  # noqa: E731
                self.looked = {key: {'rows': info['rows'], 'warnings': info['warnings'], 'likely': auto.suggest(info),
                                     'columns': [{'name': str(c['name']), 'kind': c.get('kind', 'text'), 'missing': c['missing'], 'unique': c['unique'],
                                                  'about': f"{show(c['min'])} – {show(c['max'])}" if c.get('kind') == 'number' else f"{c['first'][:10]} – {c['last'][:10]}" if c.get('kind') == 'date' else '、'.join(str(k)[:12] for k, _n in c.get('top', [])[:3])} for c in info['columns']]}}
            return self.looked[key]
        except (tables.DataError, OSError) as e:
            return {'error': str(e)}

    def api_auto(self, file: str, value: str = '', date: str = '', by: list | None = None) -> dict:
        self.run(Action('做报告', ['auto', '{folder}', '--file', file, '--value', value, '--date', date, *[x for g in (by or ['']) for x in ('--by', g)]]))
        return {}


def describe(answer: dict) -> list:
    out = []
    for f in answer.get('files') or []:
        out.append(f"{f['file']}：{f['rows']} 行")
        for c in f['columns']:
            bits = f"{c['name']}（{c.get('kind')}）缺 {c['missing']} 个，{c['unique']} 种"
            if c.get('kind') == 'number':
                bits += f"，{c['min']} 到 {c['max']}，合计 {c['sum']}"
            out.append(bits)
    if answer.get('output'):
        out.append(f"报告做好了：{answer['output']}，{answer.get('facts', 0)} 条结论带着依据")
    if not out:
        out.append(f"复核通过：{answer.get('facts', 0)} 条结论的数字都和上次一样")
    return out


CONFIG = Config('CodeData', HERE / 'codedata.py', '把 Excel 或 CSV 用“加入文件”放进项目。“体检”看数据有没有问题，“生成报告”运行左边的分析代码，“复核”重算一遍对比每个数字。',
                ('analysis.py',), [Action('体检', ['look', '{folder}']), Action('生成报告', ['run', '{folder}', '--pictures'], True), Action('复核', ['recheck', '{folder}'])],
                opens=[('打开报告', 'out/report.html'), ('打开 PDF', 'out/report.pdf'), ('打开文件夹', 'out')], add_files='数据 (*.xlsx *.csv *.tsv *.json *.txt)', describe=describe, studio_files=('analysis.py',))
PROJECT = DataProject  # webkit/check.py opens the window with it


if __name__ == '__main__':
    sys.exit(launch(CONFIG, PROJECT))
