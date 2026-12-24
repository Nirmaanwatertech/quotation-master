from __future__ import annotations

import streamlit as st

from extraction.pe_pipeline import run_extraction_pipeline
from models.user import User
from quotation_formats.registry import get_format_handler
from services.quotations import create_new_quotation


def render(user: User) -> None:
    city = st.session_state.get("new_q_city")
    if city not in {"mumbai", "ahmedabad"}:
        st.warning("Select the issuing office (Mumbai or Ahmedabad) first.")
        if st.button("Back to Create New Quotation"):
            st.session_state["page"] = "new_quotation"
            st.rerun()
        st.stop()
    q_format = st.session_state.get("new_q_format", "plant_equipment")

    from ui.components.pe_steps import render_steps
    render_steps(1)
    st.markdown("### Vendor Quotation Upload")
    st.caption(
        f"Creating **Plant & Equipment** quotation for **{city.title()} Office** from vendor document."
    )

    st.info(
        "Supported formats: **PDF, DOCX, PNG, JPG, JPEG**. "
        "Word files are read directly, including formatting and complete table cells. "
        "Component lists, plant specification tables and itemised quotations are supported. "
        "You will see the original vendor pages and source blocks; OCR is used only for scanned pages/images. "
        "Mixed component/price tables include a technical copy for selection. Enter your selling prices separately."
    )

    uploaded_file = st.file_uploader(
        "Choose Vendor Quotation File",
        type=["pdf", "docx", "png", "jpg", "jpeg"],
        key="vendor_file_input",
    )

    c1, c2 = st.columns([1.5, 1])
    with c1:
        if uploaded_file is not None:
            if st.button("🚀 Process & Extract Quotation Data", type="primary", use_container_width=True):
                with st.spinner("Reading source blocks and rendering original vendor pages…"):
                    file_bytes = uploaded_file.read()
                    res = run_extraction_pipeline(uploaded_file.name, file_bytes)

                    if not res.get("success"):
                        st.error(res.get("error", "Extraction failed."))
                    else:
                        st.session_state.pop("pe_vendor_return_quotation_id", None)
                        st.session_state["extraction_result"] = res
                        st.session_state["page"] = "extraction_review"
                        st.rerun()

    with c2:
        if st.button("Skip Upload & Enter Manually", use_container_width=True):
            handler = get_format_handler(q_format)
            init_snap = handler.default_snapshot()
            init_snap["equipment"] = handler.default_equipment()
            init_snap["pricing_items"] = handler.default_pricing()
            q, rev = create_new_quotation(
                user,
                quotation_format=q_format,
                city=city,
                initial_snapshot=init_snap,
            )
            st.session_state["edit_quotation_id"] = q.id
            st.session_state["page"] = "quotation_editor"
            st.rerun()

    retained = st.session_state.get("extraction_result", {}).get("pe_vendor_document")
    if retained and st.button("Return to retained vendor preview", key="pe_vendor_resume"):
        st.session_state["page"] = "extraction_review"
        st.rerun()
    st.write("")
    if st.button("← Back to Format Selection"):
        st.session_state["page"] = "new_quotation"
        st.rerun()
