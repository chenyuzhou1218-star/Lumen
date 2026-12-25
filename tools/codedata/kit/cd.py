"""What analysis.py imports. It reads data, works it out, and writes a report: every number in the report came from the data by this code.

    import cd
    t = cd.read('sales.xlsx')
    by = t.group('地区', sum='销售额').sort('销售额（合计）', down=True)
    cd.title('一季度销售')
    cd.say('华东最多。', evidence=by.head(1))
    cd.chart(cd.hbar(by.col('地区'), by.col('销售额（合计）'), '各地区销售额'))
    cd.table(by)
"""
from __future__ import annotations

from datetime import date, datetime
from html import escape
import json
from pathlib import Path
import re

from charts import bar, chinese, donut, histogram, hbar, line, named, scatter, short  # noqa: F401  (for analysis.py)
from stats import correlate, forecast, rank_outliers, share, trend  # noqa: F401
from tables import DataError, Table, profile  # noqa: F401
from tables import read as _read

REPORT: list = []
FACTS: list = []
SOURCES: list = []
TITLE = {'text': ''}
NOTES: list = []


def read(path: str, sheet=None, header_row=0) -> Table:
    t = _read(path, sheet, header_row)
    SOURCES.append({'file': str(path), 'rows': len(t), 'columns': t.columns})
    return t


def title(text: str) -> None:
    TITLE['text'] = text


def head(text: str) -> None:
    REPORT.append(f'<h2>{escape(text)}</h2>')


def say(text: str, evidence=None) -> None:
    """A sentence of the report. evidence: the Table or number it rests on, kept in out/facts.json so that it can be checked again."""
    shown = re.sub(r'\*\*(.+?)\*\*', lambda m: f'<b>{m.group(1)}</b>', escape(text))  # **what matters** stands out
    REPORT.append(f'<p>{shown}</p>')
    if evidence is not None:
        FACTS.append({'said': text.replace('**', ''), 'evidence': _plain(evidence)})


def chart(svg: str) -> None:
    REPORT.append(f'<figure>{svg}</figure>')


def stats(items: dict) -> None:
    """A row of headline numbers: cd.stats({'总销售额': 1200, '订单数': 86})"""
    cells = ''.join(f'<div><strong>{escape(_show(v))}</strong><span>{escape(str(k))}</span></div>' for k, v in items.items())
    REPORT.append(f'<div class="stats">{cells}</div>')
    FACTS.append({'said': '头条数字', 'evidence': _plain(items)})


def table(t: Table, most=30) -> None:
    like = lambda v: isinstance(v, (int, float)) or isinstance(v, str) and bool(re.fullmatch(r'[-+−]?[¥$€£]?[\d,.]+\s*[%％万亿KMB]?', v))  # noqa: E731
    number = [sum(like(r[i]) for r in t.rows[:most]) * 2 > sum(r[i] is not None for r in t.rows[:most]) for i in range(len(t.columns))]
    head_row = ''.join(f'<th class="{"n" if number[i] else ""}">{escape(str(c))}</th>' for i, c in enumerate(t.columns))
    rows = []
    for r in t.rows[:most]:
        rows.append('<tr>' + ''.join(f'<td class="{"n" if number[i] else ""}">{escape(_show(c))}</td>' for i, c in enumerate(r)) + '</tr>')
    more = f'<p class="note">共 {len(t)} 行，这里显示前 {most} 行。</p>' if len(t) > most else ''
    REPORT.append(f'<div class="scroll"><table><thead><tr>{head_row}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>{more}')


def _show(v) -> str:
    if v is None:
        return '—'
    if isinstance(v, bool):
        return '是' if v else '否'
    if isinstance(v, float):
        return f'{v:,.2f}'.rstrip('0').rstrip('.')
    if isinstance(v, int):
        return f'{v:,}'
    return str(v)


def _plain(v):
    if isinstance(v, Table):
        return {'columns': v.columns, 'rows': [[_plain(c) for c in r] for r in v.rows[:50]], 'count': len(v)}
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v[:50]]
    if isinstance(v, (date, datetime)):
        return str(v)
    return v


def note(text: str) -> None:
    """How the data was handled: collected in a box at the end of the report."""
    NOTES.append(text)


STYLE = """
:root{color-scheme:light;--ink:#14171f;--ink2:#5b6270;--line:#e7e9ee;--soft:#f5f7fa;--accent:#2458e6}
@page{size:A4;margin:18mm 16mm 18mm;@bottom-center{content:counter(page) " / " counter(pages);font:9pt system-ui,sans-serif;color:#5b6270}}
*{box-sizing:border-box}body{margin:0;background:#fff;color:var(--ink);font:15.5px/1.75 'Segoe UI','Microsoft YaHei','PingFang SC','Noto Sans CJK SC',system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:56px 28px 72px}h1{font-size:32px;line-height:1.3;letter-spacing:-.01em;margin:0 0 4px}.when{color:var(--ink2);font-size:14px;margin:0 0 26px}
h2{font-size:20px;line-height:1.4;margin:44px 0 8px;break-after:avoid}p{margin:8px 0;max-width:44em}p b{font-weight:650}
figure{margin:18px 0 22px;break-inside:avoid}figure svg{display:block;width:100%;height:auto}.stats{display:flex;flex-wrap:wrap;margin:22px 0 10px;border-top:1px solid var(--line);border-bottom:1px solid var(--line);break-inside:avoid}
.stats div{flex:1;min-width:140px;padding:16px 18px 14px;border-left:1px solid var(--line)}.stats div:first-child{border-left:0;padding-left:0}.stats strong{display:block;font-size:29px;line-height:1.25;letter-spacing:-.02em;font-variant-numeric:tabular-nums;white-space:nowrap}.stats span{color:var(--ink2);font-size:13.5px}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;margin:14px 0}thead{display:table-header-group}tr{break-inside:avoid}th{text-align:left;color:var(--ink2);font-weight:600;border-bottom:1.5px solid var(--ink);padding:7px 10px}th.n,td.n{text-align:right;font-variant-numeric:tabular-nums}td{border-bottom:1px solid var(--line);padding:7px 10px}
.note{color:var(--ink2);font-size:13px}.how{background:var(--soft);border-radius:12px;padding:16px 22px;margin-top:44px;break-inside:avoid}.how b{font-size:14.5px}.how ul{margin:6px 0 0;padding-left:1.2em;color:var(--ink2);font-size:13.5px}footer{color:var(--ink2);font-size:13px;margin-top:26px}
@media print{main{max-width:none;padding:0}.scroll{overflow:visible}}
"""


def save_csv(t: Table, name: str) -> None:
    """A cleaned table as a new file, beside the report. The user's own file stays as it was."""
    import csv

    path = Path('out') / f'{name}.csv'
    path.parent.mkdir(exist_ok=True)
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(t.columns)
        w.writerows(t.rows)
    FACTS.append({'said': f'存了 {path}', 'evidence': len(t)})


def save_xlsx(t, name: str, sheet: str = '') -> Path:
    """A real Excel file beside the report: a Table (its columns and rows, values kept as numbers and dates), or rows of cells, or text
    with one row a line and cells separated by | where =formulas stay formulas (xlsx.py says what is understood)."""
    import xlsx

    if isinstance(t, Table):
        rows = [list(t.columns)] + [list(r) for r in t.rows]
    elif isinstance(t, str):
        rows = xlsx.cells_of(t)
    else:
        rows = [list(r) for r in t]
    path = Path('out') / f'{name}.xlsx'
    info = xlsx.write(rows, path, sheet or name)
    FACTS.append({'said': f'存了 {path}', 'evidence': info['rows'] - 1})
    return path


def finish(folder: Path) -> dict:
    out = folder / 'out'
    out.mkdir(exist_ok=True)
    origin = ('、' if chinese() else ', ').join(f"{s['file']}（{s['rows']:,} 行）" if chinese() else f"{s['file']} ({s['rows']:,} rows)" for s in SOURCES) or '—'
    zh = chinese()
    how = f'<section class="how"><b>{"数据是怎么处理的" if zh else "How the data was handled"}</b><ul>{"".join(f"<li>{escape(n)}</li>" for n in NOTES)}</ul></section>' if NOTES else ''
    page = (f'<!doctype html><html lang="{"zh-CN" if zh else "en"}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(TITLE["text"] or "数据报告")}</title>'
            f'<style>{STYLE}</style></head><body><main><h1>{escape(TITLE["text"])}</h1><p class="when">{date.today().isoformat()}</p>{"".join(REPORT)}{how}<footer>{"数据来源：" if zh else "Source: "}{escape(origin)}</footer></main></body></html>')
    (out / 'report.html').write_text(page, encoding='utf-8')
    (out / 'facts.json').write_text(json.dumps({'sources': SOURCES, 'facts': FACTS}, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'output': 'out/report.html', 'sources': SOURCES, 'facts': len(FACTS), 'parts': len(REPORT)}
