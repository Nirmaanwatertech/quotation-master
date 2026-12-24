from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
import documents.pdf_export as pdf_module
pdf_module.convert_docx_to_pdf_libreoffice = lambda *args: None
app = AppTest.from_string("from ui.manual_commercial import render\nrender()", default_timeout=30).run()
assert not app.exception, app.exception
assert not app.sidebar.radio
next(b for b in app.button if b.label == 'Generate DOCX').click().run()
assert app.error
app.radio(key='manual_include_site').set_value('Yes').run()
app.radio(key='manual_include_attention').set_value('Yes').run()
# No Amount column until it is switched on
assert app.checkbox(key='manual_include_amount').value is False
app.checkbox(key='manual_include_amount').check().run()
fields = {'Client Name':'Demo Client','Client Address':'Demo Address','Site Name':'Demo Site',
          'Attention Name':'Demo Contact','Product Name':'100 KLD RO Plant', 'Amount (optional)':'500000'}
for label, value in fields.items():
    widgets = list(app.text_input) + list(app.text_area)
    next(w for w in widgets if w.label == label).set_value(value)
app.run()
assert next(w for w in app.text_area if w.label == 'Description').value == ''
next(w for w in app.text_area if w.label == 'Description').set_value('Edited description')
next(w for w in app.text_input if w.label == 'Quotation Number').set_value('CUSTOM/REFERENCE/001')
next(b for b in app.button if b.label == '+ Add Row').click().run()
assert next(w for w in app.text_input if w.label == 'Quotation Number').value == 'CUSTOM/REFERENCE/001'
next(b for b in app.button if b.label == 'Delete Row').click().run()
assert next(w for w in app.text_area if w.label == 'Description').value == 'Edited description'
next(w for w in app.checkbox if w.label == 'Payment Terms').check().run()
next(w for w in app.selectbox if w.label == 'Select Payment Terms').select('Custom Payment Terms').run()
next(w for w in app.text_area if w.label == 'Payment Terms details').set_value('Manual payment text')
next(b for b in app.button if b.label == 'Generate DOCX').click().run()
assert not app.exception, app.exception
assert not app.error, app.error
assert app.session_state['manual_docx']
next(w for w in app.text_input if w.label == 'Client Name').set_value('Changed Client').run()
assert 'manual_docx' not in app.session_state
print('Manual generator form, validation, prefill, editable reference, row deletion, custom terms, generation and stale-download checks passed.')
