from __future__ import annotations

from datetime import datetime

import streamlit as st
from html import escape

from config.settings import company, roles
from database.repositories import audit_log, quotations as quotations_repo
from models.user import User


def render(user: User) -> None:
    from services.permissions import has_permission
    owner = None if has_permission(user, "quotation.view_all") else user.id
    role_label = roles().get(user.role, {}).get("label", user.role.title())

    # Welcome Banner
    st.markdown(
        f"""
        <div class="brand-banner">
            <h2>Welcome, {escape(user.full_name)}</h2>
            <p>Role: {escape(role_label)} &nbsp;|&nbsp; Office: {user.city.title() if user.city else 'Headquarters'} &nbsp;|&nbsp; Company: {escape(company()['name'])}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Quick Actions Row
    c_btn1, c_btn2, c_btn3 = st.columns([1.5, 1.5, 3])
    with c_btn1:
        if has_permission(user, "quotation.create") and st.button("➕ Create New Quotation", type="primary", use_container_width=True):
            st.session_state["page"] = "new_quotation"
            st.rerun()
    with c_btn2:
        if st.button("📜 Quotation History", use_container_width=True):
            st.session_state["page"] = "quotation_history"
            st.rerun()

    st.write("")

    if has_permission(user, "quotation.create"):
        st.markdown("#### Quotation Modules")
        module_cards = st.columns(3)
        for card, label, choice in zip(module_cards,
                ["Commercial Quotation", "Miscellaneous Quotation", "Plant & Equipment Quotation"],
                ["Commercial Quotation", "Miscellaneous Quotation", "Plant & Equipment"]):
            with card:
                with st.container(border=True):
                    st.markdown("**" + label + "**")
                    if st.button("Create", key="dashboard_module_" + choice, use_container_width=True):
                        st.session_state["main_quotation_type_radio"] = choice
                        st.session_state["page"] = "new_quotation"
                        st.rerun()

    # KPI Metrics
    draft_count = quotations_repo.count_quotations(user_id=owner, status="Draft")
    gen_count = quotations_repo.count_quotations(user_id=owner, status="Generated")
    review_count = quotations_repo.count_quotations(user_id=owner, status="Under Review")
    total_count = quotations_repo.count_quotations(user_id=owner)

    kpi1, kpi2, kpi3, kpi4 = st.columns(4)
    with kpi1:
        st.markdown(
            f"""
            <div class="kpi-card" style="border-left-color: #004B87;">
                <div class="kpi-title">Active Drafts</div>
                <div class="kpi-val">{draft_count}</div>
                <div class="kpi-sub">In progress by sales</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with kpi2:
        st.markdown(
            f"""
            <div class="kpi-card" style="border-left-color: #059669;">
                <div class="kpi-title">Generated & Sent</div>
                <div class="kpi-val">{gen_count}</div>
                <div class="kpi-sub">Ready for download</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with kpi3:
        st.markdown(
            f"""
            <div class="kpi-card" style="border-left-color: #D97706;">
                <div class="kpi-title">Under Review</div>
                <div class="kpi-val">{review_count}</div>
                <div class="kpi-sub">Awaiting director review</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with kpi4:
        st.markdown(
            f"""
            <div class="kpi-card" style="border-left-color: #2563EB;">
                <div class="kpi-title">Total Quotations</div>
                <div class="kpi-val">{total_count}</div>
                <div class="kpi-sub">Across all offices</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Breakdown by Format & City
    col_breakdown, col_recent = st.columns([1.2, 1.8])
    with col_breakdown:
        st.markdown("#### Quotations Breakdown")
        pe_cnt = quotations_repo.count_quotations(quotation_format="plant_equipment", user_id=owner)
        misc_cnt = quotations_repo.count_quotations(quotation_format="miscellaneous", user_id=owner)
        comm_cnt = quotations_repo.count_quotations(quotation_format="commercial", user_id=owner)

        mum_cnt = quotations_repo.count_quotations(city="mumbai", user_id=owner)
        ahm_cnt = quotations_repo.count_quotations(city="ahmedabad", user_id=owner)

        st.markdown(
            f"""
            <div style="background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 16px; font-size: 13px;">
                <div style="font-weight: 700; color: #004B87; margin-bottom: 8px;">BY FORMAT:</div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
                    <span>Plant & Equipment:</span> <strong>{pe_cnt}</strong>
                </div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
                    <span>Miscellaneous & Consumables:</span> <strong>{misc_cnt}</strong>
                </div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 12px;">
                    <span>Commercial Offer:</span> <strong>{comm_cnt}</strong>
                </div>
                <hr style="margin: 8px 0; border: 0; border-top: 1px solid #E2E8F0;">
                <div style="font-weight: 700; color: #004B87; margin-bottom: 8px;">BY OFFICE:</div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
                    <span>Mumbai Office:</span> <strong>{mum_cnt}</strong>
                </div>
                <div style="display: flex; justify-content: space-between;">
                    <span>Ahmedabad Office:</span> <strong>{ahm_cnt}</strong>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_recent:
        st.markdown("#### Recently Modified Quotations")
        recent_qs = quotations_repo.list_quotations(limit=6, user_id=owner)
        if not recent_qs:
            if has_permission(user, "quotation.create"):
                st.info("No quotations created yet. Click '+ Create New Quotation' to begin.")
            else:
                st.info("No quotations created yet.")
        else:
            for q in recent_qs:
                with st.container():
                    c_q1, c_q2 = st.columns([3, 1])
                    with c_q1:
                        st.markdown(f"**{q.get('quotation_number')}** · *{q.get('customer_name') or 'N/A'}*")
                        st.caption(f"{q.get('quotation_format', '').replace('_', ' ').title()} · {q.get('city', '').title()} · Status: {q.get('status')}")
                    with c_q2:
                        if st.button("Open", key=f"dash_open_{q['id']}"):
                            st.session_state["edit_quotation_id"] = q["id"]
                            st.session_state["page"] = "quotation_editor"
                            st.rerun()
                    st.divider()

    # Recent Audit Log Activity
    st.markdown("#### Recent Activity Audit Log")
    logs = audit_log.list_logs(limit=5)
    if logs:
        for log in logs:
            dt_str = log["created_at"].strftime("%d-%b-%Y %H:%M") if log["created_at"] else ""
            user_lbl = log.get("user_name") or "System"
            action_lbl = log["action"].replace("_", " ").title()
            st.caption(f"🕒 **{dt_str}** | {user_lbl} performed `{action_lbl}` on {log.get('entity', 'record')} #{log.get('entity_id', '-')}")
