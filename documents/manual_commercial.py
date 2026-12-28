"""Manual Commercial generator: builds the body on the city letterhead, without calculations."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
import re
from io import BytesIO
from zipfile import ZipFile
from pathlib import Path
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Pt, RGBColor, Cm
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from documents.tables import apply_table_grid
from documents.pagination import set_repeat_table_header, set_table_row_cant_split, set_cell_margins

# The body is built in code on the selected city letterhead (Mumbai / Ahmedabad).
# MASTER is only the fallback letterhead when no city template is supplied.
MASTER = Path(__file__).resolve().parents[1] / 'templates/mumbai/Letterhead - Mumbai.docx'
TERM_DEFAULTS = [
 ('Taxes', ['18% GST Extra']),
 ('Transportation', ['Included in quoted price', 'Extra as Actual']),
 ('Packaging and Forwarding', ['Inclusive in the quoted price']),
 ('Erection, Commissioning & Supervision', ['Unskilled labour for site fabrication (if any) & pre-commissioning to be provided by client.']),
 ('Payment Terms', ['a) 50% advance along with Purchase Order\nb) 40% before delivery of the system\nc) 10% after successful installation of the system', 'a) 50% Advance with PO\nb) 50% after delivery', 'a) 100% advance']),
 ('Delivery', ['3–4 weeks from date of receipt of Purchase Order or advance payment, whichever is later.', '12–14 days from date of PO and Advance']),
 ('Validity', ['30 days from the date of offer.']),
 ('Standard Warranty', ['12 months from date of installation.']),
 ('Installation', ['Inclusive']),
 ('Extended Warranty', ['']),
]


def suggested_number(quotation_date, serial):
    start = quotation_date.year if quotation_date.month >= 4 else quotation_date.year - 1
    text = str(serial).strip()
    return f'NWTS/{start % 100:02d}_{(start + 1) % 100:02d}/{text.zfill(3)}' if text else ''


def amount_display(value):
    """Numeric input only; formatting is not a tax or total calculation."""
    from decimal import localcontext
    from services.calculations import format_inr, amount_in_words_inr
    entered = str(value).strip()
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]{1,2})?', entered):
        raise ValueError('Amount must be a non-negative number with at most two decimal places, without currency symbols or text.')
    number = Decimal(entered)
    with localcontext() as context:
        context.prec = max(28, len(entered)+8)
        formatted = format_inr(number)
        if number == number.to_integral_value():
            formatted = formatted.removesuffix('.00')
        words = amount_in_words_inr(number)
    return formatted+'/-', '('+words+')' 


# A column the author adds for a price ("Price per piece", "Rate", "Unit cost"), not "Flow rate" or "GST %".
_PRICE_COLUMN = re.compile(r'\b(?:price|rate|amount|cost|charges?|mrp)\b', re.I)
_NOT_PRICE_COLUMN = re.compile(r'%|\b(?:qty|quantity|nos|flow|dosing|gst|tax|discount|percent(?:age)?|capacity|weight)\b', re.I)
_PRICE = re.compile(r'(?P<mark>₹|rs\b\.?|inr\b|rupees\b)?\s*(?P<number>\d{1,3}(?:,\d{2,3})*,\d{3}|\d+)(?P<paise>\.\d{1,2})?'
                    r'\s*(?P<end>/\s*[-–—]?)?', re.I)


def is_price_column(name):
    return bool(_PRICE_COLUMN.search(str(name)) and not _NOT_PRICE_COLUMN.search(str(name)))


def price_value(value):
    """The number in "2600", "Rs. 2600.00" or "₹ 2,600/-"; None when the cell says anything more than a price."""
    match = _PRICE.fullmatch(str(value or '').strip())
    return Decimal(match['number'].replace(',', '') + (match['paise'] or '')) if match else None


def price_display(name, value):
    """(figure, words) for a price typed in an added column, written like Amount; None to leave it as typed."""
    number = price_value(value)
    if number is None:
        return None
    match = _PRICE.fullmatch(str(value).strip())
    if not (is_price_column(name) or match['mark'] or match['end']):
        return None
    return amount_display(str(number))


def fits_single_line(value, width_points, *, bold=False):
    """Measure text against usable cell width before assigning an exact height."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    if '\n' in str(value):
        return False
    # Use the real Times New Roman glyph metrics when installed.
    from PIL import ImageFont
    font_path = Path('/System/Library/Fonts/Supplemental') / ('Times New Roman Bold.ttf' if bold else 'Times New Roman.ttf')
    if font_path.is_file():
        measured = ImageFont.truetype(str(font_path),120).getlength(str(value))/10
    else:
        measured = stringWidth(str(value), 'Times-Bold' if bold else 'Times-Roman', 12)
    return measured <= width_points


def validate(data):
    for key, label in [('number','Quotation Number'),('date','Date'),('client','Client Name'),
                       ('address','Client Address'),('plant','Product Name')]:
        if not str(data.get(key) or '').strip():
            raise ValueError(f'{label} is required.')
    for key,label in [('site','Site Name'),('attention','Attention Name')]:
        if data.get('include_'+key, True) and not str(data.get(key) or '').strip():
            raise ValueError(f'{label} is required when included.')
    if not isinstance(data['date'], date):
        raise ValueError('Choose a valid quotation date.')
    if not data.get('rows'):
        raise ValueError('At least one description row is required.')
    for index, row in enumerate(data['rows'], 1):
        if not str(row.get('description') or '').strip():
            raise ValueError(f'Description is required for row {index}.')
        # Amount is optional: a row may leave it blank, and the whole column can be left out
        if include_amount(data) and str(row.get('amount') or '').strip() and data.get('format_version', 3) >= 3:
            amount_display(row['amount'])
    for term in data.get('terms', []):
        if not term['title'].strip() or not term['text'].strip():
            raise ValueError('Selected terms require a name and details.')
    if any(not column['name'].strip() for column in data.get('columns', [])):
        raise ValueError('Enter a name for each custom column.')


def text(paragraph, value, *, bold=False, size=12, alignment=WD_ALIGN_PARAGRAPH.LEFT, blue=False, underline=False):
    # Remove text only: preserve paragraph positioning and template properties.
    paragraph.clear()
    paragraph.alignment = alignment
    paragraph.paragraph_format.line_spacing = 1
    run = paragraph.add_run(value)
    run.font.name = 'Times New Roman'
    run.font.size = Pt(size)
    run.bold = bold
    run.underline = underline
    if blue:
        run.font.color.rgb = RGBColor.from_string('215E99')


BASE_COLUMNS = ('sr', 'description', 'amount')
HEADER_FILL = 'BFBFBF'
ALIGNMENTS = {'left': WD_ALIGN_PARAGRAPH.LEFT, 'center': WD_ALIGN_PARAGRAPH.CENTER,
              'right': WD_ALIGN_PARAGRAPH.RIGHT, 'justify': WD_ALIGN_PARAGRAPH.JUSTIFY}
ALIGNMENT_LABELS = {'left': 'Left', 'center': 'Centre', 'right': 'Right', 'justify': 'Justify'}


def include_amount(data):
    """Whether the price table has an Amount column (on unless switched off)."""
    return data.get('include_amount', True) is not False


def column_alignment(data, key):
    """The alignment chosen for a column's rows ('left', 'center', 'right', 'justify'), or None for the default."""
    chosen = (data.get('alignments') or {}).get(key)
    return chosen if chosen in ALIGNMENTS else None


def default_alignment(key):
    """What a column's rows use when no alignment is chosen (a custom column: centred numbers, other text left)."""
    return {'sr': 'center', 'description': 'left', 'amount': 'center'}.get(key)


def column_order(data):
    """The price table's column keys, left to right: 'sr', 'description', 'amount' and custom column ids.

    Uses the saved arrangement; anything missing from it keeps the default place, and Sr. No. stays first.
    """
    custom = [column['id'] for column in data.get('columns', [])]
    known = set(BASE_COLUMNS) | set(custom)
    order = [key for key in data.get('column_order') or [] if key in known]
    for key in list(BASE_COLUMNS) + custom:
        if key not in order:
            order.append(key)
    order.remove('sr')
    order = ['sr'] + list(dict.fromkeys(order))
    return order if include_amount(data) else [key for key in order if key != 'amount']


def column_roles(data):
    custom = {column['id'] for column in data.get('columns', [])}
    return [key if key in BASE_COLUMNS else 'custom' for key in column_order(data) if key in BASE_COLUMNS or key in custom]


def fill_table(table, headers, rows, fractions, bold_first=False, *, width=None, numeric_amounts=False, roles=None, alignments=None):
    apply_table_grid(table)
    borders = table._tbl.tblPr.find(qn('w:tblBorders'))
    if borders is None:
        borders = OxmlElement('w:tblBorders')
        table._tbl.tblPr.append(borders)
    for edge in ['top', 'left', 'bottom', 'right', 'insideH', 'insideV']:
        border = borders.find(qn('w:'+edge))
        if border is None:
            border = OxmlElement('w:'+edge)
            borders.append(border)
        for key, value in [('val','single'),('sz','6'),('color','000000')]:
            border.set(qn('w:'+key), value)
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    width = width or sum(column.width or 0 for column in table.columns)
    table._tbl.tblPr.find(qn('w:tblW')).set(qn('w:w'), str(round(width / 635)))
    table._tbl.tblPr.find(qn('w:tblW')).set(qn('w:type'), 'dxa')
    for column, fraction in zip(table.columns, fractions):
        column.width = int(width * fraction)
    for row in list(table.rows)[1:]:
        table._tbl.remove(row._tr)
    for values in rows:
        table.add_row()
    for index, (row, values) in enumerate(zip(table.rows, [headers] + rows)):
        if sum(len(str(value)) for value in values) < 1800:
            set_table_row_cant_split(row)
        single_line = all(fits_single_line(value, table.columns[position].width / 12700 - 12,
                                          bold=index==0 or (bold_first and position==0))
                          for position,value in enumerate(values)) and not (numeric_amounts and index>0)
        row.height = Cm(.77)
        row.height_rule = WD_ROW_HEIGHT_RULE.EXACTLY if single_line else WD_ROW_HEIGHT_RULE.AT_LEAST
        for cell_index, (cell, value) in enumerate(zip(row.cells, values)):
            cell.width = table.columns[cell_index].width
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            properties = cell._tc.get_or_add_tcPr()
            for inherited in list(properties.findall(qn('w:tcBorders'))):
                properties.remove(inherited)
            cell_borders = OxmlElement('w:tcBorders')
            for edge in ['top','left','bottom','right']:
                border = OxmlElement('w:'+edge)
                for attribute,setting in [('val','single'),('sz','6'),('space','0'),('color','000000')]:
                    border.set(qn('w:'+attribute),setting)
                cell_borders.append(border)
            properties.append(cell_borders)
            for inherited in list(properties.findall(qn('w:shd'))):
                properties.remove(inherited)
            if index == 0:
                # Header row: the same grey as the on-screen preview
                shading = OxmlElement('w:shd')
                for attribute, setting in [('val', 'clear'), ('color', 'auto'), ('fill', HEADER_FILL)]:
                    shading.set(qn('w:'+attribute), setting)
                properties.append(shading)
            set_cell_margins(cell, top=70, bottom=70, left=120, right=120)
            for paragraph in list(cell.paragraphs)[1:]:
                cell._tc.remove(paragraph._p)
            numeric = str(value).strip().replace('.', '', 1).isdigit()
            known_roles = roles or (() if bold_first else BASE_COLUMNS)
            role = known_roles[cell_index] if cell_index < len(known_roles) else 'custom'
            is_amount = not bold_first and role == 'amount'
            price = price_display(headers[cell_index], value) if numeric_amounts and index > 0 and role == 'custom' else None
            alignment = WD_ALIGN_PARAGRAPH.CENTER if index==0 or (not bold_first and (role in {'sr','amount'} or (role=='custom' and (numeric or price)))) else WD_ALIGN_PARAGRAPH.LEFT
            chosen = alignments[cell_index] if alignments and cell_index < len(alignments) else None
            if index > 0 and chosen in ALIGNMENTS:
                alignment = ALIGNMENTS[chosen]
            paragraph = cell.paragraphs[0]
            text(paragraph, str(value), bold=index==0 or (bold_first and cell_index==0) or is_amount, alignment=alignment)
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            if price or (numeric_amounts and index>0 and is_amount and str(value).strip()):
                formatted, words = price or amount_display(value)
                text(paragraph, formatted, bold=True, alignment=alignment)
                word_paragraph = cell.add_paragraph()
                text(word_paragraph, words, size=11, alignment=alignment)
                word_paragraph.paragraph_format.space_before = Pt(0)
                word_paragraph.paragraph_format.space_after = Pt(0)
    set_repeat_table_header(table.rows[0])


def verify_layout(doc, data):
    """Reject a document with broken required OOXML formatting before export."""
    def check(condition, detail):
        if not condition:
            raise ValueError('Document formatting check failed: '+detail+'.')
    metadata, price, terms = doc.tables
    check(metadata.cell(0,0).paragraphs[0].alignment==WD_ALIGN_PARAGRAPH.LEFT,'quotation number alignment')
    check(metadata.cell(0,1).paragraphs[0].alignment==WD_ALIGN_PARAGRAPH.RIGHT,'date alignment')
    expected = ['To,',data['client'],data['address']]
    if data.get('include_site', True):
        expected.append('Site: '+data['site'])
    if data.get('include_attention', True):
        expected.append('Kind Attn’.: '+data['attention'])
    for value in expected:
        paragraph = next((p for p in doc.paragraphs if p.text==value),None)
        check(paragraph is not None,'client information')
        check(paragraph.alignment==WD_ALIGN_PARAGRAPH.LEFT and not paragraph.paragraph_format.left_indent
              and not paragraph.paragraph_format.first_line_indent,'common left margin')
    subject = next(p for p in doc.paragraphs if p.text.startswith('Subject:'))
    check(subject.text=='Subject: Quotation for '+data['plant'],'product subject')
    check(subject.alignment==WD_ALIGN_PARAGRAPH.CENTER,'subject alignment')
    check(all(run.bold and run.underline and run.font.size==Pt(14) and run.font.color.rgb==RGBColor.from_string('215E99') for run in subject.runs),'subject style')
    if data.get('format_version',3)>=3:
        check(any(p.text=='Please find below our quotation for '+data['plant'] for p in doc.paragraphs),'introduction')
    available = doc.sections[0].page_width-doc.sections[0].left_margin-doc.sections[0].right_margin
    for table in [price,terms]:
        check(abs(sum(column.width for column in table.columns)-available)<2000,'table width')
        borders = table._tbl.tblPr.find(qn('w:tblBorders'))
        check(borders is not None and all(borders.find(qn('w:'+edge)) is not None and borders.find(qn('w:'+edge)).get(qn('w:val'))=='single' for edge in ['top','left','bottom','right','insideH','insideV']),'table grid')
        for index,row in enumerate(table.rows):
            check(row.height is not None and abs(row.height-Cm(.77))<1000,'standard row height')
            for cell in row.cells:
                check(cell.vertical_alignment==WD_CELL_VERTICAL_ALIGNMENT.CENTER,'cell vertical centring')
                margins=cell._tc.get_or_add_tcPr().find(qn('w:tcMar'))
                check(margins is not None and all(int(margins.find(qn('w:'+side)).get(qn('w:w')))==value for side,value in [('top',70),('bottom',70),('left',120),('right',120)]),'cell padding')
                if index==0:
                    check(cell.paragraphs[0].alignment==WD_ALIGN_PARAGRAPH.CENTER and all(run.bold for run in cell.paragraphs[0].runs),'table header')
    for row in terms.rows[1:]:
        check(all(cell.paragraphs[0].alignment==WD_ALIGN_PARAGRAPH.LEFT for cell in row.cells),'commercial terms alignment')
    roles = column_roles(data)
    order = column_order(data)
    description_at = roles.index('description')
    description_alignment = ALIGNMENTS[column_alignment(data, 'description') or 'left']
    amount_at = roles.index('amount') if 'amount' in roles else None
    amount_alignment = ALIGNMENTS[column_alignment(data, 'amount') or 'center']
    check(len(price.columns)==len(order),'price table columns')
    for index,row in enumerate(price.rows[1:]):
        check(row.cells[description_at].paragraphs[0].alignment==description_alignment,'description alignment')
        if amount_at is None:
            continue
        cell=row.cells[amount_at]
        check(all(p.alignment==amount_alignment for p in cell.paragraphs),'amount alignment')
        entered=str(data['rows'][index].get('amount') or '').strip()
        if not entered:
            check(cell.text=='','blank amount')
            continue
        check(all(run.bold for run in cell.paragraphs[0].runs),'bold amount')
        if data.get('format_version',3)>=3:
            numeric,words=amount_display(entered)
            check(cell.text==numeric+'\n'+words,'amount formatting and words')


def normalize_letterhead_crops(contents):
    """Bake the existing OOXML image crop into its image for consistent viewers.

    The image's drawing size, position and visible branding remain unchanged.
    """
    from PIL import Image
    from lxml import etree
    with ZipFile(BytesIO(contents)) as package:
        replacements = {}
        namespaces = {'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
                      'r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
        for part in package.namelist():
            if not part.startswith(('word/header','word/footer')) or not part.endswith('.xml'):
                continue
            root = etree.fromstring(package.read(part))
            rel_path = 'word/_rels/'+Path(part).name+'.rels'
            if rel_path not in package.namelist():
                continue
            relationships = etree.fromstring(package.read(rel_path))
            modified = False
            for crop in root.xpath('//a:srcRect', namespaces=namespaces):
                fill = crop.getparent()
                blip = fill.find('{'+namespaces['a']+'}blip')
                if blip is None:
                    continue
                relationship_id = blip.get('{'+namespaces['r']+'}embed')
                target = next((rel.get('Target') for rel in relationships if rel.get('Id')==relationship_id),None)
                if not target:
                    continue
                image_path = 'word/'+target
                original = Image.open(BytesIO(package.read(image_path)))
                width,height = original.size
                left,top,right,bottom = [int(crop.get(side,'0'))/100000 for side in ['l','t','r','b']]
                cropped = original.crop((round(width*left),round(height*top),round(width*(1-right)),round(height*(1-bottom))))
                buffer = BytesIO()
                if image_path.lower().endswith(('.jpg','.jpeg')):
                    cropped.convert('RGB').save(buffer,format='JPEG',quality=100,subsampling=0)
                else:
                    cropped.save(buffer,format='PNG')
                replacements[image_path] = buffer.getvalue()
                fill.remove(crop)
                modified = True
            if modified:
                replacements[part] = etree.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True)
        output = BytesIO()
        with ZipFile(output,'w') as final:
            for entry in package.infolist():
                final.writestr(entry,replacements.get(entry.filename,package.read(entry.filename)))
        return output.getvalue()


def build_body(doc):
    """Create the fixed Commercial body on a letterhead document.

    Paragraph order is relied on by generate(): 0-15 header and salutation,
    price table, 16-17 terms heading, terms table, 18-23 closing block.
    """
    body = doc.element.body
    for element in list(body):
        if element.tag != qn('w:sectPr'):
            body.remove(element)
    def para(value=''):
        paragraph = doc.add_paragraph()
        if value:
            paragraph.add_run(value)
        return paragraph
    for value in ['', '', '', 'To,', '', '', '', '', '', '', '', '', '', 'Dear Sir,', '', '']:
        para(value)
    doc.add_table(rows=2, cols=3)
    para('Commercial Terms')
    para()
    doc.add_table(rows=2, cols=2)
    for value in ['', 'For,', 'Nirmaan WaterTech Solutions Pvt. Ltd.', '', '', 'info@nirmaanwatertech.com']:
        para(value)


def generate(data, *, template_path=None, seal_path=None):
    validate(data)
    source_path = Path(template_path) if template_path and Path(template_path).is_file() else MASTER
    doc = Document(source_path)
    build_body(doc)
    if seal_path and Path(seal_path).is_file():
        from docx.shared import Inches
        doc.paragraphs[21].add_run().add_picture(seal_path, width=Inches(1.05))
    paragraphs = doc.paragraphs
    text(paragraphs[22], data.get('signatory_name', ''), bold=True)
    text(paragraphs[23], data.get('signatory_email', 'info@nirmaanwatertech.com'))
    paragraphs[20].runs[0].bold = True
    price, term_table = doc.tables
    section = doc.sections[0]
    available = section.page_width - section.left_margin - section.right_margin
    metadata = doc.add_table(rows=1, cols=2)
    metadata.autofit = False
    metadata.alignment = WD_TABLE_ALIGNMENT.LEFT
    borders = OxmlElement('w:tblBorders')
    for edge in ['top','left','bottom','right','insideH','insideV']:
        border = OxmlElement('w:'+edge)
        border.set(qn('w:val'), 'nil')
        borders.append(border)
    metadata._tbl.tblPr.append(borders)
    metadata._tbl.tblPr.find(qn('w:tblW')).set(qn('w:w'), str(round(available/635)))
    metadata._tbl.tblPr.find(qn('w:tblW')).set(qn('w:type'), 'dxa')
    for index, value in enumerate([data['number'], 'Date: '+data['date'].strftime('%d/%m/%Y')]):
        metadata.columns[index].width = int(available/2)
        cell = metadata.cell(0,index)
        cell.width = int(available/2)
        set_cell_margins(cell,top=0,bottom=0,left=0,right=0)
        text(cell.paragraphs[0], value, bold=True,
             alignment=WD_ALIGN_PARAGRAPH.LEFT if index==0 else WD_ALIGN_PARAGRAPH.RIGHT)
        cell.paragraphs[0].paragraph_format.keep_with_next = True
        cell.paragraphs[0].paragraph_format.space_after = Pt(0)
    paragraphs[1]._p.addprevious(metadata._tbl)
    paragraphs[1]._p.getparent().remove(paragraphs[1]._p)
    for index, value in [(4,data['client']), (5,data['address']), (6,'Site: ' + data['site']),
                         (8,'Kind Attn’.: ' + data['attention'])]:
        text(paragraphs[index], value, bold=True)
    if not data.get('include_site', True):
        paragraphs[6]._p.getparent().remove(paragraphs[6]._p)
    if not data.get('include_attention', True):
        for optional in [paragraphs[7], paragraphs[8]]:
            optional._p.getparent().remove(optional._p)
    text(paragraphs[11], 'Subject: Quotation for ' + data['plant'], bold=True, size=14,
         alignment=WD_ALIGN_PARAGRAPH.CENTER, blue=True, underline=True)
    text(paragraphs[13], 'Dear Sir,')
    paragraphs[13].paragraph_format.left_indent = Pt(0)
    paragraphs[13].paragraph_format.first_line_indent = Pt(0)
    if data.get('format_version', 3)>=3:
        from docx.text.paragraph import Paragraph
        introduction = OxmlElement('w:p')
        paragraphs[14]._p.addnext(introduction)
        intro_paragraph = Paragraph(introduction, doc._body)
        text(intro_paragraph, 'Please find below our quotation for '+data['plant'])
        intro_paragraph.paragraph_format.left_indent = Pt(0)
        intro_paragraph.paragraph_format.right_indent = Pt(0)
        intro_paragraph.paragraph_format.first_line_indent = Pt(0)
        intro_paragraph.paragraph_format.space_before = Pt(0)
        intro_paragraph.paragraph_format.space_after = Pt(12)
        intro_paragraph.paragraph_format.keep_with_next = True
        for run in intro_paragraph.runs:
            run.font.color.rgb = RGBColor(0,0,0)
            run.italic = False
        paragraphs[13].paragraph_format.space_before = Pt(0)
        paragraphs[13].paragraph_format.space_after = Pt(12)
        paragraphs[13].paragraph_format.keep_with_next = True
        # Use explicit paragraph spacing instead of the template's empty,
        # tabbed spacer paragraphs, which inherit inconsistent style spacing.
        for spacer in paragraphs[14:16]:
            spacer._p.getparent().remove(spacer._p)
    for paragraph in [paragraphs[i] for i in [3,4,5,6,8,19,20,22,23]]:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
        paragraph.paragraph_format.left_indent = Pt(0)
        paragraph.paragraph_format.right_indent = Pt(0)
        paragraph.paragraph_format.first_line_indent = Pt(0)
    text(paragraphs[16], 'Commercial Terms', bold=True, size=16, blue=True, underline=True)
    paragraphs[16].paragraph_format.space_before = Pt(24)
    paragraphs[16].paragraph_format.space_after = Pt(8)
    paragraphs[16].paragraph_format.keep_with_next = True
    paragraphs[17].paragraph_format.keep_with_next = True
    for paragraph in paragraphs:
        if not paragraph.text.strip() and not paragraph._p.xpath('.//w:drawing | .//w:pict'):
            properties = paragraph._p.find(qn('w:pPr'))
            if properties is not None:
                run_properties = properties.find(qn('w:rPr'))
                if run_properties is not None:
                    properties.remove(run_properties)
            if paragraph.text == '\t':
                paragraph.clear()
                paragraph.paragraph_format.left_indent = Pt(0)
    # Template instructional placeholder is not part of the quotation.
    for paragraph in doc.paragraphs:
        if 'Terms and condition' in paragraph.text or 'tick box' in paragraph.text:
            paragraph._p.getparent().remove(paragraph._p)
    columns = data.get('columns', [])
    original_width = sum(column.width or 0 for column in price.columns)
    header_properties = deepcopy(price.rows[0].cells[-1]._tc.get_or_add_tcPr())
    for column in columns:
        price.add_column(Pt(50))
        cell = price.rows[0].cells[-1]
        cell._tc.remove(cell._tc.get_or_add_tcPr())
        cell._tc.insert(0, deepcopy(header_properties))
    for column in price.columns:
        column.width = int(original_width / len(price.columns))
    order = column_order(data)
    roles = column_roles(data)
    names = {'sr': 'Sr. No.', 'description': 'Description', 'amount': 'Amount'} | {c['id']: c['name'] for c in columns}
    headers = [names[key] for key in order]
    if not include_amount(data):
        # The letterhead's table starts with Sr. No. | Description | Amount: take the Amount column out
        grid = price._tbl.tblGrid
        grid.remove(grid.findall(qn('w:gridCol'))[-1])
        for table_row in price.rows:
            table_row._tr.remove(table_row.cells[-1]._tc)
    cell = lambda index, row, key: index if key == 'sr' else row.get(key, '') if key in BASE_COLUMNS else row.get('custom', {}).get(key, '')
    values = [[cell(index, row, key) for key in order] for index, row in enumerate(data['rows'], 1)]
    if not columns:
        share = {'sr': .1589, 'description': .5233, 'amount': .3178} if include_amount(data) else {'sr': .12, 'description': .88}
    else:
        if include_amount(data):
            share = {'sr': .08, 'description': .42, 'amount': .2}
        else:
            # No Amount: each extra column gets up to a fifth of the width, Description the rest
            extra = min(.2, .5 / len(columns)) * len(columns)
            share = {'sr': .08, 'description': .92 - extra}
    custom_share = (1 - sum(share.values())) / max(len(columns), 1)
    fractions = [share.get(role, custom_share) for role in roles]
    fill_table(price, headers, values, fractions, width=available, numeric_amounts=data.get("format_version",3)>=3, roles=roles,
               alignments=[column_alignment(data, key) for key in order])
    fill_table(term_table, ['Terms', 'Details'],
               [[term['title'],term['text']] for term in data.get('terms', [])], [.32,.68], True, width=available)
    for paragraph in paragraphs[19:23]:
        paragraph.paragraph_format.keep_with_next = True
    # Closing text and the city seal are added by build_body()/generate().
    for paragraph in doc.paragraphs:
        paragraph.paragraph_format.line_spacing = 1
        for run in paragraph.runs:
            if run.text:
                run.font.name = 'Times New Roman'
                if paragraph._p not in [paragraphs[11]._p, paragraphs[16]._p]:
                    run.font.size = Pt(12)
    verify_layout(doc, data)
    # Same writing conventions as every quotation: "/" spacing, 10,000, 1 Lot, units, punctuation.
    from services.consistency import apply_to_document
    apply_to_document(doc)
    output = BytesIO()
    doc.core_properties.identifier = "nirmaan-commercial-v10" if data.get("format_version",3)>=3 else "nirmaan-commercial-v2"
    doc.save(output)
    # Keep every unedited package part byte-for-byte, including branding,
    # media, styles, relationships and footer fields.
    preserved = BytesIO()
    with ZipFile(source_path) as original, ZipFile(BytesIO(output.getvalue())) as edited, ZipFile(preserved, 'w') as final:
        for entry in original.infolist():
            modified = {'word/document.xml', 'docProps/core.xml', 'word/_rels/document.xml.rels', '[Content_Types].xml'}
            contents = edited.read(entry.filename) if entry.filename in modified else original.read(entry.filename)
            final.writestr(entry, contents)
        for entry in edited.infolist():
            if entry.filename not in original.namelist():
                final.writestr(entry, edited.read(entry.filename))
    return normalize_letterhead_crops(preserved.getvalue())
