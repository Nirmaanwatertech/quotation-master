from __future__ import annotations

import streamlit as st

from models.user import User
from quotation_formats import list_formats
from quotation_formats.registry import get_format_handler
from services.quotations import create_new_quotation as _create_new_quotation


def create_new_quotation(*args, **kwargs):
    try:
        return _create_new_quotation(*args, **kwargs)
    except ValueError as exc:
        st.error(str(exc))
        st.stop()


def render(user: User) -> None:
    st.markdown("### Create New Quotation")
    st.caption("Choose the issuing office, then start the quotation format you need.")

    # 1. City Selection: nothing is pre-selected; the user must choose before starting.
    selected_city = st.radio(
        "Select Issuing Office (Determines Word Letterhead Template & Official Seal):",
        ["Mumbai", "Ahmedabad"],
        index=None,
        horizontal=True,
        key="new_q_city_choice",
    )
    city_key = selected_city.lower() if selected_city else None
    manual = st.checkbox("Enter quotation master serial")
    serial = int(st.number_input("Master serial", min_value=1, step=1)) if manual else None
    if city_key is None:
        st.warning("Select the issuing office (Mumbai or Ahmedabad) to continue.")

    st.write("")

    formats = list_formats()
    cols = st.columns(3)

    for idx, fmt in enumerate(formats):
        with cols[idx]:
            st.markdown(
                f"""
                <div style="background: #FFFFFF; border: 1px solid #CBD5E1; border-top: 4px solid #004B87; border-radius: 8px; padding: 18px; min-height: 220px; display: flex; flex-direction: column; justify-content: space-between;">
                    <div>
                        <h4 style="margin: 0 0 8px 0; color: #004B87;">{fmt['label']}</h4>
                        <p style="color: #475569; font-size: 13px; line-height: 1.4;">{fmt['description']}</p>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            st.write("")
            if fmt["requires_vendor_upload"]:
                c_up, c_skip = st.columns(2)
                with c_up:
                    if st.button("Upload Vendor Doc", key=f"btn_fmt_up_{fmt['key']}", type="primary", disabled=city_key is None):
                        st.session_state["new_q_serial"] = serial
                        st.session_state["new_q_city"] = city_key
                        st.session_state["new_q_format"] = fmt["key"]
                        st.session_state["page"] = "vendor_upload"
                        st.rerun()
                with c_skip:
                    if st.button("Direct Entry", key=f"btn_fmt_skip_{fmt['key']}", disabled=city_key is None):
                        handler = get_format_handler(fmt["key"])
                        init_snap = handler.default_snapshot()
                        init_snap["equipment"] = handler.default_equipment()
                        init_snap["pricing_items"] = handler.default_pricing()
                        q, rev = create_new_quotation(
                            user,
                            quotation_format=fmt["key"],
                            city=city_key,
                            initial_snapshot=init_snap,
                            serial=serial,
                        )
                        st.session_state.pop("edit_revision_number", None)
                        st.session_state["edit_quotation_id"] = q.id
                        st.session_state["page"] = "quotation_editor"
                        st.rerun()
            else:
                if st.button(f"Start {fmt['label'].split('(')[0].strip()}", key=f"btn_fmt_start_{fmt['key']}", type="primary", use_container_width=True, disabled=city_key is None):
                    handler = get_format_handler(fmt["key"])
                    init_snap = handler.default_snapshot()
                    init_items = handler.default_items() if hasattr(handler, "default_items") else []
                    init_snap["pricing_items"] = init_items
                    q, rev = create_new_quotation(
                        user,
                        quotation_format=fmt["key"],
                        city=city_key,
                        initial_snapshot=init_snap,
                        serial=serial,
                    )
                    st.session_state.pop("edit_revision_number", None)
                    st.session_state["edit_quotation_id"] = q.id
                    st.session_state["page"] = "quotation_editor"
                    st.rerun()

    st.write("")
    if st.button("Cancel & Return to Dashboard"):
        st.session_state["page"] = "dashboard"
        st.rerun()
