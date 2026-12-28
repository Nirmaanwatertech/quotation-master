"""Plant-only Page 1 controls."""
from services.names import company_name, person_name
import streamlit as st
from datetime import date
from services.pe_cover import initialize_cover, update_standard, reference, financial_year, cover_errors, today
from services.text_formatting import format_volume_units
from ai.pe_proofreading import proofread, word_diff


def _passage_changed():
    draft = st.session_state["pe_draft"]
    draft["introduction"] = st.session_state["pe_passage"]
    draft["pe_passage_edited"] = True
    st.session_state.pop("pe_proofreading", None)


def _mode_changed():
    draft = st.session_state["pe_draft"]
    draft["pe_passage_mode"] = st.session_state["pe_passage_mode"]
    draft["pe_passage_edited"] = False
    draft["introduction"] = ""
    update_standard(draft)
    st.session_state["pe_passage"] = draft["introduction"]
    st.session_state.pop("pe_proofreading", None)


def render_cover(snapshot):
    initialize_cover(snapshot)
    st.markdown("#### Page 1 — Cover letter")
    snapshot["date"] = st.date_input("Quotation Date", value=date.fromisoformat(snapshot["date"][:10]), key="pe_quotation_date").isoformat()
    snapshot["pe_quote_no"] = st.text_input("Quotation no.", value=snapshot["pe_quote_no"], key="pe_quote_no")
    st.caption("Use the serial allocated in the Quotation Master Excel file and announce it in the WhatsApp team group before use. Enter only the serial, e.g. 005; the NWTS prefix and financial year are automatic.")
    if not snapshot["pe_quote_no"].strip(): st.error("Quotation no. is required.")
    st.text_input("Financial year (automatic)", value=financial_year(snapshot["date"]), disabled=True)
    try:
        snapshot["quotation_number"] = reference(snapshot)
        st.caption("Reference: " + snapshot["quotation_number"])
    except ValueError as exc:
        st.error(str(exc))
    customer = snapshot.setdefault("customer", {})
    for field, label, key, multiline in [
        ("company_name", "Client name", "pe_client_name", False),
        ("address", "Client address", "pe_client_address", True),
        ("site_location", "Site", "pe_site", False),
        ("contact_person", "Kind Attn.", "pe_attention", False),
    ]:
        widget = st.text_area if multiline else st.text_input
        customer[field] = widget(label, value=customer.get(field, ""), key=key)
        if field in ("company_name", "contact_person"):
            customer[field] = (company_name if field == "company_name" else person_name)(customer[field])
        if field == "company_name" and not customer[field].strip(): st.error("Client name is required.")
    customer["omit_site"] = not bool(customer["site_location"].strip())
    raw = snapshot.get("plant_name") or snapshot.get("subject", "")
    snapshot["subject"] = format_volume_units(st.text_input("Subject / Plant / Equipment Name", value=raw, key="pe_manual_subject_input").strip())
    snapshot["plant_name"] = snapshot["subject"]
    if not snapshot["subject"].strip(): st.error("Subject is required.")
    snapshot["pe_greeting"] = st.text_input("Greeting", value=snapshot["pe_greeting"], key="pe_greeting")
    snapshot["pe_passage_mode"] = st.radio("Passage", ["Standard passage", "Write my own"],
        index=0 if snapshot["pe_passage_mode"] == "Standard passage" else 1,
        key="pe_passage_mode", on_change=_mode_changed)
    update_standard(snapshot)
    if not snapshot["pe_passage_edited"] or "pe_passage" not in st.session_state:
        st.session_state["pe_passage"] = snapshot["introduction"]
    snapshot["introduction"] = st.text_area("Cover passage",
        key="pe_passage", height=240, on_change=_passage_changed)
    if not snapshot["introduction"].strip(): st.error("Passage is required.")
    if snapshot["pe_passage_edited"]:
        if st.button("Reset to standard passage", key="pe_reset_passage"):
            snapshot.update(pe_passage_mode="Standard passage", pe_passage_edited=False)
            update_standard(snapshot)
            # Clear on the next rerun to avoid changing an instantiated widget.
            st.session_state["pe_cover_reset_pending"] = True
            st.rerun()
    if st.button("Check spelling & grammar", key="pe_check_grammar"):
        with st.spinner("Checking your passage…"):
            st.session_state["pe_proofreading"] = proofread(snapshot["introduction"])
    suggestion = st.session_state.get("pe_proofreading")
    if suggestion:
        if not suggestion["success"]:
            st.info(suggestion["message"])
        elif suggestion["original"] != snapshot["introduction"]:
            st.info("Passage changed. Run the grammar check again.")
        elif suggestion["corrected"] == suggestion["original"]:
            st.success("No mistakes found")
        else:
            st.markdown(word_diff(suggestion["original"], suggestion["corrected"]), unsafe_allow_html=True)
            accept, keep = st.columns(2)
            if accept.button("Accept changes", key="pe_accept_grammar"):
                snapshot["introduction"] = suggestion["corrected"]
                snapshot["pe_passage_edited"] = True
                st.session_state["pe_cover_accept_pending"] = suggestion["corrected"]
                st.session_state.pop("pe_proofreading", None)
                st.rerun()
            if keep.button("Keep mine", key="pe_keep_grammar"):
                st.session_state.pop("pe_proofreading", None)
                st.rerun()
    snapshot["add_image"] = st.radio("Photo", ["No", "Yes"], index=1 if snapshot.get("add_image") else 0,
                                      key="pe_add_image_radio", horizontal=True) == "Yes"
    if snapshot["add_image"]:
        from ui.components.plant_review import render_image
        render_image(snapshot)
    errors = cover_errors(snapshot)
    for key in ["photo"]:
        if key in errors: st.error(errors[key])
    st.caption("Blank lines in the passage start new paragraphs. Preview updates after you leave a field.")
