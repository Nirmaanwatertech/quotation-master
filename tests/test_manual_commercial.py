from datetime import date
from io import BytesIO
from zipfile import ZipFile
import pytest
from docx import Document
from documents.manual_commercial import generate, validate, suggested_number, MASTER, TERM_DEFAULTS


def data():
    return dict(format_version=3, number='NWTS/26_27/005', date=date(2026,10,7), client='Demonstration Client',
                address='Example Road\nAhmedabad', site='Example Site', attention='Example Contact',
                plant='100 KLD RO Plant', rows=[{'description':'Manually edited description','amount':'180000', 'custom':{}}],
                columns=[], terms=[{'title':'Taxes','text':'18% GST Extra'}])


def test_manual_text_and_reference_preservation():
    output = generate(data())
    doc = Document(BytesIO(output))
    assert doc.tables[1].cell(1,1).text == 'Manually edited description'
    assert doc.tables[1].cell(1,2).text == '₹ 1,80,000/-\n(Rupees One Lakh Eighty Thousand Only)'
    assert len(doc.tables[1].columns) == 3
    assert len(doc.tables[2].rows) == 2
    assert not any(p.text == 'Rakesh Savariya' for p in doc.paragraphs)
    subject = next(p for p in doc.paragraphs if p.text.startswith('Subject:'))
    assert subject.runs[0].font.size.pt == 14
    assert subject.runs[0].bold and subject.runs[0].underline
    assert not any('Input' in p.text or 'tick box' in p.text for p in doc.paragraphs)
    with ZipFile(MASTER) as source, ZipFile(BytesIO(output)) as final:
        for name in source.namelist():
            if name.startswith('word/media'):
                assert name in final.namelist(), name
    assert doc.sections[0]._sectPr.xml == Document(MASTER).sections[0]._sectPr.xml


def test_custom_columns_and_multiple_rows():
    payload = data()
    payload['columns'] = [{'id':'quantity','name':'Quantity'}]
    payload['rows'].append({'description':'Second', 'amount':'1000', 'custom':{'quantity':'2'}})
    document = Document(BytesIO(generate(payload)))
    table = document.tables[1]
    assert len(table.columns) == 4
    assert table.cell(0,3).text == 'Quantity'
    assert table.cell(2,0).text == '2'
    assert table.cell(2,3).text == '2'


@pytest.mark.parametrize('key', ['number','client','address','site','attention','plant'])
def test_required_fields(key):
    payload = data()
    payload[key] = ''
    with pytest.raises(ValueError): validate(payload)


@pytest.mark.parametrize('value,fy', [(date(2026,10,7),'26_27'),(date(2027,3,25),'26_27'),(date(2027,4,5),'27_28')])
def test_fy(value,fy):
    assert suggested_number(value, '5') == f'NWTS/{fy}/005'


@pytest.mark.parametrize('city', ['mumbai','ahmedabad'])
def test_city_letterhead_crops_and_layout(city):
    from documents.template_resolver import resolve_city_template
    from lxml import etree
    from PIL import Image
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    assets = resolve_city_template(city)
    output = generate(data(), template_path=assets['template_path'],seal_path=assets['seal_path'])
    document = Document(BytesIO(output))
    assert document.tables[0].cell(0,1).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.RIGHT
    assert len(document.tables[1].columns) == 3
    assert document.core_properties.identifier == 'nirmaan-commercial-v10'
    assert document.sections[0]._sectPr.xml == Document(assets['template_path']).sections[0]._sectPr.xml
    with ZipFile(assets['template_path']) as source, ZipFile(BytesIO(output)) as final:
        ns = {'a':'http://schemas.openxmlformats.org/drawingml/2006/main','wp':'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'}
        for part in ['word/header1.xml','word/footer1.xml']:
            before=etree.fromstring(source.read(part))
            after=etree.fromstring(final.read(part))
            assert not after.xpath('//a:srcRect',namespaces=ns)
            assert [dict(e.attrib) for e in before.xpath('//wp:extent',namespaces=ns)] == [dict(e.attrib) for e in after.xpath('//wp:extent',namespaces=ns)]
        for table in document.tables[1:]:
            widths=sum(column.width for column in table.columns)
            declared=int(table._tbl.tblPr.find('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tblW').get('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}w'))*635
            assert abs(widths-declared)<2000


@pytest.mark.parametrize('entered,formatted,words', [
    ('100','₹ 100/-','(Rupees One Hundred Only)'),
    ('180000','₹ 1,80,000/-','(Rupees One Lakh Eighty Thousand Only)'),
    ('1250000','₹ 12,50,000/-','(Rupees Twelve Lakh Fifty Thousand Only)'),
    ('10000000','₹ 1,00,00,000/-','(Rupees One Crore Only)'),
])
def test_numeric_amount_examples(entered,formatted,words):
    from documents.manual_commercial import amount_display
    assert amount_display(entered)==(formatted,words)


@pytest.mark.parametrize('entered',['','-1','NaN','Infinity','1e4','₹ 100/-','100 + GST','1,000','12.345'])
def test_numeric_input_rejects_text(entered):
    from documents.manual_commercial import amount_display
    with pytest.raises(ValueError): amount_display(entered)


def test_exact_row_height_padding_and_amount_runs():
    from docx.enum.table import WD_ROW_HEIGHT_RULE, WD_CELL_VERTICAL_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm
    from docx.oxml.ns import qn
    payload=data()
    payload['terms'].append({'title':'Manual long term','text':'Multiline detail\nSecond line'})
    doc=Document(BytesIO(generate(payload)))
    for table in doc.tables[1:]:
        assert table.rows[0].height_rule==WD_ROW_HEIGHT_RULE.EXACTLY
        assert abs(table.rows[0].height-Cm(.77))<1000
        for row in table.rows:
            for cell in row.cells:
                assert cell.vertical_alignment==WD_CELL_VERTICAL_ALIGNMENT.CENTER
                margins=cell._tc.tcPr.find(qn('w:tcMar'))
                assert int(margins.find(qn('w:left')).get(qn('w:w'))) == 120
                assert int(margins.find(qn('w:right')).get(qn('w:w'))) == 120
    assert doc.tables[2].rows[1].height_rule==WD_ROW_HEIGHT_RULE.EXACTLY
    assert doc.tables[2].rows[2].height_rule==WD_ROW_HEIGHT_RULE.AT_LEAST
    amount=doc.tables[1].cell(1,2)
    assert len(amount.paragraphs)==2
    assert all(p.alignment==WD_ALIGN_PARAGRAPH.CENTER for p in amount.paragraphs)
    assert all(run.bold for run in amount.paragraphs[0].runs)
    assert all(not run.bold for run in amount.paragraphs[1].runs)
    paragraphs=[p.text for p in doc.paragraphs]
    assert paragraphs.index('Dear Sir,')<paragraphs.index('Please find below our quotation for 100 KLD RO Plant')


def test_actual_preview_converts_the_same_docx_and_caches(monkeypatch):
    from pathlib import Path
    from ui.manual_commercial import live_pdf_preview
    import documents.pdf_export as exporter
    conversions=[]
    def convert(source,directory):
        conversions.append(Path(source).read_bytes())
        target=Path(directory)/'quotation.pdf'
        target.write_bytes(b'%PDF-1.4\nmock converter output')
        return str(target)
    monkeypatch.setattr(exporter,'convert_docx_to_pdf_libreoffice',convert)
    live_pdf_preview.clear()
    payload=data()
    first,error=live_pdf_preview(payload,None,None)
    second,_=live_pdf_preview(payload,None,None)
    assert first==second and first.startswith(b'%PDF') and not error
    assert len(conversions)==1
    assert conversions[0]==generate(payload)
    live_pdf_preview.clear()


def test_pre_export_verifier_rejects_broken_amount_alignment():
    from documents.manual_commercial import verify_layout
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    payload=data()
    doc=Document(BytesIO(generate(payload)))
    doc.tables[1].cell(1,2).paragraphs[0].alignment=WD_ALIGN_PARAGRAPH.LEFT
    with pytest.raises(ValueError, match='amount alignment'):
        verify_layout(doc,payload)


def test_header_cell_borders_override_template_gray_borders():
    from docx.oxml.ns import qn
    document=Document(BytesIO(generate(data())))
    for table in document.tables[1:]:
        for row in table.rows:
            for cell in row.cells:
                groups=cell._tc.tcPr.findall(qn('w:tcBorders'))
                assert len(groups)==1
                for edge in ['top','left','bottom','right']:
                    border=groups[0].find(qn('w:'+edge))
                    assert border.get(qn('w:val'))=='single'
                    assert border.get(qn('w:color'))=='000000'
                    assert border.get(qn('w:sz'))=='6'


def test_aquatatva_intro_is_plain_body_text_with_one_line_spacing():
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor
    payload=data()
    payload['plant']='Aquatatva'
    doc=Document(BytesIO(generate(payload)))
    intro=next(p for p in doc.paragraphs if p.text=='Please find below our quotation for Aquatatva')
    assert intro.alignment==WD_ALIGN_PARAGRAPH.LEFT
    assert intro.paragraph_format.left_indent==0
    assert intro.paragraph_format.first_line_indent==0
    assert intro.paragraph_format.space_before==0
    assert intro.paragraph_format.space_after==Pt(12)
    for run in intro.runs:
        assert run.font.name=='Times New Roman' and run.font.size==Pt(12)
        assert not run.bold and not run.italic and not run.underline
        assert run.font.color.rgb==RGBColor(0,0,0)
    before=doc.paragraphs[doc.paragraphs.index(intro)-1] if intro in doc.paragraphs else None
    paragraphs=list(doc.paragraphs)
    index=next(i for i,p in enumerate(paragraphs) if p._p is intro._p)
    assert paragraphs[index-1].text=='Dear Sir,'
    assert paragraphs[index-1].paragraph_format.space_after==Pt(12)


def test_commercial_heading_has_two_body_lines_gap_after_price_table():
    from docx.shared import Pt
    payload=data()
    document=Document(BytesIO(generate(payload)))
    heading=next(p for p in document.paragraphs if p.text=='Commercial Terms')
    assert heading.paragraph_format.space_before==Pt(24)
    assert heading.paragraph_format.space_after==Pt(8)
    assert heading.paragraph_format.keep_with_next
    assert heading._p.getprevious() is document.tables[1]._tbl


@pytest.mark.parametrize('site,attention',[(True,True),(True,False),(False,True),(False,False)])
def test_site_and_attention_independent(site,attention):
    payload=data()
    payload.update(include_site=site,include_attention=attention)
    if not site: payload['site']=''
    if not attention: payload['attention']=''
    doc=Document(BytesIO(generate(payload)))
    text='\n'.join(p.text for p in doc.paragraphs)
    assert ('Site: Example Site' in text)==site
    assert ('Kind Attn’.: Example Contact' in text)==attention
    assert not ('Site: ' in text and not site)
    assert not ('Kind Attn’.:' in text and not attention)


def test_custom_column_can_be_placed_between_description_and_amount():
    payload = data()
    payload['columns'] = [{'id': 'quantity', 'name': 'Quantity'}]
    payload['rows'][0]['custom'] = {'quantity': '2 Nos'}
    payload['column_order'] = ['sr', 'description', 'quantity', 'amount']
    table = Document(BytesIO(generate(payload))).tables[1]
    assert [cell.text for cell in table.rows[0].cells] == ['Sr. No.', 'Description', 'Quantity', 'Amount']
    assert table.cell(1, 1).text == 'Manually edited description'
    assert table.cell(1, 2).text == '2 Nos.'  # house style adds the full stop
    assert table.cell(1, 3).text == '₹ 1,80,000/-\n(Rupees One Lakh Eighty Thousand Only)'
    assert all(run.bold for run in table.cell(1, 3).paragraphs[0].runs)


def test_column_order_keeps_sr_first_and_tolerates_stale_entries():
    from documents.manual_commercial import column_order
    columns = [{'id': 'a', 'name': 'A'}, {'id': 'b', 'name': 'B'}]
    assert column_order({'columns': columns}) == ['sr', 'description', 'amount', 'a', 'b']
    assert column_order({'columns': columns, 'column_order': ['amount', 'sr', 'gone', 'b']}) == ['sr', 'amount', 'b', 'description', 'a']


def test_table_headers_have_grey_background_and_rows_do_not():
    from docx.oxml.ns import qn
    payload = data()
    payload['columns'] = [{'id': 'quantity', 'name': 'Quantity'}]
    document = Document(BytesIO(generate(payload)))
    fill = lambda cell: (cell._tc.tcPr.find(qn('w:shd')).get(qn('w:fill')) if cell._tc.tcPr.find(qn('w:shd')) is not None else None)
    for table in document.tables[1:3]:
        assert [fill(cell) for cell in table.rows[0].cells] == ['BFBFBF'] * len(table.columns)
        assert all(fill(cell) in (None, 'auto', 'FFFFFF') for row in table.rows[1:] for cell in row.cells)


def test_amount_is_optional_per_row():
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    payload = data()
    payload['rows'].append({'description': 'Spares as required', 'amount': '', 'custom': {}})
    validate(payload)
    table = Document(BytesIO(generate(payload))).tables[1]
    assert table.cell(1, 2).text == '₹ 1,80,000/-\n(Rupees One Lakh Eighty Thousand Only)'
    assert table.cell(2, 1).text == 'Spares as required'
    assert table.cell(2, 2).text == ''


def test_amount_column_can_be_left_out():
    payload = data()
    payload['include_amount'] = False
    payload['rows'] = [{'description': 'Supply of RO plant', 'amount': 'not checked', 'custom': {}},
                       {'description': 'Installation', 'amount': '', 'custom': {}}]
    validate(payload)
    table = Document(BytesIO(generate(payload))).tables[1]
    assert len(table.columns) == 2
    assert [c.text for c in table.rows[0].cells] == ['Sr. No.', 'Description']
    assert [c.text for c in table.rows[2].cells] == ['2', 'Installation']


def test_amount_left_out_with_custom_column():
    payload = data()
    payload['include_amount'] = False
    payload['columns'] = [{'id': 'qty', 'name': 'Quantity'}]
    payload['rows'][0]['custom'] = {'qty': '2 Nos.'}
    table = Document(BytesIO(generate(payload))).tables[1]
    assert [c.text for c in table.rows[0].cells] == ['Sr. No.', 'Description', 'Quantity']
    assert table.cell(1, 2).text == '2 Nos.'
    widths = [c.width for c in table.columns]
    assert widths[1] > widths[2] > widths[0]


def test_each_column_can_be_aligned():
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    payload = data()
    payload['columns'] = [{'id': 'qty', 'name': 'Quantity'}]
    payload['rows'][0]['custom'] = {'qty': 'Two'}
    payload['alignments'] = {'sr': 'left', 'description': 'justify', 'amount': 'right', 'qty': 'center'}
    table = Document(BytesIO(generate(payload))).tables[1]
    row = table.rows[1].cells
    assert row[0].paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert row[1].paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.RIGHT for p in row[2].paragraphs)
    assert row[3].paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    # Headings stay centred
    assert all(c.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER for c in table.rows[0].cells)


def test_unknown_alignment_falls_back_to_default():
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    payload = data()
    payload['alignments'] = {'description': 'sideways'}
    table = Document(BytesIO(generate(payload))).tables[1]
    assert table.cell(1, 1).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.LEFT


def test_entered_amount_must_still_be_a_number():
    payload = data()
    payload['rows'][0]['amount'] = '1.8 lakh'
    with pytest.raises(ValueError):
        validate(payload)


def price_columns(name='Price per piece', value='Rs. 2600.00'):
    payload = data()
    payload['include_amount'] = False
    payload['columns'] = [{'id': 'q', 'name': 'QTY'}, {'id': 'p', 'name': name}]
    payload['rows'][0]['custom'] = {'q': '18', 'p': value}
    return payload


@pytest.mark.parametrize('typed', ['2600', 'Rs. 2600.00', 'Rs 2600', '₹2600/-', '₹ 2,600/-', '2,600'])
def test_price_in_an_added_column_is_also_written_in_words(typed):
    table = Document(BytesIO(generate(price_columns(value=typed)))).tables[1]
    assert [cell.text for cell in table.rows[0].cells] == ['Sr. No.', 'Description', 'Quantity', 'Price per piece']
    assert table.cell(1, 2).text == '18'
    assert table.cell(1, 3).text == '₹ 2,600/-\n(Rupees Two Thousand Six Hundred Only)'


@pytest.mark.parametrize('name,value,printed', [
    ('Price per piece', 'Included', 'Included'), ('Price per piece', '2600 + GST', '2600 + GST'),
    ('Price per piece', '', ''), ('Flow rate', '25', '25'), ('GST %', '18', '18'), ('Model', '2600', '2600'),
])
def test_other_values_in_added_columns_stay_as_typed(name, value, printed):
    assert Document(BytesIO(generate(price_columns(name, value)))).tables[1].cell(1, 3).text == printed


def test_a_rupee_mark_is_a_price_in_any_column():
    table = Document(BytesIO(generate(price_columns('Offer', '₹ 1500.50')))).tables[1]
    assert table.cell(1, 3).text == '₹ 1,500.50/-\n(Rupees One Thousand Five Hundred and Fifty Paise Only)'


def test_figures_and_details_are_checked_without_the_ai():
    from services.commercial_checks import commercial_checks
    payload = price_columns()
    payload.update(number='NWTS/26_27/246', date=date(2026, 12, 28), signatory_name='A Person',
                   signatory_email='sales@example.test')
    assert commercial_checks(payload) == []
    payload['include_amount'] = True
    payload['rows'][0]['amount'] = '46800'
    assert commercial_checks(payload) == []
    payload['rows'][0]['amount'] = '48600'
    payload['rows'].append({'description': 'Second', 'amount': '', 'custom': {'q': '', 'p': '26OO'}})
    payload.update(number='NWTS/25_26/246', signatory_email='sales@example')
    found = ' '.join(commercial_checks(payload))
    for part in ['25_26', '18 × ₹ 2,600 is ₹ 46,800, but Amount is ₹ 48,600', 'Row 2: QTY is blank',
                 'Row 2: Price per piece "26OO"', 'Signatory email']:
        assert part in found
