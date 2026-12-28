from __future__ import annotations

from services.names import company_name, person_name
from typing import Any

import streamlit as st

from models.user import User
from services.customers import create_customer, list_customers


def render_customer_form(actor: User, current_customer: dict[str, Any]) -> dict[str, Any]:
    """Provides customer selection and inline creation for quotations."""
    st.markdown("#### Customer Details")
    all_customers = list_customers()

    mode = st.radio(
        "Customer Selection Mode",
        ["Select Existing Customer", "Create New Customer", "Manual Entry for this Quotation"],
        index=2 if current_customer.get("company_name") and not current_customer.get("id") else 0,
        horizontal=True,
        label_visibility="collapsed",
    )

    cust_data = dict(current_customer or {})

    if mode == "Select Existing Customer":
        options = {c.id: f"{c.company_name} ({c.city or 'No city'})" for c in all_customers}
        if not options:
            st.info("No registered customers found. Please create a new customer.")
            mode = "Create New Customer"
        else:
            default_id = cust_data.get("id")
            selected_id = st.selectbox(
                "Select Registered Customer",
                options=list(options.keys()),
                format_func=lambda cid: options[cid],
                index=list(options.keys()).index(default_id) if default_id in options else 0,
            )
            selected_c = next((c for c in all_customers if c.id == selected_id), None)
            if selected_c:
                cust_data = {
                    "id": selected_c.id,
                    "company_name": selected_c.company_name,
                    "contact_person": selected_c.contact_person or "",
                    "email": selected_c.email or "",
                    "phone": selected_c.phone or "",
                    "address": selected_c.address or "",
                    "city": selected_c.city or "",
                    "state": selected_c.state or "",
                    "pincode": selected_c.pincode or "",
                    "gstin": selected_c.gstin or "",
                }

    if mode == "Create New Customer":
        st.caption("Enter details to register customer permanently in company master database:")
        c1, c2 = st.columns(2)
        with c1:
            n_name = company_name(st.text_input("Company Name *", value=cust_data.get("company_name", ""), key="new_c_name"))
            n_contact = person_name(st.text_input("Contact Person", value=cust_data.get("contact_person", ""), key="new_c_contact"))
            n_email = st.text_input("Email", value=cust_data.get("email", ""), key="new_c_email")
            n_phone = st.text_input("Phone", value=cust_data.get("phone", ""), key="new_c_phone")
        with c2:
            n_city = company_name(st.text_input("City", value=cust_data.get("city", ""), key="new_c_city"))
            n_state = company_name(st.text_input("State", value=cust_data.get("state", "Maharashtra"), key="new_c_state"))
            n_pincode = st.text_input("Pincode", value=cust_data.get("pincode", ""), key="new_c_pincode")
            n_gstin = st.text_input("GSTIN", value=cust_data.get("gstin", ""), key="new_c_gstin")

        n_addr = st.text_area("Registered Office Address", value=cust_data.get("address", ""), key="new_c_addr", height=68)

        if st.button("Save & Link Customer to Master Database", type="secondary"):
            if not n_name.strip():
                st.error("Company Name is required.")
            else:
                cid = create_customer(
                    actor,
                    company_name=n_name,
                    contact_person=n_contact,
                    email=n_email,
                    phone=n_phone,
                    address=n_addr,
                    city=n_city,
                    state=n_state,
                    pincode=n_pincode,
                    gstin=n_gstin,
                )
                st.success(f"Customer '{n_name}' saved to master database!")
                cust_data = {
                    "id": cid,
                    "company_name": n_name,
                    "contact_person": n_contact,
                    "email": n_email,
                    "phone": n_phone,
                    "address": n_addr,
                    "city": n_city,
                    "state": n_state,
                    "pincode": n_pincode,
                    "gstin": n_gstin,
                }
                st.session_state["editor_linked_customer"] = cust_data

        cust_data.update({
            "company_name": n_name,
            "contact_person": n_contact,
            "email": n_email,
            "phone": n_phone,
            "address": n_addr,
            "city": n_city,
            "state": n_state,
            "pincode": n_pincode,
            "gstin": n_gstin,
        })

    elif mode == "Manual Entry for this Quotation":
        c1, c2 = st.columns(2)
        with c1:
            cust_data["company_name"] = company_name(st.text_input("Company Name *", value=cust_data.get("company_name", "")))
            cust_data["contact_person"] = person_name(st.text_input("Contact Person", value=cust_data.get("contact_person", "")))
            cust_data["email"] = st.text_input("Email", value=cust_data.get("email", ""))
            cust_data["phone"] = st.text_input("Phone", value=cust_data.get("phone", ""))
        with c2:
            cust_data["city"] = company_name(st.text_input("City", value=cust_data.get("city", "")))
            cust_data["state"] = company_name(st.text_input("State", value=cust_data.get("state", "")))
            cust_data["pincode"] = st.text_input("Pincode", value=cust_data.get("pincode", ""))
            cust_data["gstin"] = st.text_input("GSTIN", value=cust_data.get("gstin", ""))

        cust_data["address"] = st.text_area("Address", value=cust_data.get("address", ""), height=68)

    if st.session_state.get("editor_linked_customer"):
        cust_data["id"] = st.session_state["editor_linked_customer"]["id"]
    return cust_data
