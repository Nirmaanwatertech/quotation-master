"""Commercial workflow within Quotation Master, using isolated synthetic data."""
import os,sys,tempfile
from pathlib import Path
project=Path(__file__).resolve().parents[1]
root=Path(tempfile.mkdtemp(prefix='commercial-ui-'))
os.chdir(root);sys.path.insert(0,str(project))
os.environ['DATABASE_URL']='sqlite:///'+str(root/'db.sqlite')
os.environ['STORAGE_ROOT']=str(root/'storage')
from database.connection import init_schema
init_schema()
from database.repositories import users
from services.authentication import hash_password
from services.quotations import create_new_quotation,get_quotation_bundle,duplicate_quotation
uid=users.create(employee_id='DEMO',email='demo@example.test',full_name='DEMONSTRATION',role='admin',password_hash=hash_password('demonstration123'))
actor=users.get_by_id(uid)
q,rev=create_new_quotation(actor,quotation_format='commercial',city='mumbai',initial_snapshot={'plant_system_name':'Demo 110 KLD','quoted_amount':'1250000.75','date':'2026-04-08','customer':{'company_name':'DEMO CUSTOMER','address':'Demo address','site_location':'Demo site','contact_person':'Demo contact'}})
from streamlit.testing.v1 import AppTest
import documents.pdf_export as pdf_module
pdf_module.convert_docx_to_pdf_libreoffice = lambda *args: None
app=AppTest.from_file(str(project/'app.py'),default_timeout=30)
app.session_state['user_id']=uid;app.session_state['page']='quotation_editor';app.session_state['edit_quotation_id']=q.id
app.run();assert not app.exception,app.exception
assert app.radio(key='sidebar_navigation')
assert next(w for w in app.text_input if w.label=='Client Name').value=='DEMO CUSTOMER'
# A new Commercial quotation starts without the Amount column; it can still be switched on
assert app.checkbox(key='manual_include_amount').value is False
assert not any(w.label=='Amount (optional)' for w in app.text_input)
app.checkbox(key='manual_include_amount').check().run()
next(w for w in app.text_input if w.label=='Amount (optional)').set_value('500000')
next(w for w in app.text_input if w.label=='Quotation Number').set_value('CUSTOM-REFERENCE-005')
next(w for w in app.text_input if w.label=='Product Name').set_value('Updated Demo 130 KLD')
next(w for w in app.text_area if w.label=='Description').set_value('Approved manual description')
next(b for b in app.button if b.label=='+ Add Column').click().run()
next(w for w in app.text_input if w.label=='Custom column name').set_value('Quantity');app.run()
next(w for w in app.text_input if w.label=='Quantity').set_value('One Set')
next(w for w in app.checkbox if w.label=='Extended Warranty').check();app.run()
next(b for b in app.button if b.label=='Save Draft').click().run()
assert app.error
assert get_quotation_bundle(q.id,actor=actor)['quotation'].current_revision_number==0
next(w for w in app.checkbox if w.label=='Extended Warranty').uncheck();app.run()
app.radio(key='manual_include_attention').set_value('No').run()
assert any(w.label=='Site Name' for w in app.text_input)
assert not any(w.label=='Attention Name' for w in app.text_input)
next(b for b in app.button if b.label=='Save & Preview').click().run()
assert not app.exception,app.exception
assert app.session_state['page']=='preview_download'
bundle=get_quotation_bundle(q.id,actor=actor)
payload=bundle['snapshot']['manual_commercial']
assert payload['include_site'] and not payload['include_attention']
assert payload['rows'][0]['amount']=='500000'
assert payload['rows'][0]['description']=='Approved manual description'
assert payload['columns'][0]['name']=='Quantity'
assert bundle['quotation'].quotation_number=='CUSTOM-REFERENCE-005'
from documents.docx_export import export_quotation_docx
from docx import Document
from io import BytesIO
result=export_quotation_docx(actor,q.id)
doc=Document(BytesIO(result['bytes']))
assert doc.tables[1].cell(1,2).text=='₹ 5,00,000/-\n(Rupees Five Lakh Only)'
assert doc.tables[1].cell(1,3).text=='One Set'
assert doc.tables[0].cell(0,1).text=='Date: 08/04/2026'
assert not any(p.text=='Rakesh Savariya' for p in doc.paragraphs)
assert any(p.text=='Site: Demo site' for p in doc.paragraphs)
assert not any(p.text.startswith('Kind Attn') for p in doc.paragraphs)
assert export_quotation_docx(actor,q.id)['document_id']==result['document_id']
next(b for b in app.button if b.label=='✏️ Edit Quotation').click().run()
assert not app.exception,app.exception
assert next(w for w in app.text_input if w.label=='Amount (optional)').value=='500000'
assert next(w for w in app.text_input if w.label=='Quantity').value=='One Set'
dup,dup_rev=duplicate_quotation(actor,q.id,new_city='ahmedabad')
assert dup_rev.get_snapshot()['manual_commercial']['number']==dup.quotation_number
# Alignment chosen on screen is saved and used in the document; Amount can be switched off
from docx.enum.text import WD_ALIGN_PARAGRAPH
app.selectbox(key='align_description').set_value('justify').run()
app.checkbox(key='manual_include_amount').uncheck().run()
assert not app.exception,app.exception
assert not any(w.label=='Amount (optional)' for w in app.text_input)
next(w for w in app.text_area if w.label=='Description').set_value('Description only')
next(b for b in app.button if b.label=='Save Draft').click().run()
assert not app.exception,app.exception
payload=get_quotation_bundle(q.id,actor=actor)['snapshot']['manual_commercial']
assert payload['include_amount'] is False and payload['alignments']['description']=='justify'
table=Document(BytesIO(export_quotation_docx(actor,q.id)['bytes'])).tables[1]
assert [c.text for c in table.rows[0].cells]==['Sr. No.','Description','Quantity']
assert table.cell(1,1).text=='Description only'
assert table.cell(1,1).paragraphs[0].alignment==WD_ALIGN_PARAGRAPH.JUSTIFY
app.checkbox(key='manual_include_amount').check().run()
assert next(w for w in app.text_input if w.label=='Amount (optional)').value=='500000'
app.session_state['edit_quotation_id']=dup.id
if 'edit_revision_number' in app.session_state:
    del app.session_state['edit_revision_number']
app.run();assert not app.exception,app.exception
assert next(w for w in app.text_input if w.label=='Quotation Number').value==dup.quotation_number
next(b for b in app.button if b.label=='Generate DOCX').click().run()
assert not app.exception,app.exception
assert app.session_state['manual_docx']
# The AI check reads the whole Commercial quotation and never changes the draft
import json
import ai.quotation_analysis as analysis
seen={}
class FakeAI:
    is_available=True
    model='test'
    def chat_completion(self,messages,**kwargs):
        seen['content']=messages[1]['content']
        return True,json.dumps({'score':9,'critical_warnings':[],'technical_suggestions':[],'commercial_suggestions':[],
                                'language_suggestions':['Description: Descripton → Description']}),None
analysis.default_ai_client=FakeAI()
before=get_quotation_bundle(dup.id,actor=actor)['quotation'].version
next(b for b in app.button if b.label=='Check Quotation with AI').click().run()
assert not app.exception,app.exception
assert 'Approved manual description' in seen['content'] and 'One Set' in seen['content']
assert any('Descripton' in m.value for m in app.markdown)
assert get_quotation_bundle(dup.id,actor=actor)['quotation'].version==before
print('PASS: commercial AI check')
app.radio(key='sidebar_navigation').set_value('quotation_history').run()
assert not app.exception,app.exception
assert app.session_state['page']=='quotation_history'
print('Integrated Commercial editor, custom amounts/columns/references, revision save, preview/export, reopen, city duplication and history passed.')
