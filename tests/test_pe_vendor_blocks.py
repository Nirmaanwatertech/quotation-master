import copy
import io
from pathlib import Path
from unittest.mock import patch
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from extraction.pe_docx_blocks import read_docx_blocks
from extraction.pe_pdf_blocks import read_pdf_blocks,read_ocr_blocks
from services.pe_vendor_blocks import classify_blocks,is_locked,set_unlocked


def vendor_docx():
    doc=Document()
    doc.sections[0].header.paragraphs[0].text='Copperleaf Engineering Pvt. Ltd.'
    doc.sections[0].footer.paragraphs[0].text='info@copperleaf.example'
    doc.add_paragraph('Quotation No: CL-428')
    doc.add_paragraph('To,')
    p=doc.add_paragraph();p.add_run('Another Customer,').bold=True
    doc.add_paragraph('Dear Madam,')
    doc.add_heading('3. PROCESS BASIS',level=1)
    p=doc.add_paragraph();p.add_run('All original ').bold=True;p.add_run('words and 130 m3/day values.').underline=True
    t=doc.add_table(rows=3,cols=3);t.cell(0,0).merge(t.cell(0,2)).text='TECHNICAL LIMITS'
    t.cell(1,0).text='pH';t.cell(1,1).text='6 to 8';t.cell(1,2).text='At inlet\nNo dilution'
    t.cell(2,0).text='Flow';t.cell(2,1).text='130 m3/day';t.cell(2,2).text='Full note stays'
    doc.add_paragraph('Note: Every word under this table must stay.')
    doc.add_paragraph('One complete bullet.',style='List Bullet')
    doc.add_heading('SERVICES',level=1)
    doc.add_paragraph('Includes maintenance scope.')
    doc.add_heading('Price',level=1)
    t=doc.add_table(rows=2,cols=2);t.cell(0,0).text='Item';t.cell(0,1).text='Amount';t.cell(1,0).text='Plant';t.cell(1,1).text='123,000'
    doc.add_heading('Terms and Conditions',level=1)
    doc.add_paragraph('Warranty: 12 months.')
    doc.add_paragraph('For Copperleaf Engineering')
    doc.add_paragraph('Jane Example')
    doc.add_paragraph('+91 98765 43210')
    buffer=io.BytesIO();doc.save(buffer);return buffer.getvalue()


def test_word_order_full_text_format_and_merged_cells():
    parsed=read_docx_blocks(vendor_docx());blocks=parsed['blocks']
    texts=[b['text'] for b in blocks]
    table=next(b for b in blocks if b['kind']=='table')
    assert table['column_count']==3 and table['rows'][0]['cells'][0]['colspan']==3
    assert table['grid'][0][2]['merged']
    assert texts.index('Note: Every word under this table must stay.')==blocks.index(table)+1
    assert table['rows'][1]['cells'][2]['text']=='At inlet\nNo dilution'
    paragraph=next(b for b in blocks if b['text'].startswith('All original'))
    assert paragraph['runs'][0]['bold'] and paragraph['runs'][1]['underline']
    bullet=next(b for b in blocks if b['text']=='One complete bullet.')
    assert bullet['numbering'] is not None
    assert table['raw_ooxml']


def test_generic_sections_locks_and_manual_unlock():
    parsed=read_docx_blocks(vendor_docx());original_text=[b['text'] for b in parsed['blocks']]
    document={'blocks':classify_blocks(parsed['blocks'])}
    assert [b['text'] for b in document['blocks']]==original_text
    locked=[b for b in document['blocks'] if is_locked(b)]
    assert any(b['region']=='header' for b in locked)
    assert any('Another Customer' in b['text'] for b in locked)
    assert any('123,000' in b['text'] for b in locked)
    assert any('Jane Example' in b['text'] for b in locked)
    process=next(b for b in document['blocks'] if b['text']=='3. PROCESS BASIS')
    note=next(b for b in document['blocks'] if b['text'].startswith('Note:'))
    assert not is_locked(process) and note['id'] in process['section_ids']
    set_unlocked(document,locked[0]['id'],True)
    assert not is_locked(locked[0]) and locked[0]['text']==original_text[0]
    set_unlocked(document,locked[0]['id'],False)
    assert is_locked(locked[0])


def test_vertical_merge():
    doc=Document();t=doc.add_table(rows=3,cols=2);t.cell(0,0).merge(t.cell(2,0)).text='Three rows'
    t.cell(0,1).text='One';t.cell(1,1).text='Two';t.cell(2,1).text='Three'
    data=io.BytesIO();doc.save(data)
    table=next(b for b in read_docx_blocks(data.getvalue())['blocks'] if b['kind']=='table')
    assert table['rows'][0]['cells'][0]['rowspan']==3
    assert table['grid'][2][0]['origin_row']==0
    assert table['text'].count('Three rows')==1


def text_pdf():
    from reportlab.pdfgen import canvas
    buffer=io.BytesIO();c=canvas.Canvas(buffer,pagesize=(595,842))
    c.setFont('Helvetica-Bold',16);c.drawString(50,790,'Independent Process Specification')
    c.setFont('Helvetica',11);c.drawString(50,755,'Full process description with no summarising.')
    xs=[50,210,370,545];ys=[710,680,650]
    for y in ys:c.line(xs[0],y,xs[-1],y)
    for x in xs:c.line(x,ys[-1],x,ys[0])
    for y,texts in [(690,['Parameter','Inlet','Outlet']),(660,['COD','400 to 600','100'])]:
        for x,text in zip(xs,texts):c.drawString(x+7,y,text)
    c.drawString(50,625,'Note: Technical disposal qualification retained in full.')
    c.save();return buffer.getvalue()


def test_text_pdf_retains_table_and_note_without_ocr():
    from documents.pe_vendor_preview import pdf_page_images
    data=text_pdf();images=[p['bytes'] for p in pdf_page_images(data)]
    with patch('extraction.pe_pdf_blocks.read_ocr_blocks',side_effect=AssertionError('Text PDF must not use OCR')):
        result=read_pdf_blocks(data,images)
    assert result['method']=='direct_pdf'
    table=next(b for b in result['blocks'] if b['kind']=='table')
    assert table['column_count']==3 and table['rows'][1]['cells'][1]['text']=='400 to 600'
    assert any('disposal qualification retained in full' in b['text'] for b in result['blocks'])
    assert all(b.get('regions') for b in result['blocks'])


def test_scanned_pdf_uses_ocr_and_keeps_original_geometry():
    from documents.pe_vendor_preview import pdf_page_images
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
    from PIL import Image
    image=Image.new('RGB',(700,1000),'white');buffer=io.BytesIO();c=canvas.Canvas(buffer,pagesize=(350,500));c.drawImage(ImageReader(image),0,0,350,500);c.save();data=buffer.getvalue()
    images=[p['bytes'] for p in pdf_page_images(data)]
    block={'kind':'paragraph','text':'OCR original data','bbox':[10,20,100,40],'regions':[{'page':1,'bbox':[10,20,100,40]}],'region':'body','page_number':1,'ocr':True}
    with patch('extraction.pe_pdf_blocks.read_ocr_blocks',return_value=([block],['Verify OCR'])) as ocr:
        result=read_pdf_blocks(data,images)
    assert result['method']=='ocr_pdf' and ocr.call_count==1
    assert result['blocks'][0]['text']=='OCR original data'
    assert 'Verify OCR' in result['warnings']


def test_corrupt_upload_and_docx_does_not_call_ocr(tmp_path,monkeypatch):
    from extraction.pe_pipeline import run_extraction_pipeline
    from unittest.mock import patch
    # Rendering can fail gracefully while the complete Word source remains inspectable.
    with patch('extraction.pe_pipeline.save_vendor_file',side_effect=lambda name,data:_save(tmp_path/name,data)), \
         patch('extraction.pe_pipeline.render_vendor_pages',return_value={'pages':[],'pdf_bytes':None,'warnings':['Renderer unavailable']}), \
         patch('extraction.pe_pipeline.read_picture_blocks',side_effect=AssertionError('DOCX must not use OCR')):
        result=run_extraction_pipeline('other.docx',vendor_docx())
    assert result['success'] and result['pe_vendor_document']['blocks']
    assert 'Renderer unavailable' in result['pe_vendor_document']['warnings']
    assert not run_extraction_pipeline('bad.docx',b'not a word file')['success']


def _save(path,data):
    path.write_bytes(data);return str(path)
