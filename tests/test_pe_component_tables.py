import copy
import io
from unittest.mock import patch

import pytest
from docx import Document
from PIL import Image, ImageDraw

from extraction.pe_component_tables import prepare_component_tables
from extraction.pe_docx_blocks import read_docx_blocks
from extraction.pe_pdf_blocks import read_ocr_blocks, _ruled_tables
from services.pe_vendor_blocks import classify_blocks, is_locked
from services.pe_vendor_selection import add_blocks
from documents.pe_selected_blocks import render_selected


def table_blocks(title, headers, items, footer):
    doc = Document()
    table = doc.add_table(rows=2 + len(items) + 1, cols=len(headers))
    table.cell(0, 0).merge(table.cell(0, len(headers)-1)).text = title
    for row, values in zip(list(table.rows)[1:], [headers, *items, footer]):
        for cell, value in zip(row.cells, values):
            cell.text = str(value)
    data = io.BytesIO()
    doc.save(data)
    return read_docx_blocks(data.getvalue())['blocks']


@pytest.mark.parametrize('title,headers,items,footer', [
    ('RO 1000LPH FRP', ['SR NO', 'ITEM DISCRIPTION', 'BRAND', 'QTY'],
     [['12', 'PRESSURE TUBE 4080', 'AWS', '2'], ['13', '4040', 'Salt agua', '0']],
     ['', 'TOTAL AMOUNT', '90000 PLUS GST', '']),
    ('RO PLANT 1000 LPH', ['SR NO', 'PRODUCT', 'DISCRIPTION', 'MAKE', 'QTY'],
     [['11', 'ROTAMETER', 'FM 25 (160-1600) LPH', 'AMD', '1'],
      ['12', '', 'FM 25 (250-2500) LPH', 'AMD', '1']],
     ['* GST EXTRA *', '', '', 'TOTAL', '1,44,000/-']),
    ('8M3 RO UPVC + SS PIPING', ['SR NO', 'ITEM DISCRIPTION', 'MODEL', 'BRAND', 'QTY'],
     [['19', 'DOSING PUMP', '6LPH', 'SALT AGUA / INFINITY', '1'],
      ['19', 'DOSING PUMP', '6LPH', 'SALT AGUA / INFINITY', '1'],
      ['', 'HARDNESS CHEMICAL', 'K170', '25LTR', '25']],
     ['', '', 'TOTAL', '790000 + GST', '']),
    ('10000LPD WATER SYSTEM', ['SR NO', 'COMPONENTS', 'BRAND', 'NOS'],
     [['1', 'VESSEL 1665', 'AWS', '1'], ['2', 'RESIN', 'AION ION EXCAHNGE', '200']],
     ['', '', 'AMOUNT', '50000 PLUS GST']),
])
def test_component_formats_preserve_every_technical_cell(title, headers, items, footer):
    source = table_blocks(title, headers, items, footer)
    original = copy.deepcopy(source[0])
    prepared = prepare_component_tables(source)
    document = {'blocks': classify_blocks(prepared)}
    assert len(document['blocks']) == 2
    full, technical = document['blocks']
    assert full['rows'] == original['rows'] and full['text'] == original['text']
    assert is_locked(full) and not is_locked(technical)
    assert technical['source_block_id'] == full['id']
    assert technical['rows'][0]['cells'][0]['colspan'] == len(headers)
    assert [[c['text'] for c in r['cells']] for r in technical['rows'][2:]] == items
    assert 'GST' not in technical['text']
    assert add_blocks(document, [b['id'] for b in document['blocks']]) == 1
    output = Document()
    render_selected(output, document)
    assert len(output.tables) == 1
    assert len(output.tables[0].rows) == len(items) + 2
    assert 'GST' not in '\n'.join(c.text for r in output.tables[0].rows for c in r.cells)


def test_itemised_quote_removes_price_columns_and_tax_footer():
    source = table_blocks('Standalone Products', ['Product', 'Qty', 'Price', 'Total'],
                          [['DOSING TANK 100 LTR - SEGAM', '4', '1,300.00', '5,200.00']],
                          ['Grand Total', '', '', '6,136.00'])
    blocks = classify_blocks(prepare_component_tables(source))
    full, technical = blocks
    assert is_locked(full) and not is_locked(technical)
    assert technical['column_count'] == 2
    assert technical['rows'][2]['cells'][0]['text'] == 'DOSING TANK 100 LTR - SEGAM'
    assert technical['rows'][2]['cells'][1]['text'] == '4'
    assert all(value not in technical['text'] for value in ['1,300', '5,200', '6,136'])


def test_pure_technical_table_does_not_get_a_duplicate():
    source = table_blocks('RO', ['COMPONENTS', 'NOS'], [['PUMP', '1']], ['', ''])
    before = copy.deepcopy(source)
    assert prepare_component_tables(source) == before


def test_total_dissolved_solids_is_a_technical_item():
    source = table_blocks('RO', ['COMPONENTS', 'NOS'],
                          [['Total dissolved solids meter', '1']], ['', ''])
    blocks = classify_blocks(prepare_component_tables(source))
    assert len(blocks) == 1 and not is_locked(blocks[0])


def test_upload_pipeline_offers_technical_copy_and_retains_original(tmp_path):
    from extraction.pe_pipeline import run_extraction_pipeline
    doc = Document()
    table = doc.add_table(rows=3, cols=3)
    for row, values in zip(table.rows, [
        ['Product', 'Qty', 'Price'], ['DOSING TANK', '4', '1300'], ['Total', '', '5200']
    ]):
        for cell, text in zip(row.cells, values):
            cell.text = text
    data = io.BytesIO()
    doc.save(data)

    def save(name, content):
        path = tmp_path / name
        path.write_bytes(content)
        return str(path)

    with patch('extraction.pe_pipeline.save_vendor_file', side_effect=save), \
         patch('extraction.pe_pipeline.render_vendor_pages', return_value={
             'pages': [], 'pdf_bytes': None, 'warnings': []
         }):
        result = run_extraction_pipeline('components.docx', data.getvalue())
    assert result['success']
    document = result['pe_vendor_document']
    assert len(document['blocks']) == 2
    assert is_locked(document['blocks'][0])
    assert not is_locked(document['blocks'][1])
    assert any('technical copy' in message for message in document['warnings'])
    from pathlib import Path
    assert Path(document['source_path']).read_bytes() == data.getvalue()


def test_standalone_price_and_gst_footers_locked():
    blocks = [{'id': str(i), 'order': i, 'kind': 'paragraph', 'text': text, 'region': 'body'}
              for i, text in enumerate(['TOTAL AMOUNT 90000 PLUS GST', '* GST EXTRA *',
                                        '790000 + GST', 'Note: Extra piping is client scope'])]
    # OCR often retains decorative asterisks around a GST notice.
    blocks = classify_blocks(blocks)
    assert all(is_locked(b) for b in blocks[:3])
    assert not is_locked(blocks[3])


def merged_grid_image():
    image = Image.new('RGB', (1000, 300), 'white')
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 10, 990, 80), fill='yellow')
    draw.rectangle((10, 80, 990, 290), fill=(190, 228, 242))
    for y in [10, 80, 120, 160, 200, 290]:
        draw.line((10, y, 990, y), fill='black', width=1)
    for x in [10, 990]:
        draw.line((x, 10, x, 290), fill='black', width=1)
    for x in [100, 500, 800]:
        draw.line((x, 80, x, 200), fill='black', width=1)
    return image


def test_ocr_grid_keeps_merged_title_and_footer_with_short_internal_dividers():
    image = merged_grid_image()
    grids = _ruled_tables(image)
    assert len(grids) == 1
    assert len(grids[0]['x']) == 5
    assert grids[0]['boundaries'][0] == [0, 4]
    assert grids[0]['boundaries'][-1] == [0, 4]
    data = io.BytesIO()
    image.save(data, format='PNG')
    words = {'text': ['RO PLANT', '13', '4040', 'Salt agua', '0', 'TOTAL 90000 PLUS GST'],
             'left': [300, 30, 120, 520, 830, 200], 'top': [30, 170, 170, 170, 170, 220],
             'width': [200, 20, 80, 110, 20, 500], 'height': [20]*6,
             'conf': [95]*6, 'block_num': [1, 2, 3, 4, 5, 6],
             'par_num': [1]*6, 'line_num': [1]*6}
    with patch('shutil.which', return_value='/usr/bin/tesseract'), \
         patch('pytesseract.image_to_data', return_value=words):
        blocks, warnings = read_ocr_blocks(data.getvalue())
    table = blocks[0]
    assert table['rows'][0]['cells'][0]['colspan'] == 4
    assert [c['text'] for c in table['rows'][3]['cells']] == ['13', '4040', 'Salt agua', '0']
    assert table['rows'][-1]['cells'][0]['colspan'] == 4
    assert table['requires_verification'] and warnings


def test_ocr_retries_visible_quantity_omitted_by_sparse_page_pass():
    image = merged_grid_image()
    draw = ImageDraw.Draw(image)
    # Simulate a printed zero omitted by the full-page OCR pass.
    draw.ellipse((835, 170, 847, 190), outline='black', width=2)
    data = io.BytesIO()
    image.save(data, format='PNG')
    with patch('shutil.which', return_value='/usr/bin/tesseract'), \
         patch('pytesseract.image_to_data', return_value={'text': []}), \
         patch('pytesseract.image_to_string', return_value='0\n') as retry:
        blocks, _ = read_ocr_blocks(data.getvalue())
    retry.assert_called_once()
    assert blocks[0]['rows'][3]['cells'][3]['text'] == '0'
