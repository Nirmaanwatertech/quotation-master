from __future__ import annotations

import streamlit as st

from database.repositories import generated_documents as docs_repo, revisions as revisions_repo
from documents.context import DocumentContext
from documents.docx_export import export_quotation_docx
from documents.pdf_export import export_quotation_pdf
from documents.preview import render_document_preview
from models.user import User
from services.quotations import get_quotation_bundle


def render(user: User) -> None:
    qid = st.session_state.get("view_quotation_id") or st.session_state.get("edit_quotation_id")
    if not qid:
        st.session_state["page"] = "quotation_history"
        st.rerun()

    rev_num = st.session_state.get("view_revision_number")

    try:
        bundle = get_quotation_bundle(qid, rev_num, actor=user)
    except Exception as e:
        st.error(f"Error loading quotation: {e}")
        if st.button("Back to History"):
            st.session_state["page"] = "quotation_history"
            st.rerun()
        return

    q = bundle["quotation"]
    rev = bundle["revision"]
    items = bundle["items"]
    cust = bundle["customer"]

    if st.session_state.get("active_pdf_rev") != rev.id:
        st.session_state.pop("active_pdf_bytes", None)
    if rev.revision_number != q.current_revision_number:
        st.info("This is a historical revision. A newer saved revision exists.")
    context = DocumentContext.from_quotation_and_revision(q, rev, items, cust)

    if q.quotation_format == "plant_equipment":
        from ui.screens.plant_preview import render as render_plant_preview
        return render_plant_preview(user, bundle, context)

    from services.permissions import has_permission
    if has_permission(user, "quotation.approve"):
        with st.expander("Admin verification before sending"):
            comments = st.text_area("Review comments")
            result = st.selectbox("Review status", ["approved", "rejected", "revision_requested"])
            if st.button("Record review"):
                from services.approvals import review_revision
                review_revision(user, q.id, rev.id, result, comments)
                st.success("Reviewer and revision recorded.")
    from pathlib import Path
    if not context.template_path or not Path(context.template_path).is_file():
        st.warning("City template is missing. Configure the approved shared letterhead before final issue.")
    if not context.seal_path or not Path(context.seal_path).is_file():
        st.warning("Matching city seal is missing. Configure it before final issue.")
    # Top Toolbar
    col_back, col_revs, col_docx, col_pdf, col_edit = st.columns([1, 1.2, 1.2, 1.2, 1])

    with col_back:
        if st.button("← History"):
            st.session_state["page"] = "quotation_history"
            st.rerun()

    with col_revs:
        all_revs = revisions_repo.list_for_quotation(q.id)
        rev_opts = {r.revision_number: f"Revision {r.revision_number}" for r in all_revs}
        cur_selected = st.selectbox(
            "Revision",
            list(rev_opts.keys()),
            format_func=lambda r: rev_opts[r],
            index=list(rev_opts.keys()).index(rev.revision_number) if rev.revision_number in rev_opts else 0,
            label_visibility="collapsed",
        )
        if cur_selected != rev.revision_number:
            st.session_state["view_revision_number"] = cur_selected
            st.rerun()

    renderer_id = ("commercial-v10" if context.manual_commercial.get("format_version",2)>=3 else "commercial-v2") if context.manual_commercial else "commercial-v1"
    if context.manual_miscellaneous: renderer_id = "miscellaneous-v1"
    with col_docx:
        # Pre-export or generate DOCX on demand
        if "cached_docx_bytes" not in st.session_state or st.session_state.get("cached_docx_rev") != rev.id or st.session_state.get("cached_docx_renderer") != renderer_id:
            try:
                docx_res = export_quotation_docx(user, q.id, rev.revision_number)
            except ValueError as exc:
                st.error(str(exc))
                return
            st.session_state["cached_docx_bytes"] = docx_res["bytes"]
            st.session_state["cached_docx_name"] = docx_res["filename"]
            st.session_state["cached_docx_rev"] = rev.id
            st.session_state["cached_docx_renderer"] = renderer_id

        st.download_button(
            "📥 Download DOCX",
            data=st.session_state["cached_docx_bytes"],
            file_name=st.session_state["cached_docx_name"],
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            type="primary",
            use_container_width=True,
        )

    with col_pdf:
        if st.button("📥 Generate & Download PDF", use_container_width=True):
            with st.spinner("Converting document via LibreOffice..."):
                pdf_res = export_quotation_pdf(user, q.id, rev.revision_number)
                if not pdf_res["success"]:
                    st.warning(pdf_res["error"])
                else:
                    st.session_state["active_pdf_rev"] = rev.id
                    st.session_state["active_pdf_bytes"] = pdf_res["bytes"]
                    st.session_state["active_pdf_name"] = pdf_res["filename"]
                    st.rerun()

        if "active_pdf_bytes" in st.session_state:
            st.download_button(
                "⬇️ Click to Save PDF",
                data=st.session_state["active_pdf_bytes"],
                file_name=st.session_state["active_pdf_name"],
                mime="application/pdf",
                type="secondary",
                use_container_width=True,
            )

    with col_edit:
        if st.button("✏️ Edit Quotation", use_container_width=True):
            st.session_state["edit_quotation_id"] = q.id
            st.session_state["edit_revision_number"] = rev.revision_number
            st.session_state["page"] = "quotation_editor"
            st.rerun()

    st.write("")

    # Render Document Preview
    if "active_pdf_bytes" in st.session_state:
        from ui.components.pdf_pages import show_pdf_pages
        show_pdf_pages(st.session_state["active_pdf_bytes"])
    else:
        st.caption("Content preview only. Generate PDF to preview the converted DOCX layout.")
        render_document_preview(context)
