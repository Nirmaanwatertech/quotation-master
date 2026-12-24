import json
from types import SimpleNamespace
from copy import deepcopy
from pathlib import Path

from ai import quotation_analysis
from ui.editors.miscellaneous import _pdf_page_images


def test_overall_review_receives_full_miscellaneous_content(monkeypatch):
    seen = {}
    class Client:
        is_available = True
        def chat_completion(self, messages, **kwargs):
            seen['messages'] = messages
            return True, json.dumps({'language_suggestions': [], 'score': 8, 'critical_warnings': [], 'technical_suggestions': ['Clarify scope'], 'commercial_suggestions': []}), None
    monkeypatch.setattr(quotation_analysis, 'default_ai_client', Client())
    manual = {'number': 'NWTS/26_27/005', 'introduction': 'Intro', 'rows': [{'description': 'Pump', 'amount': '180000'}], 'blocks': [{'type': 'Table', 'headers': ['Description'], 'cells': [['Dosing Pump']]}, {'type': 'Image', 'path': '/private/image.png', 'caption': 'Pump photo'}], 'agreements': [{'title': 'General', 'text': 'Edited clause'}], 'agreement_enabled': True}
    bundle = {'quotation': SimpleNamespace(quotation_number=manual['number'], quotation_format='miscellaneous', city='mumbai'), 'snapshot': {'manual_miscellaneous': manual}}
    original = deepcopy(manual)
    result = quotation_analysis.analyze_quotation_content(bundle)
    assert result['success']
    content = seen['messages'][1]['content']
    assert 'Dosing Pump' in content and '180000' in content and 'Edited clause' in content and 'Intro' in content
    assert '/private/image.png' not in content
    assert manual == original


def test_preview_renders_pdf_to_png_pages():
    from io import BytesIO
    from reportlab.pdfgen.canvas import Canvas
    output = BytesIO()
    canvas = Canvas(output)
    canvas.drawString(50, 700, 'Quotation preview')
    canvas.showPage()
    canvas.drawString(50, 700, 'Agreement Terms')
    canvas.save()
    images = _pdf_page_images(output.getvalue())
    assert len(images) == 2
    assert all(image.startswith(b'\x89PNG') for image in images)


def test_no_data_pdf_iframe_in_miscellaneous_preview():
    source = (Path(__file__).resolve().parents[1] / 'ui/editors/miscellaneous.py').read_text()
    assert 'data:application/pdf' not in source


def test_miscellaneous_audit_uses_strict_schema_and_sufficient_budget(monkeypatch):
    seen = {}
    class Client:
        is_available = True
        model = 'openai/gpt-oss-20b'
        def chat_completion(self, messages, **kwargs):
            seen.update(kwargs)
            return True, json.dumps({'language_suggestions': [], 'score': 8, 'critical_warnings': [], 'technical_suggestions': [], 'commercial_suggestions': []}), None
    monkeypatch.setattr(quotation_analysis, 'default_ai_client', Client())
    quotation = SimpleNamespace(quotation_number='test', quotation_format='miscellaneous', city='mumbai')
    assert quotation_analysis.analyze_quotation_content({'quotation': quotation, 'snapshot': {}})['success']
    assert seen['max_tokens'] == 6000
    assert seen['reasoning_effort'] == 'low'
    fmt = seen['response_format']
    assert fmt['type'] == 'json_schema' and fmt['json_schema']['strict']
    assert set(fmt['json_schema']['schema']['required']) == {'score', 'critical_warnings', 'technical_suggestions', 'commercial_suggestions', 'language_suggestions'}
    # Commercial quotations get the same full proofread
    quotation.quotation_format = 'commercial'
    seen.clear()
    quotation_analysis.analyze_quotation_content({'quotation': quotation, 'snapshot': {}})
    assert seen['max_tokens'] == 6000 and seen['response_format']['type'] == 'json_schema'
    quotation.quotation_format = 'plant_equipment_other'
    seen.clear()
    quotation_analysis.analyze_quotation_content({'quotation': quotation, 'snapshot': {}})
    assert seen['response_format'] == {'type': 'json_object'}
    assert 'reasoning_effort' not in seen and 'max_tokens' not in seen


def test_commercial_check_reads_the_table_as_the_client_sees_it(monkeypatch):
    seen = {}
    class Client:
        is_available = True
        def chat_completion(self, messages, **kwargs):
            seen['messages'] = messages
            return True, json.dumps({'language_suggestions': ['Row 1: Supplly → Supply'], 'score': 8,
                                     'critical_warnings': [], 'technical_suggestions': [], 'commercial_suggestions': []}), None
    monkeypatch.setattr(quotation_analysis, 'default_ai_client', Client())
    manual = {'number': 'NWTS/26_27/005', 'date': '2026-10-06', 'client': 'Demo Client', 'plant': 'Softener',
              'rows': [{'id': 'r1', 'description': 'Supplly of softener', 'amount': '99999', 'custom': {'c1': 'One Set'}}],
              'columns': [{'id': 'c1', 'name': 'Quantity'}], 'column_order': ['sr', 'description', 'amount', 'c1'],
              'include_amount': False, 'terms': [{'title': 'Delivery', 'text': 'Within 4 weeks'}]}
    original = deepcopy(manual)
    q = SimpleNamespace(quotation_number=manual['number'], quotation_format='commercial', city='mumbai')
    result = quotation_analysis.analyze_quotation_content({'quotation': q, 'snapshot': {'manual_commercial': manual}})
    assert result['success'] and result['language_suggestions'] == ['Row 1: Supplly → Supply']
    content = seen['messages'][1]['content']
    data = json.loads(content.split('Quotation Data:\n', 1)[1])['commercial_quotation']
    assert data['price_table_columns'] == ['Sr. No.', 'Description', 'Quantity']
    assert data['price_table_rows'] == [{'Sr. No.': '1', 'Description': 'Supplly of softener', 'Quantity': 'One Set'}]
    assert '99999' not in content and 'Within 4 weeks' in content and 'Demo Client' in content
    assert 'deliberately have no Amount column' in seen['messages'][0]['content']
    assert manual == original


def test_invalid_key_error_explains_active_config_without_leaking_credentials(monkeypatch):
    from ai.client import AIClient
    import ai.client as client_module
    response = SimpleNamespace(status_code=401, text='private-provider-detail')
    monkeypatch.setattr(client_module.requests, 'post', lambda *args, **kwargs: response)
    success, message, reason = AIClient(api_key='test-secret').chat_completion([{'role': 'user', 'content': 'test'}])
    assert not success
    assert '.streamlit/secrets.toml' in message and 'environment override' in message
    assert 'test-secret' not in message and reason == 'invalid_api_key'


def test_schema_generation_400_retries_without_provider_schema(monkeypatch):
    class Client:
        is_available = True
        model = 'openai/gpt-oss-20b'
        calls = []
        def chat_completion(self, messages, **kwargs):
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                return False, 'Status 400', json.dumps({'error': {'code': 'json_validate_failed'}})
            return True, json.dumps({'score': 8, 'critical_warnings': [], 'technical_suggestions': [], 'commercial_suggestions': [], 'language_suggestions': ['Introduction: submitt → submit']}), None
    client = Client()
    monkeypatch.setattr(quotation_analysis, 'default_ai_client', client)
    q = SimpleNamespace(quotation_number='test', quotation_format='miscellaneous', city='mumbai')
    result = quotation_analysis.analyze_quotation_content({'quotation': q, 'snapshot': {}})
    assert result['success'] and result['language_suggestions']
    assert len(client.calls) == 2
    assert client.calls[0]['response_format']['type'] == 'json_schema'
    assert 'response_format' not in client.calls[1]


def test_retry_does_not_accept_incomplete_review(monkeypatch):
    class Client:
        is_available = True
        model = 'openai/gpt-oss-20b'
        count = 0
        def chat_completion(self, *args, **kwargs):
            self.count += 1
            if self.count == 1:
                return False, '400', json.dumps({'error': {'code': 'json_validate_failed'}})
            return True, '{"score":8}', None
    monkeypatch.setattr(quotation_analysis, 'default_ai_client', Client())
    q = SimpleNamespace(quotation_number='test', quotation_format='miscellaneous', city='mumbai')
    assert not quotation_analysis.analyze_quotation_content({'quotation': q, 'snapshot': {}})['success']
