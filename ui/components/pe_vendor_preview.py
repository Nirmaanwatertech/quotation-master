"""Plant-only original-page preview step plus the block inspector reused by the pick step."""
from __future__ import annotations
import copy
from html import escape
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
from services.pe_vendor_blocks import is_locked, set_unlocked, block_title
from ui.components.pe_steps import render_steps

_page_component=components.declare_component('pe_vendor_source_page',path=str(Path(__file__).with_name('pe_vendor_page')))


def _table_html(block):
    rows=[]
    for row in block.get('rows',[]):
        cells=[]
        for cell in row['cells']:
            if cell.get('vmerge')=='continue':continue
            text=escape(cell.get('text','')).replace('\n','<br>')
            cells.append(f'<td rowspan="{cell.get("rowspan",1)}" colspan="{cell.get("colspan",1)}" style="border:1px solid #cbd5e1;padding:6px;vertical-align:top">{text}</td>')
        rows.append('<tr>'+''.join(cells)+'</tr>')
    return '<div style="overflow-x:auto"><table style="border-collapse:collapse;width:100%">'+''.join(rows)+'</table></div>'


def _show_block(block,document):
    st.markdown('#### '+escape(block_title(block)))
    if block.get('detected_locked'):
        st.caption('Your own pages replace this · '+', '.join(block.get('lock_reasons',[])))
        unlocked=st.checkbox('Unlock this block (detection is incorrect)',value=block.get('unlocked_by_user',False),key='pe_vendor_unlock_'+block['id'])
        set_unlocked(document,block['id'],unlocked)
    st.caption(('🔒 Locked' if is_locked(block) else 'Available for picking')+' · '+block['kind'].title()+' · source order '+str(block['order']+1))
    from services.pe_vendor_selection import add_blocks
    selected_ids = {b['id'] for b in document.get('picked_blocks', [])}
    if st.button('Already selected' if block['id'] in selected_ids else 'Add this block to quotation',
                 disabled=is_locked(block) or block['id'] in selected_ids, key='pe_vendor_add_'+block['id']):
        add_blocks(document, [block['id']])
        st.rerun()
    if block.get('section_ids') and st.button('Add entire section (available blocks)', disabled=is_locked(block), key='pe_vendor_section_'+block['id']):
        add_blocks(document, block['section_ids'])
        st.rerun()
    if block.get('ai_read'):st.warning('Read by AI from a picture: check quantities and models against the original page.')
    elif block.get('requires_verification'):st.warning('OCR source: verify this block against the original page.')
    if block['kind']=='table':
        st.markdown(_table_html(block),unsafe_allow_html=True)
        st.caption('Merged cells, rows and columns are retained. Row/column picking belongs to the next stage.')
    elif block['kind']=='image':
        asset=document.get('assets',{}).get(block.get('asset_id'),{})
        if asset.get('path') and Path(asset['path']).is_file():
            if asset.get('content_type') in {'image/png','image/jpeg','image/gif'}:st.image(asset['path'],width='stretch')
            else:st.info('The image is visible on the original vendor page.')
        else:st.info('The image is visible on the original vendor page.')
    elif block['kind']=='spacer':st.caption('Source page break retained.')
    else:
        # No shortening, normalisation, or AI mapping in the source inspector.
        st.text_area('Complete original text',value=block.get('text',''),height=220,disabled=True,key='pe_vendor_text_'+block['id'])
    if block.get('section_ids'):st.caption(f"Section contains {len(block['section_ids'])} source blocks, including its heading.")
    with st.expander('Source structure and formatting'):
        st.json({k:v for k,v in block.items() if k not in {'raw_ooxml'}},expanded=False)


def render_vendor_preview(user,result):
    """Step 3: read-only view of the original vendor pages; picking happens in the next step."""
    document=result['pe_vendor_document']
    render_steps(2)
    st.markdown('### 3 · Vendor quotation preview')
    st.caption(document['source_file']+' · '+document['method'].replace('_',' ').title())
    for message in document.get('warnings',[]):st.warning(message)
    existing=st.session_state.get('pe_vendor_return_quotation_id')
    back,forward=st.columns(2)
    if back.button('← Upload / replace vendor file',key='pe_vendor_back_upload',width='stretch'):
        st.session_state['page']='vendor_upload';st.rerun()
    if forward.button('Next: Pick content from vendor quotation →',type='primary',key='pe_vendor_continue',width='stretch'):
        if existing:
            draft=st.session_state.get('pe_draft')
            if draft is not None:draft['pe_vendor_document']=document
            quotation_id=existing
        else:
            from quotation_formats.plant_equipment import PlantEquipmentFormat
            from services.quotations import create_new_quotation
            snapshot=PlantEquipmentFormat.default_snapshot()
            snapshot.update(pe_vendor_document=copy.deepcopy(document),source_reference=document['source_path'],
                            source_sha256=document['source_sha256'],equipment=[],pricing_items=[])
            quotation,_=create_new_quotation(user,quotation_format='plant_equipment',city=st.session_state.get('new_q_city','mumbai'),initial_snapshot=snapshot)
            quotation_id=quotation.id
        st.session_state['edit_quotation_id']=quotation_id
        # Not a pe_* key, so it survives the editor's session reset for a newly opened quotation.
        st.session_state['plant_vendor_workspace_resume']={'qid':quotation_id,'mode':'pick','notice':False}
        st.session_state.pop('edit_revision_number',None)
        st.session_state['page']='quotation_editor';st.rerun()
    pages=[p for p in document.get('pages',[]) if Path(p['path']).is_file()]
    blocks=[b for b in document['blocks'] if b['kind']!='spacer']
    stats=st.columns(3)
    stats[0].metric('Pages',len(document.get('pages',[])))
    stats[1].metric('Content blocks',len(blocks))
    stats[2].metric('Locked (replaced by your own pages)',sum(is_locked(b) for b in blocks))
    st.caption('Check that the vendor quotation was read correctly. In the next step you pick the content to include in your quotation.')
    if Path(document['source_path']).is_file():
        st.download_button('Download unchanged vendor source',Path(document['source_path']).read_bytes(),file_name=document['source_file'],key='pe_vendor_download_source',on_click='ignore')
    if not pages:
        st.info('Exact page rendering is unavailable for this file. Its extracted content is listed below; you can still pick it in the next step.')
        with st.container(height=700):
            for block in blocks:
                if block['kind']=='table':st.markdown(_table_html(block),unsafe_allow_html=True)
                elif block['kind']!='image':st.markdown(('#### ' if block['kind']=='heading' else '')+escape(block.get('text','')).replace('\n','  \n'))
        return
    with st.container(height=900,key='pe_vendor_pages'):
        for page in pages:
            st.image(page['path'],width='stretch',caption=f"Original vendor page {page['page']} of {len(document.get('pages',[]))}")
