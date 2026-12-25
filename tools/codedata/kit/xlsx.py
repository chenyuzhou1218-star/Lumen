"""A real Excel file (.xlsx) from rows, with nothing but the standard library. Came from CodeTools' 做 Excel (2026-12-20).

    rows = cells_of('产品|数量|单价|金额\\n茶|3|¥20|=B2*C2\\n合计|||=SUM(D2:D2)')
    info = write(rows, Path('out/报价.xlsx'), name='报价')    # {'rows', 'columns', 'computed', 'unknown'}

Text cells become real values: 12, 1,200, ¥12.5 / $3 money, 15% percentages, 2026-12-20 dates. =formulas stay formulas, with the
value already worked out for the simple ones (+ - * / ^, cell references, SUM AVERAGE MIN MAX COUNT ROUND ABS over cells and ranges),
so the file shows numbers even where nothing recalculates it; Excel works the rest out when it opens the file. The header is bold on a
tint, frozen, with a filter; a last row starting 合计/总计/Total is bold; columns are as wide as what is in them. Rows may also hold
Python values (numbers, dates, None), as a cd.Table does.
"""
from __future__ import annotations

import ast
from datetime import date, datetime
import math
from pathlib import Path
import re
import zipfile
from xml.sax.saxutils import escape

NUMBER_FORMATS = {'¥': (164, '"¥"#,##0.00'), '$': (165, '"$"#,##0.00'), '%': (10, None), ',': (4, None), 'date': (14, None)}
TOTALS = ('合计', '总计', '小计', 'Total', 'Sum')
EPOCH = date(1899, 12, 30)


class XlsxError(Exception):
    """Something the person can fix, in words."""


def cells_of(text: str) -> list:
    """One row a line, cells separated by |."""
    rows = [[c.strip() for c in line.split('|')] for line in str(text or '').splitlines() if line.strip()]
    if not rows:
        raise XlsxError('一行一行写，列之间用 | 隔开')
    return rows


def col(n: int) -> str:
    out = ''
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _colnum(s: str) -> int:
    n = 0
    for ch in s:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _flat(x):
    out = []
    for v in x:
        out.extend(_flat(v) if isinstance(v, (list, tuple)) else [v] if isinstance(v, (int, float)) else [])
    return out


def evaluate(formula: str, cells: dict):
    """A formula's value for the simple ones a table needs; None for anything else (Excel works it out on opening)."""
    def ref(c: str, r: str):
        v = cells.get(f'{c}{r}')
        if isinstance(v, str) and v.startswith('='):
            v = evaluate(v[1:], cells)
        return v

    def rng(a, b):
        ca, ra = re.match(r'([A-Z]+)(\d+)', a).groups()
        cb, rb = re.match(r'([A-Z]+)(\d+)', b).groups()
        cols = [col(i) for i in range(_colnum(ca), _colnum(cb) + 1)]
        vals = [ref(c, str(r)) for c in cols for r in range(int(ra), int(rb) + 1)]
        return [v for v in vals if isinstance(v, (int, float))]

    fns = {'SUM': lambda *x: sum(_flat(x)), 'AVERAGE': lambda *x: sum(_flat(x)) / len(_flat(x)), 'MIN': lambda *x: min(_flat(x)),
           'MAX': lambda *x: max(_flat(x)), 'COUNT': lambda *x: len(_flat(x)), 'ROUND': lambda v, d=0: round(v, int(d)), 'ABS': abs}
    expr = re.sub(r'\b([A-Z]+\d+):([A-Z]+\d+)\b', lambda m: f'R("{m.group(1)}","{m.group(2)}")', formula.replace('^', '**'))
    expr = re.sub(r'(?<!["\w])([A-Z]{1,3})(\d+)\b(?!["(])', lambda m: f'C("{m.group(1)}","{m.group(2)}")', expr)
    try:
        tree = ast.parse(expr, mode='eval')
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id not in fns and node.id not in ('R', 'C'):
                return None
            if isinstance(node, (ast.Attribute, ast.Subscript, ast.Lambda)):
                return None
        v = eval(compile(tree, '<formula>', 'eval'), {'__builtins__': {}}, {**fns, 'R': rng, 'C': ref})  # names checked above: only these functions
        return v if isinstance(v, (int, float)) and math.isfinite(v) else None
    except (SyntaxError, TypeError, ValueError, ZeroDivisionError, KeyError, AttributeError):
        return None


def _value(v):
    """(value, format kind) of one cell as given: text read as a number, money, percent or date where it is one."""
    if v is None or isinstance(v, bool):
        return ('' if v is None else str(v)), None
    if isinstance(v, (int, float)):
        return (v, None) if math.isfinite(v) else (str(v), None)
    if isinstance(v, datetime):
        v = v.date()
    if isinstance(v, date):
        return (v - EPOCH).days, 'date'
    v = str(v).strip()
    if v.startswith('='):
        return v, None
    if m := re.fullmatch(r'([¥$])\s?(-?[\d,]+(?:\.\d+)?)', v):
        return float(m.group(2).replace(',', '')), m.group(1)
    if m := re.fullmatch(r'(-?\d+(?:\.\d+)?)%', v):
        return float(m.group(1)) / 100, '%'
    if re.fullmatch(r'-?\d{1,3}(,\d{3})+(\.\d+)?', v):
        return float(v.replace(',', '')), ','
    if re.fullmatch(r'-?\d+(\.\d+)?', v):
        return (float(v) if '.' in v else int(v)), None
    if m := re.fullmatch(r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?', v):
        try:
            return (date(int(m.group(1)), int(m.group(2)), int(m.group(3))) - EPOCH).days, 'date'
        except ValueError:
            return v, None
    return v, None


def write(rows: list, path: Path, name: str = '表格', filter: bool = True) -> dict:  # noqa: A002 (the field's name in the guide)
    rows = [list(r) for r in rows if r is not None]
    if not rows or not any(rows):
        raise XlsxError('一行一行写，列之间用 | 隔开')
    cells, kinds = {}, {}
    for r, row in enumerate(rows, 1):
        for c, v in enumerate(row):
            value, kind = _value(v)
            if value != '':
                cells[f'{col(c)}{r}'] = value
            if kind:
                kinds[f'{col(c)}{r}'] = kind
    xml, strings, computed, unknown = [], [], 0, 0
    styles = {None: 0}
    style_list = ['<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>', '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"/>']

    def style_of(kind, bold=False):
        key = (kind, bold)
        if key not in styles:
            fmt = NUMBER_FORMATS[kind][0] if kind else 0
            style_list.append(f'<xf numFmtId="{fmt}" fontId="{1 if bold else 0}" fillId="0" borderId="{1 if bold else 0}" xfId="0" applyNumberFormat="1"' + (' applyFont="1" applyBorder="1"' if bold else '') + '/>')
            styles[key] = len(style_list) - 1
        return styles[key]

    last_row = len(rows)
    width = max(map(len, rows))
    total_row = bool(rows[-1]) and str(rows[-1][0]).strip() in TOTALS
    widths = {}
    for r, row in enumerate(rows, 1):
        out_cells = []
        for c, _ in enumerate(row):
            ref = f'{col(c)}{r}'
            v = cells.get(ref)
            if v is None or v == '':
                continue
            bold = r == 1 or (total_row and r == last_row)
            kind = kinds.get(ref)
            attr = ''
            if isinstance(v, str) and v.startswith('='):
                val = evaluate(v[1:], cells)
                near = next((kinds[x] for x in re.findall(r'[A-Z]{1,3}\d+', v) if kinds.get(x) in ('¥', '$', ',')), None)  # a sum of money is money
                if near:
                    kinds[ref] = near
                s = 1 if r == 1 else style_of(near, bold) if near or bold else 0
                attr = f' s="{s}"' if s else ''
                cached = f'<v>{val:g}</v>' if isinstance(val, (int, float)) else ''
                computed += cached != ''
                unknown += cached == ''
                out_cells.append(f'<c r="{ref}"{attr}><f>{escape(v[1:])}</f>{cached}</c>')
                shown = f'{val:,.2f}' if isinstance(val, float) else str(val)
            elif isinstance(v, (int, float)):
                s = 1 if r == 1 else style_of(kind, bold) if kind or bold else 0
                attr = f' s="{s}"' if s else ''
                out_cells.append(f'<c r="{ref}"{attr}><v>{v}</v></c>')
                shown = f'{v:,.2f}'
            else:
                if v not in strings:
                    strings.append(v)
                s = 1 if r == 1 else style_of(None, True) if bold else 0
                attr = f' s="{s}"' if s else ''
                out_cells.append(f'<c r="{ref}" t="s"{attr}><v>{strings.index(v)}</v></c>')
                shown = v
            w = sum(2 if '一' <= ch <= '鿿' else 1 for ch in str(shown)) + 3
            widths[c] = max(widths.get(c, 8), min(60, w))
        xml.append(f'<row r="{r}">{"".join(out_cells)}</row>')
    cols = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{widths.get(i, 10)}" customWidth="1"/>' for i in range(width))
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    fmts = ''.join(f'<numFmt numFmtId="{fid}" formatCode="{escape(code, {chr(34): "&quot;"})}"/>' for fid, code in NUMBER_FORMATS.values() if code)
    sheet_name = escape(re.sub(r'[\\/?*\[\]:]', ' ', str(name or '表格')).strip()[:31] or 'Sheet1')
    view = '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
    auto = f'<autoFilter ref="A1:{col(width - 1)}{last_row}"/>' if filter and last_row > 1 else ''
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                   '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{sheet_name}" sheetId="1" r:id="rId1"/></sheets><calcPr fullCalcOnLoad="1"/></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{ns}">{view}<cols>{cols}</cols><sheetData>{"".join(xml)}</sheetData>{auto}</worksheet>')
        z.writestr('xl/sharedStrings.xml', f'<?xml version="1.0" encoding="UTF-8"?><sst xmlns="{ns}" count="{len(strings)}" uniqueCount="{len(strings)}">' + ''.join(f'<si><t xml:space="preserve">{escape(s)}</t></si>' for s in strings) + '</sst>')
        z.writestr('xl/styles.xml', f'<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="{ns}"><numFmts count="{fmts.count("<numFmt ")}">{fmts}</numFmts>'
                   '<fonts count="2"><font><sz val="11"/><name val="Microsoft YaHei"/></font><font><b/><sz val="11"/><name val="Microsoft YaHei"/></font></fonts>'
                   '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFEEF2FA"/></patternFill></fill></fills>'
                   '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left/><right/><top/><bottom style="thin"><color rgb="FFC8CED8"/></bottom><diagonal/></border></borders>'
                   f'<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="{len(style_list)}">{"".join(style_list)}</cellXfs></styleSheet>')
    return {'rows': len(rows), 'columns': width, 'computed': computed, 'unknown': unknown, 'file': str(path)}


def lines_of(info: dict) -> list:
    """What was made, in words (whole lines, so that i18n.localize can say them in Lumen's language)."""
    lines = [f'{info["rows"]} 行 {info["columns"]} 列的表格']
    if info['computed'] or info['unknown']:
        lines.append(f'{info["computed"]} 个公式已经算好值，打开就能看到')
        if info['unknown']:
            lines.append(f'{info["unknown"]} 个公式要 Excel 打开时再算')
    return lines
