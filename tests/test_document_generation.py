import pytest

from documents.builder import generate_docx_bytes
from documents.context import DocumentContext
from documents.filenames import generate_quotation_filename, sanitize_filename_part
from models.quotation import Quotation
from models.revision import QuotationRevision
from services.validation import validate_quotation_for_generation


def test_filename_sanitization():
    safe_name = sanitize_filename_part("NWT/MUM/2026-27/0001")
    assert "/" not in safe_name
    assert "\\" not in safe_name

    assert generate_quotation_filename("NWTS/26_27/230", "Apollo Hospital", 0, "docx",
        subject="Quotation for RO Spare", quotation_date="15/12/2026") == "Quotation (230) RO Spare - Apollo Hospital (15-12-2026).docx"
    assert generate_quotation_filename("NWTS/26_27/230", "Apollo Hospital", 2, "pdf",
        subject="RO Spare", quotation_date="2026-12-15") == "Quotation (230) RO Spare - Apollo Hospital (15-12-2026) R2.pdf"
    assert generate_quotation_filename("NWTS/26_27/005", "A/B: Pharma", 0, "docx") == "Quotation (005) A-B- Pharma.docx"


def test_document_context_and_docx_generation():
    q = Quotation(
        id=1,
        quotation_number="NWT/MUM/2026-27/0001",
        quotation_format="plant_equipment",
        city="mumbai",
        customer_id=1,
        subject="RO Plant 5000 LPH",
    )
    rev = QuotationRevision(
        id=1,
        quotation_id=1,
        revision_number=0,
        snapshot_data="{}",
    )

    ctx = DocumentContext.from_quotation_and_revision(q, rev, [])
    assert ctx.quotation_number == "NWT/MUM/2026-27/0001"
    assert ctx.city_label == "Mumbai"

    docx_bytes = generate_docx_bytes(ctx)
    assert len(docx_bytes) > 10000
    assert docx_bytes.startswith(b"PK\x03\x04")


def test_validation_checklist():
    q = Quotation(
        id=1,
        quotation_number="NWT/MUM/2026-27/0001",
        quotation_format="plant_equipment",
        city="mumbai",
        customer_id=1,
    )
    rev = QuotationRevision(
        id=1,
        quotation_id=1,
        revision_number=0,
        snapshot_data="{}",
    )

    bundle = {
        "quotation": q,
        "revision": rev,
        "items": [],
        "snapshot": {
            "customer": {"company_name": "Test Co"},
            "terms": [{"title": "Payment", "text": "30% adv"}],
            "signatory": {"name": "Signatory Name"},
        },
    }

    warnings = validate_quotation_for_generation(bundle)
    assert not any("mandatory" in w for w in warnings)
