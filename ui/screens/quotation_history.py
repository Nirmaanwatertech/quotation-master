from __future__ import annotations

import streamlit as st

from database.repositories import quotations as quotations_repo
from models.user import User
from services.permissions import has_permission
from services.quotations import create_new_revision, duplicate_quotation, delete_quotation


def render(user: User) -> None:
    st.markdown("### Quotation History & Register")
    st.caption("Manage all created quotations, revisions, and status workflows.")
    if message := st.session_state.pop("history_delete_success", None):
        st.success(message)

    # Search and Filter Bar
    c_srch, c_fmt, c_city, c_st = st.columns([2, 1.2, 1.2, 1.2])
    with c_srch:
        search_query = st.text_input("Search Quotations", placeholder="Search by number, customer, subject...", label_visibility="collapsed")
    with c_fmt:
        fmt_filter = st.selectbox("Format", ["All Formats", "plant_equipment", "miscellaneous", "commercial"], label_visibility="collapsed")
    with c_city:
        city_filter = st.selectbox("Office", ["All Offices", "mumbai", "ahmedabad"], label_visibility="collapsed")
    with c_st:
        status_filter = st.selectbox("Status", ["All Statuses", "Draft", "Under Review", "Approved", "Generated", "Sent", "Revised"], label_visibility="collapsed")

    # Permission check for viewing all vs own
    can_view_all = has_permission(user, "quotation.view_all")
    user_id_filter = None if can_view_all else user.id

    q_fmt = None if fmt_filter == "All Formats" else fmt_filter
    c_city_val = None if city_filter == "All Offices" else city_filter
    s_stat = None if status_filter == "All Statuses" else status_filter

    rows = quotations_repo.list_quotations(
        search=search_query,
        quotation_format=q_fmt,
        city=c_city_val,
        status=s_stat,
        user_id=user_id_filter,
        limit=200,
    )

    if not rows:
        if has_permission(user, "quotation.create"):
            st.info("No quotations found matching the criteria. Click '+ Create New Quotation' to get started.")
            if st.button("➕ Create New Quotation", type="primary"):
                st.session_state["page"] = "new_quotation"
                st.rerun()
        else:
            st.info("No quotations found matching the criteria.")
        return

    st.markdown(f"**Showing {len(rows)} Quotation(s):**")

    for r in rows:
        with st.container():
            c_info, c_acts = st.columns([3.2, 1.8])

            status_cls = "badge-draft"
            if r.get("status") == "Approved":
                status_cls = "badge-approved"
            elif r.get("status") == "Generated":
                status_cls = "badge-generated"
            elif r.get("status") == "Under Review":
                status_cls = "badge-review"

            with c_info:
                st.markdown(
                    f"""
                    <div style="display: flex; align-items: baseline; gap: 8px;">
                        <h4 style="margin: 0; color: #004B87;">{r.get('quotation_number')}</h4>
                        <span style="font-weight: 700; background: #E2E8F0; padding: 1px 6px; border-radius: 4px; font-size: 11px;">R{r.get('current_revision_number', 0)}</span>
                        <span class="{status_cls}">{r.get('status')}</span>
                    </div>
                    <div style="font-size: 13px; font-weight: 600; margin-top: 3px;">
                        M/s {r.get('customer_name') or 'Client Not Specified'}
                        {" · " + r.get('customer_city') if r.get('customer_city') else ''}
                    </div>
                    <div style="color: #64748B; font-size: 12px; margin-top: 2px;">
                        {r.get('quotation_format', '').replace('_', ' ').title()} &nbsp;|&nbsp;
                        {r.get('city', '').title()} Office &nbsp;|&nbsp;
                        Owner: {r.get('created_by_name') or 'N/A'} &nbsp;|&nbsp;
                        Updated: {r.get('updated_at').strftime('%d-%b-%Y %H:%M') if r.get('updated_at') else ''}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            with c_acts:
                is_misc = r.get("quotation_format") == "miscellaneous"
                col_a, col_b = st.columns(2)
                with col_a:
                    if is_misc:
                        if st.button("Preview Quotation", key=f"hist_v_{r['id']}", use_container_width=True, help="Read-only preview of saved draft"):
                            st.session_state["misc_preview_quotation_id"] = r["id"]
                            st.session_state["misc_preview_revision_number"] = r.get("current_revision_number", 0)
                            st.session_state["page"] = "misc_preview"
                            st.rerun()
                    else:
                        if st.button("👁️ View", key=f"hist_v_{r['id']}", use_container_width=True):
                            st.session_state["view_quotation_id"] = r["id"]
                            st.session_state["view_revision_number"] = r.get("current_revision_number", 0)
                            st.session_state["page"] = "preview_download"
                            st.rerun()

                    if st.button("➕ Revise", key=f"hist_rev_{r['id']}", help="Create new revision preserving history", use_container_width=True):
                        try:
                            new_q, new_r = create_new_revision(user, r["id"])
                            st.success(f"Created Revision {new_r.revision_number}!")
                            st.session_state["edit_quotation_id"] = new_q.id
                            st.session_state["edit_revision_number"] = new_r.revision_number
                            st.session_state["page"] = "quotation_editor"
                            st.rerun()
                        except Exception as ex:
                            st.error(str(ex))

                with col_b:
                    if st.button("✏️ Edit", key=f"hist_e_{r['id']}", type="primary", use_container_width=True):
                        st.session_state["edit_quotation_id"] = r["id"]
                        st.session_state["edit_revision_number"] = r.get("current_revision_number", 0)
                        st.session_state["page"] = "quotation_editor"
                        st.rerun()

                    if st.button("📋 Duplicate", key=f"hist_dup_{r['id']}", help="Duplicate into new quotation", use_container_width=True):
                        try:
                            dup_q, dup_r = duplicate_quotation(user, r["id"])
                            st.success(f"Duplicated as {dup_q.quotation_number}!")
                            st.session_state["edit_quotation_id"] = dup_q.id
                            st.session_state["edit_revision_number"] = 0
                            st.session_state["page"] = "quotation_editor"
                            st.rerun()
                        except Exception as ex:
                            st.error(str(ex))

            can_delete = has_permission(user, "quotation.edit_all") or (
                r.get("created_by") == user.id and has_permission(user, "quotation.edit_own")
            )
            if can_delete:
                with c_acts:
                    if st.button("🗑️ Delete", key=f"hist_delete_{r['id']}", use_container_width=True):
                        st.session_state["history_delete_pending"] = (r["id"], r["version"])
                pending = st.session_state.get("history_delete_pending")
                if pending and pending[0] == r["id"]:
                    st.warning(f"Permanently delete {r['quotation_number']} and all its revisions? This cannot be undone in the app. "
                               f"Its number {r['quotation_number']} becomes free to use again.")
                    confirm, cancel = st.columns(2)
                    if confirm.button("Delete permanently", key=f"hist_delete_confirm_{r['id']}", type="primary"):
                        try:
                            delete_quotation(user, r["id"], expected_version=pending[1])
                        except (ValueError, PermissionError) as exc:
                            st.error(str(exc))
                        else:
                            st.session_state.pop("history_delete_pending", None)
                            st.session_state["history_delete_success"] = f"Deleted {r['quotation_number']}. The number can now be used again."
                            st.rerun()
                    if cancel.button("Cancel", key=f"hist_delete_cancel_{r['id']}"):
                        st.session_state.pop("history_delete_pending", None)
                        st.rerun()
            st.divider()
