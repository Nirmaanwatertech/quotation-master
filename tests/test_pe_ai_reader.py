"""Vendor quotations sent as pictures (Excel screenshots, scans) are read by a vision AI."""
import io
import json

import pytest
from PIL import Image

import extraction.pe_ai_reader as reader


def picture(width=900, height=600):
    output = io.BytesIO()
    Image.new('RGB', (width, height), 'white').save(output, format='PNG')
    return output.getvalue()


# How the AI reads the vendor's "RO 100LPH FRP" sheet: a title bar, the item rows and a price line
READING = {'blocks': [
    {'type': 'text', 'text': 'KARAN', 'bold': True},
    {'type': 'table', 'rows': [
        [{'text': 'RO 100LPH FRP', 'span': 4}],
        [{'text': 'SR NO'}, {'text': 'ITEM DISCRIPTION'}, {'text': 'BRAND'}, {'text': 'QTY'}],
        [{'text': '1'}, {'text': 'RAW WATER'}, {'text': 'ALGO 0.5HP'}, {'text': '1'}],
        [{'text': '2'}, {'text': 'HPP'}, {'text': 'JARO 100'}],
        [{'text': ''}, {'text': ''}, {'text': ''}, {'text': ''}],
        [{'text': ''}, {'text': ''}, {'text': '29000 PLUS GST', 'span': 2}],
    ], 'unclear': [{'row': 4, 'column': 4, 'reading': ''}]},
]}


class FakeVision:
    is_available = True

    def __init__(self, *replies):
        # Each reply is a JSON-able reading, a raw string, or (False, error) for a failed request
        self.replies = list(replies)
        self.calls = []

    def chat_completion(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, tuple):
            return reply[0], reply[1], None
        return True, reply if isinstance(reply, str) else json.dumps(reply), None


@pytest.fixture
def vision(monkeypatch):
    monkeypatch.setattr(reader, 'RETRY_WAIT', 0)

    def use(*clients):
        clients = [c if isinstance(c, FakeVision) else FakeVision(c) for c in clients]
        monkeypatch.setattr(reader, '_readers', lambda: [(f'ai{i}', c) for i, c in enumerate(clients, 1)])
        return clients[0]
    return use


def test_picture_is_copied_exactly_into_table_blocks(vision):
    client = vision(READING)
    blocks, warnings = reader.read_page_with_ai(picture())
    title, table = blocks
    assert title['kind'] == 'paragraph' and title['runs'][0]['bold'] and title['ai_read']
    assert table['kind'] == 'table' and table['column_count'] == 4 and table['requires_verification']
    texts = [[cell['text'] for cell in row['cells']] for row in table['rows']]
    # Wording kept as printed; the blank row left out; the short row padded to four columns
    assert texts[1] == ['SR NO', 'ITEM DISCRIPTION', 'BRAND', 'QTY']
    assert texts[3] == ['2', 'HPP', 'JARO 100', '']
    assert len(table['rows']) == 5
    assert table['rows'][0]['cells'][0]['colspan'] == 4
    assert [c['column'] for c in table['rows'][4]['cells']] == [0, 1, 2]
    assert all(len(row) == 4 for row in table['grid'])
    assert any('read by AI' in w for w in warnings)
    assert any('row 4, column 4' in w for w in warnings)
    image = client.calls[0][0][1]['content'][1]['image_url']
    assert image['url'].startswith('data:image/png;base64,') and image['detail'] == 'high'
    assert client.calls[0][1]['temperature'] == 0


def test_small_screenshot_is_enlarged_and_large_scan_reduced():
    import base64
    for size in [(900, 600), (5000, 3000)]:
        url, read = reader._image_url(picture(*size))
        assert max(read) == reader.MAX_SIDE
        with Image.open(io.BytesIO(base64.b64decode(url.split(',', 1)[1]))) as sent:
            assert max(sent.size) == reader.MAX_SIDE


@pytest.mark.parametrize('reply', ['not json', '{"blocks": "none"}', '{"blocks": []}'])
def test_unusable_reply_falls_back(vision, reply):
    vision(reply)
    blocks, reason = reader.read_page_with_ai(picture())
    assert blocks is None and reason


def test_next_ai_is_tried_when_one_fails(vision):
    out_of_credit = FakeVision((False, 'AI suggestions are currently unavailable (Status 401).'))
    unreadable = FakeVision('not json')
    working = FakeVision(READING)
    vision(out_of_credit, unreadable, working)
    blocks, warnings = reader.read_page_with_ai(picture())
    assert blocks and any(b['kind'] == 'table' for b in blocks)
    assert len(out_of_credit.calls) == 1 and len(unreadable.calls) == 1 and len(working.calls) == 1


def test_busy_ai_is_asked_again_once(vision):
    busy = FakeVision((False, 'AI suggestions are currently unavailable (Status 429).'), READING)
    vision(busy)
    blocks, _ = reader.read_page_with_ai(picture())
    assert blocks and len(busy.calls) == 2


def test_every_reason_is_reported_when_all_fail(vision):
    vision(FakeVision((False, 'Status 401')), FakeVision((False, 'Status 500')))
    blocks, reason = reader.read_page_with_ai(picture())
    assert blocks is None and 'ai1: Status 401' in reason and 'ai2: Status 500' in reason


def test_text_recognition_fallback_says_values_may_be_missing(monkeypatch):
    from extraction import pe_pdf_blocks
    ocr = ([{'kind': 'paragraph', 'text': 'OCR'}], ['Verify OCR'])
    monkeypatch.setattr(pe_pdf_blocks, 'read_ocr_blocks', lambda *a, **k: ocr)
    blocks, warnings = pe_pdf_blocks.read_picture_blocks(picture(), page_number=2)
    assert blocks == ocr[0] and warnings[1:] == ['Verify OCR']
    assert 'Page 2' in warnings[0] and 'no AI that reads pictures is set up' in warnings[0]
    assert 'misses quantities and whole rows' in warnings[0]


def test_every_ai_key_is_used_whatever_the_provider_setting(monkeypatch):
    monkeypatch.undo()  # the test-wide switch; this test checks the real list
    import config.settings as settings
    from ai import client as client_module
    keys = {'openai': 'k1', 'groq': 'k2', 'gemini': ''}
    def build(provider=None, model=None, api_key=None):
        made = client_module.AIClient.__new__(client_module.AIClient)
        made.provider, made.model, made.api_key = provider, model, keys[provider]
        return made
    monkeypatch.setattr(reader, 'AIClient', build)
    readers = reader._readers()
    assert [name for name, _ in readers] == ['openai', 'groq']
    assert dict(readers)['groq'].model == settings.GROQ_VISION_MODEL


def test_uploaded_screenshot_hides_vendor_price_and_offers_a_clean_copy(vision, tmp_path, monkeypatch):
    from extraction import pe_pipeline
    vision(READING)
    monkeypatch.setenv('STORAGE_ROOT', str(tmp_path))
    monkeypatch.setattr(pe_pipeline, 'save_vendor_file', lambda name, data: str(tmp_path / name))
    monkeypatch.setattr(pe_pipeline, 'render_vendor_pages', lambda path, folder: {
        'pages': [{'page': 1, 'bytes': picture(), 'width': 900, 'height': 600}], 'pdf_bytes': None, 'warnings': []})
    saved = {}
    monkeypatch.setattr(pe_pipeline.default_storage, 'save', lambda key, data: saved.setdefault(key, key))
    result = pe_pipeline.run_extraction_pipeline('vendor.png', picture())
    assert result['success'] and result['extraction_method'] == 'ai_image'
    blocks = result['pe_vendor_document']['blocks']
    source = next(b for b in blocks if b['kind'] == 'table' and not b.get('technical_projection'))
    copy = next(b for b in blocks if b.get('technical_projection'))
    assert source['detected_locked'] and 'Vendor price table' in source['lock_reasons']
    assert not copy['detected_locked']
    assert not any('29000' in cell['text'] for row in copy['rows'] for cell in row['cells'])


def test_span_written_as_loose_cells_and_stray_empty_column_are_repaired(vision):
    vision({'blocks': [{'type': 'table', 'rows': [
        ['SR NO', 'ITEM', 'MODEL', 'QTY'],
        ['1', 'RAW WATER', '3.5KG @12M3', '1', ''],
        ['2', 'HPP', '12M3 @12KG', '1'],
        ['', 'TOTAL 790000 + GST', 'span', 3],
    ]}]})
    blocks, _ = reader.read_page_with_ai(picture())
    table = blocks[0]
    assert table['column_count'] == 4
    texts = [[cell['text'] for cell in row['cells']] for row in table['rows']]
    assert texts[1] == ['1', 'RAW WATER', '3.5KG @12M3', '1']
    assert texts[3] == ['', 'TOTAL 790000 + GST']
    assert table['rows'][3]['cells'][1]['colspan'] == 3
