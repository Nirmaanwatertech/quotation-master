"""Miscellaneous quotation workflow test within Quotation Master using isolated synthetic data."""
import os
import sys
import tempfile
from pathlib import Path

project = Path(__file__).resolve().parents[1]
root = Path(tempfile.mkdtemp(prefix='misc-ui-'))
os.chdir(root)
sys.path.insert(0, str(project))
os.environ['DATABASE_URL'] = 'sqlite:///' + str(root / 'db.sqlite')
os.environ['STORAGE_ROOT'] = str(root / 'storage')

from database.connection import init_schema
init_schema()

from database.repositories import users
from services.authentication import hash_password
from services.quotations import create_new_quotation, get_quotation_bundle
from streamlit.testing.v1 import AppTest
import documents.pdf_export as pdf_module

pdf_module.convert_docx_to_pdf_libreoffice = lambda *args: None

uid = users.create(
    employee_id='DEMO_MISC',
    email='misc_demo@example.test',
    full_name='Demo Operator',
    role='admin',
    password_hash=hash_password('miscpassword123'),
)
actor = users.get_by_id(uid)

init_snap = {
    'quotation_format': 'miscellaneous',
    'subject': 'Dosing Pump',
    'customer': {
        'company_name': 'ACME Chemicals Ltd.',
        'address': 'Plot 42, GIDC Vatva, Ahmedabad',
        'site_location': 'Vatva Unit 2',
        'contact_person': 'Mr. Patel',
    },
    'date': '2026-10-07',
    'pricing_items': [{'item_name': 'Dosing Pump System', 'rate': '180000', 'quantity': 1}],
}

q, rev = create_new_quotation(actor, quotation_format='miscellaneous', city='mumbai', initial_snapshot=init_snap)

app = AppTest.from_file(str(project / 'app.py'), default_timeout=30)
app.session_state['user_id'] = uid
app.session_state['page'] = 'quotation_editor'
app.session_state['edit_quotation_id'] = q.id
app.run()
assert not app.exception, app.exception

# Check that form loaded with prefilled data
client_inp = next((w for w in app.text_input if w.label == 'Client Name'), None)
assert client_inp is not None
assert client_inp.value == 'Acme Chemicals Ltd.'

# Update fields
next(w for w in app.text_input if w.label == 'Quotation Number').set_value('NWTS/26_27/005')
next(w for w in app.text_area if w.label == 'Introduction Paragraph').set_value('Thank you for your inquiry. Please find our offer below.')

# Add a block (Heading)
next(b for b in app.button if b.label == '+ Add Content Block').click().run()
assert not app.exception, app.exception

# Click Save Draft
save_btn = next(b for b in app.button if b.label == 'Save Draft')
save_btn.click().run()
assert not app.exception, app.exception

bundle = get_quotation_bundle(q.id, actor=actor)
misc_snap = bundle['snapshot'].get('manual_miscellaneous', {})
assert misc_snap.get('number') == 'NWTS/26_27/005'
assert misc_snap.get('client') == 'Acme Chemicals Ltd.'

# Test DOCX Export
from documents.docx_export import export_quotation_docx
from docx import Document
from io import BytesIO

docx_res = export_quotation_docx(actor, q.id)
assert docx_res['bytes']
doc = Document(BytesIO(docx_res['bytes']))

# Assert presence of repeated client info before pricing table
doc_text = [p.text for p in doc.paragraphs]
pricing_intro_idx = doc_text.index('Please find the below pricing for your requirement:')
assert pricing_intro_idx > 0
preceding_text = doc_text[pricing_intro_idx - 10 : pricing_intro_idx]
assert any('NWTS/26_27/005' in t for t in preceding_text)
assert 'To,' in preceding_text
assert 'Acme Chemicals Ltd.' in preceding_text

# Assert pricing table amount
price_table = doc.tables[1] if len(doc.tables) == 2 else doc.tables[2]
amt_cell = price_table.cell(1, 2).text
assert '₹ 1,80,000/-' in amt_cell
assert '(Rupees One Lakh Eighty Thousand Only)' in amt_cell

print('Miscellaneous UI smoke and DOCX export test passed successfully.')

# Enter a custom table value once, then mutate surrounding state and save.
next(w for w in app.selectbox if w.label == 'Select Content Block Type').select('Table').run()
next(b for b in app.button if b.label == '+ Add Content Block').click().run()
cell = next(w for w in app.text_input if w.label == 'Row 1 — Column 1')
cell.set_value('Dosing Pump').run()
next(w for w in app.text_input if w.label == 'Row 1 — Column 2').set_value('2').run()
next(b for b in app.button if b.label == '+ Add Table Row').click().run()
assert next(w for w in app.text_input if w.label == 'Row 1 — Column 1').value == 'Dosing Pump'
[b for b in app.button if b.label == 'Delete Table Row'][1].click().run()
next(w for w in app.text_input if w.label == 'Client Name').set_value('Updated Client').run()
assert next(w for w in app.text_input if w.label == 'Row 1 — Column 1').value == 'Dosing Pump'

# Select All must work in both directions and follow individual selections.
next(w for w in app.checkbox if w.label == 'Add Commercial Terms').check().run()
app.checkbox(key='misc_term_select_all').check().run()
assert all(app.checkbox(key=f'misc_term_chk_{i}').value for i in range(10))
app.checkbox(key='misc_term_chk_0').uncheck().run()
assert not app.checkbox(key='misc_term_select_all').value
app.checkbox(key='misc_term_chk_0').check().run()
assert app.checkbox(key='misc_term_select_all').value
app.checkbox(key='misc_term_select_all').uncheck().run()
assert not any(app.checkbox(key=f'misc_term_chk_{i}').value for i in range(10))
next(w for w in app.checkbox if w.label == 'Add Commercial Terms').uncheck().run()
next(w for w in app.checkbox if w.label == 'Add Agreement Terms').check().run()
app.checkbox(key='misc_agree_select_all').check().run()
assert all(app.checkbox(key=f'misc_agree_chk_{i}').value for i in range(10))
app.checkbox(key='misc_agree_chk_0').uncheck().run()
assert not app.checkbox(key='misc_agree_select_all').value
app.checkbox(key='misc_agree_select_all').check().run()
app.checkbox(key='misc_agree_select_all').uncheck().run()
assert not any(app.checkbox(key=f'misc_agree_chk_{i}').value for i in range(10))
next(w for w in app.checkbox if w.label == 'Add Agreement Terms').uncheck().run()

next(b for b in app.button if b.label == 'Save Draft').click().run()
bundle = get_quotation_bundle(q.id, actor=actor)
table = next(b for b in bundle['snapshot']['manual_miscellaneous']['blocks'] if b['type'] == 'Table')
assert table['cells'] == [['Dosing Pump', '2']]
assert len(table['row_ids']) == 1 and len(table['col_ids']) == 2
next(w for w in app.text_input if w.label == 'Client Name').set_value('Preview Updated Client').run()
next(b for b in app.button if b.label == 'Preview Quotation').click().run()
assert not app.exception, app.exception
assert not app.text_input
assert get_quotation_bundle(q.id, actor=actor)['snapshot']['manual_miscellaneous']['client'] == 'Preview Updated Client'
next(b for b in app.button if b.key == 'misc_prev_edit').click().run()
assert next(w for w in app.text_input if w.label == 'Row 1 — Column 1').value == 'Dosing Pump'
res = export_quotation_docx(actor, q.id)
assert any('Dosing Pump' in t.cell(1, 0).text for t in Document(BytesIO(res['bytes'])).tables if len(t.rows) > 1)
# Incomplete rows can be saved without passing export validation.
next(b for b in app.button if b.label == '+ Add Pricing Row').click().run()
next(b for b in app.button if b.label == 'Save Draft').click().run()
assert not app.exception, app.exception
assert len(get_quotation_bundle(q.id, actor=actor)['snapshot']['manual_miscellaneous']['rows']) == 2
print('Table persistence, selection, saved preview and incomplete draft checks passed.')

