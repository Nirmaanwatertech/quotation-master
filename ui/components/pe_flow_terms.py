"""Plant quotation price/terms/agreement forms for the video-style workflow."""
from services.names import person_name
import copy,uuid
import streamlit as st
from quotation_formats.plant_equipment_defaults import STANDARD_COMMERCIAL_TERMS,STANDARD_AGREEMENT_TERMS,DEFAULT_CLOSING_INFO
from services.calculations import to_decimal,amount_in_words_inr,calculate_line_item


def _terms(snapshot,kind,defaults):
    rows=snapshot.setdefault(kind,copy.deepcopy(defaults))
    for index,row in enumerate(rows):
        key='pe_flow_'+kind+'_'+str(row.get('uid') or row.get('id') or index)
        row['selected']=st.checkbox(row.get('title','Term'),value=row.get('selected',True),key=key+'_selected')
        if not row['selected']:continue
        choices=row.get('options',[])
        if choices:
            choice=st.selectbox('Choose details',choices+['Write custom details'],index=choices.index(row['text']) if row.get('text') in choices else (len(choices) if row.get('text') else 0),key=key+'_option')
            if choice!='Write custom details':row['text']=choice
            else:row['text']=st.text_area('Custom details',value=row.get('text',''),key=key+'_custom')
        else:row['text']=st.text_area('Details',value=row.get('text',''),key=key+'_text')
    with st.expander('Add custom term'):
        title=st.text_input('Heading',key='pe_flow_'+kind+'_new_title')
        text=st.text_area('Text',key='pe_flow_'+kind+'_new_text')
        if st.button('Add term',disabled=not title.strip() or not text.strip(),key='pe_flow_'+kind+'_add'):
            rows.append({'uid':uuid.uuid4().hex,'title':title.strip(),'text':text,'selected':True,'origin':'User-entered','is_default':False})
            st.rerun()


def pricing(snapshot):
    rows=snapshot.setdefault('pricing_items',[])
    if not rows:rows.append({'uid':uuid.uuid4().hex,'item_type':'pricing','description':snapshot.get('subject',''),'quantity':1,'rate':0,'tax_percent':0,'discount_percent':0})
    for index,row in enumerate(rows):
        key='pe_flow_price_'+str(row.get('uid') or index)
        with st.expander(f'Price item {index+1}',expanded=True):
            row['item_type']='pricing'
            if key+'_description' not in st.session_state and (row.get('description') or row.get('item_name','')).strip().casefold() in {'','industrial water treatment solution','water treatment system'}:
                row['description']=snapshot.get('subject','')
            row['description']=st.text_area('Description',value=row.get('description') or row.get('item_name',''),key=key+'_description')
            row['quantity']=st.number_input('Quantity',min_value=0.01,value=max(.01,float(to_decimal(row.get('quantity',1)))),key=key+'_quantity')
            row['rate']=st.number_input('Unit selling price (₹)',min_value=0.0,value=max(0.,float(to_decimal(row.get('rate',0)))),step=1000.0,key=key+'_amount')
            row['tax_percent']=st.number_input('GST charged in this price (%)',min_value=0.0,max_value=100.0,value=float(to_decimal(row.get('tax_percent',0))),key=key+'_tax')
            amount=calculate_line_item(row['quantity'],row['rate'],row.get('discount_percent',0),row['tax_percent'])['taxable_amount']
            row['amount']=str(amount);st.caption('₹ '+str(amount)+' · '+amount_in_words_inr(amount))
            if st.button('Remove price item',disabled=len(rows)==1,key=key+'_remove'):
                rows.pop(index);st.rerun()
    if st.button('Add price item',key='pe_flow_add_price'):
        rows.append({'uid':uuid.uuid4().hex,'item_type':'pricing','description':'','quantity':1,'rate':0,'tax_percent':0});st.rerun()
    snapshot['add_commercial_terms']=st.checkbox('Include commercial terms?',value=snapshot.get('add_commercial_terms',True),key='pe_flow_include_commercial')
    if snapshot['add_commercial_terms']:_terms(snapshot,'commercial_terms',STANDARD_COMMERCIAL_TERMS)


def agreements(snapshot):
    snapshot['add_agreement_terms']=st.checkbox('Include agreement terms?',value=snapshot.get('add_agreement_terms',True),key='pe_flow_include_agreement')
    if snapshot['add_agreement_terms']:_terms(snapshot,'agreement_terms',STANDARD_AGREEMENT_TERMS)
    closing=snapshot.setdefault('signatory',{})
    with st.expander('Signature',expanded=True):
        closing['name']=person_name(st.text_input('Signatory name',value=closing.get('name',DEFAULT_CLOSING_INFO['signatory_name']),key='pe_flow_signatory'))
        closing['email']=st.text_input('Email',value=closing.get('email',DEFAULT_CLOSING_INFO['email']),key='pe_flow_email')
