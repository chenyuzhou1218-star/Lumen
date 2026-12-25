"""A PowerPoint file, written as what it is: a zip of XML. Only Python's own library.

Everything stays what a person expects to edit: titles and texts sit in the layout's own placeholders (so the outline, the layouts and a screen
reader work), charts are real charts with their numbers in a small workbook, tables are tables, colours are the theme's, notes are the notes.
"""
from __future__ import annotations

import datetime
import io
from pathlib import Path
import re
import zipfile
from xml.sax.saxutils import escape, quoteattr

import measure

XMLH = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS = f'xmlns:a="{A}" xmlns:r="{R}" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
CT = 'application/vnd.openxmlformats-officedocument.'
PX = 9525          # one pixel of the 1280 x 720 page
CJK = re.compile(r'[⺀-鿿＀-￯]')
BAD = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')


def e(v) -> int:
    return int(round(v * PX))


def words(v) -> str:
    return escape(BAD.sub('', str(v)))


def rels(items: list) -> str:
    return (XMLH + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + ''.join(f'<Relationship Id="{i}" Type="{t if "://" in t else R + "/" + t}" Target={quoteattr(target)}{" TargetMode=" + chr(34) + "External" + chr(34) if outside else ""}/>' for i, t, target, outside in items) + '</Relationships>')


class Look:
    """The deck's theme as PowerPoint knows it: a colour of the theme is written by its name, so that changing the theme changes the slides."""

    def __init__(self, theme: dict, font: str):
        self.t, self.font = theme, font
        self.face = measure.FONTS.get(font, (font,))[0]
        s = theme['series']
        self.names = {}
        for name, color in (('accent6', s[5]), ('accent5', s[4]), ('accent4', s[3]), ('accent3', s[2]), ('accent2', s[1]), ('accent1', theme['accent']), ('bg2', theme['soft']), ('tx2', theme['ink2']), ('tx1', theme['ink']), ('bg1', theme['bg'])):
            self.names[color.lower()] = name
        f = measure._face(font, False)
        self.natural = sum(f.getmetrics()) / 200 if f is not None else 1.32

    def color(self, c: str, alpha: float | None = None) -> str:
        inner = f'<a:alpha val="{int(alpha * 100000)}"/>' if alpha is not None and alpha < 1 else ''
        name = self.names.get(c.lower())
        return f'<a:schemeClr val="{name}">{inner}</a:schemeClr>' if name else f'<a:srgbClr val="{c.lstrip("#").upper()}">{inner}</a:srgbClr>'

    def fill(self, c: str, alpha: float | None = None) -> str:
        return f'<a:solidFill>{self.color(c, alpha)}</a:solidFill>'

    def theme_xml(self, name: str) -> str:
        t, s = self.t, self.t['series']
        c = lambda tag, v: f'<a:{tag}><a:srgbClr val="{v.lstrip("#").upper()}"/></a:{tag}>'  # noqa: E731
        colors = ''.join(c(tag, v) for tag, v in (('dk1', t['ink']), ('lt1', t['bg']), ('dk2', t['ink2']), ('lt2', t['soft']), ('accent1', t['accent']), ('accent2', s[1]), ('accent3', s[2]), ('accent4', s[3]), ('accent5', s[4]), ('accent6', s[5]), ('hlink', t['accent']), ('folHlink', t['ink2'])))
        font = ''.join(f'<a:{k}><a:latin typeface="{self.face}"/><a:ea typeface="{self.face}"/><a:cs typeface=""/></a:{k}>' for k in ('majorFont', 'minorFont'))
        ph = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        return (XMLH + f'<a:theme xmlns:a="{A}" name="{words(name)}"><a:themeElements><a:clrScheme name="{words(name)}">{colors}</a:clrScheme><a:fontScheme name="{words(name)}">{font}</a:fontScheme><a:fmtScheme name="Office">'
                f'<a:fillStyleLst>{ph * 3}</a:fillStyleLst><a:lnStyleLst>' + ''.join(f'<a:ln w="{w}" cap="flat" cmpd="sng" algn="ctr">{ph}<a:prstDash val="solid"/></a:ln>' for w in (6350, 12700, 19050))
                + f'</a:lnStyleLst><a:effectStyleLst>{"<a:effectStyle><a:effectLst/></a:effectStyle>" * 3}</a:effectStyleLst><a:bgFillStyleLst>{ph * 3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>')


class Slide:
    """One slide's shapes and what they point at."""

    def __init__(self, book: 'Book', number: int):
        self.book, self.look, self.number = book, book.look, number
        self.rels, self.next = [], 2

    def rel(self, kind: str, target: str, outside: bool = False) -> str:
        for i, k, t, _o in self.rels:
            if (k, t) == (kind, target):
                return i
        self.rels.append((f'rId{len(self.rels) + 1}', kind, target, outside))
        return self.rels[-1][0]

    def id(self) -> int:
        self.next += 1
        return self.next - 1

    # ---- text

    def run(self, r: dict, p: dict, major: bool) -> str:
        color = r.get('color') or p.get('color', '#000000')
        face = 'mj' if major else 'mn'
        link = f'<a:hlinkClick r:id="{self.rel("hyperlink", r["link"], True)}"/>' if r.get('link') else ''
        lang = 'lang="zh-CN" altLang="en-US"' if CJK.search(r['text']) else 'lang="en-US" altLang="zh-CN"'
        bold = 1 if r.get('bold') or p.get('bold') else 0
        return (f'<a:r><a:rPr {lang} sz="{int(round(p.get("size", 20) * 75 / 50) * 50)}" b="{bold}" dirty="0">{self.look.fill(color)}<a:latin typeface="+{face}-lt"/><a:ea typeface="+{face}-ea"/>{link}</a:rPr><a:t>{words(r["text"])}</a:t></a:r>')

    def para(self, p: dict, major: bool, last: bool) -> str:
        size = p.get('size', 20)
        step = e(measure.indent(size))
        props = f'algn="{ {"center": "ctr", "right": "r"}.get(p.get("align"), "l") }"'
        if p.get('bullet'):
            mark = f'<a:buClr>{self.look.color(p.get("mark") or self.look.t["accent"])}</a:buClr><a:buFont typeface="Arial"/><a:buChar char="•"/>'
            props = f'marL="{step}" indent="-{step}" ' + props
        else:
            mark = '<a:buNone/>'
            props = f'marL="{step if p.get("indent") else 0}" indent="0" ' + props
        lead = int(round(p.get('lead', measure.LEAD) / self.look.natural * 100)) * 1000
        gap = '' if last else f'<a:spcAft><a:spcPts val="{int(round(p.get("space", 0) * 75))}"/></a:spcAft>'
        body = ''
        for r in p.get('runs') or [{'text': str(p.get('text', ''))}]:
            pieces = r['text'].split('\n')
            for i, piece in enumerate(pieces):
                body += ('<a:br/>' if i else '') + (self.run({**r, 'text': piece}, p, major) if piece else '')
        return f'<a:p><a:pPr {props}><a:lnSpc><a:spcPct val="{lead}"/></a:lnSpc><a:spcBef><a:spcPts val="0"/></a:spcBef>{gap}{mark}</a:pPr>{body}</a:p>'

    def frame(self, t: dict, tag: str = 'a') -> str:
        return f'<{tag}:xfrm><a:off x="{e(t["x"])}" y="{e(t["y"])}"/><a:ext cx="{max(0, e(t["w"]))}" cy="{max(0, e(t["h"]))}"/></{tag}:xfrm>'

    def text(self, t: dict, layout: str) -> str:
        i, role = self.id(), t.get('role')
        holder = {'title': '<p:ph type="ctrTitle"/>' if layout == 'title' else '<p:ph type="title"/>', 'subtitle': '<p:ph type="subTitle" idx="1"/>' if layout == 'title' else '<p:ph type="body" idx="1"/>' if layout == 'section' else '',
                  'body': '<p:ph idx="1"/>', 'footer': '<p:ph type="ftr" sz="quarter" idx="11"/>', 'number': '<p:ph type="sldNum" sz="quarter" idx="12"/>'}.get(role, '')
        name = {'title': '标题', 'subtitle': '副标题', 'body': '正文', 'footer': '页脚', 'number': '页码'}.get(role) or t.get('name') or '文字'
        anchor = {'middle': 'ctr', 'bottom': 'b'}.get(t.get('valign'), 't')
        major = role == 'title'
        if role == 'number':
            p = t['paras'][0]
            paras = (f'<a:p><a:pPr algn="r"/><a:fld id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum"><a:rPr lang="zh-CN" sz="{int(p["size"] * 75)}">{self.look.fill(p["color"])}</a:rPr><a:t>{self.number}</a:t></a:fld></a:p>')
        else:
            paras = ''.join(self.para(p, major, k == len(t['paras']) - 1) for k, p in enumerate(t['paras']))
        kind = f'<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr>{holder}</p:nvPr>' if holder else '<p:cNvSpPr txBox="1"/><p:nvPr/>'
        shape = '' if holder else '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/>'
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{words(name)} {i}"/>{kind}</p:nvSpPr><p:spPr>{self.frame(t)}{shape}</p:spPr>'
                f'<p:txBody><a:bodyPr vert="horz" wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" rtlCol="0" anchor="{anchor}"><a:normAutofit/></a:bodyPr><a:lstStyle/>{paras}</p:txBody></p:sp>')

    # ---- shapes

    def shape(self, t: dict) -> str:
        i, kind = self.id(), t['kind']
        if kind == 'line':
            return (f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{i}" name="线 {i}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr><p:spPr>{self.frame(t)}<a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
                    f'<a:ln w="{e(t.get("width", 1))}">{self.look.fill(t["color"])}</a:ln></p:spPr></p:cxnSp>')
        if kind == 'path':
            d, at = '', re.findall(r'[MLCZ]|-?\d+(?:\.\d+)?', t['d'])
            k = 0
            while k < len(at):
                op, need = at[k], {'M': 2, 'L': 2, 'C': 6, 'Z': 0}[at[k]]
                nums = [int(round(float(v))) for v in at[k + 1:k + 1 + need]]
                pts = ''.join(f'<a:pt x="{nums[q]}" y="{nums[q + 1]}"/>' for q in range(0, need, 2))
                d += {'M': f'<a:moveTo>{pts}</a:moveTo>', 'L': f'<a:lnTo>{pts}</a:lnTo>', 'C': f'<a:cubicBezTo>{pts}</a:cubicBezTo>', 'Z': '<a:close/>'}[op]
                k += 1 + need
            geom = f'<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="0" t="0" r="r" b="b"/><a:pathLst><a:path w="1000" h="1000">{d}</a:path></a:pathLst></a:custGeom>'
        elif kind == 'ellipse':
            geom = '<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom>'
        elif t.get('radius'):
            geom = f'<a:prstGeom prst="roundRect"><a:avLst><a:gd name="adj" fmla="val {int(min(50000, t["radius"] / max(1, min(t["w"], t["h"])) * 100000))}"/></a:avLst></a:prstGeom>'
        else:
            geom = '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        if t.get('alpha'):
            a, b = t['alpha']
            fill = f'<a:gradFill rotWithShape="1"><a:gsLst><a:gs pos="0">{self.look.color(t["fill"], a)}</a:gs><a:gs pos="100000">{self.look.color(t["fill"], b)}</a:gs></a:gsLst><a:lin ang="5400000" scaled="0"/></a:gradFill>'
        else:
            fill = self.look.fill(t['fill']) if t.get('fill') else '<a:noFill/>'
        edge = f'<a:ln w="{e(t.get("width", 1))}">{self.look.fill(t["stroke"])}</a:ln>' if t.get('stroke') else '<a:ln><a:noFill/></a:ln>'
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="形状 {i}"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr><p:spPr>{self.frame(t)}{geom}{fill}{edge}</p:spPr>'
                '<p:txBody><a:bodyPr rtlCol="0" anchor="ctr"/><a:lstStyle/><a:p><a:endParaRPr lang="zh-CN" altLang="en-US"/></a:p></p:txBody></p:sp>').replace(' userDrawn="1"', '')

    def picture(self, t: dict) -> str:
        i = self.id()
        name = self.book.media(t['file'])
        rid = self.rel('image', f'../media/{name}')
        iw, ih = t['pixels']
        crop, box = '', dict(t)
        if t.get('fit') == 'logo':
            k = min(t['w'] / iw, t['h'] / ih)
            box['w'], box['h'], box['y'] = iw * k, ih * k, t['y'] + (t['h'] - ih * k) / 2
        else:                                       # filled, as on the page: what sticks out is cropped, and can be un-cropped in PowerPoint
            want, have = t['w'] / t['h'], iw / ih
            if have > want:
                cut = int((1 - want / have) / 2 * 100000)
                crop = f'<a:srcRect l="{cut}" r="{cut}"/>'
            elif have < want:
                cut = int((1 - have / want) / 2 * 100000)
                crop = f'<a:srcRect t="{cut}" b="{cut}"/>'
        geom = 'ellipse' if t.get('shape') == 'circle' else 'roundRect' if t.get('radius') else 'rect'
        adj = f'<a:gd name="adj" fmla="val {int(min(50000, t["radius"] / min(t["w"], t["h"]) * 100000))}"/>' if geom == 'roundRect' else ''
        return (f'<p:pic><p:nvPicPr><p:cNvPr id="{i}" name="图片 {i}" descr={quoteattr(BAD.sub("", t.get("alt") or ""))}/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
                f'<p:blipFill><a:blip r:embed="{rid}"/>{crop}<a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>{self.frame(box)}<a:prstGeom prst="{geom}"><a:avLst>{adj}</a:avLst></a:prstGeom></p:spPr></p:pic>')

    def table(self, t: dict) -> str:
        i, th, look = self.id(), t['theme'], self.look
        edge = lambda tag, color, w: f'<a:{tag} w="{e(w)}" cap="flat" cmpd="sng" algn="ctr">{look.fill(color)}<a:prstDash val="solid"/></a:{tag}>' if w else f'<a:{tag} w="0"><a:noFill/></a:{tag}>'  # noqa: E731
        body = ''
        for ri, row in enumerate(t['rows']):
            head, total, mark = ri == 0, ri in t['total'], ri in t['mark']
            cells = ''
            for c, value in enumerate(row):
                para = self.para({'text': value, 'size': t['size'], 'color': th['ink2'] if head else th['ink'], 'bold': head or total or mark, 'align': 'right' if t['right'][c] else 'left', 'lead': measure.LEAD}, False, True)
                under = (th['ink'], 1.5) if head else (th['line'], 1 if ri < len(t['rows']) - 1 else 1)
                over = (th['ink'], 1.5) if total else (th['line'], 0) if head else ((th['ink'], 1.5) if ri == 1 else (th['line'], 1))
                fill = look.fill(th['soft']) if total or mark else '<a:noFill/>'
                pad = e(t['pad'])
                cells += (f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>{para}</a:txBody><a:tcPr marL="{pad}" marR="{pad}" marT="45720" marB="45720" anchor="ctr">'
                          f'{edge("lnL", th["line"], 0)}{edge("lnR", th["line"], 0)}{edge("lnT", *over)}{edge("lnB", *((th["ink"], 1.5) if ri + 1 in t["total"] else under))}{fill}</a:tcPr></a:tc>')
            body += f'<a:tr h="{e(t["heights"][ri])}">{cells}</a:tr>'
        grid = ''.join(f'<a:gridCol w="{e(w)}"/>' for w in t['widths'])
        return (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{i}" name="表格 {i}"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>{self.frame(t, "p")}'
                f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl><a:tblPr firstRow="1"/><a:tblGrid>{grid}</a:tblGrid>{body}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')

    def chart(self, t: dict) -> str:
        i = self.id()
        rid = self.rel('chart', f'../charts/chart{self.book.chart(t)}.xml')
        return (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{i}" name="图表 {i}" descr={quoteattr(BAD.sub("", t.get("alt") or ""))}/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>{self.frame(t, "p")}'
                f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" r:id="{rid}"/></a:graphicData></a:graphic></p:graphicFrame>')


# ---- a chart part and its workbook ------------------------------------------------------------------------------------------

def _col(n: int) -> str:
    out = ''
    while True:
        out = chr(65 + n % 26) + out
        n = n // 26 - 1
        if n < 0:
            return out


def workbook(labels: list, series: dict) -> bytes:
    """The small Excel file behind a chart: what 编辑数据 opens."""
    text = lambda ref, v: f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{words(v)}</t></is></c>'  # noqa: E731
    rows = ['<row r="1">' + text('A1', ' ') + ''.join(text(f'{_col(k + 1)}1', name) for k, name in enumerate(series)) + '</row>']
    for i, label in enumerate(labels):
        rows.append(f'<row r="{i + 2}">' + text(f'A{i + 2}', label) + ''.join(f'<c r="{_col(k + 1)}{i + 2}"><v>{v:.10g}</v></c>' for k, (_n, vals) in enumerate(series.items()) if (v := vals[i]) is not None) + '</row>')
    main = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', XMLH + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   f'<Override PartName="/xl/workbook.xml" ContentType="{CT}spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{CT}spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="{CT}spreadsheetml.styles+xml"/></Types>')
        z.writestr('_rels/.rels', rels([('rId1', 'officeDocument', 'xl/workbook.xml', False)]))
        z.writestr('xl/workbook.xml', XMLH + f'<workbook xmlns="{main}" xmlns:r="{R}"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', rels([('rId1', 'worksheet', 'worksheets/sheet1.xml', False), ('rId2', 'styles', 'styles.xml', False)]))
        z.writestr('xl/styles.xml', XMLH + f'<styleSheet xmlns="{main}"><fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
                   '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs></styleSheet>')
        z.writestr('xl/worksheets/sheet1.xml', XMLH + f'<worksheet xmlns="{main}"><cols><col min="1" max="1" width="18" customWidth="1"/></cols><sheetData>{"".join(rows)}</sheetData></worksheet>')
    return buf.getvalue()


def chart_xml(c: dict, look: Look, w: float, h: float) -> tuple:
    """(the chart part, its workbook). c: from deckcharts.ready."""
    import deckcharts

    t, kind, labels, n = look.t, c['type'], c['labels'], len(c['labels'])
    code = '#,##0' + ('.' + '0' * c['places'] if c['places'] else '')
    unit = c['unit'] if len(c['unit']) <= 3 else ''
    shown = escape(code + (f'"{unit}"' if unit else ''), {'"': '&quot;'})

    def tx(size, color, bold=False):
        return (f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="{int(size * 75)}" b="{int(bold)}">{look.fill(color)}<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/></a:defRPr></a:pPr><a:endParaRPr lang="zh-CN"/></a:p></c:txPr>')

    def name_of(k, name):
        return f'<c:tx><c:strRef><c:f>Sheet1!${_col(k + 1)}$1</c:f><c:strCache><c:ptCount val="1"/><c:pt idx="0"><c:v>{words(name)}</c:v></c:pt></c:strCache></c:strRef></c:tx>'

    cats = f'<c:cat><c:strRef><c:f>Sheet1!$A$2:$A${n + 1}</c:f><c:strCache><c:ptCount val="{n}"/>{"".join(f"<c:pt idx={chr(34)}{i}{chr(34)}><c:v>{words(x)}</c:v></c:pt>" for i, x in enumerate(labels))}</c:strCache></c:strRef></c:cat>'

    def vals(k, values):
        pts = ''.join(f'<c:pt idx="{i}"><c:v>{v:.10g}</c:v></c:pt>' for i, v in enumerate(values) if v is not None)
        return f'<c:val><c:numRef><c:f>Sheet1!${_col(k + 1)}$2:${_col(k + 1)}${n + 1}</c:f><c:numCache><c:formatCode>General</c:formatCode><c:ptCount val="{n}"/>{pts}</c:numCache></c:numRef></c:val>'

    flags = lambda v: ''.join(f'<c:{k} val="{int(k == "showVal" and v)}"/>' for k in ('showLegendKey', 'showVal', 'showCatName', 'showSerName', 'showPercent', 'showBubbleSize'))  # noqa: E731
    none = f'<c:dLbls>{flags(False)}</c:dLbls>'
    label = lambda pos, size=deckcharts.LABEL, color=None, bold=True, fmt=shown: f'<c:dLbls><c:numFmt formatCode="{fmt}" sourceLinked="0"/><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>{tx(size, color or t["ink"], bold)}' + (f'<c:dLblPos val="{pos}"/>' if pos else '') + flags(True) + '</c:dLbls>'  # noqa: E731
    solid = lambda color: f'<c:spPr>{look.fill(color)}<a:ln><a:noFill/></a:ln></c:spPr>'  # noqa: E731
    series = dict(c['series'])
    axes = '<c:axId val="111111111"/><c:axId val="222222222"/>'
    f = None if kind in ('donut', 'pie') else deckcharts.frame(c, w, h, look.font)
    if kind in ('donut', 'pie'):
        values = next(iter(series.values()))
        points = ''.join(f'<c:dPt><c:idx val="{i}"/><c:bubble3D val="0"/><c:spPr>{look.fill(p[3])}<a:ln w="{e(2.5)}">{look.fill(t["bg"])}</a:ln></c:spPr></c:dPt>' for i, p in enumerate(c['parts']))
        tag = 'doughnutChart' if kind == 'donut' else 'pieChart'
        plot = (f'<c:layout><c:manualLayout><c:layoutTarget val="inner"/><c:xMode val="edge"/><c:yMode val="edge"/><c:x val="0.01"/><c:y val="0.01"/><c:w val="0.98"/><c:h val="0.98"/></c:manualLayout></c:layout><c:{tag}><c:varyColors val="1"/>'
                f'<c:ser><c:idx val="0"/><c:order val="0"/>{name_of(0, next(iter(series)) or "占比")}{points}{none}{cats}{vals(0, values)}</c:ser>{none}<c:firstSliceAng val="0"/>' + ('<c:holeSize val="62"/>' if kind == 'donut' else '') + f'</c:{tag}>')
    else:
        lo, hi, step = c['scale']
        place = f'<c:layout><c:manualLayout><c:layoutTarget val="inner"/><c:xMode val="edge"/><c:yMode val="edge"/><c:x val="{f["left"] / w:.4f}"/><c:y val="{f["top"] / h:.4f}"/><c:w val="{(f["right"] - f["left"]) / w:.4f}"/><c:h val="{(f["bottom"] - f["top"]) / h:.4f}"/></c:manualLayout></c:layout>'
        body = ''
        if kind == 'waterfall':
            s = c['steps']
            series = {'基座': s['base'], '合计': s['whole'], '增加': s['up'], '减少': s['down']}
            for k, (name, values) in enumerate(series.items()):
                look_ = '<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>' if k == 0 else solid(c['colors'][k - 1])
                fmt = {2: escape(f'"+"{code}' + (f'"{unit}"' if unit else ''), {'"': '&quot;'}), 3: escape(f'"−"{code}' + (f'"{unit}"' if unit else ''), {'"': '&quot;'})}.get(k, shown)
                body += f'<c:ser><c:idx val="{k}"/><c:order val="{k}"/>{name_of(k, name)}{look_}<c:invertIfNegative val="0"/>{none if k == 0 else label("inEnd", color=_on(c["colors"][k - 1]), fmt=fmt)}{cats}{vals(k, values)}</c:ser>'
            body = f'<c:barChart><c:barDir val="col"/><c:grouping val="stacked"/><c:varyColors val="0"/>{body}<c:gapWidth val="60"/><c:overlap val="100"/>{axes}</c:barChart>'
        elif kind in ('bar', 'hbar', 'stack', 'percent'):
            many = len(series)
            for k, (name, values) in enumerate(series.items()):
                points = ''
                if c.get('mark') and many == 1:
                    points = ''.join(f'<c:dPt><c:idx val="{i}"/><c:invertIfNegative val="0"/><c:bubble3D val="0"/>{solid(c["muted"])}</c:dPt>' for i in range(n) if i not in c['mark'])
                if not c['show']:
                    lab = none
                elif kind in ('stack', 'percent'):
                    if kind == 'percent':         # PowerPoint has no percent label for bars: the shares themselves are the numbers
                        values = [None if v is None else v / (sum(series[x][i] or 0 for x in series) or 1) * 100 for i, v in enumerate(values)]
                    lab = label('ctr', deckcharts.LABEL - 2, _on(c['colors'][k]), fmt='0&quot;%&quot;;;' if kind == 'percent' else escape(code + ';-' + code + ';'))
                else:
                    lab = label('outEnd', deckcharts.LABEL if many == 1 or kind == 'hbar' else deckcharts.LABEL - 2)
                body += f'<c:ser><c:idx val="{k}"/><c:order val="{k}"/>{name_of(k, name)}{solid(c["colors"][k])}<c:invertIfNegative val="0"/>{points}{lab}{cats}{vals(k, values)}</c:ser>'
            if kind == 'percent' and c['show']:
                series = {k: [None if v is None else round(v / (sum(series[x][i] or 0 for x in series) or 1) * 100, 4) for i, v in enumerate(vs)] for k, vs in series.items()}
            gap = {'bar': int(max(50, (1 - .64) / (.64 / many) * 100)), 'hbar': int(max(50, (1 - .66) / (.66 / many) * 100))}.get(kind, 61)
            body = (f'<c:barChart><c:barDir val="{"bar" if kind == "hbar" else "col"}"/><c:grouping val="{ {"stack": "stacked", "percent": "percentStacked"}.get(kind, "clustered")}"/><c:varyColors val="0"/>{body}'
                    f'<c:gapWidth val="{gap}"/><c:overlap val="{100 if kind in ("stack", "percent") else 0}"/>{axes}</c:barChart>')
        else:
            for k, (name, values) in enumerate(series.items()):
                color, last = c['colors'][k], max(i for i, v in enumerate(values) if v is not None) if any(v is not None for v in values) else 0
                one = (f'<c:dLbls><c:dLbl><c:idx val="{last}"/><c:numFmt formatCode="{shown}" sourceLinked="0"/><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>{tx(deckcharts.LABEL, t["ink"], True)}' + ('<c:dLblPos val="r"/>' if kind == 'line' else '') + f'{flags(True)}</c:dLbl>{flags(False)}</c:dLbls>')
                if kind == 'line':
                    dot = f'<c:dPt><c:idx val="{last}"/><c:marker><c:symbol val="circle"/><c:size val="8"/><c:spPr>{look.fill(color)}<a:ln><a:noFill/></a:ln></c:spPr></c:marker><c:bubble3D val="0"/></c:dPt>'
                    body += (f'<c:ser><c:idx val="{k}"/><c:order val="{k}"/>{name_of(k, name)}<c:spPr><a:ln w="{e(3)}" cap="rnd">{look.fill(color)}<a:round/></a:ln></c:spPr><c:marker><c:symbol val="none"/></c:marker>{dot}{one}{cats}{vals(k, values)}<c:smooth val="0"/></c:ser>')
                else:
                    body += f'<c:ser><c:idx val="{k}"/><c:order val="{k}"/>{name_of(k, name)}<c:spPr>{look.fill(color, .18)}<a:ln w="{e(3)}">{look.fill(color)}</a:ln></c:spPr>{none}{cats}{vals(k, values)}</c:ser>'
            body = f'<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>{body}<c:marker val="1"/>{axes}</c:lineChart>' if kind == 'line' else f'<c:areaChart><c:grouping val="standard"/><c:varyColors val="0"/>{body}{axes}</c:areaChart>'
        flat = kind == 'hbar'
        axis = f.get('axis', False)
        code_ax = '0%' if kind == 'percent' else escape('#,##0' + ('' if float(step).is_integer() else '.' + '0' * max(1, c['places'])) + (f'"{unit}"' if unit == '%' else ''), {'"': '&quot;'})
        lo_, hi_, step_ = (0, 1, .25) if kind == 'percent' else (lo, hi, step)
        cat_ax = (f'<c:catAx><c:axId val="111111111"/><c:scaling><c:orientation val="{"maxMin" if flat else "minMax"}"/></c:scaling><c:delete val="0"/><c:axPos val="{"l" if flat else "b"}"/><c:numFmt formatCode="General" sourceLinked="0"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
                  f'<c:tickLblPos val="low"/><c:spPr><a:ln w="9525">{look.fill(t["ink2"]) if kind == "bar" else "<a:noFill/>"}</a:ln></c:spPr>{tx(deckcharts.AX + (1 if flat else 0), t["ink"] if flat else t["ink2"])}<c:crossAx val="222222222"/><c:crosses val="autoZero"/><c:auto val="0"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="1"/></c:catAx>')
        lines = f'<c:majorGridlines><c:spPr><a:ln w="9525">{look.fill(t["line"])}</a:ln></c:spPr></c:majorGridlines>' if axis else ''
        val_ax = (f'<c:valAx><c:axId val="222222222"/><c:scaling><c:orientation val="minMax"/><c:max val="{hi_:.10g}"/><c:min val="{lo_:.10g}"/></c:scaling><c:delete val="{int(not axis)}"/><c:axPos val="{"t" if flat else "l"}"/>{lines}<c:numFmt formatCode="{code_ax}" sourceLinked="0"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
                  f'<c:tickLblPos val="nextTo"/><c:spPr><a:ln><a:noFill/></a:ln></c:spPr>{tx(deckcharts.AX, t["ink2"])}<c:crossAx val="111111111"/><c:crosses val="autoZero"/><c:crossBetween val="{"midCat" if kind in ("line", "area") else "between"}"/><c:majorUnit val="{step_:.10g}"/></c:valAx>')
        plot = place + body + cat_ax + val_ax
    legend = (f'<c:legend><c:legendPos val="t"/><c:layout><c:manualLayout><c:xMode val="edge"/><c:yMode val="edge"/><c:x val="0"/><c:y val="0"/></c:manualLayout></c:layout><c:overlay val="0"/>{tx(deckcharts.AX, t["ink"])}</c:legend>' if f and f['legend'] else '')
    xml = (XMLH + f'<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="{A}" xmlns:r="{R}"><c:date1904 val="0"/><c:roundedCorners val="0"/><c:chart><c:autoTitleDeleted val="1"/>'
           f'<c:plotArea>{plot}<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr></c:plotArea>{legend}<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>{tx(deckcharts.AX, t["ink2"])}'
           '<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>')
    return xml, workbook(labels, series)


def _on(color: str) -> str:
    from layout import on
    return on(color)


# ---- the file ---------------------------------------------------------------------------------------------------------------

LAYOUTS = (('title', '标题页', 'title'), ('section', '章节', 'secHead'), ('body', '标题和内容', 'obj'), ('only', '仅标题', 'titleOnly'), ('blank', '空白', 'blank'))
LAYOUTS_EN = ('Title', 'Section', 'Title and content', 'Title only', 'Blank')


class Book:
    def __init__(self, theme: dict, font: str, title: str, company: str = '', author: str = '', english: bool = False):
        self.look, self.title, self.company, self.author, self.english = Look(theme, font), title, company, author, english
        self.parts, self.types, self.files, self.charts = {}, [], {}, 0
        self.notes = []

    def media(self, path) -> str:
        path = str(path)
        if path not in self.files:
            self.files[path] = f'image{len(self.files) + 1}{Path(path).suffix.lower()}'
        return self.files[path]

    def chart(self, t: dict) -> int:
        self.charts += 1
        n = self.charts
        xml, book = chart_xml(t['chart'], self.look, t['w'], t['h'])
        self.parts[f'ppt/charts/chart{n}.xml'] = xml
        self.parts[f'ppt/charts/_rels/chart{n}.xml.rels'] = rels([('rId1', 'package', f'../embeddings/Microsoft_Excel_Sheet{n}.xlsx', False)])
        self.parts[f'ppt/embeddings/Microsoft_Excel_Sheet{n}.xlsx'] = book
        self.types.append((f'/ppt/charts/chart{n}.xml', CT + 'drawingml.chart+xml'))
        return n

    def tree(self, shapes: str) -> str:
        return ('<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>' + shapes + '</p:spTree>')

    def holder(self, i: int, name: str, ph: str, box: tuple, prompt: str, size=0, color='', bold=None, align='', anchor='', field=False) -> str:
        x, y, w, h = box
        style = ''
        if size:
            fill = self.look.fill(color) if color else ''
            style = f'<a:lvl1pPr marL="0" indent="0"{f" algn={chr(34)}{align}{chr(34)}" if align else ""}><a:buNone/><a:defRPr sz="{int(size * 75)}"{"" if bold is None else f" b={chr(34)}{int(bold)}{chr(34)}"}>{fill}</a:defRPr></a:lvl1pPr>'
        text = f'<a:fld id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum"><a:rPr lang="zh-CN"/><a:t>‹#›</a:t></a:fld>' if field else f'<a:r><a:rPr lang="zh-CN"/><a:t>{words(prompt)}</a:t></a:r>' if prompt else '<a:endParaRPr lang="zh-CN"/>'
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{words(name)} {i}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="{e(x)}" y="{e(y)}"/><a:ext cx="{e(w)}" cy="{e(h)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr vert="horz" lIns="0" tIns="0" rIns="0" bIns="0" rtlCol="0"{f" anchor={chr(34)}{anchor}{chr(34)}" if anchor else ""}><a:normAutofit/></a:bodyPr><a:lstStyle>{style}</a:lstStyle><a:p>{text}</a:p></p:txBody></p:sp>')

    def master(self) -> None:
        t, k = self.look.t, self.look
        say = (lambda zh, en: en) if self.english else (lambda zh, en: zh)
        title, body = say('单击编辑标题', 'Click to edit title'), say('单击编辑文字', 'Click to edit text')
        foot = lambda i: (self.holder(i, '页脚', '<p:ph type="ftr" sz="quarter" idx="11"/>', (64, 678, 800, 20), '', 12, t['ink2'], anchor='ctr') + self.holder(i + 1, '页码', '<p:ph type="sldNum" sz="quarter" idx="12"/>', (1116, 678, 100, 20), '', 12, t['ink2'], align='r', anchor='ctr', field=True))  # noqa: E731
        head = lambda: self.holder(2, '标题', '<p:ph type="title"/>', (64, 40, 1152, 88), title)  # noqa: E731
        shapes = {
            'title': self.holder(2, '标题', '<p:ph type="ctrTitle"/>', (64, 150, 640, 270), title, 58, t['ink'], True, anchor='b') + self.holder(3, '副标题', '<p:ph type="subTitle" idx="1"/>', (64, 440, 600, 110), say('单击编辑副标题', 'Click to edit subtitle'), 23, t['ink2']),
            'section': self.holder(2, '标题', '<p:ph type="title"/>', (64, 316, 1032, 150), title, 50, t['on_dark'], True, anchor='t') + self.holder(3, '说明', '<p:ph type="body" idx="1"/>', (64, 482, 952, 90), body, 23, t['on_dark']),
            'body': head() + self.holder(3, '正文', '<p:ph idx="1"/>', (64, 150, 1152, 500), body) + foot(4), 'only': head() + foot(3), 'blank': foot(2)}
        names = LAYOUTS_EN if self.english else [n for _k, n, _t in LAYOUTS]
        for n, ((key, _zh, kind), name) in enumerate(zip(LAYOUTS, names), 1):
            bg = f'<p:bg><p:bgPr>{k.fill(t["dark"])}<a:effectLst/></p:bgPr></p:bg>' if key == 'section' else ''
            self.parts[f'ppt/slideLayouts/slideLayout{n}.xml'] = (XMLH + f'<p:sldLayout {NS} type="{kind}" preserve="1"><p:cSld name="{name}">{bg}{self.tree(shapes[key])}</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')
            self.parts[f'ppt/slideLayouts/_rels/slideLayout{n}.xml.rels'] = rels([('rId1', 'slideMaster', '../slideMasters/slideMaster1.xml', False)])
            self.types.append((f'/ppt/slideLayouts/slideLayout{n}.xml', CT + 'presentationml.slideLayout+xml'))
        lead = int(round(1.32 / k.natural * 100)) * 1000
        level = lambda i, size: (f'<a:lvl{i}pPr marL="{e(28 + (i - 1) * 28)}" indent="-{e(28)}" algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" hangingPunct="1"><a:lnSpc><a:spcPct val="{lead}"/></a:lnSpc><a:spcBef><a:spcPts val="0"/></a:spcBef><a:spcAft><a:spcPts val="1000"/></a:spcAft><a:buClr><a:schemeClr val="accent1"/></a:buClr>'  # noqa: E731
                                 f'<a:buFont typeface="Arial"/><a:buChar char="•"/><a:defRPr sz="{int(size * 75)}" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/></a:defRPr></a:lvl{i}pPr>')
        other = ''.join(f'<a:lvl{i}pPr marL="{457200 * (i - 1)}" algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" hangingPunct="1"><a:defRPr sz="1800" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/></a:defRPr></a:lvl{i}pPr>' for i in range(1, 6))
        self.parts['ppt/slideMasters/slideMaster1.xml'] = (XMLH + f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgPr>{k.fill(t["bg"])}<a:effectLst/></p:bgPr></p:bg>{self.tree(head() + self.holder(3, "正文", "<p:ph type=" + chr(34) + "body" + chr(34) + " idx=" + chr(34) + "1" + chr(34) + "/>", (64, 150, 1152, 500), body) + foot(4))}</p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:sldLayoutIdLst>'
            + ''.join(f'<p:sldLayoutId id="{2147483649 + n}" r:id="rId{n}"/>' for n in range(1, len(LAYOUTS) + 1)) + '</p:sldLayoutIdLst><p:txStyles><p:titleStyle><a:lvl1pPr algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" hangingPunct="1">'
            f'<a:lnSpc><a:spcPct val="{int(round(1.24 / k.natural * 100)) * 1000}"/></a:lnSpc><a:spcBef><a:spcPct val="0"/></a:spcBef><a:buNone/><a:defRPr sz="2550" b="1" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mj-lt"/><a:ea typeface="+mj-ea"/><a:cs typeface="+mj-cs"/></a:defRPr></a:lvl1pPr></p:titleStyle>'
            f'<p:bodyStyle>{level(1, 26)}{level(2, 22)}{level(3, 19)}</p:bodyStyle><p:otherStyle>{other}</p:otherStyle></p:txStyles></p:sldMaster>')
        self.parts['ppt/slideMasters/_rels/slideMaster1.xml.rels'] = rels([(f'rId{n}', 'slideLayout', f'../slideLayouts/slideLayout{n}.xml', False) for n in range(1, len(LAYOUTS) + 1)] + [(f'rId{len(LAYOUTS) + 1}', 'theme', '../theme/theme1.xml', False)])

    def notes_master(self) -> None:
        inner = (self.holder(2, '幻灯片', '<p:ph type="sldImg" idx="2"/>', (72, 72, 576, 324), '').replace('<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>', '<p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr>').split('<p:txBody>')[0] + '</p:sp>'
                 + self.holder(3, '备注', '<p:ph type="body" sz="quarter" idx="3"/>', (72, 420, 576, 480), '单击编辑备注' if not self.english else 'Click to edit notes'))
        self.parts['ppt/notesMasters/notesMaster1.xml'] = (XMLH + f'<p:notesMaster {NS}><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>{self.tree(inner)}</p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:notesStyle><a:lvl1pPr marL="0" algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" hangingPunct="1"><a:defRPr sz="1200" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/></a:defRPr></a:lvl1pPr></p:notesStyle></p:notesMaster>')
        self.parts['ppt/notesMasters/_rels/notesMaster1.xml.rels'] = rels([('rId1', 'theme', '../theme/theme2.xml', False)])
        white = {**self.look.t, 'bg': '#ffffff', 'ink': '#111111', 'ink2': '#555555', 'soft': '#f3f3f3'}
        self.parts['ppt/theme/theme2.xml'] = Look(white, self.look.font).theme_xml('Notes')
        self.types += [('/ppt/notesMasters/notesMaster1.xml', CT + 'presentationml.notesMaster+xml'), ('/ppt/theme/theme2.xml', CT + 'theme+xml')]

    def add(self, number: int, kind: str, bg: str, things: list, notes: str) -> None:
        roles = {t.get('role') for t in things}
        layout = 'title' if kind in ('title', 'end') else 'section' if kind == 'section' else 'body' if 'body' in roles else 'only' if 'title' in roles else 'blank'
        s = Slide(self, number)
        s.rel('slideLayout', f'../slideLayouts/slideLayout{[k for k, _n, _t in LAYOUTS].index(layout) + 1}.xml')
        shapes = ''
        for t in things:
            if t['kind'] == 'text':
                shapes += s.text(t, layout)
            elif t['kind'] in ('rect', 'ellipse', 'path', 'line'):
                shapes += s.shape(t)
            elif t['kind'] == 'table':
                shapes += s.table(t)
            elif t['kind'] == 'chart':
                shapes += s.chart(t)
            elif t.get('file'):
                shapes += s.picture(t)
        same = bg == (self.look.t['dark'] if layout == 'section' else self.look.t['bg'])
        back = '' if same else f'<p:bg><p:bgPr>{self.look.fill(bg)}<a:effectLst/></p:bgPr></p:bg>'
        if notes:
            s.rel('notesSlide', f'../notesSlides/notesSlide{number}.xml')
            paras = ''.join(f'<a:p><a:r><a:rPr lang="zh-CN" altLang="en-US"/><a:t>{words(line)}</a:t></a:r></a:p>' for line in notes.split('\n'))
            self.parts[f'ppt/notesSlides/notesSlide{number}.xml'] = (XMLH + f'<p:notes {NS}><p:cSld>' + self.tree('<p:sp><p:nvSpPr><p:cNvPr id="2" name="幻灯片 2"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
                f'<p:sp><p:nvSpPr><p:cNvPr id="3" name="备注 3"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>{paras}</p:txBody></p:sp>') + '</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>')
            self.parts[f'ppt/notesSlides/_rels/notesSlide{number}.xml.rels'] = rels([('rId1', 'notesMaster', '../notesMasters/notesMaster1.xml', False), ('rId2', 'slide', f'../slides/slide{number}.xml', False)])
            self.types.append((f'/ppt/notesSlides/notesSlide{number}.xml', CT + 'presentationml.notesSlide+xml'))
            self.notes.append(number)
        self.parts[f'ppt/slides/slide{number}.xml'] = XMLH + f'<p:sld {NS}><p:cSld>{back}{self.tree(shapes)}</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
        self.parts[f'ppt/slides/_rels/slide{number}.xml.rels'] = rels(s.rels)
        self.types.append((f'/ppt/slides/slide{number}.xml', CT + 'presentationml.slide+xml'))

    def save(self, path: Path, count: int) -> None:
        self.master()
        if self.notes:
            self.notes_master()
        self.parts['ppt/theme/theme1.xml'] = self.look.theme_xml('CodeDeck')
        links = [('rId1', 'slideMaster', 'slideMasters/slideMaster1.xml', False)] + [(f'rId{n + 1}', 'slide', f'slides/slide{n}.xml', False) for n in range(1, count + 1)]
        at = count + 2
        extra = [('theme', 'theme/theme1.xml'), ('presProps', 'presProps.xml'), ('viewProps', 'viewProps.xml'), ('tableStyles', 'tableStyles.xml')] + ([('notesMaster', 'notesMasters/notesMaster1.xml')] if self.notes else [])
        links += [(f'rId{at + i}', kind, target, False) for i, (kind, target) in enumerate(extra)]
        notes = f'<p:notesMasterIdLst><p:notesMasterId r:id="rId{at + 4}"/></p:notesMasterIdLst>' if self.notes else ''
        ids = ''.join(f'<p:sldId id="{255 + n}" r:id="rId{n + 1}"/>' for n in range(1, count + 1))
        self.parts['ppt/presentation.xml'] = (XMLH + f'<p:presentation {NS} saveSubsetFonts="1" autoCompressPictures="0"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>{notes}<p:sldIdLst>{ids}</p:sldIdLst><p:sldSz cx="{e(1280)}" cy="{e(720)}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
        self.parts['ppt/_rels/presentation.xml.rels'] = rels(links)
        self.parts['ppt/presProps.xml'] = XMLH + f'<p:presentationPr {NS}/>'
        self.parts['ppt/viewProps.xml'] = XMLH + f'<p:viewPr {NS}/>'
        self.parts['ppt/tableStyles.xml'] = XMLH + f'<a:tblStyleLst xmlns:a="{A}" def="{{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}}"/>'
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.parts['docProps/core.xml'] = (XMLH + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{words(self.title)}</dc:title><dc:creator>{words(self.author or self.company)}</dc:creator><cp:lastModifiedBy>{words(self.author or self.company)}</cp:lastModifiedBy><dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified></cp:coreProperties>')
        self.parts['docProps/app.xml'] = XMLH + f'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>CodeDeck</Application><Slides>{count}</Slides><Notes>{len(self.notes)}</Notes><Company>{words(self.company)}</Company></Properties>'
        self.parts['_rels/.rels'] = rels([('rId1', 'officeDocument', 'ppt/presentation.xml', False), ('rId2', 'http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties', 'docProps/core.xml', False), ('rId3', 'extended-properties', 'docProps/app.xml', False)])
        types = self.types + [('/ppt/presentation.xml', CT + 'presentationml.presentation.main+xml'), ('/ppt/slideMasters/slideMaster1.xml', CT + 'presentationml.slideMaster+xml'), ('/ppt/theme/theme1.xml', CT + 'theme+xml'), ('/ppt/presProps.xml', CT + 'presentationml.presProps+xml'),
                              ('/ppt/viewProps.xml', CT + 'presentationml.viewProps+xml'), ('/ppt/tableStyles.xml', CT + 'presentationml.tableStyles+xml'), ('/docProps/core.xml', 'application/vnd.openxmlformats-package.core-properties+xml'), ('/docProps/app.xml', CT + 'extended-properties+xml')]
        plain = {'rels': 'application/vnd.openxmlformats-package.relationships+xml', 'xml': 'application/xml', 'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'xlsx': CT + 'spreadsheetml.sheet'}
        content = (XMLH + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' + ''.join(f'<Default Extension="{k}" ContentType="{v}"/>' for k, v in plain.items()) + ''.join(f'<Override PartName="{p}" ContentType="{c}"/>' for p, c in types) + '</Types>')
        fresh = path.with_suffix('.new')
        with zipfile.ZipFile(fresh, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('[Content_Types].xml', content)
            for name, data in self.parts.items():
                z.writestr(name, data)
            for src, name in self.files.items():
                z.write(src, f'ppt/media/{name}', zipfile.ZIP_STORED)
        fresh.replace(path)          # an open PowerPoint keeps the old file whole instead of a half-written one
