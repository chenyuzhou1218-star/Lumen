"""Rows into a real Excel file, quickly (100,000 rows in a few seconds) and without a library. Numbers become numbers, 2026-12-23 a date;
codes like 0012 and long ids stay text, so that nothing loses its zeros or its last digits."""
from __future__ import annotations

from datetime import date
from pathlib import Path
import re
import zipfile
from xml.sax.saxutils import escape

M = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
P = 'http://schemas.openxmlformats.org/package/2006'
H = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
NUM = re.compile(r'-?(0|[1-9]\d{0,14})(\.\d{1,12})?$')
DAY = re.compile(r'(\d{4})[-/](\d{1,2})[-/](\d{1,2})$')
BAD = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')


def col(n: int) -> str:
    s = ''
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def cell(ref: str, v, head: bool) -> str:
    if v is None or v == '':
        return ''
    if not head:
        if isinstance(v, bool):
            return f'<c r="{ref}" t="b"><v>{int(v)}</v></c>'
        if isinstance(v, (int, float)) and abs(v) < 1e15:
            return f'<c r="{ref}"><v>{v!r}</v></c>'
        s = str(v).strip()
        if NUM.match(s):
            return f'<c r="{ref}"><v>{s}</v></c>'
        if m := DAY.match(s):
            try:
                return f'<c r="{ref}" s="2"><v>{(date(*map(int, m.groups())) - date(1899, 12, 30)).days}</v></c>'
            except ValueError:
                pass
    return f'<c r="{ref}" t="inlineStr"{" s=" + chr(34) + "1" + chr(34) if head else ""}><is><t xml:space="preserve">{escape(BAD.sub("", str(v))[:32767])}</t></is></c>'


def write(path: Path, rows: list, name: str = 'Sheet1') -> Path:
    wide = max(map(len, rows))
    letters = [col(i) for i in range(wide)]
    size = [min(48, max([6] + [sum(2 if ord(c) > 0x2E7F else 1 for c in str(r[i])) for r in rows[:200] if i < len(r) and r[i] is not None]) + 3) for i in range(wide)]
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        z.writestr('[Content_Types].xml', H + f'<Types xmlns="{P}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   + ''.join(f'<Override PartName="/xl/{p}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.{t}+xml"/>' for p, t in (('workbook.xml', 'sheet.main'), ('worksheets/sheet1.xml', 'worksheet'), ('styles.xml', 'styles'))) + '</Types>')
        z.writestr('_rels/.rels', H + f'<Relationships xmlns="{P}/relationships"><Relationship Id="rId1" Type="{R}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/_rels/workbook.xml.rels', H + f'<Relationships xmlns="{P}/relationships"><Relationship Id="rId1" Type="{R}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="{R}/styles" Target="styles.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', H + f'<workbook xmlns="{M}" xmlns:r="{R}"><sheets><sheet name="{escape(name[:31])}" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/styles.xml', H + f'<styleSheet xmlns="{M}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
                   '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="14" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs></styleSheet>')
        with z.open('xl/worksheets/sheet1.xml', 'w', force_zip64=True) as f:
            f.write((H + f'<worksheet xmlns="{M}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>' + ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(size)) + '</cols><sheetData>').encode())
            part = []
            for n, r in enumerate(rows, 1):
                part.append(f'<row r="{n}">' + ''.join(cell(f'{letters[i]}{n}', v, n == 1) for i, v in enumerate(r)) + '</row>')
                if len(part) == 2000:
                    f.write(''.join(part).encode())
                    part = []
            f.write((''.join(part) + f'</sheetData><autoFilter ref="A1:{letters[-1]}{len(rows)}"/></worksheet>').encode())
    return path
