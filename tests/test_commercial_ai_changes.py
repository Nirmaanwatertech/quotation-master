import copy
import json
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from services.commercial_ai_changes import validate_language_edits
from tests.test_revisions import setup_db


def edit(field='description_r1', original='Supplly of 100 KLD RO plant',
         corrected='Supply of 100 KLD RO plant'):
    return dict(field=field, original=original, corrected=corrected, reason='Correct spelling.')


@pytest.mark.parametrize('change', [
    edit(corrected='Supply of 110 KLD RO plant'),
    edit(corrected='Supply of 100 LPH RO plant'),
    edit(field='amount_r1'),
    edit(original='Different source text'),
    edit(corrected=''),
    edit(corrected='Supply of 100 KLD RO plant without installation'),
    edit(original='Delivery is 4 weeks', corrected='Delivery shall be 4 weeks'),
    edit(original='Installation exclussive', corrected='Installation inclusive'),
    edit(original='Model: AB-120\nSupplly of pump', corrected='Model: AB-130\nSupply of pump'),
    edit(original='Price ₹ 1,80,000', corrected='Price ₹ 180000'),
    edit(original='Supplly of one pump', corrected='Supply of two pumps'),
    edit(original='Delivery within 4 weks', corrected='Delivery within 4 days'),
    {}, None,
])
def test_rejects_unsafe_or_mismatched_changes(change):
    source = change.get('original') if isinstance(change, dict) else ''
    fields = {'description_r1': {'label': 'Description', 'text': source}}
    if isinstance(change, dict) and change.get('original') == 'Different source text':
        fields['description_r1']['text'] = 'Actual source text'
    assert validate_language_edits(fields, [change]) == []


def test_accepts_exact_wording_correction_and_rejects_duplicate_targets():
    fields = {'description_r1': {'label': 'Row 1', 'text': edit()['original']}}
    assert validate_language_edits(fields, [edit()])[0]['corrected'] == edit()['corrected']
    assert validate_language_edits(fields, [edit(), edit()]) == []
    assert validate_language_edits(fields, {'not': 'a list'}) == []


def test_analysis_requests_structured_edits_and_filters_unsafe_targets(monkeypatch):
    import ai.quotation_analysis as analysis
    captured = {}
    class Client:
        is_available = True
        model = 'openai/gpt-oss-20b'
        def chat_completion(self, messages, **kwargs):
            captured.update(kwargs)
            captured['messages'] = messages
            return True, json.dumps(dict(score=9, critical_warnings=[], technical_suggestions=[],
                commercial_suggestions=[], language_suggestions=['Supplly → Supply'],
                language_edits=[edit(), edit(field='manual_number')])), None
    monkeypatch.setattr(analysis, 'default_ai_client', Client())
    result = analysis.analyze_quotation_content({
        'quotation': SimpleNamespace(quotation_format='commercial', quotation_number='TEST', city='mumbai'),
        'snapshot': {}, 'editable_language_fields': {
            'description_r1': {'label': 'Row 1', 'text': edit()['original']}}})
    assert result['success'] and len(result['language_edits']) == 1
    schema = captured['response_format']['json_schema']['schema']
    assert 'language_edits' in schema['required']
    assert schema['properties']['language_edits']['items']['additionalProperties'] is False


@pytest.fixture
def editor(setup_db, monkeypatch):
    import ui.manual_commercial as ui
    import ai.quotation_analysis as analysis
    sq, user = setup_db
    payload = dict(format_version=3, date='2026-12-25', client='Example Client', address='Example address',
        site='', attention='', include_site=False, include_attention=False, plant='100 KLD RO plant',
        rows=[dict(id='r1', description=edit()['original'], amount='180000', custom={'c1': 'One sett'})],
        columns=[dict(id='c1', name='Quantitty')], include_amount=True,
        terms=[dict(title='Delivery', text='4 weeks from reciept of PO'),
               dict(title='Custom warrenty', text='We provides support')])
    q, rev = sq.create_new_quotation(user, quotation_format='commercial', city='mumbai',
                                   initial_snapshot={'manual_commercial': payload})
    monkeypatch.setattr(ui, 'live_pdf_preview', lambda *args: (None, 'Preview skipped in test'))
    monkeypatch.setattr(ui, 'preview', lambda *args, **kwargs: None)
    seen = {}
    def analyze(bundle):
        seen.update(copy.deepcopy(bundle['editable_language_fields']))
        edits = [edit(), edit('column_c1', 'Quantitty', 'Quantity'),
                 edit('r1c1', 'One sett', 'One set'),
                 edit('details_Delivery', '4 weeks from reciept of PO', '4 weeks from receipt of PO')]
        for field, value in bundle['editable_language_fields'].items():
            if field.startswith('term_name_'):
                edits.append(edit(field, value['text'], 'Custom warranty'))
        return dict(success=True, score=8, language_suggestions=['Correct spelling.'],
                    language_edits=edits, critical_warnings=[], technical_suggestions=[], commercial_suggestions=[])
    monkeypatch.setattr(analysis, 'analyze_quotation_content', analyze)
    app = AppTest.from_string(f'''
from services.quotations import get_quotation_bundle
from database.repositories.users import get_by_id
from ui.manual_commercial import render
actor = get_by_id({user.id})
render(actor, get_quotation_bundle({q.id}, actor=actor))
''', default_timeout=20).run()
    assert not app.exception
    return app, sq, user, q, seen


def test_review_select_apply_save_and_reopen(editor):
    app, sq, user, q, seen = editor
    app.button(key='manual_ai_check').click().run()
    assert not app.exception
    assert app.text_area(key='description_r1').value == edit()['original']
    assert 'manual_client' not in seen and 'amount_r1' not in seen
    # Leave a suggested header change unchecked; apply descriptions, cells and terms.
    app.checkbox(key='manual_ai_select_1').uncheck().run()
    app.session_state['manual_docx'] = b'stale document'
    app.button(key='manual_ai_apply').click().run()
    assert not app.exception
    assert app.text_area(key='description_r1').value == edit()['corrected']
    assert app.text_input(key='column_c1').value == 'Quantitty'
    assert app.text_input(key='r1c1').value == 'One set'
    assert app.text_area(key='details_Delivery').value == '4 weeks from receipt of PO'
    assert next(w for w in app.text_input if w.label == 'Term Name').value == 'Custom warranty'
    assert app.text_input(key='amount_r1').value == '180000'
    assert 'manual_docx' not in app.session_state
    assert sq.get_quotation_bundle(q.id, actor=user)['snapshot']['manual_commercial']['rows'][0]['description'] == edit()['original']
    next(button for button in app.button if button.label == 'Save Draft').click().run()
    assert not app.exception
    saved = sq.get_quotation_bundle(q.id, actor=user)['snapshot']['manual_commercial']
    assert saved['rows'][0]['description'] == edit()['corrected']
    assert saved['rows'][0]['amount'] == '180000'
    assert saved['terms'][0]['text'] == '4 weeks from receipt of PO'
    # Reinitialize the editor from the saved revision.
    app.session_state['manual_identity'] = None
    app.run()
    assert app.text_area(key='description_r1').value == edit()['corrected']


def test_apply_rejects_changes_made_in_same_event(editor):
    app, _, _, _, _ = editor
    app.button(key='manual_ai_check').click().run()
    app.text_input(key='amount_r1').set_value('190000')
    app.button(key='manual_ai_apply').click().run()
    assert not app.exception
    assert app.text_area(key='description_r1').value == edit()['original']
    assert app.text_input(key='amount_r1').value == '190000'
    assert any('changed' in warning.value for warning in app.warning)


def test_no_selection_and_stale_review_leave_draft_untouched(editor):
    app, _, _, _, _ = editor
    app.button(key='manual_ai_check').click().run()
    for checkbox in app.checkbox:
        if checkbox.key and checkbox.key.startswith('manual_ai_select_'):
            checkbox.uncheck()
    app.button(key='manual_ai_apply').click().run()
    assert not app.exception
    assert any('Select at least one' in warning.value for warning in app.warning)
    assert app.text_area(key='description_r1').value == edit()['original']
    app.text_area(key='description_r1').set_value('Manually updated wording').run()
    assert not any(button.key == 'manual_ai_apply' for button in app.button)


@pytest.mark.parametrize('result', [
    {'success': False, 'message': 'AI unavailable'},
    dict(success=True, score=10, language_suggestions=[], critical_warnings=[],
         technical_suggestions=[], commercial_suggestions=[], language_edits=[]),
    dict(success=True, score=8, language_suggestions=['Review wording'], critical_warnings=[],
         technical_suggestions=[], commercial_suggestions=[], language_edits=[edit(field='manual_client')]),
])
def test_unavailable_or_no_applicable_edits_shows_no_apply_button(editor, monkeypatch, result):
    import ai.quotation_analysis as analysis
    app, _, _, _, _ = editor
    monkeypatch.setattr(analysis, 'analyze_quotation_content', lambda bundle: result)
    app.button(key='manual_ai_check').click().run()
    assert not app.exception
    assert not any(button.key == 'manual_ai_apply' for button in app.button)
    assert app.text_area(key='description_r1').value == edit()['original']


def test_ai_receives_and_reports_on_the_whole_quotation(monkeypatch):
    import ai.quotation_analysis as analysis
    captured = {}
    parts = {key: dict(ok=True, note='') for key in analysis.COMMERCIAL_SECTIONS}
    parts['client_details'] = dict(ok=False, note='Address has no PIN code.')
    del parts['signatory']
    class Client:
        is_available = True
        model = 'openai/gpt-oss-20b'
        def chat_completion(self, messages, **kwargs):
            captured.update(kwargs, content=messages[1]['content'])
            return True, json.dumps(dict(score=9, critical_warnings=[], technical_suggestions=[],
                commercial_suggestions=[], language_suggestions=[], language_edits=[], sections=parts)), None
    monkeypatch.setattr(analysis, 'default_ai_client', Client())
    manual = dict(date='2026-12-28', client='Example Client', address='Example Road', plant='Diffuser',
        attention='Example Person', include_attention=True, include_site=False, include_amount=False,
        columns=[dict(id='p', name='Price per piece')], rows=[dict(description='Disc', custom={'p': '2600'})],
        terms=[dict(title='Taxes', text='18% GST Extra')], signatory_name='Signer', signatory_email='s@example.test')
    result = analysis.analyze_quotation_content({
        'quotation': SimpleNamespace(quotation_format='commercial', quotation_number='NWTS/26_27/246', city='mumbai'),
        'snapshot': {'manual_commercial': manual}})
    for text in ['NWTS/26_27/246', '2026-12-28', 'Example Client', 'Example Road', 'Example Person',
                 'Quotation for Diffuser', 'Rupees Two Thousand Six Hundred Only', '18% GST Extra', 'Signer', 's@example.test']:
        assert text in captured['content']
    assert set(captured['response_format']['json_schema']['schema']['properties']['sections']['required']) == set(analysis.COMMERCIAL_SECTIONS)
    assert result['sections']['client_details'] == dict(ok=False, note='Address has no PIN code.')
    assert 'signatory' not in result['sections']


def test_editor_shows_every_part_and_names_any_part_missed(editor, monkeypatch):
    import ai.quotation_analysis as analysis
    app, _, _, _, _ = editor
    parts = {key: dict(ok=True, note='') for key in analysis.COMMERCIAL_SECTIONS}
    parts['client_details'] = dict(ok=False, note='Address has no PIN code.')
    del parts['signatory']
    monkeypatch.setattr(analysis, 'analyze_quotation_content', lambda bundle: dict(
        success=True, score=8, language_suggestions=[], critical_warnings=[], technical_suggestions=[],
        commercial_suggestions=[], language_edits=[], sections=parts))
    app.button(key='manual_ai_check').click().run()
    assert not app.exception
    shown = ' '.join(item.value for item in app.markdown)
    assert 'Price table: No problems found.' in shown and 'Address has no PIN code.' in shown
    assert 'Signatory name is blank.' in shown or 'Figures and details' in shown
    assert any('Signatory details' in warning.value for warning in app.warning)
