import copy,io
from pathlib import Path
from docx import Document
from tests.test_revisions import setup_db
from tests.test_pe_cover import sample


def test_selected_heading_preserves_blue_and_underline_with_editor_settings():
    from docx import Document
    from documents.pe_selected_blocks import _paragraph
    from documents.pe_formatting import BLUE
    for level in (2, 3):
        p = _paragraph(Document(), {
            'kind': 'heading', 'level': level, 'text': 'Design details',
            'editor_format': {'bold': False, 'underline': False},
        })
        assert all(r.font.color.rgb == BLUE and r.bold and r.underline for r in p.runs)
from tests.test_pe_vendor_selection import source
from services.pe_vendor_selection import add_blocks
from services.pe_selected_validation import selection_fingerprint,validate_selected,output_fingerprint


def test_renderer_change_invalidates_download_without_changing_source_review():
    from unittest.mock import patch
    data = snapshot()
    reviewed = selection_fingerprint(data['pe_vendor_document'])
    with patch('documents.renderer_version.plant_renderer_version', return_value='before'):
        before = output_fingerprint(data)
    with patch('documents.renderer_version.plant_renderer_version', return_value='after'):
        after = output_fingerprint(data)
    assert before != after
    assert selection_fingerprint(data['pe_vendor_document']) == reviewed


def snapshot():
    data=sample();doc=source();doc['source_sha256']='fixture'
    h=next(b for b in doc['blocks'] if b['text']=='3. PROCESS BASIS');add_blocks(doc,h['section_ids'])
    doc['reviewed_fingerprint']=selection_fingerprint(doc);data['pe_vendor_document']=doc
    data['add_commercial_terms']=False;data['add_agreement_terms']=False
    data['pricing_items']=[{'item_type':'pricing','description':'MBBR STP 130 KLD','quantity':1,'rate':'213000','tax_percent':0}]
    return data


def test_review_invalidated_by_cell_or_block_changes():
    data=snapshot();d=data['pe_vendor_document'];fp=selection_fingerprint(d)
    d['picked_blocks'][0]['text']='Edited heading'
    assert selection_fingerprint(d)!=fp
    a=output_fingerprint(data);data['pricing_items'][0]['rate']='999'
    assert output_fingerprint(data)!=a


def test_save_and_export_selected_docx_with_revision_history(setup_db,tmp_path,monkeypatch):
    sq,actor=setup_db
    from services.pe_quotations import save_quotation_draft
    from storage.local import LocalStorageProvider
    import documents.pe_selected_export as exports
    monkeypatch.setattr(exports,'default_storage',LocalStorageProvider(tmp_path/'files'))
    q,rev=sq.create_new_quotation(actor,quotation_format='plant_equipment',city='mumbai',initial_snapshot={})
    data=snapshot()
    assert save_quotation_draft(actor,q.id,rev.id,snapshot_data=data,items=data['pricing_items'],expected_version=q.version)
    bundle=sq.get_quotation_bundle(q.id,actor=actor)
    assert not validate_selected(bundle),validate_selected(bundle)
    result=exports.export_selected(actor,q.id)
    assert result['filename'].startswith('Quotation (173) ') and ' - Kothari Group (' in result['filename'] and result['filename'].endswith(') R1.docx')
    assert Path(result['file_path']).read_bytes()==result['bytes']
    doc=Document(io.BytesIO(result['bytes']));text='\n'.join(p.text for p in doc.paragraphs)
    assert '3. PROCESS BASIS' in text and 'Price Schedule' in text
    assert any('213,000' in c.text or '2,13,000' in c.text for t in doc.tables for r in t.rows for c in r.cells)
    data['pe_vendor_document']['picked_blocks'][0]['text']='Revised technical heading'
    data['pe_vendor_document']['reviewed_fingerprint']=selection_fingerprint(data['pe_vendor_document'])
    assert save_quotation_draft(actor,q.id,bundle['revision'].id,snapshot_data=data,items=data['pricing_items'],expected_version=sq.get_quotation_bundle(q.id,actor=actor)['quotation'].version)
    later=exports.export_selected(actor,q.id)
    assert later['file_path']!=result['file_path'] and Path(result['file_path']).read_bytes()==result['bytes']
