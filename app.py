"""Entry point: streamlit run app.py"""
import streamlit as st

from database.connection import init_schema
from ui import navigation, theme

theme.apply()

from database.connection import database_is_temporary

if database_is_temporary():
    # Without DATABASE_URL every restart of the hosted app wipes Quotation History
    st.error(
        "**Quotation History is not being kept.** This app is saving to temporary storage that is "
        "erased whenever the app restarts, sleeps or is updated. An administrator must add the "
        "company database address as `DATABASE_URL` in the app's Streamlit secrets "
        "(Manage app → Settings → Secrets), then reboot the app."
    )


@st.cache_resource
def _bootstrap() -> bool:
    init_schema()
    from services.account_bootstrap import bootstrap_accounts
    bootstrap_accounts()
    return True


_bootstrap()
navigation.route()
