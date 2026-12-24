"""Vendor equipment lists read cleanly: column headings reach the AI, shorthand is written out,
and the vendor's letterhead (address lines, partner logos) never reaches the client."""
import io
import json

from services import pe_report_proofreading as proofreading
from services.pe_report_proofreading import column_headings, expand_shorthand


def cell(column, text, colspan=1):
    return {'column': column, 'colspan': colspan, 'text': text, 'vmerge': None, 'tables': []}


TABLE = {'kind': 'table', 'column_count': 4, 'rows': [
    {'cells': [cell(0, 'RO 1000LPH FRP', 4)]},
    {'cells': [cell(0, 'SR NO'), cell(1, 'ITEM DISCRIPTION'), cell(2, 'BRAND'), cell(3, 'QTY')]},
    {'cells': [cell(0, '1'), cell(1, 'HPP'), cell(2, 'Salt agua'), cell(3, '1')]},
    {'cells': [cell(0, '2'), cell(1, '25NB TMF'), cell(2, 'DANFFOS'), cell(3, '2')]},
]}


def test_header_row_found_below_a_title_bar():
    headings, row = column_headings(TABLE)
    assert row == 1
    assert headings == {0: 'SR NO', 1: 'ITEM DISCRIPTION', 2: 'BRAND', 3: 'QTY'}


def test_table_cells_carry_their_column_heading():
    entries = proofreading.fields({'pe_vendor_document': {'picked_blocks': [TABLE]}})
    by_text = {entry['text']: entry.get('column') for entry in entries}
    assert by_text['Salt agua'] == 'BRAND' and by_text['HPP'] == 'ITEM DISCRIPTION'
    # The title bar and the header row itself are not under a heading
    assert by_text['RO 1000LPH FRP'] is None and by_text['ITEM DISCRIPTION'] is None


def test_ai_sees_the_column_and_shorthand_is_proposed_in_full(monkeypatch):
    seen = []

    def complete(messages):
        batch = json.loads(messages[1]['content'])
        seen.extend(batch)
        return True, json.dumps({'reviewed': [p['id'] for p in batch], 'changes': [], 'clarifications': []}), None

    monkeypatch.setattr(proofreading, 'complete', complete)
    monkeypatch.setattr(proofreading.default_ai_client, 'api_key', 'test')
    result = proofreading.review({'pe_vendor_document': {'picked_blocks': [TABLE]}})
    brand = next(item for item in seen if item['text'] == 'Salt agua')
    assert brand['column'] == 'BRAND'
    changes = {change['text']: change['corrected'] for change in result['changes']}
    assert changes['HPP'] == 'HIGH PRESSURE PUMP'
    assert changes['25NB TMF'] == '25NB TOP MOUNT FILTER VALVE'
    assert 'Salt agua' not in changes  # a brand is never expanded or "corrected" locally


def test_shorthand_only_in_item_columns_and_in_the_cells_case():
    assert expand_shorthand('LPS', 'ITEM DISCRIPTION') == 'LOW PRESSURE SWITCH'
    assert expand_shorthand('Dosing SV', 'Product') == 'Dosing Solenoid Valve'
    assert expand_shorthand('RAW WATER', 'ITEM') == 'RAW WATER PUMP'
    assert expand_shorthand('Raw water', 'Item') == 'Raw water pump'
    assert expand_shorthand('Raw water tank', 'Item') == 'Raw water tank'
    assert expand_shorthand('UPVC AFTER HPP SS 304', 'MODEL') == 'UPVC AFTER HPP SS 304'
    assert expand_shorthand('HPP', 'BRAND') == 'HPP'
    assert expand_shorthand('HPP', None) == 'HPP'
    assert expand_shorthand('HPPS / SVX', 'ITEM') == 'HPPS / SVX'


def letterhead_pdf():
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
    from PIL import Image
    logo = io.BytesIO()
    Image.new('RGB', (200, 40), 'blue').save(logo, format='PNG')
    output = io.BytesIO()
    page = canvas.Canvas(output, pagesize=(600, 800))
    for number in (1, 2):
        page.drawString(40, 770, 'Phone 97277 97848')
        # The address sits below the top tenth of the page, as vendor letterheads often do
        page.drawString(40, 700, 'Plot No. 181, Kathwada GIDC, Ahmedabad')
        page.drawString(40, 400, f'Technical details page {number} with enough text to be read directly')
        page.drawString(40, 120, 'Work With All Component of Water Treatment')
        page.drawImage(ImageReader(Image.open(io.BytesIO(logo.getvalue()))), 40, 30, 200, 40)
        page.showPage()
    page.save()
    return output.getvalue()


def test_repeated_address_line_and_logos_are_letterhead():
    from extraction.pe_pdf_blocks import read_pdf_blocks
    from documents.pe_vendor_preview import pdf_page_images
    data = letterhead_pdf()
    blocks = read_pdf_blocks(data, [p['bytes'] for p in pdf_page_images(data)])['blocks']
    region = {(b['page_number'], b.get('text') or b['kind']): b['region'] for b in blocks}
    for page in (1, 2):
        assert region[(page, 'Plot No. 181, Kathwada GIDC, Ahmedabad')] == 'header'
        assert region[(page, 'Work With All Component of Water Treatment')] == 'footer'
        assert region[(page, f'Technical details page {page} with enough text to be read directly')] == 'body'
    images = [b for b in blocks if b['kind'] == 'image']
    assert images and all(b['region'] == 'footer' for b in images)
