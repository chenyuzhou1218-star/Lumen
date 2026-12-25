"""A Word file, written as what it is: a zip of XML. Real styles (so the navigation pane, a table of contents and a restyle work), real numbered
lists in lists, tables whose heading row repeats on every page, links, a page number, and room for a cover and a table of contents."""
from __future__ import annotations

import datetime
from pathlib import Path
import re
import zipfile

import measure
from pptx import CT, R, XMLH, rels, words

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS = (f'xmlns:w="{W}" xmlns:r="{R}" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
TEXT = 9360          # the text's width on A4 with these margins, in twentieths of a point
PAGE = '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1273" w:bottom="1304" w:left="1273" w:header="720" w:footer="624" w:gutter="0"/>'


class Doc:
    def __init__(self, theme: dict, font: str, info: dict, english: bool):
        self.t, self.info, self.english = theme, info, english
        self.font = font
        self.face = measure.FONTS.get(font, (font,))[0]
        self.links, self.media, self.lists, self.marks = [], [], [], 0

    def link(self, url: str) -> str:
        if url not in self.links:
            self.links.append(url)
        return f'rIdL{self.links.index(url) + 1}'

    def runs(self, pieces: list, bold: bool = False) -> str:
        out = ''
        for p in pieces:
            props = '<w:rStyle w:val="Hyperlink"/>' if p.get('link') else ''
            if p.get('code'):
                props += '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/>'
            if p.get('bold') or bold:
                props += '<w:b/>'
            if p.get('italic'):
                props += '<w:i/>'
            if p.get('strike'):
                props += '<w:strike/>'
            if p.get('code'):
                props += '<w:sz w:val="20"/><w:shd w:val="clear" w:color="auto" w:fill="F1F2F4"/>'
            text = ''.join(('<w:br/>' if i else '') + (f'<w:t xml:space="preserve">{words(part)}</w:t>' if part else '') for i, part in enumerate(p['text'].split('\n')))
            run = f'<w:r>{f"<w:rPr>{props}</w:rPr>" if props else ""}{text}</w:r>'
            out += (f'<w:hyperlink r:id="{self.link(p["link"])}" w:history="1">{run}</w:hyperlink>' if re.match(r'(https?|mailto|ftp):', p['link']) else run) if p.get('link') else run
        return out

    def para(self, inside: str, style: str = '', extra: str = '') -> str:
        s = f'<w:pStyle w:val="{style}"/>' if style else ''
        return f'<w:p>{f"<w:pPr>{s}{extra}</w:pPr>" if s or extra else ""}{inside}</w:p>'

    def list(self, b: dict) -> str:
        start = [1, 1, 1, 1]
        for lv in range(4):
            start[lv] = next((it['at'] for it in b['items'] if it['level'] == lv and it['ordered']), 1) or 1
        self.lists.append(start)
        number, out = len(self.lists) + 1, ''
        for it in b['items']:
            if it['task'] is not None:
                out += self.para(self.runs([{'text': ('☑ ' if it['task'] else '☐ ')}] + it['inline']), 'ListParagraph', f'<w:ind w:left="{420 * (it["level"] + 1)}" w:hanging="340"/>')
            else:
                out += self.para(self.runs(it['inline']), 'ListParagraph', f'<w:numPr><w:ilvl w:val="{it["level"]}"/><w:numId w:val="{number if it["ordered"] else 1}"/></w:numPr>')
        return out

    def table(self, b: dict) -> str:
        rows, cols = b['rows'], len(b['rows'][0])
        plain = lambda c: ''.join(p['text'] for p in c)  # noqa: E731
        want = [min(30, max(3.2, max(measure.width(plain(r[c]), 1, self.font, i == 0) for i, r in enumerate(rows)))) for c in range(cols)]
        wide = [int(w * TEXT / sum(want)) for w in want]
        wide[-1] += TEXT - sum(wide)
        body = ''
        for ri, row in enumerate(rows):
            cells = ''
            for c in range(cols):
                shade = f'<w:shd w:val="clear" w:color="auto" w:fill="{self.t["soft"][1:].upper()}"/>' if ri == 0 else ''
                jc = f'<w:jc w:val="{b["align"][c]}"/>' if b['align'][c] != 'left' else ''
                cells += f'<w:tc><w:tcPr><w:tcW w:w="{wide[c]}" w:type="dxa"/>{shade}<w:vAlign w:val="center"/></w:tcPr>{self.para(self.runs(row[c], ri == 0), "TableText", jc)}</w:tc>'
            body += f'<w:tr><w:trPr><w:cantSplit/>{"<w:tblHeader/>" if ri == 0 else ""}</w:trPr>{cells}</w:tr>'
        return (f'<w:tbl><w:tblPr><w:tblStyle w:val="DeckTable"/><w:tblW w:w="{TEXT}" w:type="dxa"/><w:tblLayout w:type="fixed"/><w:tblLook w:val="0420" w:firstRow="1" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/></w:tblPr>'
                f'<w:tblGrid>{"".join(f"<w:gridCol w:w={chr(34)}{x}{chr(34)}/>" for x in wide)}</w:tblGrid>{body}</w:tbl>' + self.para('', '', '<w:spacing w:after="60" w:line="120" w:lineRule="exact"/>'))

    def picture(self, file: Path, size: tuple, alt: str, caption: str) -> str:
        if file not in self.media:
            self.media.append(file)
        iw, ih = size
        k = min(TEXT / 20 / 72 * 96 / iw, 760 / ih, 1.0)
        cx, cy, n = int(iw * k * 9525), int(ih * k * 9525), len(self.media) + 100
        self.marks += 1
        from xml.sax.saxutils import quoteattr
        inside = (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n + self.marks}" name="图片 {self.marks}" descr={quoteattr(alt)}/><wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
                  f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="{n + self.marks}" name={quoteattr(file.name)}/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="rIdM{self.media.index(file) + 1}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                  f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')
        return self.para(inside, 'Figure', '<w:keepNext/>' if caption else '') + (self.para(self.runs([{'text': caption}]), 'Caption') if caption else '')

    def field(self, code: str, shown: str, props: str = '') -> str:
        rp = f'<w:rPr>{props}</w:rPr>' if props else ''
        return (f'<w:r>{rp}<w:fldChar w:fldCharType="begin"/></w:r><w:r>{rp}<w:instrText xml:space="preserve"> {code} </w:instrText></w:r><w:r>{rp}<w:fldChar w:fldCharType="separate"/></w:r><w:r>{rp}<w:t>{words(shown)}</w:t></w:r><w:r>{rp}<w:fldChar w:fldCharType="end"/></w:r>')

    def toc(self, heads: list, pages: dict) -> str:
        """Word's own table of contents, already filled in, so that nothing has to be updated to read it."""
        rows = [(k, level, text) for k, (_i, level, text) in enumerate(heads) if level <= 3]
        if not rows:
            return ''
        out = self.para(self.runs([{'text': 'Contents' if self.english else '目录'}]), 'TOCHeading')
        for n, (k, level, text) in enumerate(rows):
            begin = f'<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> TOC \\o "1-3" \\h \\z \\u </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>' if n == 0 else ''
            end = '<w:r><w:fldChar w:fldCharType="end"/></w:r>' if n == len(rows) - 1 else ''
            page = self.field(f'PAGEREF _Toc{100000 + k} \\h', str(pages.get(k, 1)))
            out += self.para(f'{begin}<w:hyperlink w:anchor="_Toc{100000 + k}" w:history="1"><w:r><w:t xml:space="preserve">{words(text)}</w:t></w:r><w:r><w:tab/></w:r>{page}</w:hyperlink>{end}', f'TOC{level}')
        return out

    def styles(self) -> str:
        t, hexa = self.t, lambda c: c[1:].upper()
        ink, ink2, accent, line = hexa(t['ink']), hexa(t['ink2']), hexa(t['accent']), hexa(t['line'])
        f = f'<w:rFonts w:ascii="{self.face}" w:hAnsi="{self.face}" w:eastAsia="{self.face}" w:cs="{self.face}"/>'
        style = lambda sid, name, ppr='', rpr='', base='Normal', nxt='', q=True, ui=1: (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/>' + (f'<w:basedOn w:val="{base}"/>' if base else '') + (f'<w:next w:val="{nxt}"/>' if nxt else '')  # noqa: E731
                         + f'<w:uiPriority w:val="{ui}"/>' + ('<w:qFormat/>' if q else '') + (f'<w:pPr>{ppr}</w:pPr>' if ppr else '') + (f'<w:rPr>{rpr}</w:rPr>' if rpr else '') + '</w:style>')
        heads = ''.join(style(f'Heading{n}', f'heading {n}', f'<w:keepNext/><w:keepLines/><w:spacing w:before="{b}" w:after="{a}" w:line="288" w:lineRule="auto"/><w:outlineLvl w:val="{n - 1}"/>', f'<w:b/><w:color w:val="{c}"/><w:sz w:val="{s}"/>', nxt='Normal', ui=9)
                        for n, s, b, a, c in ((1, 34, 420, 140, ink), (2, 27, 300, 100, ink), (3, 23, 220, 80, ink), (4, 22, 180, 60, ink2), (5, 21, 160, 60, ink2)))
        tocs = ''.join(style(f'TOC{n}', f'toc {n}', f'<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="{TEXT}"/></w:tabs><w:spacing w:before="{80 if n == 1 else 0}" w:after="40"/><w:ind w:left="{(n - 1) * 320}"/>', '<w:b/>' if n == 1 else '', q=False, ui=39) for n in (1, 2, 3))
        border = lambda side, w=4, c=line: f'<w:{side} w:val="single" w:sz="{w}" w:space="0" w:color="{c}"/>'  # noqa: E731
        return (XMLH + f'<w:styles {NS}><w:docDefaults><w:rPrDefault><w:rPr>{f}<w:color w:val="{ink}"/><w:kern w:val="2"/><w:sz w:val="21"/><w:szCs w:val="21"/><w:lang w:val="en-US" w:eastAsia="zh-CN" w:bidi="ar-SA"/></w:rPr></w:rPrDefault>'
                '<w:pPrDefault><w:pPr><w:spacing w:after="130" w:line="336" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
                '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style><w:style w:type="character" w:default="1" w:styleId="DefaultParagraphFont"><w:name w:val="Default Paragraph Font"/><w:uiPriority w:val="1"/><w:semiHidden/></w:style>'
                '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:uiPriority w:val="99"/><w:semiHidden/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
                + heads + style('Title', 'Title', '<w:keepNext/><w:spacing w:before="0" w:after="260" w:line="276" w:lineRule="auto"/>', '<w:b/><w:sz w:val="52"/>', nxt='Normal', ui=10)
                + style('Subtitle', 'Subtitle', '<w:spacing w:after="200"/>', f'<w:color w:val="{ink2}"/><w:sz w:val="28"/>', nxt='Normal', ui=11)
                + style('ListParagraph', 'List Paragraph', '<w:spacing w:after="70"/>', ui=34)
                + style('Quote', 'Quote', f'<w:pBdr><w:left w:val="single" w:sz="18" w:space="12" w:color="{hexa(t["muted"])}"/></w:pBdr><w:spacing w:before="80" w:after="160"/><w:ind w:left="300"/>', f'<w:color w:val="{ink2}"/>', ui=29)
                + style('Code', 'Code', '<w:keepLines/><w:shd w:val="clear" w:color="auto" w:fill="F5F6F8"/><w:spacing w:after="0" w:line="276" w:lineRule="auto"/><w:ind w:left="120" w:right="120"/>', f'<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:eastAsia="{self.face}" w:cs="Consolas"/><w:sz w:val="19"/>', ui=36)
                + style('TableText', 'Table Text', '<w:spacing w:before="50" w:after="50" w:line="288" w:lineRule="auto"/>', '<w:sz w:val="20"/>', ui=37)
                + style('Figure', 'Figure', '<w:spacing w:before="160" w:after="80" w:line="240" w:lineRule="auto"/><w:jc w:val="center"/>', ui=38)
                + style('Caption', 'caption', '<w:spacing w:after="200"/><w:jc w:val="center"/>', f'<w:color w:val="{ink2}"/><w:sz w:val="18"/>', ui=35)
                + style('CoverNote', 'Cover Note', '<w:spacing w:after="60"/>', f'<w:color w:val="{ink2}"/><w:sz w:val="24"/>', ui=40)
                + style('TOCHeading', 'TOC Heading', '<w:spacing w:before="0" w:after="200"/>', '<w:b/><w:sz w:val="34"/>', ui=39) + tocs
                + style('Header', 'header', f'<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="6" w:color="{line}"/></w:pBdr><w:tabs><w:tab w:val="right" w:pos="{TEXT}"/></w:tabs><w:spacing w:after="0" w:line="240" w:lineRule="auto"/>', f'<w:color w:val="{ink2}"/><w:sz w:val="17"/>', q=False, ui=99)
                + style('Footer', 'footer', '<w:spacing w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="center"/>', f'<w:color w:val="{ink2}"/><w:sz w:val="17"/>', q=False, ui=99)
                + f'<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/><w:uiPriority w:val="99"/><w:rPr><w:color w:val="{accent}"/><w:u w:val="single"/></w:rPr></w:style>'
                f'<w:style w:type="table" w:styleId="DeckTable"><w:name w:val="Deck Table"/><w:basedOn w:val="TableNormal"/><w:uiPriority w:val="41"/><w:tblPr><w:tblBorders>{border("top", 8, ink)}{border("bottom", 8, ink)}{border("insideH")}</w:tblBorders><w:tblCellMar><w:left w:w="120" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style></w:styles>')

    def numbering(self) -> str:
        level = lambda i, fmt, text: f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{420 * (i + 1)}" w:hanging="340"/></w:pPr>{"<w:rPr><w:rFonts w:ascii=" + chr(34) + "Arial" + chr(34) + " w:hAnsi=" + chr(34) + "Arial" + chr(34) + " w:cs=" + chr(34) + "Arial" + chr(34) + "/></w:rPr>" if fmt == "bullet" else ""}</w:lvl>'  # noqa: E731
        bullets = ''.join(level(i, 'bullet', c) for i, c in enumerate('•–•–'))
        numbers = level(0, 'decimal', '%1.') + level(1, 'lowerLetter', '%2)') + level(2, 'lowerRoman', '%3.') + level(3, 'decimal', '%4)')
        nums = '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
        for k, start in enumerate(self.lists):       # each list starts its own numbers
            nums += f'<w:num w:numId="{k + 2}"><w:abstractNumId w:val="1"/>' + ''.join(f'<w:lvlOverride w:ilvl="{lv}"><w:startOverride w:val="{v}"/></w:lvlOverride>' for lv, v in enumerate(start)) + '</w:num>'
        return (XMLH + f'<w:numbering {NS}><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>{bullets}</w:abstractNum><w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="multilevel"/>{numbers}</w:abstractNum>{nums}</w:numbering>')


def write_docx(path: Path, blocks: list, title: str, theme: dict, font: str, info: dict, pictures: dict, pages: dict, english: bool = False) -> None:
    """blocks: from markdown.parse. pictures: {path as written: (file ready for Word, (w, h))}. pages: {heading number: page} from the PDF."""
    import markdown

    d = Doc(theme, font, info, english)
    heads = markdown.headings(blocks)
    number = {i: (k, level) for k, (i, level, _t) in enumerate(heads)}
    toc = d.toc(heads, pages) if markdown.yes(info.get('toc', '')) or any(b['kind'] == 'toc' for b in blocks) else ''
    cover = markdown.yes(info.get('cover', ''))
    body = ''
    if cover:
        body += d.para('', '', '<w:spacing w:before="3000"/>') + d.para(d.runs([{'text': title}]), 'Title')
        if info.get('subtitle'):
            body += d.para(d.runs([{'text': info['subtitle']}]), 'Subtitle')
        body += d.para('', '', '<w:spacing w:before="3600"/>') + ''.join(d.para(d.runs([{'text': str(info[k])}]), 'CoverNote') for k in ('company', 'author', 'version', 'date') if info.get(k))
        body += '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
    if toc and markdown.yes(info.get('toc', '')):
        body += toc + '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
    for i, b in enumerate(blocks):
        kind = b['kind']
        if kind == 'heading':
            if i in number:
                k, level = number[i]
                body += d.para(f'<w:bookmarkStart w:id="{k + 1}" w:name="_Toc{100000 + k}"/>{d.runs(b["inline"])}<w:bookmarkEnd w:id="{k + 1}"/>', f'Heading{min(level, 5)}')
            elif not cover:
                body += d.para(d.runs(b['inline']), 'Title') + (d.para(d.runs([{'text': info['subtitle']}]), 'Subtitle') if info.get('subtitle') else '')
        elif kind == 'para':
            body += d.para(d.runs(b['inline']))
        elif kind == 'quote':
            body += d.para(d.runs(b['inline']), 'Quote')
        elif kind == 'list':
            body += d.list(b)
        elif kind == 'code':
            body += ''.join(d.para(d.runs([{'text': line}]) if line else '', 'Code') for line in b['text'].split('\n')) + d.para('', '', '<w:spacing w:after="60" w:line="120" w:lineRule="exact"/>')
        elif kind == 'table':
            body += d.table(b)
        elif kind == 'rule':
            body += d.para('', '', f'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="{theme["line"][1:].upper()}"/></w:pBdr>')
        elif kind == 'pagebreak':
            body += '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
        elif kind == 'toc':
            body += toc
        elif kind == 'image' and pictures.get(b['path']):
            body += d.picture(*pictures[b['path']], b['alt'], b.get('caption', ''))
    head = info.get('header') or ' · '.join(x for x in (info.get('company'), title) if x)
    first = '<w:titlePg/>' if cover else ''
    section = f'<w:sectPr><w:headerReference w:type="default" r:id="rId4"/><w:footerReference w:type="default" r:id="rId5"/>{PAGE}{first}</w:sectPr>'
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    who = words(info.get('author') or info.get('company') or '')
    parts = {
        '[Content_Types].xml': XMLH + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Default Extension="jpg" ContentType="image/jpeg"/>'
            + ''.join(f'<Override PartName="/{p}" ContentType="{c}"/>' for p, c in (('word/document.xml', CT + 'wordprocessingml.document.main+xml'), ('word/styles.xml', CT + 'wordprocessingml.styles+xml'), ('word/numbering.xml', CT + 'wordprocessingml.numbering+xml'), ('word/settings.xml', CT + 'wordprocessingml.settings+xml'),
                      ('word/header1.xml', CT + 'wordprocessingml.header+xml'), ('word/footer1.xml', CT + 'wordprocessingml.footer+xml'), ('docProps/core.xml', 'application/vnd.openxmlformats-package.core-properties+xml'), ('docProps/app.xml', CT + 'extended-properties+xml'))) + '</Types>',
        '_rels/.rels': rels([('rId1', 'officeDocument', 'word/document.xml', False), ('rId2', 'http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties', 'docProps/core.xml', False), ('rId3', 'extended-properties', 'docProps/app.xml', False)]),
        'docProps/core.xml': XMLH + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{words(title)}</dc:title><dc:creator>{who}</dc:creator><dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified></cp:coreProperties>',
        'docProps/app.xml': XMLH + f'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>CodeDeck</Application><Company>{words(info.get("company") or "")}</Company></Properties>',
        'word/document.xml': XMLH + f'<w:document {NS}><w:body>{body}{section}</w:body></w:document>',
        'word/styles.xml': d.styles(), 'word/numbering.xml': d.numbering(),
        'word/settings.xml': XMLH + f'<w:settings {NS}><w:zoom w:percent="100"/><w:defaultTabStop w:val="420"/><w:characterSpacingControl w:val="compressPunctuation"/><w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat><w:themeFontLang w:val="en-US" w:eastAsia="zh-CN"/></w:settings>',
        'word/header1.xml': XMLH + f'<w:hdr {NS}>{d.para(d.runs([{"text": head}]), "Header")}</w:hdr>',
        'word/footer1.xml': XMLH + f'<w:ftr {NS}>{d.para(d.field("PAGE", "1") + "<w:r><w:t xml:space=" + chr(34) + "preserve" + chr(34) + "> / </w:t></w:r>" + d.field("NUMPAGES", str(max(pages.values(), default=1))), "Footer")}</w:ftr>',
        'word/_rels/document.xml.rels': rels([('rId1', 'styles', 'styles.xml', False), ('rId2', 'numbering', 'numbering.xml', False), ('rId3', 'settings', 'settings.xml', False), ('rId4', 'header', 'header1.xml', False), ('rId5', 'footer', 'footer1.xml', False)]
                                             + [(f'rIdL{i + 1}', 'hyperlink', u, True) for i, u in enumerate(d.links)] + [(f'rIdM{i + 1}', 'image', f'media/image{i + 1}{m.suffix.lower()}', False) for i, m in enumerate(d.media)]),
    }
    fresh = path.with_suffix('.new')
    with zipfile.ZipFile(fresh, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
        for i, m in enumerate(d.media):
            z.write(m, f'word/media/image{i + 1}{m.suffix.lower()}', zipfile.ZIP_STORED)
    fresh.replace(path)
