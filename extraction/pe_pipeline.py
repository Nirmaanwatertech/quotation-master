"""Plant-only source-preserving upload pipeline, separate from legacy field mapping."""
from __future__ import annotations
import hashlib
import uuid
from pathlib import Path
from extraction.file_validation import validate_vendor_file
from extraction.pe_docx_blocks import read_docx_blocks
from extraction.pe_pdf_blocks import read_pdf_blocks, read_picture_blocks
from extraction.pe_component_tables import prepare_component_tables
from services.pe_vendor_blocks import classify_blocks
from storage.uploads import save_vendor_file
from storage.local import default_storage
from documents.pe_vendor_preview import render_vendor_pages, map_docx_regions


def run_extraction_pipeline(filename,file_bytes):
    valid,message=validate_vendor_file(filename,file_bytes)
    if not valid:return {'success':False,'error':message}
    ext=Path(filename).suffix.lower()
    if ext=='.doc':return {'success':False,'error':'Save legacy .doc as .docx, then upload it. Word extraction does not use OCR.'}
    stored=None
    try:
        stored=save_vendor_file(uuid.uuid4().hex+'_'+Path(filename).name,file_bytes)
        digest=hashlib.sha256(file_bytes).hexdigest();prefix='pe_vendor/'+digest
        # Render the retained original, never an edited or re-saved vendor Word file.
        folder=Path(stored).parent/('pe-preview-'+digest)
        visual=render_vendor_pages(stored,folder)
        images=[p['bytes'] for p in visual['pages']]
        warnings=list(visual['warnings'])
        if ext=='.docx':
            parsed=read_docx_blocks(file_bytes);method='direct_docx'
            if visual['pdf_bytes']:
                mapped=map_docx_regions(parsed['blocks'],visual['pdf_bytes'])
                if mapped['unmapped_blocks']:
                    warnings.append(f"{mapped['unmapped_blocks']} source blocks have no reliable page outline. They remain available in the complete block list.")
        elif ext=='.pdf':
            parsed=read_pdf_blocks(file_bytes,images);method=parsed['method'];warnings.extend(parsed['warnings'])
        else:
            blocks,messages=read_picture_blocks(images[0]);warnings.extend(messages)
            for index,block in enumerate(blocks):
                block.update(order=index,id='b-'+hashlib.sha256(f'{index}:{block.get("text")}'.encode()).hexdigest()[:16])
            parsed={'blocks':blocks,'assets':{}};method='ai_image' if any(b.get('ai_read') for b in blocks) else 'ocr_image'
        if not parsed['blocks']:warnings.append('No source blocks were extracted. The original file is retained; verify the scan or try a readable DOCX/PDF.')
        prepared=prepare_component_tables(parsed['blocks'])
        if any(b.get('technical_projection') for b in prepared):
            warnings.append('Component tables with vendor pricing include a selectable technical copy. The complete source table is retained and locked; enter your selling prices separately.')
        blocks=classify_blocks(prepared)
        pages=[]
        for page in visual['pages']:
            path=default_storage.save(prefix+f'/page-{page["page"]}.png',page['bytes'])
            pages.append({k:v for k,v in page.items() if k!='bytes'}|{'path':path})
        assets={}
        for asset_id,asset in parsed.get('assets',{}).items():
            ext={'image/png':'.png','image/jpeg':'.jpg','image/gif':'.gif','image/svg+xml':'.svg'}.get(asset['content_type'],'.bin')
            assets[asset_id]={'path':default_storage.save(prefix+'/assets/'+asset_id+ext,asset['bytes']), 'content_type':asset['content_type']}
        pdf_path=default_storage.save(prefix+'/original-preview.pdf',visual['pdf_bytes']) if visual['pdf_bytes'] else None
        document={'version':1,'source_file':Path(filename).name,'source_path':stored,'source_sha256':digest,
                  'method':method,'blocks':blocks,'pages':pages,'assets':assets,'preview_pdf_path':pdf_path,
                  'warnings':list(dict.fromkeys(warnings)),'lock_overrides':{},'picked_blocks':[]}
        return {'success':True,'error':None,'stored_path':stored,'extraction_method':method,
                'pe_vendor_document':document}
    except Exception as exc:
        return {'success':False,'error':'Could not read or render this vendor file. '+str(exc), 'stored_path':stored}
