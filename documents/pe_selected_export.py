"""Revision-preserving export for the explicit Plant vendor-picker workflow."""
import hashlib,tempfile
from pathlib import Path
from services.permissions import require
from services.quotations import get_quotation_bundle
from services.pe_selected_validation import validate_selected,output_fingerprint
from services.pe_cover import reference
from storage.local import default_storage
from storage.paths import sanitize_filename
from database.repositories import generated_documents,quotations,audit_log
from documents.context import DocumentContext
from documents.builder import generate_docx_bytes
from documents.pdf_export import convert_docx_to_pdf_libreoffice


def export_selected(actor,quotation_id,revision_number=None,kind='docx'):
    require(actor,'quotation.download')
    bundle=get_quotation_bundle(quotation_id,revision_number,actor=actor)
    q=bundle['quotation'];rev=bundle['revision'];snapshot=bundle['snapshot']
    if q.quotation_format!='plant_equipment' or not snapshot.get('pe_vendor_document',{}).get('use_selected_blocks'):
        raise ValueError('A selected-block Plant quotation is required.')
    if errors:=validate_selected(bundle):raise ValueError('Final export blocked: '+'; '.join(errors[:15]))
    ctx=DocumentContext.from_quotation_and_revision(q,rev,bundle['items'],bundle['customer'])
    raw=generate_docx_bytes(ctx)
    if kind=='pdf':
        with tempfile.TemporaryDirectory(prefix='pe-final-') as folder:
            docx=Path(folder)/'quotation.docx';docx.write_bytes(raw)
            pdf=convert_docx_to_pdf_libreoffice(str(docx),folder)
            if not pdf:raise ValueError('PDF conversion is unavailable. DOCX download remains available.')
            raw=Path(pdf).read_bytes()
    elif kind!='docx':raise ValueError('Unsupported export format.')
    from documents.filenames import generate_quotation_filename
    name=generate_quotation_filename(reference(snapshot),snapshot['customer']['company_name'],rev.revision_number,kind,subject=ctx.subject,quotation_date=ctx.quotation_date)
    checksum=hashlib.sha256(raw).hexdigest()
    # Versioned folders preserve all historical exports while keeping the requested outward filename.
    path=default_storage.save(f'generated/plant/{q.id}/R{rev.revision_number}/{checksum[:16]}/{name}',raw)
    doc_id=generated_documents.record_document(quotation_id=q.id,revision_id=rev.id,doc_type=kind,file_name=name,file_path=path,file_size=len(raw),checksum=checksum,generated_by=actor.id)
    if q.status=='Draft':quotations.update_status(q.id,'Generated',updated_by=actor.id)
    audit_log.record('quotation_generated_'+kind,actor.id,entity='quotation',entity_id=q.id,details={'revision_number':rev.revision_number,'filename':name})
    return {'document_id':doc_id,'revision_id':rev.id,'filename':name,'file_path':path,'checksum':checksum,'bytes':raw,'success':True,'inputs_fingerprint':output_fingerprint(snapshot)}
