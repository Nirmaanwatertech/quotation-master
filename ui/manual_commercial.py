"""One manual form and a live preview; no database, login or calculations."""
from services.names import company_name, description, person_name, tidy_state
from datetime import date
from hashlib import sha256
from html import escape
import base64
from pathlib import Path
import tempfile
import copy
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile
import xml.etree.ElementTree as ET
import streamlit as st
import streamlit.components.v1 as components
from documents.manual_commercial import (TERM_DEFAULTS, MASTER, ALIGNMENT_LABELS, generate, suggested_number, validate, amount_display, price_display,
    column_order, column_alignment, default_alignment, include_amount)


def new_row():
    return {'id': uuid4().hex, 'description': '', 'amount': '', 'custom': {}}


@st.cache_data
def template_images(template_path=str(MASTER), seal_path=None):
    result = []
    with ZipFile(template_path) as package:
        for part, rel_file in [('header1.xml', 'header1.xml.rels'), ('document.xml', 'document.xml.rels'), ('footer1.xml', 'footer1.xml.rels')]:
            if 'word/'+part not in package.namelist():
                result.append('')
                continue
            root = ET.fromstring(package.read('word/'+part))
            embed = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed'
            image = next((element.attrib[embed] for element in root.iter() if embed in element.attrib), None)
            relations = ET.fromstring(package.read('word/_rels/'+rel_file))
            target = next((relation.attrib['Target'] for relation in relations if relation.attrib['Id'] == image), None)
            if target:
                contents = package.read('word/'+target)
                mime = 'image/png' if target.lower().endswith('.png') else 'image/jpeg'
                uri = 'data:'+mime+';base64,'+base64.b64encode(contents).decode()
                crop = root.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}srcRect')
                if crop is not None:
                    from PIL import Image
                    width, height = Image.open(BytesIO(contents)).size
                    left, top, right, bottom = [int(crop.get(side, '0'))/100000 for side in ['l','t','r','b']]
                    bounds = f'{width*left} {height*top} {width*(1-left-right)} {height*(1-top-bottom)}'
                    extent = root.find('.//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent')
                    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{extent.get("cx")}" height="{extent.get("cy")}" viewBox="{bounds}" preserveAspectRatio="none"><image href="{uri}" width="{width}" height="{height}"/></svg>'
                    uri = 'data:image/svg+xml;base64,'+base64.b64encode(svg.encode()).decode()
                result.append(uri)
            else:
                result.append('')
    if seal_path and Path(seal_path).is_file():
        contents = Path(seal_path).read_bytes()
        result[1] = 'data:image/png;base64,'+base64.b64encode(contents).decode()
    return result


def preview(data, *, template_path=None, seal_path=None):
    source = template_path if template_path and Path(template_path).is_file() else str(MASTER)
    header, seal, footer = template_images(source, seal_path)
    esc = lambda value: escape(str(value)).replace('\n', '<br>')
    site_html = '<br>Site: '+esc(data['site']) if data.get('include_site',True) else ''
    attention_html = '<p><b>Kind Attn’.: '+esc(data['attention'])+'</b></p>' if data.get('include_attention',True) else ''
    order = column_order(data)
    names = {'sr': 'Sr. No.', 'description': 'Description', 'amount': 'Amount'} | {c['id']: c['name'] for c in data['columns']}
    from services.text_formatting import format_short_forms
    headers = [format_short_forms(names[key]) for key in order]
    prices = ''
    def price(key, value):
        return price_display(names[key], value) if data.get('format_version',2)>=3 else None
    def figures(numeric, words):
        return '<b>'+esc(numeric)+'</b><br><span style="font-size:11pt">'+esc(words)+'</span>'
    def custom_html(key, value):
        shown = price(key, value)
        return figures(*shown) if shown else esc(value)
    def align(key, value=''):
        chosen = column_alignment(data, key) or default_alignment(key)
        if chosen is None:  # custom column: numbers and prices centred, text left
            chosen = 'center' if str(value).strip().replace('.', '', 1).isdigit() or price(key, value) else 'left'
        return ' style="text-align:'+chosen+'"'
    for i,row in enumerate(data['rows'],1):
        amount = str(row.get('amount') or '').strip()
        if not amount:
            amount_html = ''
        elif data.get('format_version',2)<3:
            amount_html = '<b>'+esc(amount)+'</b>'
        else:
            try:
                amount_html = figures(*amount_display(amount))
            except ValueError:
                amount_html = ''
        cells = {'sr': '<td'+align('sr')+'>'+str(i)+'</td>', 'description': '<td'+align('description')+'>'+esc(row['description'])+'</td>',
                 'amount': '<td'+align('amount')+'>'+amount_html+'</td>'}
        prices += '<tr>'+''.join(cells.get(key) or '<td'+align(key, row['custom'].get(key,''))+'>'+custom_html(key, row['custom'].get(key,''))+'</td>' for key in order)+'</tr>'
    terms = ''.join(f"<tr><td><b>{esc(term['title'])}</b></td><td>{esc(term['text'])}</td></tr>" for term in data['terms'])
    components.html(f'''<style>body{{font:12pt 'Times New Roman';line-height:1;background:#eee;margin:0}}article{{background:white;padding:0;margin:8px}}.content{{padding:0 12.1%}}table{{border-collapse:collapse;width:100%;margin:16px 0}}td,th{{border:1px solid black;padding:3.5pt 6pt;vertical-align:middle;height:0.77cm;box-sizing:border-box}}th{{text-align:center;background:#bfbfbf}}p{{margin:12px 0}}h3{{font-size:14pt;text-align:center;color:#215e99;text-decoration:underline}}h2{{font-size:16pt;color:#215e99;text-decoration:underline}}.ref{{display:flex;justify-content:space-between}}</style>
    <article><img src="{header}" style="width:100%;margin-bottom:24px"><div class="content"><div class="ref"><b>{esc(data['number'])}</b><b>Date: {data['date'].strftime('%d/%m/%Y')}</b></div>
    <p><b>To,<br>{esc(data['client'])}<br>{esc(data['address'])}{site_html}</b></p>
    {attention_html}<h3>Subject: Quotation for {esc(data['plant'])}</h3><p style="margin-bottom:12pt">Dear Sir,</p><p style="margin-top:0;margin-bottom:12pt;text-align:left;text-indent:0;font:12pt 'Times New Roman';color:#000">Please find below our quotation for {esc(data['plant'])}</p>
    <table style="margin-bottom:0"><tr>{''.join('<th>'+esc(h)+'</th>' for h in headers)}</tr>{prices}</table><h2 style="margin-top:24pt;margin-bottom:8pt">Commercial Terms</h2>
    <table><colgroup><col style="width:32%"><col style="width:68%"></colgroup><tr><th>Terms</th><th>Details</th></tr>{terms}</table><p>For,<br><b>Nirmaan WaterTech Solutions Pvt. Ltd.</b></p>
    <img src="{seal}" style="width:105px"><p><b>{esc(data.get('signatory_name',''))}</b><br>{esc(data.get('signatory_email','info@nirmaanwatertech.com'))}</p></div><img src="{footer}" style="width:100%;margin-top:24px"></article>''', height=1050, scrolling=True)


def initialize(bundle):
    identity = (bundle['quotation'].id, bundle['revision'].id)
    if st.session_state.get('manual_identity') == identity and 'manual_client' in st.session_state:
        return
    prefixes = ('manual_', 'column_', 'align_', 'description_', 'amount_', 'include_', 'option_', 'last_option_', 'details_', 'term_name_', 'term_text_')
    for key in list(st.session_state):
        if key.startswith(prefixes):
            st.session_state.pop(key, None)
    snapshot = bundle['snapshot']
    customer = snapshot.get('customer', {})
    payload = copy.deepcopy(snapshot.get('manual_commercial') or {})
    payload.setdefault('number', snapshot.get('quotation_number', bundle['quotation'].quotation_number))
    payload.setdefault('date', snapshot.get('date') or date.today().isoformat())
    payload.setdefault('client', customer.get('company_name', ''))
    payload.setdefault('address', customer.get('address', ''))
    payload.setdefault('site', customer.get('site_location', ''))
    payload.setdefault('attention', customer.get('contact_person', ''))
    payload.setdefault('plant', snapshot.get('plant_system_name') or snapshot.get('subject', '').removeprefix('Quotation for '))
    if not payload.get('rows'):
        previous = snapshot.get('pricing_items') or [item.to_dict() for item in bundle['items'] if item.item_type=='pricing']
        payload['rows'] = [{'id':uuid4().hex, 'description':row.get('description') or row.get('item_name') or '',
                            'amount':str(row.get('rate', '')), 'custom':{}} for row in previous] or [new_row()]
        if snapshot.get('quoted_amount') is not None:
            payload['rows'][0]['amount'] = str(snapshot['quoted_amount'])
    st.session_state['manual_rows'] = payload['rows']
    st.session_state['manual_columns'] = payload.get('columns', [])
    st.session_state['manual_column_order'] = payload.get('column_order', [])
    # New quotations have no Amount column; ones saved before keep the table they were issued with
    st.session_state['manual_include_amount'] = include_amount(payload) if snapshot.get('manual_commercial') else False
    st.session_state['manual_alignments'] = dict(payload.get('alignments') or {})
    for key, value in (payload.get('alignments') or {}).items():
        if value in ALIGNMENT_LABELS:
            st.session_state['align_'+key] = value
    st.session_state['manual_custom_terms'] = []
    st.session_state['manual_number'] = payload['number']
    st.session_state['manual_signatory_name'] = payload.get('signatory_name', snapshot.get('signatory', {}).get('name') or '')
    st.session_state['manual_signatory_email'] = payload.get('signatory_email', snapshot.get('signatory', {}).get('email') or 'info@nirmaanwatertech.com')
    serial = payload['number'].rsplit('/',1)[-1]
    st.session_state['manual_serial'] = serial if serial.isdigit() else str(snapshot.get('quotation_serial') or '001')
    st.session_state['manual_date'] = date.fromisoformat(str(payload['date'])[:10])
    st.session_state['manual_suggestion'] = suggested_number(st.session_state['manual_date'], st.session_state['manual_serial'])
    for field in ['client','address','site','attention','plant']:
        st.session_state['manual_'+field] = payload[field]
    for field in ['site','attention']:
        st.session_state['manual_include_'+field] = 'Yes' if payload.get('include_'+field,bool(payload[field])) else 'No'
        st.session_state['manual_'+field+'_backup'] = payload[field]
    st.session_state['manual_prefill'] = payload['plant']
    for row in payload['rows']:
        row.setdefault('id',uuid4().hex)
        row.setdefault('custom',{})
        st.session_state['description_'+row['id']] = row['description']
        st.session_state['amount_'+row['id']] = row['amount']
        for column_id,value in row['custom'].items():
            st.session_state[row['id']+column_id] = value
    for column in st.session_state.manual_columns:
        st.session_state['column_'+column['id']] = column['name']
    aliases = {'packing':'Packaging and Forwarding','erection':'Erection, Commissioning & Supervision','warranty':'Standard Warranty', 'extended':'Extended Warranty'}
    canonical = {name.casefold():name for name,_ in TERM_DEFAULTS}
    for term in payload.get('terms',snapshot.get('terms', [])):
        name = canonical.get(str(term.get('title','')).strip().casefold()) or aliases.get(term.get('id'))
        if name:
            options = dict(TERM_DEFAULTS)[name]
            details = term.get('text','')
            option = details if details in options else options[0]
            if details not in options and name in {'Payment Terms','Delivery'}:
                option = 'Custom Payment Terms' if name=='Payment Terms' else 'Custom Delivery'
            st.session_state['include_'+name] = True
            st.session_state['option_'+name] = option
            st.session_state['last_option_'+name] = option
            st.session_state['details_'+name] = details
        else:
            item = {'id':uuid4().hex}
            st.session_state.manual_custom_terms.append(item)
            st.session_state['term_name_'+item['id']] = term.get('title','')
            st.session_state['term_text_'+item['id']] = term.get('text','')
    st.session_state['manual_identity'] = identity


def render(actor=None, bundle=None):
    if bundle:
        initialize(bundle)
        from ui.components import render_quotation_header
        render_quotation_header(bundle['quotation'], bundle['revision'], bundle['snapshot'].get('last_saved_at',''))
    else:
        st.title('NWTS Commercial Quotation Generator')
    if 'manual_rows' not in st.session_state:
        st.session_state.manual_rows = [new_row()]
        st.session_state.manual_columns = []
        st.session_state.manual_column_order = []
        st.session_state.manual_custom_terms = []
    form, display = st.columns([1, 1.15], gap='large')
    with form:
        serial = st.text_input('Quotation Serial Number', key='manual_serial') if bundle else st.text_input('Quotation Serial Number', value='005')
        quotation_date = st.date_input('Quotation Date', key='manual_date', format='DD/MM/YYYY') if bundle else st.date_input('Quotation Date', value=date.today(), format='DD/MM/YYYY')
        suggestion = suggested_number(quotation_date, serial)
        if st.session_state.get('manual_suggestion') != suggestion:
            st.session_state['manual_number'] = suggestion
            st.session_state['manual_suggestion'] = suggestion
        number = st.text_input('Quotation Number', key='manual_number')
        tidy_state(st.session_state, 'manual_client', company_name)
        client = st.text_input('Client Name', key='manual_client')
        tidy_state(st.session_state, 'manual_address', company_name)
        address = st.text_area('Client Address', key='manual_address')
        include_site = st.radio('Include Site?', ['Yes','No'], index=None if bundle else 1, horizontal=True, key='manual_include_site')=='Yes'
        if include_site:
            if 'manual_site' not in st.session_state:
                st.session_state['manual_site'] = st.session_state.get('manual_site_backup','')
            tidy_state(st.session_state, 'manual_site', company_name)
            site = st.text_input('Site Name', key='manual_site')
            st.session_state['manual_site_backup'] = site
        else:
            site = st.session_state.get('manual_site_backup','')
        include_attention = st.radio("Include Kind Attn'?", ['Yes','No'], index=None if bundle else 1, horizontal=True, key='manual_include_attention')=='Yes'
        if include_attention:
            if 'manual_attention' not in st.session_state:
                st.session_state['manual_attention'] = st.session_state.get('manual_attention_backup','')
            tidy_state(st.session_state, 'manual_attention', person_name)
            attention = st.text_input('Attention Name', key='manual_attention')
            st.session_state['manual_attention_backup'] = attention
        else:
            attention = st.session_state.get('manual_attention_backup','')
        tidy_state(st.session_state, 'manual_plant', company_name)
        plant = st.text_input('Product Name', key='manual_plant')
        st.subheader('Price Table')
        st.caption('Sr. No. and Description are required. The Amount column and extra columns are optional.')
        st.session_state.setdefault('manual_include_amount', False)
        amount_on = st.checkbox('Include Amount column', key='manual_include_amount')
        columns_changed = False
        if st.button('+ Add Column'):
            st.session_state.manual_columns.append({'id': uuid4().hex, 'name': ''})
            columns_changed = True
        for column in list(st.session_state.manual_columns):
            tidy_state(st.session_state, 'column_'+column['id'], company_name)
            column['name'] = st.text_input('Custom column name', key='column_'+column['id'])
            if st.button('Remove Column', key='remove_column_'+column['id']):
                st.session_state.manual_columns.remove(column)
                columns_changed = True
        # The full order (Amount kept in place even while it is switched off), shown without Amount when off
        full_order = column_order({'columns': st.session_state.manual_columns,
                                   'column_order': st.session_state.get('manual_column_order', [])})
        current_order = [key for key in full_order if amount_on or key != 'amount']
        # Every column's alignment, kept while a column is hidden (Amount switched off)
        alignments = st.session_state.setdefault('manual_alignments', {})
        st.markdown('**Arrange and align columns** (left to right in the quotation table)')
        names = {'sr': 'Sr. No.', 'description': 'Description', 'amount': 'Amount'} | {
            c['id']: (c['name'].strip() or 'New column') for c in st.session_state.manual_columns}
        labels = ALIGNMENT_LABELS | {'auto': 'Auto'}
        for position, key in enumerate(current_order):
            label, aligned, up, down = st.columns([3, 2, 1, 1])
            label.markdown(f'{position + 1}. {escape(names[key])}')
            # Custom columns start on Auto: numbers centred, text left, as before
            choices = list(ALIGNMENT_LABELS) if default_alignment(key) else ['auto'] + list(ALIGNMENT_LABELS)
            st.session_state.setdefault('align_'+key, alignments.get(key) or default_alignment(key) or 'auto')
            if st.session_state['align_'+key] not in choices:
                st.session_state['align_'+key] = choices[0]
            alignments[key] = aligned.selectbox('Align '+names[key], choices, key='align_'+key,
                format_func=labels.get, label_visibility='collapsed', help='How the text in this column lines up')
            if key == 'sr':
                continue  # Sr. No. always stays first
            if len(current_order) > 2:
                if up.button('↑', key='column_up_'+key, disabled=position <= 1, help='Move left'):
                    current_order[position - 1], current_order[position] = current_order[position], current_order[position - 1]
                    st.session_state.manual_column_order = current_order + [k for k in full_order if k not in current_order]
                    st.rerun()
                if down.button('↓', key='column_down_'+key, disabled=position == len(current_order) - 1, help='Move right'):
                    current_order[position + 1], current_order[position] = current_order[position], current_order[position + 1]
                    st.session_state.manual_column_order = current_order + [k for k in full_order if k not in current_order]
                    st.rerun()
        # Keep Amount's place in the saved order while it is switched off
        st.session_state.manual_column_order = full_order if not amount_on else current_order
        rows = st.session_state.manual_rows
        for i, row in enumerate(rows, 1):
            st.markdown(f'**Sr. No. {i}**')
            tidy_state(st.session_state, 'description_'+row['id'], description)
            row['description'] = st.text_area('Description', key='description_'+row['id'])
            if amount_on:
                # Streamlit forgets a hidden input's value: bring back what was typed before Amount was switched off
                if 'amount_'+row['id'] not in st.session_state:
                    st.session_state['amount_'+row['id']] = row.get('amount', '')
                row['amount'] = st.text_input('Amount (optional)', key='amount_'+row['id'], placeholder='180000')
            if amount_on and row['amount'].strip():
                try:
                    numeric, words = amount_display(row['amount'])
                    st.caption(numeric+' '+words)
                except ValueError as exc:
                    st.error(str(exc))
            for column in list(st.session_state.manual_columns):
                row['custom'][column['id']] = st.text_input(column['name'] or 'Custom column value', key=row['id']+column['id'])
                if shown := price_display(column['name'], row['custom'][column['id']]):
                    st.caption(' '.join(shown))
            if i > 1 and st.button('Delete Row', key='delete_'+row['id']):
                rows.remove(row)
                st.rerun()
        if columns_changed:
            st.rerun()
        if st.button('+ Add Row'):
            rows.append(new_row())
            st.rerun()
        st.subheader('Commercial Terms')
        terms = []
        for name, alternatives in TERM_DEFAULTS:
            if st.checkbox(name, key='include_'+name):
                chosen = alternatives[0]
                if len(alternatives) > 1:
                    choices = list(alternatives)
                    if name in {'Payment Terms', 'Delivery'}:
                        choices.append('Custom Payment Terms' if name == 'Payment Terms' else 'Custom Delivery')
                    chosen = st.selectbox('Select '+name, choices, key='option_'+name)
                if st.session_state.get('last_option_'+name) != chosen or 'details_'+name not in st.session_state:
                    st.session_state['details_'+name] = '' if chosen.startswith('Custom ') else chosen
                    st.session_state['last_option_'+name] = chosen
                details = st.text_area(name+' details', key='details_'+name)
                terms.append({'title': name, 'text': details})
        if st.button('+ Add Custom Term'):
            st.session_state.manual_custom_terms.append({'id': uuid4().hex})
            st.rerun()
        for term in st.session_state.manual_custom_terms:
            tidy_state(st.session_state, 'term_name_'+term['id'], company_name)
            title = st.text_input('Term Name', key='term_name_'+term['id'])
            detail = st.text_area('Details', key='term_text_'+term['id'])
            if st.button('Delete Term', key='delete_term_'+term['id']):
                st.session_state.manual_custom_terms.remove(term)
                st.rerun()
            terms.append({'title': title, 'text': detail})
        st.subheader('Signatory Details')
        st.session_state.setdefault('manual_signatory_name', '')
        st.session_state.setdefault('manual_signatory_email', 'info@nirmaanwatertech.com')
        tidy_state(st.session_state, 'manual_signatory_name', person_name)
        signatory_name = st.text_input('Signatory Name', key='manual_signatory_name')
        signatory_email = st.text_input('Signatory Email', key='manual_signatory_email')
        data = dict(signatory_name=signatory_name, signatory_email=signatory_email, format_version=3, number=number, date=quotation_date, client=client, address=address, site=site,
                    attention=attention, include_site=include_site, include_attention=include_attention, plant=plant, rows=rows, columns=st.session_state.manual_columns,
                    column_order=list(st.session_state.manual_column_order), terms=terms,
                    include_amount=amount_on, alignments=dict(alignments))
        digest = sha256(repr(data).encode()).hexdigest()
        render_ai_check(bundle, data, digest)
        if st.session_state.get('manual_output_digest') != digest:
            for key in ['manual_docx', 'manual_pdf']:
                st.session_state.pop(key, None)
        saved_bundle = None
        def save_current():
            from services.quotations import save_quotation_draft, get_quotation_bundle
            validate(data)
            payload = copy.deepcopy(data)
            payload['date'] = payload['date'].isoformat()
            snapshot = copy.deepcopy(bundle['snapshot'])
            snapshot['manual_commercial'] = payload
            success = save_quotation_draft(actor, bundle['quotation'].id, bundle['revision'].id,
                snapshot_data=snapshot, items=[], expected_version=bundle['quotation'].version)
            if not success:
                raise ValueError('Another user changed this quotation. Reopen it before saving.')
            result = get_quotation_bundle(bundle['quotation'].id, actor=actor)
            st.session_state.pop('edit_revision_number',None)
            st.session_state['manual_identity'] = (result['quotation'].id,result['revision'].id)
            return result
        if bundle:
            save_button, preview_button, history_button = st.columns(3)
            save_clicked = save_button.button('Save Draft')
            preview_clicked = preview_button.button('Save & Preview')
            if save_clicked or preview_clicked:
                try:
                    saved_bundle = save_current()
                    if preview_clicked:
                        st.session_state.update(page='preview_download', view_quotation_id=bundle['quotation'].id,
                            view_revision_number=saved_bundle['revision'].revision_number)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            if history_button.button('Back to History'):
                st.session_state['page'] = 'quotation_history'
                st.rerun()
        docx_button, pdf_button = st.columns(2)
        with docx_button:
            docx_clicked = st.button('Generate DOCX', type='primary')
        with pdf_button:
            pdf_clicked = st.button('Generate PDF')
        if docx_clicked or pdf_clicked:
            try:
                if bundle:
                    from documents.docx_export import export_quotation_docx
                    saved_bundle = save_current()
                    docx_result = export_quotation_docx(actor,bundle['quotation'].id,saved_bundle['revision'].revision_number)
                    contents = docx_result['bytes']
                else:
                    contents = generate(data)
                st.session_state['manual_docx'] = contents
                st.session_state['manual_output_digest'] = digest
                if pdf_clicked:
                    if bundle:
                        from documents.pdf_export import export_quotation_pdf
                        pdf_result = export_quotation_pdf(actor,bundle['quotation'].id,saved_bundle['revision'].revision_number)
                        if pdf_result['success']:
                            st.session_state['manual_pdf'] = pdf_result['bytes']
                        else:
                            st.error(pdf_result['error'])
                    else:
                        from documents.pdf_export import convert_docx_to_pdf_libreoffice
                        with tempfile.TemporaryDirectory(prefix='nwts-pdf-') as temp:
                            source = Path(temp)/'quotation.docx'
                            source.write_bytes(contents)
                            result = convert_docx_to_pdf_libreoffice(str(source), temp)
                            if result:
                                st.session_state['manual_pdf'] = Path(result).read_bytes()
                            else:
                                st.error('PDF conversion could not complete. The editable DOCX is available below.')
            except ValueError as exc:
                st.error(str(exc))
        from documents.filenames import generate_quotation_filename
        filename = generate_quotation_filename(number, client, 0, '', subject=plant,
            quotation_date=quotation_date.strftime('%d/%m/%Y') if quotation_date else '').removesuffix('.')
        if 'manual_docx' in st.session_state:
            st.download_button('Download DOCX', st.session_state.manual_docx, filename+'.docx',
                               mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        if 'manual_pdf' in st.session_state:
            st.download_button('Download PDF', st.session_state.manual_pdf, filename+'.pdf', mime='application/pdf')
    with display:
        st.subheader('Live Quotation Preview')
        if 'manual_pdf' in st.session_state:
            from ui.components.pdf_pages import show_pdf_pages
            show_pdf_pages(st.session_state.manual_pdf)
        else:
            from documents.template_resolver import resolve_city_template
            assets = resolve_city_template(bundle['quotation'].city) if bundle else {}
            if bundle:
                assets = bundle['snapshot'].get('asset_versions') or assets
            try:
                validate(data)
                pdf_bytes, error = live_pdf_preview(data, assets.get('template_path'), assets.get('seal_path'))
                if pdf_bytes:
                    from ui.components.pdf_pages import show_pdf_pages
                    show_pdf_pages(pdf_bytes)
                else:
                    st.caption('Content preview. Actual document preview is unavailable: '+error)
                    preview(data,template_path=assets.get('template_path'),seal_path=assets.get('seal_path'))
            except ValueError:
                st.caption('Complete the required fields with numeric amounts to show the actual document preview.')
                preview(data,template_path=assets.get('template_path'),seal_path=assets.get('seal_path'))


def render_ai_check(bundle, data, digest):
    """Review wording and let the author explicitly apply selected corrections."""
    st.subheader('AI Quotation Check')
    st.caption('Checks the whole quotation: number and date, client details, subject, price table, every '
               'commercial term and the signatory. Review the findings, then apply the corrections you want.')
    if message := st.session_state.pop('manual_ai_apply_message', None):
        st.success(message)
    if message := st.session_state.pop('manual_ai_apply_error', None):
        st.warning(message)
    fields = commercial_ai_fields(data)
    if st.button('Check Quotation with AI', key='manual_ai_check'):
        for key in list(st.session_state):
            if key.startswith('manual_ai_select_'):
                st.session_state.pop(key)
        from types import SimpleNamespace
        from ai.quotation_analysis import analyze_quotation_content
        payload = copy.deepcopy(data)
        if payload.get('date'):
            payload['date'] = payload['date'].isoformat()
        quotation = bundle['quotation'] if bundle else None
        review = {'quotation': SimpleNamespace(
            quotation_number=data.get('number', ''), quotation_format='commercial',
            city=getattr(quotation, 'city', '')), 'snapshot': {'manual_commercial': payload}, 'items': [],
            'editable_language_fields': fields}
        with st.spinner('Checking the complete quotation...'):
            st.session_state['manual_ai_review'] = (digest, analyze_quotation_content(review))
        st.session_state['manual_ai_source'] = commercial_ai_source_state(fields)
    saved = st.session_state.get('manual_ai_review')
    if not saved:
        return
    if saved[0] != digest:
        st.caption('The quotation has changed. Run the AI check again for updated findings.')
        return
    result = saved[1]
    from services.commercial_checks import commercial_checks
    st.markdown('**Figures and details**')
    problems = commercial_checks(data)
    for problem in problems:
        st.write('• ' + problem)
    if not problems:
        st.caption('No blank cells, wrong totals or wrong details found.')
    if not result.get('success'):
        st.info(result.get('message', 'AI check unavailable.'))
        return
    from ai.quotation_analysis import COMMERCIAL_SECTIONS
    sections = result.get('sections', {})
    st.markdown('**Parts of the quotation checked**')
    for key, title in COMMERCIAL_SECTIONS.items():
        if key in sections:
            mark = '✅' if sections[key]['ok'] else '⚠️'
            st.write(f"{mark} {title}: {sections[key]['note'] or 'No problems found.'}")
    if missed := [title for key, title in COMMERCIAL_SECTIONS.items() if key not in sections]:
        st.warning('The AI did not confirm these parts: ' + ', '.join(missed) + '. Run the check again.')
    for key, title in [('language_suggestions', 'Spelling, grammar and wording corrections'),
                       ('critical_warnings', 'Issues to review'),
                       ('technical_suggestions', 'Content suggestions'),
                       ('commercial_suggestions', 'Terms suggestions')]:
        st.markdown(f'**{title}**')
        findings = result.get(key, [])
        for finding in findings:
            st.write('• ' + finding)
        if not findings:
            st.caption('No issues reported in this category.')

    # Validate again before rendering so only edits for this exact form can be applied.
    from services.commercial_ai_changes import validate_language_edits
    changes = validate_language_edits(fields, result.get('language_edits'))
    st.markdown('**Apply wording corrections**')
    st.caption('Prices, quotation numbers, dates, client names and contact details are not edited. '
               'Content and commercial concerns remain suggestions for manual review.')
    if not changes:
        st.info('No applicable wording corrections. Review the findings above and edit other details manually.')
        return
    for index, change in enumerate(changes):
        st.checkbox(change['label'], value=True, key=f'manual_ai_select_{index}')
        before, after = st.columns(2)
        before.text('Current wording')
        before.text(change['original'])
        after.text('Suggested wording')
        after.text(change['corrected'])
        if change['reason']:
            st.caption(change['reason'])
    st.button('Apply Selected Changes', key='manual_ai_apply', type='primary',
              on_click=apply_commercial_ai_changes, args=(changes, st.session_state.get('manual_ai_source', {})))
    st.caption('Applying updates the form and preview. Use Save Draft to keep the changes.')


def commercial_ai_fields(data):
    """Map editable authored text to its existing form widget; never expose price/identity targets."""
    fields = {}
    def add(key, label, value):
        if isinstance(value, str) and value.strip():
            fields[key] = {'label': label, 'text': value}
    add('manual_plant', 'Product name', data.get('plant'))
    for column in data.get('columns', []):
        add('column_'+column['id'], 'Column: '+column['name'], column['name'])
    for index, row in enumerate(data.get('rows', []), 1):
        add('description_'+row['id'], f'Row {index}: Description', row['description'])
        for column in data.get('columns', []):
            add(row['id']+column['id'], f"Row {index}: {column['name']}", row['custom'].get(column['id']))
    # Standard terms appear first, followed by custom terms in the form's order.
    custom = st.session_state.get('manual_custom_terms', [])
    standard_count = len(data.get('terms', [])) - len(custom)
    for index, term in enumerate(data.get('terms', [])):
        if index < standard_count:
            add('details_'+term['title'], term['title'], term['text'])
        else:
            identifier = custom[index-standard_count]['id']
            add('term_name_'+identifier, 'Custom term title', term['title'])
            add('term_text_'+identifier, term['title'] or 'Custom term details', term['text'])
    return fields


def commercial_ai_source_state(fields):
    """Capture form values to reject a review if any source input changes before Apply."""
    prefixes = ('column_', 'align_', 'description_', 'amount_', 'include_', 'option_',
                'details_', 'term_name_', 'term_text_')
    return {key: copy.deepcopy(st.session_state[key]) for key in st.session_state
            if key in fields or key.startswith(prefixes) or (
                key.startswith('manual_') and not key.startswith(('manual_ai_', 'manual_output', 'manual_docx', 'manual_pdf')))}


def apply_commercial_ai_changes(changes, source):
    """Streamlit callback: update widgets before rendering them again, or leave all untouched."""
    selected = [change for index, change in enumerate(changes)
                if st.session_state.get(f'manual_ai_select_{index}', False)]
    if not selected:
        st.session_state['manual_ai_apply_error'] = 'Select at least one correction to apply.'
        return
    if not source or any(key not in st.session_state or st.session_state[key] != value
                         for key, value in source.items()):
        st.session_state['manual_ai_apply_error'] = 'The quotation has changed. Run the AI check again before applying corrections.'
        return
    for change in selected:
        st.session_state[change['field']] = change['corrected']
    for key in ('manual_ai_review', 'manual_ai_source', 'manual_docx', 'manual_pdf', 'manual_output_digest'):
        st.session_state.pop(key, None)
    st.session_state['manual_ai_apply_message'] = f'Applied {len(selected)} wording correction(s). Save Draft to keep the changes.'


def live_pdf_preview(data, template_path, seal_path):
    from documents.renderer_version import renderer_version
    return _live_pdf_preview(data, template_path, seal_path, renderer_version())


@st.cache_data(show_spinner=False, max_entries=24)
def _live_pdf_preview(data, template_path, seal_path, renderer_key=None):
    """Live conversion has no database writes; final export uses identical DOCX generation."""
    from documents.pdf_export import convert_docx_to_pdf_libreoffice
    try:
        contents = generate(data,template_path=template_path,seal_path=seal_path)
        with tempfile.TemporaryDirectory(prefix='nwts-live-preview-') as directory:
            source = Path(directory)/'quotation.docx'
            source.write_bytes(contents)
            result = convert_docx_to_pdf_libreoffice(str(source), directory)
            if result:
                return Path(result).read_bytes(), ''
        return b'', 'LibreOffice conversion could not complete.'
    except (ValueError, OSError) as exc:
        return b'', str(exc)


live_pdf_preview.clear = _live_pdf_preview.clear
