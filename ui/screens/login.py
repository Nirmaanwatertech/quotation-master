from __future__ import annotations

from html import escape
import streamlit as st

from config.settings import company, get_secret


def render() -> None:
    """All new browser sessions go through the central employee directory and app permissions."""
    _, mid, _ = st.columns([1, 1.4, 1])
    with mid:
        st.markdown(
            f"""
            <div class="login-brand">
                <div class="brand-symbol">💧</div>
                <h1 style="color: #004B87; margin: 0; font-size: 30px;">{escape(company()['name'])}</h1>
                <div class="product-name">QUOTATION MASTER</div>
                <div class="tagline">{escape(company().get('tagline', ''))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.markdown("#### Sign in with Nirmaan")
        st.write("Use your Nirmaan employee account. A Director must give you Quotation Master access from Staff → Manage apps.")
        origin = str(get_secret("SUITE_PORTAL_URL", "https://nirmaan-software-eta.vercel.app")).rstrip("/")
        st.link_button("Open Nirmaan sign-in", f"{origin}/login?next=/api/quotation/launch", type="primary", use_container_width=True)
