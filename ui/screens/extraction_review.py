from __future__ import annotations

from services.names import company_name, person_name
from typing import Any

import streamlit as st
import copy

from models.user import User
from quotation_formats.registry import get_format_handler
from services.quotations import create_new_quotation


def render(user: User) -> None:
    res = st.session_state.get("extraction_result")
    if not res:
        st.session_state["page"] = "vendor_upload"
        st.rerun()

    if res.get("pe_vendor_document"):
        from ui.components.pe_vendor_preview import render_vendor_preview
        render_vendor_preview(user, res)
        return

    city = st.session_state.get("new_q_city", "mumbai")
    q_format = st.session_state.get("new_q_format", "plant_equipment")
    if "original_extracted_data" not in res:
        res["original_extracted_data"] = copy.deepcopy(res.get("extracted_data", {}))
    ext_data = res.get("extracted_data", {})

    st.markdown("### Vendor Quotation Extraction Review")
    st.caption("Review and verify extracted fields before populating the quotation editor. Vendor costs are retained privately and never copied into customer selling prices.")

    # Status Pill Banner
    method_lbl = res.get("extraction_method", "direct_text").replace("_", " ").title()
    conf = int(res.get("confidence", 0.9) * 100)
    st.markdown(
        f"""
        <div style="background: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 6px; padding: 12px 16px; margin-bottom: 20px;">
            <strong>Extraction Method:</strong> <code>{method_lbl}</code> &nbsp;|&nbsp;
            <strong>Confidence Score:</strong> <strong>{conf}%</strong> &nbsp;|&nbsp;
            <strong>File Path:</strong> <code>{res.get('stored_path', '')}</code>
        </div>
        """,
        unsafe_allow_html=True,
    )

    t_cust, t_tech, t_equip, t_scope, t_raw = st.tabs([
        "1. Customer / Project",
        "2. Technical Specifications",
        "3. Equipment BOM",
        "4. Scope of Supply",
        "5. Source Tracking",
    ])

    # 1. Customer
    with t_cust:
        st.markdown("#### Extracted Customer Information")
        c_cust = ext_data.get("customer", {})
        col1, col2 = st.columns(2)
        with col1:
            c_name = company_name(st.text_input("Company Name", value=c_cust.get("company_name", ""), key="rev_c_name"))
            c_contact = person_name(st.text_input("Contact Person", value=c_cust.get("contact_person", ""), key="rev_c_contact"))
            c_email = st.text_input("Email", value=c_cust.get("email", ""), key="rev_c_email")
        with col2:
            c_phone = st.text_input("Phone", value=c_cust.get("phone", ""), key="rev_c_phone")
            c_city = st.text_input("City / Location", value=c_cust.get("city", ""), key="rev_c_city")

        c_cust.update({
            "company_name": c_name,
            "contact_person": c_contact,
            "email": c_email,
            "phone": c_phone,
            "city": c_city,
        })
        ext_data["customer"] = c_cust

    # 2. Technical
    with t_tech:
        st.markdown("#### Extracted Plant Details & Parameters")
        c_tech = ext_data.get("technical", {})
        col_t1, col_t2 = st.columns(2)
        with col_t1:
            p_name = st.text_input("Plant Name", value=c_tech.get("plant_name", ""), key="rev_p_name")
            p_cap = st.text_input("Design Capacity", value=c_tech.get("capacity", ""), key="rev_p_cap")
        with col_t2:
            p_app = st.text_input("Application", value=c_tech.get("application", ""), key="rev_p_app")
            p_proc = st.text_area("Process Scheme", value=c_tech.get("process", ""), key="rev_p_proc", height=68)

        c_tech["plant_name"] = p_name
        c_tech["capacity"] = p_cap
        c_tech["application"] = p_app
        c_tech["process"] = p_proc

        st.markdown("##### Operating Design Parameters")
        dp = c_tech.get("design_parameters", {})
        cdp1, cdp2, cdp3 = st.columns(3)
        with cdp1:
            dp["raw_water_tds"] = st.text_input("Raw Water TDS", value=dp.get("raw_water_tds", ""))
            dp["product_water_tds"] = st.text_input("Product Water TDS", value=dp.get("product_water_tds", ""))
        with cdp2:
            dp["recovery_rate"] = st.text_input("Recovery %", value=dp.get("recovery_rate", ""))
            dp["operating_pressure"] = st.text_input("Operating Pressure", value=dp.get("operating_pressure", ""))
        with cdp3:
            dp["moc_high_pressure"] = st.text_input("MOC High Pressure", value=dp.get("moc_high_pressure", ""))
            dp["moc_low_pressure"] = st.text_input("MOC Low Pressure", value=dp.get("moc_low_pressure", ""))

        c_tech["design_parameters"] = dp
        ext_data["technical"] = c_tech

    # 3. Equipment BOM
    with t_equip:
        st.markdown("#### Extracted Equipment Bill of Quantities")
        eq_list = ext_data.get("equipment", [])
        if not eq_list:
            st.info("No equipment table found. Add equipment manually in the editor.")
            handler = get_format_handler("plant_equipment")
            eq_list = handler.default_equipment()
            ext_data["equipment"] = eq_list

        for idx, item in enumerate(eq_list):
            with st.container():
                c_idx, c_main, c_m, c_q = st.columns([0.4, 2.5, 1.5, 1])
                with c_idx:
                    st.write(f"#{idx+1}")
                with c_main:
                    item["item_name"] = st.text_input("Equipment Name", value=item.get("item_name", ""), key=f"rev_eq_n_{idx}")
                    item["description"] = st.text_area("Specification", value=item.get("description", ""), key=f"rev_eq_d_{idx}", height=68)
                with c_m:
                    item["make"] = st.text_input("Make", value=item.get("make", ""), key=f"rev_eq_mk_{idx}")
                    item["model"] = st.text_input("Model", value=item.get("model", ""), key=f"rev_eq_md_{idx}")
                with c_q:
                    item["quantity"] = st.text_input("Qty", value=str(item.get("quantity", "1")), key=f"rev_eq_q_{idx}")
                    item["unit"] = st.text_input("Unit", value=str(item.get("unit", "Nos")), key=f"rev_eq_u_{idx}")
            st.divider()

    # 4. Scope
    with t_scope:
        st.markdown("#### Scope Boundaries")
        sc = ext_data.get("scope", {})
        sc["scope_of_supply"] = st.text_area("Scope of Supply", value=sc.get("scope_of_supply", ""), height=100)
        sc["inclusions"] = st.text_area("Inclusions", value=sc.get("inclusions", ""), height=68)
        sc["exclusions"] = st.text_area("Exclusions", value=sc.get("exclusions", ""), height=68)
        ext_data["scope"] = sc

    # 5. Source Tracking
    with t_raw:
        st.markdown("#### Audit & Source Traceability")
        traces = ext_data.get("traces", [])
        if traces:
            st.dataframe(traces, use_container_width=True, hide_index=True)
        if res.get("full_text_snippet"):
            st.markdown("##### Extracted Text Preview")
            st.code(res.get("source_text", ""), language="text")

    with st.expander("Optional AI extraction assistance"):
        st.caption("This action sends vendor text to the configured external AI provider. Candidates are suggestions for manual review.")
        if st.button("Suggest structured fields with AI"):
            from ai.structured_extraction import extract_with_ai_diagnostics
            with st.spinner("Checking source fields with AI…"):
                suggestion, message = extract_with_ai_diagnostics(res.get("source_text", ""))
            if suggestion is not None:
                st.info(message)
                st.json(suggestion)
            else:
                st.warning(message)
    # Continue Button
    st.divider()
    col_cont, col_cancel = st.columns([2, 1])
    with col_cont:
        if st.button("Continue to Draft & Review", type="primary", use_container_width=True):
            handler = get_format_handler(q_format)
            final_snapshot = handler.default_snapshot()
            final_snapshot["customer"] = ext_data.get("customer", {})
            final_snapshot["technical"] = ext_data.get("technical", {})
            final_snapshot["scope"] = ext_data.get("scope", {})
            final_snapshot["equipment"] = ext_data.get("equipment", [])
            final_snapshot["source_reference"] = res.get("stored_path")
            final_snapshot["source_data"] = copy.deepcopy(res["original_extracted_data"])
            final_snapshot["client_rows"] = copy.deepcopy(ext_data.get("client_rows", []))
            final_snapshot["internal_costing"] = {"vendor_costs": copy.deepcopy(ext_data.get("vendor_costs", [])), "tax_basis": "Unconfirmed"}
            final_snapshot["vendor_reference"] = {
                "commercial": copy.deepcopy(ext_data.get("vendor_commercial", [])),
                "agreement": copy.deepcopy(ext_data.get("vendor_agreement", [])),
            }
            from services.plant_review import initialize, sync
            original_snapshot = copy.deepcopy(final_snapshot)
            for key in ("customer", "technical", "equipment", "scope", "client_rows"):
                original_snapshot[key] = copy.deepcopy(res["original_extracted_data"].get(key, {} if key in ("customer", "technical", "scope") else []))
            initialize(original_snapshot, res["original_extracted_data"])
            if original_snapshot.get("technical", {}).get("water_grid"):
                final_snapshot["technical"]["water_grid"] = copy.deepcopy(original_snapshot["technical"]["water_grid"])
            final_snapshot["plant_review"] = original_snapshot["plant_review"]
            sync(final_snapshot, user.id, 0)

            # Default pricing from handler (never copy vendor prices)
            final_snapshot["pricing_items"] = handler.default_pricing()

            q, rev = create_new_quotation(
                user,
                quotation_format=q_format,
                city=city,
                initial_snapshot=final_snapshot,
                serial=st.session_state.get("new_q_serial"),
            )

            # Clean session
            st.session_state.pop("extraction_result", None)
            st.session_state.pop("edit_revision_number", None)
            st.session_state["edit_quotation_id"] = q.id
            st.session_state["page"] = "quotation_editor"
            st.rerun()

    with col_cancel:
        if st.button("Cancel & Discard", use_container_width=True):
            st.session_state.pop("extraction_result", None)
            st.session_state["page"] = "vendor_upload"
            st.rerun()
