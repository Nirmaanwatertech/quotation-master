"""Routing: public pages, permission-filtered sidebar, and quotation sub-screens."""
from __future__ import annotations

import streamlit as st
import time
from html import escape

from config.settings import company, roles
from database.repositories import users as users_repo
from models.user import User
from services.permissions import has_permission
from importlib import import_module


def screen(name: str):
    """Import a screen only when it is rendered, keeping editors and document tools off startup."""
    def render(*args, **kwargs):
        return import_module(f"ui.screens.{name}").render(*args, **kwargs)
    return render



def _render_misc_preview(user: User) -> None:
    """Load the saved Miscellaneous Quotation bundle and show read-only preview."""
    from ui.editors.miscellaneous import render_miscellaneous_preview

    from services.quotations import get_quotation_bundle

    qid = st.session_state.get("misc_preview_quotation_id")
    rev_num = st.session_state.get("misc_preview_revision_number")
    if not qid:
        st.session_state["page"] = "quotation_history"
        st.rerun()
    try:
        bundle = get_quotation_bundle(qid, rev_num, actor=user)
    except Exception as exc:
        st.error(f"Error loading quotation: {exc}")
        if st.button("Back to History"):
            st.session_state["page"] = "quotation_history"
            st.rerun()
        return
    render_miscellaneous_preview(user, bundle)

PAGE_TITLES = {
    "dashboard": "Dashboard",
    "new_quotation": "Create New Quotation",
    "quotation_history": "Quotation History",
    "admin": "Administration",
    "vendor_upload": "Vendor Upload",
    "extraction_review": "Extraction Review",
    "quotation_editor": "Quotation Editor",
    "preview_download": "Preview & Download",
    "misc_preview": "Quotation Preview",
}
# Where Back goes when the way in is unknown (e.g. after a reload)
DEFAULT_PARENT = {"vendor_upload": "new_quotation", "extraction_review": "vendor_upload"}


_SCROLL_TO_TOP = """
<script>
// A new screen starts at its top. Streamlit keeps a page pinned to the bottom while it loads if the
// previous screen was scrolled to the bottom (short laptop screens), so hold the top until the user
// scrolls or types, or the screen has had time to load. Reruns on the same screen do nothing.
(() => {
  const parent = window.parent, doc = parent.document, screen = "__SCREEN__";
  if (parent.__nirmaanScreen === screen) return;
  parent.__nirmaanScreen = screen;
  const main = () => doc.querySelector('[data-testid="stMain"]') || doc.querySelector('section.main');
  let stop = false;
  const release = () => { stop = true; };
  ['wheel', 'touchstart', 'keydown', 'mousedown'].forEach((e) => doc.addEventListener(e, release, { once: true, capture: true }));
  const started = Date.now();
  const hold = () => {
    if (stop || parent.__nirmaanScreen !== screen || Date.now() - started > 20000) return;
    const el = main();
    if (el && el.scrollTop !== 0) el.scrollTop = 0;
    setTimeout(hold, 100);
  };
  hold();
})();
</script>
"""


def _scroll_to_top_on_new_screen(page: str) -> None:
    """Rendered on every run at the same place (so nothing below it shifts); acts only when the screen changes."""
    import streamlit.components.v1 as components
    screen = page + ":" + str(st.session_state.get("edit_quotation_id") or st.session_state.get("view_quotation_id") or "")
    components.html(_SCROLL_TO_TOP.replace("__SCREEN__", "".join(ch for ch in screen if ch.isalnum() or ch in ":_-")), height=0)


def _track_page(page: str, sidebar_keys) -> list[str]:
    """The path taken to this page: a sidebar page starts it, sub-pages extend it, revisits cut it back."""
    trail = st.session_state.get("_page_trail") or []
    if page in sidebar_keys:
        trail = [page]
    elif page in trail:
        trail = trail[: trail.index(page) + 1]
    else:
        trail = trail + [page]
    st.session_state["_page_trail"] = trail
    return trail


def _render_back_button(page: str, visible_sidebar) -> None:
    """Top-left Back on every screen opened from a quotation action."""
    trail = _track_page(page, visible_sidebar)
    target = trail[-2] if len(trail) > 1 else DEFAULT_PARENT.get(page, "dashboard")
    if target not in visible_sidebar and target not in SUB_PAGES:
        target = "dashboard"
    if st.button(f"← Back to {PAGE_TITLES.get(target, 'Dashboard')}", key="top_back_button", width="content"):
        st.session_state["_page_trail"] = trail[:-1] if len(trail) > 1 else [target]
        st.session_state["page"] = target
        st.rerun()


# Primary navigation pages visible in the sidebar menu
# key -> (label, required_permission, render_func)
SIDEBAR_PAGES = {
    "dashboard": ("📊 Dashboard", None, screen("dashboard")),
    "new_quotation": ("➕ New Quotation", "quotation.create", screen("new_quotation")),
    "quotation_history": ("📜 Quotation History", "quotation.history", screen("quotation_history")),
    "admin": ("⚙️ Administration", "admin.register", screen("admin")),
}

# Subflow pages entered through actions or buttons
SUB_PAGES = {
    "vendor_upload": screen("vendor_upload"),
    "extraction_review": screen("extraction_review"),
    "quotation_editor": screen("quotation_editor"),
    "preview_download": screen("preview_download"),
    "misc_preview": _render_misc_preview,
}


def current_user() -> User | None:
    uid = st.session_state.get("user_id")
    now = time.time()
    if uid and now - st.session_state.get("last_activity", now) > 1800:
        logout()
        return None
    st.session_state["last_activity"] = now
    user = users_repo.get_by_id(uid) if uid else None
    import hashlib
    fingerprint = hashlib.sha256((user.password_hash or "").encode()).hexdigest() if user else ""
    previous = st.session_state.get("auth_fingerprint")
    if previous and previous != fingerprint:
        logout()
        return None
    if user: st.session_state["auth_fingerprint"] = fingerprint
    if user is None or not user.is_active:
        st.session_state.pop("user_id", None)
        return None
    return user


def logout() -> None:
    for k in list(st.session_state.keys()):
        st.session_state.pop(k, None)
    st.session_state["page"] = "login"


def _refresh_suite_sign_in(already_retried: bool) -> None:
    """Return through the portal cookie, never extend or reuse the expired ticket."""
    import json
    import streamlit.components.v1 as components
    from services.suite_sign_in import suite_portal_url

    launch = f"{suite_portal_url()}/api/quotation/launch"
    if already_retried or st.session_state.get("_suite_recovery_started"):
        st.error("Your Nirmaan sign-in could not be refreshed. Please sign in through Nirmaan.")
        st.link_button("Continue with Nirmaan", launch)
        return
    st.session_state["_suite_recovery_started"] = True
    st.info("Quotation Master is awake. Refreshing your Nirmaan sign-in…")
    target = launch + "?retry=1"
    # The iframe runs in the app's origin; top-level navigation lets the portal read its own cookie.
    components.html(
        f"<script>window.parent.location.replace({json.dumps(target)});</script>", height=0,
    )
    st.link_button("Continue with Nirmaan", target)


def route() -> None:
    # Consume the URL credential once, and remove it before rendering app content.
    tickets = st.query_params.get_all("suite_ticket")
    if tickets:
        retry = st.query_params.get("suite_retry") == "1"
        del st.query_params["suite_ticket"]
        if "suite_retry" in st.query_params:
            del st.query_params["suite_retry"]
        from services.authentication import AuthError
        from services.suite_sign_in import SuiteTicketExpired, authenticate_suite_ticket
        try:
            if len(tickets) != 1:
                raise AuthError("Invalid sign-in link. Open Quotation Master from Nirmaan again.")
            suite_user = authenticate_suite_ticket(tickets[0])
        except SuiteTicketExpired:
            _refresh_suite_sign_in(retry)
            st.stop()
        except AuthError as exc:
            st.error(str(exc))
            st.stop()
        # Discard any previous account's drafts and cached authentication state.
        logout()
        st.session_state["user_id"] = suite_user.id
        st.session_state["page"] = "dashboard"
        st.session_state["last_activity"] = time.time()
        st.rerun()
    user = current_user()

    # Public unauthenticated routes
    if user is None:
        target = st.session_state.get("page")
        if target == "password_setup":
            screen("password_setup")()
        elif target == "password_reset":
            screen("password_reset")()
        else:
            screen("login")()
        return

    # User is authenticated
    active_page = st.session_state.get("page", "dashboard")

    # Filter sidebar choices by user permission
    visible_sidebar = {
        k: v for k, v in SIDEBAR_PAGES.items()
        if v[1] is None or has_permission(user, v[1])
    }

    with st.sidebar:
        st.markdown(
            f"""
            <div style="padding-bottom: 15px; border-bottom: 1px solid #334155; margin-bottom: 15px;">
                <h3 style="color: #38BDF8; margin: 0; font-size: 18px;">💧 {escape(company()['short_name'])}</h3>
                <div style="font-size: 12px; color: #94A3B8;">Quotation Master</div>
                <div style="margin-top: 10px; font-size: 13px; font-weight: 600; color: #F8FAFC;">{escape(user.full_name)}</div>
                <div style="font-size: 11px; color: #64748B;">{escape(roles().get(user.role, {}).get('label', user.role.title()))} · {escape(user.city.title()) if user.city else 'HQ'}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Radio selection only syncs with SIDEBAR_PAGES
        sidebar_keys = list(visible_sidebar.keys())
        default_index = sidebar_keys.index(active_page) if active_page in sidebar_keys else 0

        if active_page in sidebar_keys:
            st.session_state['sidebar_navigation'] = active_page
        elif st.session_state.get('sidebar_navigation') not in sidebar_keys:
            st.session_state['sidebar_navigation'] = sidebar_keys[0]

        def navigate():
            st.session_state['page'] = st.session_state['sidebar_navigation']

        choice = st.radio(
            "Navigation Menu",
            sidebar_keys,
            index=None,
            format_func=lambda k: visible_sidebar[k][0],
            label_visibility="collapsed",
            key="sidebar_navigation",
            on_change=navigate,
        )

        # If user explicitly clicked on a sidebar item different from current active page, switch to it
        if choice != active_page and active_page in sidebar_keys:
            st.session_state["page"] = choice
            st.rerun()
        elif active_page not in sidebar_keys and active_page not in SUB_PAGES:
            st.session_state["page"] = choice
            st.rerun()

        st.markdown("<div style='height: 40px;'></div>", unsafe_allow_html=True)
        if st.button("🚪 Sign Out", use_container_width=True):
            logout()
            st.rerun()

    # Render appropriate screen
    curr_target = st.session_state.get("page", "dashboard")
    _scroll_to_top_on_new_screen(curr_target)
    if curr_target in SUB_PAGES:
        _render_back_button(curr_target, visible_sidebar)
        SUB_PAGES[curr_target](user)
    elif curr_target in visible_sidebar:
        _track_page(curr_target, visible_sidebar)
        visible_sidebar[curr_target][2](user)
    else:
        screen("dashboard")(user)
