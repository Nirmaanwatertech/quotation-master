"""Multi-tab interactive quotation editor for Plant & Equipment format."""

from __future__ import annotations

import copy
import hashlib
import json
from html import escape
import tempfile
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import streamlit as st

from config.settings import cities
from documents.builder import generate_docx_bytes
from documents.context import DocumentContext
from documents.pdf_export import convert_docx_to_pdf_libreoffice
from documents.pe_export import export_quotation_docx, export_quotation_pdf
from models.user import User
from quotation_formats.plant_equipment_defaults import (
    DEFAULT_CLOSING_INFO,
    STANDARD_AGREEMENT_TERMS,
    STANDARD_COMMERCIAL_TERMS,
    build_fixed_introduction,
    normalize_subject_and_plant_name,
)
from services.calculations import amount_in_words_inr, format_inr, to_decimal, calculate_line_item
from services.permissions import has_permission
from services.plant_review import initialize, sync
from services.pe_quotations import save_quotation_draft as _save_plant_draft
from services.pe_validation import validate_quotation_for_generation
from ui.components import (
    render_ai_language_enhancer,
    render_customer_form,
    render_quotation_header,
    render_signatory_picker,
    render_technical_form,
)
from ui.components.plant_review import (
    render_blocks,
    render_costing,
    render_rows,
    render_source_review,
    render_water,
)
from ui.editors.miscellaneous import _pdf_page_images


def _live_plant_pdf_preview(context: DocumentContext) -> tuple[bytes | None, list[bytes]]:
    """Renders DOCX and converts to PDF page images for browser-compatible live preview."""
    try:
        docx_bytes = generate_docx_bytes(context)
        with tempfile.TemporaryDirectory(prefix="pe-live-prev-") as folder:
            src = Path(folder) / "quotation.docx"
            src.write_bytes(docx_bytes)
            pdf_path = convert_docx_to_pdf_libreoffice(str(src), folder)
            if pdf_path and Path(pdf_path).is_file():
                pdf_bytes = Path(pdf_path).read_bytes()
                pages = _pdf_page_images(pdf_bytes)
                return pdf_bytes, pages
    except Exception:
        pass
    return None, []


def save_quotation_draft(**kwargs):
    try:
        return _save_plant_draft(**kwargs)
    except ValueError as exc:
        st.error(str(exc))
        return None


def _apply_commercial_preset(uid: str) -> None:
    preset = st.session_state.get(f"pe_ct_pre_{uid}")
    if preset and preset != "(Custom)":
        st.session_state[f"pe_ct_txt_{uid}"] = preset


def render_plant_equipment_editor(actor: User, bundle: dict[str, Any]) -> None:
    """Complete interactive editor for Plant & Equipment quotation."""
    q = bundle["quotation"]
    rev = bundle["revision"]
    items = bundle["items"]
    cust = bundle["customer"]
    identity = (q.id, rev.id)

    if st.session_state.get("pe_draft_identity") != identity:
        st.session_state["pe_draft"] = copy.deepcopy(bundle["snapshot"])
        st.session_state["pe_draft_identity"] = identity

    snapshot = st.session_state["pe_draft"]
    resume = st.session_state.pop('plant_vendor_workspace_resume', None)
    if resume and resume['qid'] == q.id:
        st.session_state['pe_pick_workspace_qid'] = q.id
        st.session_state['pe_pick_workspace_mode'] = resume['mode']
        st.session_state['pe_pick_saved'] = resume.get('notice', True)
    source_path = snapshot.get("source_reference")
    if not snapshot.get("pe_vendor_document") and source_path and Path(source_path).is_file():
        if st.button("Open vendor quotation preview & select content", key="pe_load_vendor_preview"):
            from extraction.pe_pipeline import run_extraction_pipeline
            with st.spinner("Preparing original vendor pages and complete source blocks…"):
                result = run_extraction_pipeline(Path(source_path).name, Path(source_path).read_bytes())
            if result.get("success"):
                snapshot["pe_vendor_document"] = result["pe_vendor_document"]
                st.session_state["pe_pick_workspace_qid"] = q.id
                st.session_state["pe_pick_workspace_mode"] = "pick"
                st.rerun()
            else:
                st.error(result.get("error", "Could not prepare the source preview."))
    if st.session_state.pop("pe_cover_reset_pending", False):
        st.session_state.pop("pe_passage", None)
        st.session_state["pe_passage_mode"] = "Standard passage"
    if accepted_passage := st.session_state.pop("pe_cover_accept_pending", None):
        st.session_state["pe_passage"] = accepted_passage
    for widget_key, value in st.session_state.pop("pe_pending_language", {}).items():
        st.session_state[widget_key] = value
    initialize(snapshot)

    from services.plant_content import repair_candidates, repair_vendor_terms, SECTION_NAMES
    candidates = repair_candidates(snapshot)
    if candidates:
        with st.expander("Repair vendor-imported terms", expanded=True):
            st.warning("Vendor agreement/condition entries belong in internal source review. Review this repair before saving a new revision.")
            st.dataframe([{"Section": key, "Heading": row.get("title"), "Text": row.get("text")} for key, row in candidates], hide_index=True)
            reason = st.text_input("Repair reason", value="Separate vendor references from Nirmaan customer terms", key="pe_repair_reason")
            eligible = q.status == "Draft" and rev.revision_number == q.current_revision_number
            if not eligible:
                st.info("Repair is available on the latest Draft only. Create a draft revision for an approved or generated quotation.")
            if st.button("Apply repair to editable draft", key="pe_repair_apply", disabled=not eligible):
                try:
                    repaired = repair_vendor_terms(snapshot, actor.id, reason)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    for key in list(st.session_state):
                        if key.startswith(("pe_ct_", "pe_at_", "pe_preview_")):
                            st.session_state.pop(key, None)
                    st.session_state["pe_draft"] = repaired
                    st.rerun()

    # Ensure reference terms defaults if missing
    if "commercial_terms" not in snapshot:
        snapshot["commercial_terms"] = copy.deepcopy(
            snapshot.get("terms") or STANDARD_COMMERCIAL_TERMS
        )
    if "agreement_terms" not in snapshot:
        snapshot["agreement_terms"] = copy.deepcopy(STANDARD_AGREEMENT_TERMS)
    if "add_commercial_terms" not in snapshot:
        snapshot["add_commercial_terms"] = True
    if "add_agreement_terms" not in snapshot:
        snapshot["add_agreement_terms"] = True
    if "add_image" not in snapshot:
        snapshot["add_image"] = bool(
            snapshot.get("plant_image") and snapshot["plant_image"].get("path")
        )

    from services.pe_cover import initialize_cover
    initialize_cover(snapshot)
    if snapshot.get('pe_vendor_document'):
        # Vendor-based quotations always use the step workspace (Pick → Edit → Page 1 → Price → Agreement → Download).
        if st.session_state.get('pe_pick_workspace_qid') != q.id:
            st.session_state['pe_pick_workspace_qid'] = q.id
            st.session_state.setdefault('pe_pick_workspace_mode', 'pick')
        from ui.components.pe_pick_workspace import render_workspace
        render_workspace(actor, bundle, snapshot)
        return
    last_saved = snapshot.get("last_saved_at", "")
    display_q = copy.copy(q)
    display_q.quotation_number = snapshot.get("quotation_number") if snapshot.get("pe_quote_no") else "Plant & Equipment Draft"
    render_quotation_header(display_q, rev, last_saved)

    st.info("Edit vendor technical content on the left and see the quotation on the right. "
            "Vendor pages are rebuilt in the Nirmaan format; check the original source for missing content. "
            "The opening uses your new template. Pricing, commercial terms and agreement/closing keep their current layout until the next review stages.")
    edit_column, preview_column = st.columns([1.15, 1], gap="large")
    with edit_column:
        with st.expander("Vendor source and where to edit"):
            st.markdown(
                "- **Technical Details:** choose sections, edit design/process and water data.\n"
                "- **Equipment BOM:** edit specifications and quantities, remove or reorder individual items.\n"
                "- **Scope Boundaries:** edit client responsibilities, inclusions and exclusions.\n"
                "- **Custom Sections:** add vendor content the extraction missed.\n"
                "- **Review & Validate:** compare vendor original, suggested wording and final values."
            )
            source_path = snapshot.get("source_reference")
            if source_path and Path(source_path).is_file() and has_permission(actor, "quotation.download"):
                st.download_button("Download original vendor quotation", Path(source_path).read_bytes(),
                                   file_name=Path(source_path).name, key="pe_editor_vendor_source", on_click="ignore")
            st.json(snapshot.get("plant_review", {}).get("original_extraction", {}), expanded=False)
        tabs = st.tabs([
            "1. Customer & Opening",
            "2. Technical Details",
            "3. Equipment BOM",
            "4. Scope Boundaries",
            "5. Pricing Schedule",
            "6. Commercial Terms",
            "7. Agreement Terms",
            "8. Custom Sections",
            "9. Signatory & Closing",
            "10. Review & Validate",
        ])

        # -------------------------------------------------------------------------
        # TAB 1: Customer & Opening
        # -------------------------------------------------------------------------
        with tabs[0]:
            from ui.components.pe_cover import render_cover
            render_cover(snapshot)

        # -------------------------------------------------------------------------
        # TAB 2: Technical Details
        # -------------------------------------------------------------------------
        with tabs[1]:
            with st.expander("Choose vendor sections to include from page 2 onwards", expanded=True):
                selection = snapshot.setdefault("section_selection", {})
                for section_key, label in SECTION_NAMES.items():
                    setting = selection.setdefault(section_key, {"included": True, "reason": ""})
                    setting["included"] = st.checkbox(label, value=setting["included"], key="pe_section_" + section_key)
                    if not setting["included"]:
                        setting["reason"] = st.text_input("Reason for excluding " + label, value=setting.get("reason", ""), key="pe_section_reason_" + section_key)
            current_tech = snapshot.get("technical", {})
            updated_tech = render_technical_form(current_tech, structured_water=True)
            snapshot["technical"] = updated_tech
            render_water(snapshot)

        # -------------------------------------------------------------------------
        # TAB 3: Equipment BOM
        # -------------------------------------------------------------------------
        with tabs[2]:
            if "equipment" not in snapshot:
                snapshot["equipment"] = [
                    it.to_dict() if hasattr(it, "to_dict") else dict(it)
                    for it in items
                    if getattr(it, "item_type", "") == "equipment"
                ]
            updated_equip = render_rows(snapshot, "equipment", "Equipment Technical Specifications")

        # -------------------------------------------------------------------------
        # TAB 4: Scope Boundaries
        # -------------------------------------------------------------------------
        with tabs[3]:
            st.markdown("#### Scope of Supply & Civil Overview")
            scope = dict(snapshot.get("scope", {}))

            c_sc1, c_sc2 = st.columns(2)
            with c_sc1:
                scope["scope_of_supply"] = st.text_area(
                    "Scope of Supply",
                    value=scope.get("scope_of_supply", ""),
                    height=100,
                    key="pe_scope_supply",
                )
                accepted = render_ai_language_enhancer("Scope of Supply", scope["scope_of_supply"], key_prefix="pe_ai_supply")
                if accepted is not None:
                    st.session_state["pe_pending_language"] = {"pe_scope_supply": accepted}
                    st.rerun()

                scope["inclusions"] = st.text_area(
                    "Technical Inclusions",
                    value=scope.get("inclusions", ""),
                    height=100,
                    key="pe_inclusions",
                )
                accepted = render_ai_language_enhancer("Technical Inclusions", scope["inclusions"], key_prefix="pe_ai_incl")
                if accepted is not None:
                    st.session_state["pe_pending_language"] = {"pe_inclusions": accepted}
                    st.rerun()

            with c_sc2:
                scope["exclusions"] = st.text_area(
                    "Explicit Exclusions",
                    value=scope.get("exclusions", ""),
                    height=100,
                    key="pe_exclusions",
                )
                scope["customer_scope"] = st.text_area(
                    "Customer Scope / Site Obligations",
                    value=scope.get("customer_scope", ""),
                    height=100,
                    key="pe_cust_scope",
                )
                scope["installation_commissioning"] = st.text_area(
                    "Installation & Commissioning Supervision Scope",
                    value=scope.get("installation_commissioning", ""),
                    height=100,
                    key="pe_inst_comm",
                )

            scope["supplier_notes"] = st.text_area(
                "Supplier Limitations & Battery Limits",
                value=scope.get("supplier_notes", ""),
                key="pe_supplier_notes",
            )
            snapshot["scope"] = scope
            render_rows(snapshot, "client_rows", "Client Scope Civil Rows")

        # -------------------------------------------------------------------------
        # TAB 5: Pricing Schedule
        # -------------------------------------------------------------------------
        with tabs[4]:
            if "editor_pricing_items" in st.session_state:
                pricing_items = st.session_state["editor_pricing_items"]
            else:
                pricing_items = snapshot.get("pricing_items", [])
                if not pricing_items:
                    pricing_items = [
                        it.to_dict() if hasattr(it, "to_dict") else dict(it)
                        for it in items
                        if getattr(it, "item_type", "") == "pricing" or (isinstance(it, dict) and it.get("item_type") == "pricing")
                    ]
                if not pricing_items:
                    # Default single pricing item
                    pricing_items = [{
                        "uid": uuid.uuid4().hex,
                        "sr_no": 1,
                        "item_type": "pricing",
                        "item_name": snapshot.get("plant_name") or "Water Treatment System",
                        "description": "",
                        "quantity": 1,
                        "rate": "0.00",
                        "amount": "0.00",
                    }]
                st.session_state["editor_pricing_items"] = pricing_items

            snapshot["pricing_items"] = pricing_items
            render_costing(snapshot, actor)

            st.markdown("##### Customer Selling Price Schedule")
            st.caption(
                "Table layout: Sr. No. | Description | Amount. The cell displays bold numeric INR with words centered beneath."
            )

            with st.expander("+ Add Pricing Line Item", expanded=False):
                with st.form("pe_add_pricing_item_form", clear_on_submit=True):
                    c_pi1, c_pi2 = st.columns([3, 1.5])
                    with c_pi1:
                        new_pi_desc = st.text_input("Scope / Description *", placeholder="e.g. MBBR STP (Civil) 130 KLD")
                    with c_pi2:
                        new_pi_amt = st.text_input("Selling Amount (₹) *", value="0.00")
                    if st.form_submit_button("Add Line Item"):
                        if new_pi_desc.strip():
                            pricing_items.append({
                                "uid": uuid.uuid4().hex,
                                "sr_no": len(pricing_items) + 1,
                                "item_type": "pricing",
                                "item_name": new_pi_desc.strip(),
                                "description": new_pi_desc.strip(),
                                "quantity": 1,
                                "rate": new_pi_amt.strip() or "0.00",
                                "amount": new_pi_amt.strip() or "0.00",
                            })
                            snapshot["pricing_items"] = pricing_items
                            st.session_state["editor_pricing_items"] = pricing_items
                            st.rerun()

            # Display and edit line items
            to_delete_idx = None
            for idx, p_item in enumerate(pricing_items):
                p_item.setdefault("uid", uuid.uuid4().hex)
                p_uid = p_item["uid"]
                c_row1, c_row2, c_row3 = st.columns([3, 2, 0.8])
                with c_row1:
                    p_item["description"] = st.text_area(
                        f"#{idx+1} Description",
                        value=p_item.get("description") or p_item.get("item_name") or "",
                        height=68,
                        key=f"pe_pi_{p_uid}_desc",
                    )
                    p_item["item_name"] = p_item["description"]
                with c_row2:
                    cur_amt = p_item.get("rate") or p_item.get("amount") or "0.00"
                    new_amt_str = st.text_input(
                        f"#{idx+1} Unit / Lump-sum Price (₹)",
                        value=str(cur_amt),
                        key=f"pe_pi_{p_uid}_rate",
                    )
                    p_item["amount"] = new_amt_str
                    p_item["rate"] = new_amt_str
                    with st.expander("Quantity, discount & GST"):
                        p_item["quantity"] = st.text_input(
                            "Quantity", value=str(p_item.get("quantity", 1)), key=f"pe_pi_{p_uid}_qty"
                        )
                        p_item["discount_percent"] = st.text_input(
                            "Discount %", value=str(p_item.get("discount_percent") or "0"), key=f"pe_pi_{p_uid}_discount"
                        )
                        p_item["tax_percent"] = st.text_input(
                            "GST % added to total", value=str(p_item.get("tax_percent") or "0"), key=f"pe_pi_{p_uid}_tax"
                        )
                    line = calculate_line_item(p_item["quantity"], new_amt_str, p_item["discount_percent"], p_item["tax_percent"])
                    p_item["amount"] = str(line["taxable_amount"])

                    # Live preview of Amount cell
                    d_amt = line["taxable_amount"]
                    st.caption(f"**Amount Display:** {format_inr(d_amt)}\n\n*({amount_in_words_inr(d_amt)})*")
                with c_row3:
                    st.write("")
                    st.write("")
                    if st.button("🗑️", key=f"pe_pi_{p_uid}_del"):
                        to_delete_idx = idx

            if to_delete_idx is not None:
                pricing_items.pop(to_delete_idx)
                snapshot["pricing_items"] = pricing_items
                st.rerun()

            snapshot["pricing_items"] = pricing_items

        # -------------------------------------------------------------------------
        # TAB 6: Commercial Terms
        # -------------------------------------------------------------------------
        with tabs[5]:
            st.markdown("#### Commercial Terms")
            add_ct_choice = st.radio(
                "Add Commercial Terms?",
                ["No", "Yes"],
                index=1 if snapshot.get("add_commercial_terms", True) else 0,
                horizontal=True,
                key="pe_add_ct_radio",
            )
            snapshot["add_commercial_terms"] = add_ct_choice == "Yes"

            if snapshot["add_commercial_terms"]:
                st.caption("Select standard Nirmaan terms or customize wording. Only selected terms will be rendered.")
                comm_list = snapshot.get("commercial_terms", [])
                if not comm_list:
                    comm_list = copy.deepcopy(STANDARD_COMMERCIAL_TERMS)
                    snapshot["commercial_terms"] = comm_list

                for term in comm_list:
                    term.setdefault("uid", uuid.uuid4().hex)
                    t_uid = term["uid"]
                    c_chk, c_term_body = st.columns([0.8, 4])
                    with c_chk:
                        st.write("")
                        term["selected"] = st.checkbox(
                            "Include",
                            value=term.get("selected", True),
                            key=f"pe_ct_sel_{t_uid}",
                        )
                    with c_term_body:
                        with st.expander(f"**{term.get('title', 'Term')}**", expanded=term["selected"]):
                            term["title"] = st.text_input("Term Name", value=term.get("title", ""), key=f"pe_ct_t_{t_uid}")
                            options = term.get("options") or []
                            if options and len(options) > 1:
                                sel_preset = st.selectbox(
                                    "Preset Option",
                                    ["(Custom)"] + options,
                                    index=options.index(term["text"]) + 1 if term.get("text") in options else 0,
                                    key=f"pe_ct_pre_{t_uid}",
                                    on_change=_apply_commercial_preset,
                                    args=(t_uid,),
                                )

                            term["text"] = st.text_area("Details", value=term.get("text", ""), height=70, key=f"pe_ct_txt_{t_uid}")

                st.divider()
                st.markdown("##### + Add Custom Commercial Term")
                with st.form("pe_add_custom_ct_form", clear_on_submit=True):
                    c_nc1, c_nc2 = st.columns([2, 3])
                    with c_nc1:
                        new_ct_name = st.text_input("Term Name", placeholder="e.g. Inspection")
                    with c_nc2:
                        new_ct_det = st.text_area("Details", placeholder="Commercial term details...", height=68)
                    if st.form_submit_button("Add Custom Term"):
                        if new_ct_name.strip():
                            comm_list.append({
                                "uid": uuid.uuid4().hex,
                                "id": f"custom_{len(comm_list)+1}",
                                "title": new_ct_name.strip(),
                                "text": new_ct_det.strip(),
                                "selected": True,
                                "options": [],
                            })
                            snapshot["commercial_terms"] = comm_list
                            st.rerun()

                snapshot["commercial_terms"] = comm_list
                snapshot["terms"] = comm_list
            else:
                st.info("Commercial Terms will be omitted from the quotation.")

        # -------------------------------------------------------------------------
        # TAB 7: Agreement Terms
        # -------------------------------------------------------------------------
        with tabs[6]:
            st.markdown("#### Agreement Terms & Conditions")
            add_at_choice = st.radio(
                "Add Agreement Terms?",
                ["No", "Yes"],
                index=1 if snapshot.get("add_agreement_terms", True) else 0,
                horizontal=True,
                key="pe_add_at_radio",
            )
            snapshot["add_agreement_terms"] = add_at_choice == "Yes"

            if snapshot["add_agreement_terms"]:
                st.caption(
                    "Standard 10 clauses preloaded from Nirmaan reference format. Displayed as headings followed by body text."
                )
                agr_list = snapshot.get("agreement_terms", [])
                if not agr_list:
                    agr_list = copy.deepcopy(STANDARD_AGREEMENT_TERMS)
                    snapshot["agreement_terms"] = agr_list

                for idx, clause in enumerate(agr_list, 1):
                    clause.setdefault("uid", uuid.uuid4().hex)
                    c_uid = clause["uid"]
                    c_sel, c_body = st.columns([0.8, 4])
                    with c_sel:
                        st.write("")
                        clause["selected"] = st.checkbox(
                            "Include",
                            value=clause.get("selected", True),
                            key=f"pe_at_sel_{c_uid}",
                        )
                    with c_body:
                        with st.expander(f"{idx}. **{clause.get('title', 'Clause')}**", expanded=False):
                            clause["title"] = st.text_input(
                                "Agreement Term Heading",
                                value=clause.get("title", ""),
                                key=f"pe_at_t_{c_uid}",
                            )
                            clause["text"] = st.text_area(
                                "Agreement Term Details",
                                value=clause.get("text", ""),
                                height=100,
                                key=f"pe_at_txt_{c_uid}",
                            )

                st.divider()
                st.markdown("##### + Add Custom Agreement Clause")
                with st.form("pe_add_custom_at_form", clear_on_submit=True):
                    new_at_heading = st.text_input("Agreement Term Heading", placeholder="e.g. Dispute Resolution")
                    new_at_details = st.text_area("Agreement Term Details", placeholder="Clause terms and conditions...", height=90)
                    if st.form_submit_button("Add Custom Clause"):
                        if new_at_heading.strip():
                            agr_list.append({
                                "uid": uuid.uuid4().hex,
                                "id": f"custom_agr_{len(agr_list)+1}",
                                "origin": "User-entered",
                                "title": new_at_heading.strip(),
                                "text": new_at_details.strip(),
                                "selected": True,
                            })
                            snapshot["agreement_terms"] = agr_list
                            st.rerun()

                snapshot["agreement_terms"] = agr_list
            else:
                st.info("Agreement Terms will be omitted from the quotation.")

            st.divider()
            snapshot["project_notes"] = st.text_area(
                "Project Notes (Optional)",
                value=snapshot.get("project_notes", ""),
                key="pe_proj_notes",
            )
            snapshot["optional_offer_text"] = st.text_area(
                "Optional Offers (Separate from Selling Price)",
                value=snapshot.get("optional_offer_text", ""),
                key="pe_opt_offers",
            )

        # -------------------------------------------------------------------------
        # TAB 8: Custom Sections
        # -------------------------------------------------------------------------
        with tabs[7]:
            updated_custom = render_blocks(snapshot)
            snapshot["custom_sections"] = updated_custom

        # -------------------------------------------------------------------------
        # TAB 9: Signatory & Closing
        # -------------------------------------------------------------------------
        with tabs[8]:
            st.markdown("#### Closing & Authorized Signatory")
            st.caption("Matches official Nirmaan closing structure.")
            st.markdown(
                f"""
                <div style="background: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 6px; padding: 14px; margin-bottom: 16px;">
                    <p style="margin: 0 0 8px 0; font-weight: bold;">For,<br>{DEFAULT_CLOSING_INFO['company']}</p>
                    <p style="margin: 12px 0 4px 0; font-weight: bold;">{DEFAULT_CLOSING_INFO['signatory_name']}</p>
                    <p style="margin: 0; color: #475569;">{DEFAULT_CLOSING_INFO['email']}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            updated_sig = render_signatory_picker(snapshot.get("signatory", {}), key_prefix="pe_signatory", optional=True)
            snapshot["signatory"] = updated_sig

        # -------------------------------------------------------------------------
        # TAB 10: Review & Validate
        # -------------------------------------------------------------------------
        with tabs[9]:
            all_combined_items = list(snapshot.get("equipment", [])) + list(snapshot.get("pricing_items", []))
            temp_bundle = {**bundle, "snapshot": snapshot, "items": all_combined_items}
            sync(snapshot)
            render_source_review(snapshot, actor, q.current_revision_number + 1)

            st.divider()
            val_errors = validate_quotation_for_generation(temp_bundle)
            if val_errors:
                st.error(f"⚠️ {len(val_errors)} validation issue(s) require attention before final export:")
                for err in val_errors:
                    st.write(f"• {err}")
            else:
                st.success("✅ All validation checks passed! Ready for generation.")

    # -------------------------------------------------------------------------
    # TAB 11: 👁️ Live Quotation Preview
    # -------------------------------------------------------------------------
    with preview_column:
        st.markdown("### Live Quotation Preview")
        from services.pe_cover import cover_errors
        for message in cover_errors(snapshot).values():
            st.error(message)
        st.caption(
            "See your current, unsaved quotation while editing. The page preview uses the same document format as DOCX export."
        )

        all_combined_items = list(snapshot.get("equipment", [])) + list(snapshot.get("pricing_items", []))
        preview_context = DocumentContext.from_quotation_and_revision(
            quotation=q,
            revision=rev,
            items=all_combined_items,
            customer_record=cust,
            snapshot_override=snapshot,
        )

        auto_preview = st.checkbox("Update preview automatically after edits", value=True, key="pe_auto_preview")
        st.caption("Text edits update after leaving the field. Exact page rendering can take a few seconds.")
        from documents.renderer_version import plant_renderer_version
        renderer_version = plant_renderer_version()
        fingerprint = hashlib.sha256((renderer_version + json.dumps(snapshot, sort_keys=True, default=str)).encode()).hexdigest()
        renderer_changed = st.session_state.get("pe_preview_cache", {}).get("renderer_version") != renderer_version
        c_prev_btn, c_prev_docx, c_prev_pdf = st.columns([1.2, 1.4, 1.4])
        with c_prev_btn:
            refresh = st.button("🔄 Refresh Preview", key="pe_refresh_live_prev")
            if refresh or renderer_changed or (auto_preview and st.session_state.get("pe_preview_cache", {}).get("fingerprint") != fingerprint):
                try:
                    with st.spinner("Rendering live page preview…"):
                        docx_raw = generate_docx_bytes(preview_context)
                        pdf_bytes, pages = _live_plant_pdf_preview(preview_context)
                    st.session_state["pe_preview_cache"] = {
                        "fingerprint": fingerprint,
                        "renderer_version": renderer_version,
                        "docx": docx_raw, "pdf": pdf_bytes, "pages": pages,
                    }
                except Exception as exc:
                    st.error(f"Could not render current draft: {exc}")

        cached = st.session_state.get("pe_preview_cache", {})
        fingerprint = hashlib.sha256((renderer_version + json.dumps(snapshot, sort_keys=True, default=str)).encode()).hexdigest()
        pdf_bytes, pages = cached.get("pdf"), cached.get("pages", [])
        if cached and cached.get("fingerprint") != fingerprint:
            st.info("The draft has changed. Refresh Preview to see the latest document.")
        elif not cached:
            st.info("Click Refresh Preview to render the current draft.")
        elif pdf_bytes:
            st.caption("Preview is up to date with your current draft. Saving is not required to preview.")

        draft_docx = None
        with c_prev_docx:
            if has_permission(actor, "quotation.download"):
                try:
                    draft_docx = (
                        cached.get("docx") if cached.get("fingerprint") == fingerprint else None
                    ) or generate_docx_bytes(preview_context)
                    st.download_button(
                        "📥 Download Draft DOCX",
                        draft_docx,
                        file_name=_pe_file_name(preview_context, "docx"),
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        key="pe_dl_prev_docx",
                        on_click="ignore",
                    )
                except Exception as exc:
                    st.error(f"Could not create DOCX: {exc}")

        if pdf_bytes and cached.get("fingerprint") == fingerprint:
            with c_prev_pdf:
                st.download_button(
                    "📥 Download Preview PDF",
                    pdf_bytes,
                    file_name=_pe_file_name(preview_context, "pdf"),
                    mime="application/pdf",
                    key="pe_dl_prev_pdf",
                )

            if pages:
                page_options = list(range(1, len(pages) + 1))
                if st.session_state.get("pe_preview_page", 1) not in page_options:
                    st.session_state["pe_preview_page"] = 1
                selected_page = st.selectbox(
                    "Preview page", page_options,
                    format_func=lambda number: f"Page {number} of {len(pages)}",
                    key="pe_preview_page",
                )
                with st.container(height=950):
                    st.image(pages[selected_page - 1], caption=f"Page {selected_page} of {len(pages)}", use_container_width=True)
            else:
                with st.container(height=950):
                    st.info("PDF page images are unavailable. Download the preview PDF to inspect pages.")
        else:
            st.caption("Content preview below is approximate; exact pagination is available when PDF conversion succeeds.")
            st.write(snapshot.get("quotation_number", ""))
            st.write(snapshot.get("customer", {}).get("company_name", ""))
            st.markdown("**Subject: Quotation for " + escape(snapshot.get("subject", "")) + "**")
            st.write(snapshot.get("pe_greeting", "Dear Sir,"))
            st.write(snapshot.get("introduction", ""))
            from services.pe_cover import cover_errors
            for message in cover_errors(snapshot).values():
                st.error(message)

    # -------------------------------------------------------------------------
    # Bottom Action Bar
    # -------------------------------------------------------------------------
    st.divider()
    col_act1, col_act2, col_act3, col_act4 = st.columns([1.5, 1.5, 1.5, 1])

    all_combined_items = list(snapshot.get("equipment", [])) + list(snapshot.get("pricing_items", []))

    with col_act1:
        if st.button("💾 Save Quotation Draft", type="primary", use_container_width=True, key="pe_btn_save_draft"):
            saved = save_quotation_draft(
                actor=actor,
                quotation_id=q.id,
                revision_id=rev.id,
                snapshot_data=snapshot,
                items=all_combined_items,
                expected_version=q.version,
            )
            if saved is None:
                return
            if not saved:
                st.error("Another user saved changes. Reopen before saving.")
                return
            st.session_state.pop("edit_revision_number", None)
            st.success("Quotation draft saved successfully!")
            st.rerun()

    with col_act2:
        if st.button("👁️ View Preview & Export", use_container_width=True, key="pe_btn_view_preview"):
            saved = save_quotation_draft(
                actor=actor,
                quotation_id=q.id,
                revision_id=rev.id,
                snapshot_data=snapshot,
                items=all_combined_items,
                expected_version=q.version,
            )
            if saved is None:
                return
            if not saved:
                st.error("Another user saved changes. Reopen before saving.")
                return
            st.session_state["view_quotation_id"] = q.id
            st.session_state["view_revision_number"] = q.current_revision_number + 1
            st.session_state["page"] = "preview_download"
            st.rerun()

    val_bundle = {**bundle, "snapshot": snapshot, "items": all_combined_items}
    can_generate = (not validate_quotation_for_generation(val_bundle)) and has_permission(actor, "quotation.download")

    with col_act3:
        if draft_docx is not None:
            st.download_button(
                "📥 Download Draft DOCX", draft_docx,
                file_name=_pe_file_name(preview_context, "docx"),
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                key="pe_download_draft_docx", on_click="ignore", use_container_width=True,
            )
        if st.button("📄 Generate DOCX", disabled=not can_generate, use_container_width=True, key="pe_btn_gen_docx"):
            saved = save_quotation_draft(
                actor=actor,
                quotation_id=q.id,
                revision_id=rev.id,
                snapshot_data=snapshot,
                items=all_combined_items,
                expected_version=q.version,
            )
            if saved is None:
                return
            if not saved:
                st.error("Another user saved changes. Reopen before generating.")
                return
            try:
                res = export_quotation_docx(actor, q.id, q.current_revision_number + 1)
                st.session_state["pe_generated_docx"] = (res["revision_id"], res)
                st.session_state["view_quotation_id"] = q.id
                st.session_state["view_revision_number"] = q.current_revision_number + 1
                st.session_state["page"] = "preview_download"
                st.rerun()
            except Exception as ex:
                st.error(str(ex))

    with col_act4:
        if st.button("Back to History", use_container_width=True, key="pe_btn_back_history"):
            st.session_state["page"] = "quotation_history"
            st.rerun()


def _pe_file_name(context, extension: str) -> str:
    from documents.filenames import generate_quotation_filename
    return generate_quotation_filename(context.quotation_number, context.customer.get("company_name", ""),
                                       context.revision_number, extension,
                                       subject=context.subject, quotation_date=context.quotation_date)
