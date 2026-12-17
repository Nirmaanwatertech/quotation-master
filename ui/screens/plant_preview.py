"""Read-only Plant draft preview from the same DOCX renderer used for export."""

import tempfile
from pathlib import Path
import streamlit as st

from documents.filenames import generate_quotation_filename
from documents.builder import generate_docx_bytes
from documents.pdf_export import convert_docx_to_pdf_libreoffice
from documents.pe_export import export_quotation_docx, export_quotation_pdf
from services.pe_validation import validate_quotation_for_generation
from services.permissions import has_permission


@st.cache_data(show_spinner=False, max_entries=12)
def preview_pdf(docx_bytes):
    with tempfile.TemporaryDirectory(prefix="plant-preview-") as folder:
        p = Path(folder) / "preview.docx"
        p.write_bytes(docx_bytes)
        result = convert_docx_to_pdf_libreoffice(str(p), folder)
        return Path(result).read_bytes() if result else None


def render(user, bundle, context):
    from documents.renderer_version import plant_renderer_version
    renderer_version = plant_renderer_version()
    if st.session_state.get('pe_generated_renderer_version') != renderer_version:
        st.session_state.pop('pe_generated_docx', None)
        st.session_state.pop('pe_generated_pdf', None)
        st.session_state['pe_generated_renderer_version'] = renderer_version
    q = bundle["quotation"]
    rev = bundle["revision"]
    st.markdown("### Plant & Equipment Quotation Preview")
    st.caption(
        f"{q.quotation_number} · Revision {rev.revision_number} · Read-only saved draft"
    )
    c1, c2, c3, c4 = st.columns(4)
    if c1.button("← History", key="pe_preview_history"):
        st.session_state["page"] = "quotation_history"
        st.rerun()
    if c2.button(
        "Edit Draft",
        key="pe_preview_edit",
        disabled=not (
            has_permission(user, "quotation.edit_all")
            or (q.created_by == user.id and has_permission(user, "quotation.edit_own"))
        ),
    ):
        st.session_state.update(
            edit_quotation_id=q.id,
            edit_revision_number=rev.revision_number,
            page="quotation_editor",
        )
        st.rerun()
    errors = validate_quotation_for_generation(bundle)
    if errors:
        st.warning(
            f"Final export blocked: {len(errors)} review or validation item(s) pending. Draft preview remains available."
        )
        with st.expander("Mandatory items"):
            for error in errors:
                st.write("• " + error)
    if has_permission(user, "quotation.download"):
        try:
            st.download_button(
                "Download Draft DOCX",
                generate_docx_bytes(context),
                file_name=generate_quotation_filename(context.quotation_number, context.customer.get("company_name", ""),
                    rev.revision_number, "docx", subject=context.subject, quotation_date=context.quotation_date),
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                key="pe_saved_draft_docx",
                on_click="ignore",
            )
        except Exception as exc:
            st.error(f"Could not create DOCX: {exc}")
    downloadable = not errors and has_permission(user, "quotation.download")
    if c3.button("Generate DOCX", disabled=not downloadable, key="pe_preview_docx"):
        try:
            st.session_state["pe_generated_docx"] = (
                rev.id,
                export_quotation_docx(user, q.id, rev.revision_number),
            )
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))
    if c4.button("Generate PDF", disabled=not downloadable, key="pe_preview_pdf"):
        try:
            result = export_quotation_pdf(user, q.id, rev.revision_number)
            if result["success"]:
                st.session_state["pe_generated_pdf"] = (rev.id, result)
            else:
                st.warning(result["error"])
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))
    for kind in ["docx", "pdf"]:
        saved = st.session_state.get("pe_generated_" + kind)
        if downloadable and saved and saved[0] == rev.id:
            result = saved[1]
            st.download_button(
                "Download " + kind.upper(),
                result["bytes"],
                file_name=result["filename"],
                key="pe_download_" + kind,
            )
    # Preserve the application's existing administrator approval workflow.
    if has_permission(user, "quotation.approve"):
        with st.expander("Admin verification before sending"):
            comments = st.text_area("Review comments", key="pe_preview_comments")
            status = st.selectbox(
                "Review status",
                ["approved", "rejected", "revision_requested"],
                key="pe_preview_status",
            )
            if st.button("Record review", key="pe_preview_record"):
                from services.approvals import review_revision

                review_revision(user, q.id, rev.id, status, comments)
                st.success("Reviewer and revision recorded.")
    with st.spinner("Rendering saved draft through DOCX and PDF…"):
        try:
            pdf = preview_pdf(generate_docx_bytes(context))
        except Exception:
            pdf = None
    from documents.preview import render_document_preview

    if pdf:
        st.caption(
            "Layout preview of the generated DOCX converted to PDF. Pending approvals remain draft-only."
        )
        from ui.editors.miscellaneous import _pdf_page_images

        pv_tab1, pv_tab2 = st.tabs(["📑 Converted PDF Pages", "📄 Live Document Format"])
        with pv_tab1:
            for i, page in enumerate(_pdf_page_images(pdf), 1):
                st.image(page, caption=f"Page {i}", use_container_width=True)
        with pv_tab2:
            render_document_preview(context)
    else:
        render_document_preview(context)
