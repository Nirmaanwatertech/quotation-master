from __future__ import annotations

import hashlib
from typing import Any, Optional

from database.repositories import (
    audit_log,
    generated_documents as docs_repo,
    quotations as quotations_repo,
    revisions as revisions_repo,
)
from documents.builder import generate_docx_bytes
from documents.context import DocumentContext
from documents.filenames import generate_quotation_filename
from models.user import User
from services.quotations import get_quotation_bundle
from storage.local import default_storage
from storage.paths import generated_document_path


def export_quotation_docx(
    actor: User,
    quotation_id: int,
    revision_number: Optional[int] = None,
) -> dict[str, Any]:
    """Generates and persists DOCX document for the requested quotation revision."""
    from services.permissions import require
    require(actor, "quotation.download")
    bundle = get_quotation_bundle(quotation_id, revision_number, actor=actor)
    q = bundle["quotation"]
    rev = bundle["revision"]
    items = bundle["items"]
    cust = bundle["customer"]

    if q.quotation_format == "commercial":
        from services.commercial import normalize_commercial
        normalize_commercial(rev.get_snapshot(), validate=True)
    if q.quotation_format == "miscellaneous" and rev.get_snapshot().get("manual_miscellaneous"):
        from documents.manual_miscellaneous import validate
        validate(rev.get_snapshot()["manual_miscellaneous"])
    if q.quotation_format == "plant_equipment":
        from services.validation import validate_quotation_for_generation
        errors = validate_quotation_for_generation(bundle)
        if errors:
            raise ValueError("Final export blocked: " + "; ".join(errors[:15]))
    context = DocumentContext.from_quotation_and_revision(q, rev, items, cust)
    from pathlib import Path
    existing = docs_repo.get_latest_for_revision(rev.id, "docx")
    if existing and Path(existing["file_path"]).is_file():
        data = Path(existing["file_path"]).read_bytes()
        import io
        from docx import Document
        renderer_id = ("nirmaan-commercial-v10" if context.manual_commercial.get("format_version",2)>=3 else "nirmaan-commercial-v2") if context.manual_commercial else "nirmaan-commercial-v1"
        if context.manual_miscellaneous: renderer_id = "nirmaan-miscellaneous-v1"
        renderer_matches = (q.quotation_format != "commercial" and not context.manual_miscellaneous) or Document(io.BytesIO(data)).core_properties.identifier == renderer_id
        if q.quotation_format == "plant_equipment" and context.plant_data.get("plant_review"):
            renderer_matches = Document(io.BytesIO(data)).core_properties.identifier in {"nirmaan-plant-reference-173-v1", "nirmaan-plant-reference-173-v2"}
        if renderer_matches and hashlib.sha256(data).hexdigest() == existing["checksum"]:
            return {"document_id": existing["id"], "revision_id": rev.id,
                    "filename": existing["file_name"], "file_path": existing["file_path"],
                    "file_size": len(data), "checksum": existing["checksum"], "bytes": data, "context": context}
    docx_bytes = generate_docx_bytes(context)

    customer_name = context.customer.get("company_name") or "Client"
    filename = generate_quotation_filename(context.quotation_number, customer_name, rev.revision_number, "docx", subject=context.subject, quotation_date=context.quotation_date, customer_count=int(rev.get_snapshot().get("customer_quotation_count", 1)))
    from storage.paths import quotation_outward_path
    rel_path = quotation_outward_path(context, filename)

    stored_path = default_storage.save(rel_path, docx_bytes)
    file_size = len(docx_bytes)
    checksum = hashlib.sha256(docx_bytes).hexdigest()

    doc_id = docs_repo.record_document(
        quotation_id=q.id,
        revision_id=rev.id,
        doc_type="docx",
        file_name=filename,
        file_path=stored_path,
        file_size=file_size,
        checksum=checksum,
        generated_by=actor.id,
    )

    # Update quotation status to Generated if it was Draft
    if q.status == "Draft":
        quotations_repo.update_status(q.id, "Generated", updated_by=actor.id)

    audit_log.record(
        "quotation_generated_docx",
        actor.id,
        entity="quotation",
        entity_id=q.id,
        details={"revision_number": rev.revision_number, "filename": filename},
    )

    return {
        "document_id": doc_id,
        "revision_id": rev.id,
        "filename": filename,
        "file_path": stored_path,
        "file_size": file_size,
        "checksum": checksum,
        "bytes": docx_bytes,
        "context": context,
    }
