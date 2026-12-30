"""Render a local DOCX snapshot to a paginated PDF using Qt."""
from html import escape
from pathlib import Path
import posixpath
import re
import sys
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from PySide6.QtCore import QMarginsF, QSizeF, QUrl
from PySide6.QtGui import QFont, QGuiApplication, QImage, QImageReader, QPageLayout, QPageSize, QPdfWriter, QTextDocument


WORD = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
DRAWING = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
PART_LIMIT = 12 * 1024 * 1024
PAGE_BREAK = '<docx-page-break/>'
RASTER_TYPES = {'.png','.jpeg','.jpg','.gif','.bmp','.tiff','.tif','.webp'}


def word_value(node, key='val', default=None):
    return default if node is None else node.get(WORD+key,default)


def properties(node):
    return {} if node is None else {child.tag.removeprefix(WORD):child for child in node}


def number(value, default=0):
    if value is None or not re.fullmatch(r'-?[0-9]{1,9}',value):
        return default
    return int(value)


def points(value, divisor=20):
    return f'{number(value)/divisor:g}pt'


def color(value):
    return '#' + value if value and re.fullmatch(r'[0-9A-Fa-f]{6}',value) else None


def css(values):
    return escape(';'.join(f'{name}:{value}' for name,value in values.items() if value is not None),quote=True)


class DocxLayout:
    def __init__(self, archive, document):
        self.archive = archive
        self.document = document
        self.body = self.xml('word/document.xml').find(WORD+'body')
        if self.body is None:
            raise ValueError('Missing Word document body')
        styles = self.xml('word/styles.xml')
        self.styles = {word_value(style,'styleId'):style for style in styles.findall(WORD+'style')}
        self.default_paragraph = next((word_value(style,'styleId') for style in self.styles.values()
                                       if word_value(style,'type') == 'paragraph'
                                       and word_value(style,'default') == '1'),None)
        self.paragraph_defaults = properties(styles.find(f'{WORD}docDefaults/{WORD}pPrDefault/{WORD}pPr'))
        self.run_defaults = properties(styles.find(f'{WORD}docDefaults/{WORD}rPrDefault/{WORD}rPr'))
        numbering = self.xml('word/numbering.xml')
        self.abstract_lists = {word_value(item,'abstractNumId'):item for item in numbering.findall(WORD+'abstractNum')}
        self.lists = {word_value(item,'numId'):item for item in numbering.findall(WORD+'num')}
        self.list_counts = {}
        self.images = {}
        self.relationships = {relation.get('Id'):posixpath.normpath(posixpath.join('word',relation.get('Target','')))
                              for relation in self.xml('word/_rels/document.xml.rels')
                              if relation.get('TargetMode') != 'External'}
        self.section = self.body.find(WORD+'sectPr')

    def read(self, path):
        try:
            entry = self.archive.getinfo(path)
        except KeyError:
            return b''
        if entry.file_size > PART_LIMIT:
            raise ValueError('Document part exceeds preview limit')
        return self.archive.read(entry)

    def xml(self, path):
        data = self.read(path)
        if b'<!DOCTYPE' in data.replace(b'\x00',b'').upper():
            raise ValueError('Document type declarations are unsupported')
        return ET.fromstring(data) if data else ET.Element('empty')

    def style_properties(self, style_id, kind):
        chain = []
        seen = set()
        while style_id in self.styles and style_id not in seen:
            seen.add(style_id)
            style = self.styles[style_id]
            chain.append(properties(style.find(WORD+kind)))
            style_id = word_value(style.find(WORD+'basedOn'))
        merged = {}
        for fields in reversed(chain):
            merged.update(fields)
        return merged

    def list_marker(self, numbering):
        fields = properties(numbering)
        num_id = word_value(fields.get('numId'))
        level_id = word_value(fields.get('ilvl'),default='0')
        definition = self.lists.get(num_id)
        if definition is None:
            return ''
        abstract = self.abstract_lists.get(word_value(definition.find(WORD+'abstractNumId')))
        if abstract is None:
            return ''
        level = next((item for item in abstract.findall(WORD+'lvl')
                      if word_value(item,'ilvl') == level_id),None)
        if level is None:
            return ''
        fields = properties(level)
        if word_value(fields.get('numFmt')) == 'bullet':
            return '• '
        key = (num_id,level_id)
        count = self.list_counts.get(key,number(word_value(fields.get('start')),1)-1)+1
        self.list_counts[key] = count
        marker = word_value(fields.get('lvlText'),default=f'%{number(level_id)+1}.')
        for index in range(1,min(9,number(level_id)+1)+1):
            marker = marker.replace(f'%{index}',str(self.list_counts.get((num_id,str(index-1)),1)))
        return marker + ' '

    def paragraph(self, node):
        direct = properties(node.find(WORD+'pPr'))
        style_id = word_value(direct.get('pStyle'),default=self.default_paragraph)
        fields = {**self.paragraph_defaults,**self.style_properties(style_id,'pPr'),**direct}
        style = self.style_properties(style_id,'rPr')
        run_defaults = {**self.run_defaults,**style,**properties(fields.get('rPr'))}
        alignment = {'left':'left','right':'right','center':'center','both':'justify','start':'left','end':'right'}
        spacing = fields.get('spacing')
        indent = fields.get('ind')
        before = word_value(spacing,'before')
        after = word_value(spacing,'after')
        left = word_value(indent,'left',word_value(indent,'start'))
        right = word_value(indent,'right',word_value(indent,'end'))
        paragraph_style = {
            'text-align':alignment.get(word_value(fields.get('jc'))),
            'margin-top':points(before),
            'margin-bottom':points(after) if after is not None else '4pt',
            'margin-left':points(left),
            'margin-right':points(right),
            'text-indent':points(word_value(indent,'firstLine')),
            'page-break-before':'always' if self.enabled(fields.get('pageBreakBefore')) else None,
        }
        line = word_value(spacing,'line')
        if line is not None and word_value(spacing,'lineRule',default='auto') == 'auto':
            paragraph_style['line-height'] = f'{max(50,number(line)*100/240):g}%'
        if 'numPr' in fields:
            marker = escape(self.list_marker(fields['numPr']))
            if left is None:
                paragraph_style['margin-left'] = '14pt'
        else:
            marker = ''
        runs = ''.join(self.run(run,run_defaults) for run in node.iter(WORD+'r'))
        paragraphs = []
        for index,piece in enumerate(runs.split(PAGE_BREAK)):
            if index:
                paragraph_style['page-break-before'] = 'always'
            elif marker:
                piece = marker + piece
            if piece or not runs or index:
                paragraphs.append(f'<p style="{css(paragraph_style)}">{piece or "&nbsp;"}</p>')
        return ''.join(paragraphs)

    @staticmethod
    def enabled(node):
        return node is not None and word_value(node,default='1') not in ('0','false','off')

    def run(self, node, defaults):
        direct = properties(node.find(WORD+'rPr'))
        fields = {**defaults,**self.style_properties(word_value(direct.get('rStyle')),'rPr'),**direct}
        fonts = fields.get('rFonts')
        text = ''.join(child.text or '' for child in node.findall(WORD+'t'))
        family = word_value(fonts,'eastAsia') if any('\u3000' <= ch <= '\uffef' for ch in text) else None
        family = family or word_value(fonts,'ascii') or word_value(fonts,'hAnsi')
        decorations = []
        if self.enabled(fields.get('u')) and word_value(fields.get('u')) != 'none':
            decorations.append('underline')
        if self.enabled(fields.get('strike')):
            decorations.append('line-through')
        size = word_value(fields.get('sz'))
        style = {
            'font-family':re.sub(r'''[;"']''','',family) if family else None,
            'font-size':points(size,2) if size else None,
            'font-weight':'bold' if self.enabled(fields.get('b')) else None,
            'font-style':'italic' if self.enabled(fields.get('i')) else None,
            'text-decoration':' '.join(decorations) if decorations else None,
            'color':color(word_value(fields.get('color'))),
        }
        fragments = []
        for child in node:
            if child.tag == WORD+'t':
                fragments.append(escape(child.text or '').replace('  ',' &nbsp;'))
            elif child.tag == WORD+'tab':
                fragments.append('&nbsp;'*4)
            elif child.tag in (WORD+'br',WORD+'cr'):
                fragments.append(PAGE_BREAK if word_value(child,'type') == 'page'
                                 else '<br/>')
            elif child.tag == WORD+'drawing':
                fragments.append(self.picture(child))
        style_value = css(style)
        return PAGE_BREAK.join(f'<span style="{style_value}">{part}</span>' if part else ''
                               for part in ''.join(fragments).split(PAGE_BREAK))

    def picture(self, node):
        blip = node.find('.//'+DRAWING+'blip')
        name = self.relationships.get(blip.get(REL+'embed')) if blip is not None else None
        if not name or not name.startswith('word/media/') or Path(name).suffix.lower() not in RASTER_TYPES:
            return ''
        if name not in self.images:
            image = QImage.fromData(self.read(name))
            if image.isNull():
                return ''
            url = f'docx-image:{len(self.images)}'
            self.document.addResource(QTextDocument.ResourceType.ImageResource,QUrl(url),image)
            self.images[name] = url,image.size()
        url,size = self.images[name]
        extent = node.find('.//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent')
        width = number(extent.get('cx'))/9525 if extent is not None else size.width()
        height = number(extent.get('cy'))/9525 if extent is not None else size.height()
        fit = min(1,self.document.pageSize().width()/max(1,width))
        return f'<img src="{url}" width="{max(1,round(width*fit))}" height="{max(1,round(height*fit))}" />'

    def table(self, node):
        rows = []
        for row in node.findall(WORD+'tr'):
            cells = []
            for cell in row.findall(WORD+'tc'):
                fields = properties(cell.find(WORD+'tcPr'))
                span = max(1,min(64,number(word_value(fields.get('gridSpan')),1)))
                fill = color(word_value(fields.get('shd'),'fill'))
                width = fields.get('tcW')
                style = {'background-color':fill,'width':points(word_value(width,'w'))
                         if word_value(width,'type') == 'dxa' else None}
                cells.append(f'<td colspan="{span}" style="{css(style)}">{self.blocks(cell)}</td>')
            rows.append(f'<tr>{"".join(cells)}</tr>')
        return f'<table border="1" cellpadding="4" cellspacing="0">{"".join(rows)}</table>'

    def blocks(self, node):
        contents = []
        for child in node:
            if child.tag == WORD+'p':
                contents.append(self.paragraph(child))
            elif child.tag == WORD+'tbl':
                contents.append(self.table(child))
            elif child.tag == WORD+'sdt':
                content = child.find(WORD+'sdtContent')
                if content is not None:
                    contents.append(self.blocks(content))
        return ''.join(contents)

    def page_layout(self):
        fields = properties(self.section)
        size = fields.get('pgSz')
        width = max(72,min(2400,number(word_value(size,'w'),11906)/20))
        height = max(72,min(2400,number(word_value(size,'h'),16838)/20))
        margins = fields.get('pgMar')
        left = min(width/3,max(0,number(word_value(margins,'left'),1440)/20))
        right = min(width/3,max(0,number(word_value(margins,'right'),1440)/20))
        top = min(height/3,max(0,number(word_value(margins,'top'),1440)/20))
        bottom = min(height/3,max(0,number(word_value(margins,'bottom'),1440)/20))
        page = QPageSize(QSizeF(width,height),QPageSize.Unit.Point)
        return QPageLayout(page,QPageLayout.Orientation.Portrait,QMarginsF(left,top,right,bottom),
                           QPageLayout.Unit.Point)


def render_docx(source, target):
    QImageReader.setAllocationLimit(64)
    document = QTextDocument()
    font = QFont()
    font.setFamilies(['Microsoft YaHei UI','Segoe UI'])
    font.setPointSize(11)
    document.setDefaultFont(font)
    document.setDocumentMargin(0)
    with ZipFile(source) as archive:
        layout = DocxLayout(archive,document)
        writer = QPdfWriter(str(target))
        writer.setResolution(96)
        writer.setPageLayout(layout.page_layout())
        page_size = QSizeF(writer.pageLayout().paintRectPixels(writer.resolution()).size())
        document.setPageSize(page_size)
        document.setHtml(layout.blocks(layout.body))
        document.print_(writer)


if __name__ == '__main__':
    platform = 'windows:fontengine=freetype' if sys.platform == 'win32' else 'offscreen'
    app = QGuiApplication(['ronova-docx-preview','-platform',platform])
    try:
        render_docx(Path(sys.argv[1]),Path(sys.argv[2]))
    except (BadZipFile,ET.ParseError,OSError,RuntimeError,ValueError,RecursionError) as error:
        print(str(error),file=sys.stderr)
        sys.exit(1)
