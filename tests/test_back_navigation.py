import streamlit as st

from ui import navigation


SIDEBAR = {"dashboard": 0, "new_quotation": 0, "quotation_history": 0}


def walk(*pages):
    st.session_state.clear()
    trail = []
    for page in pages:
        trail = navigation._track_page(page, SIDEBAR)
    return trail


def test_sub_pages_extend_the_path_from_the_sidebar_page():
    assert walk("new_quotation", "vendor_upload", "extraction_review", "quotation_editor") == [
        "new_quotation", "vendor_upload", "extraction_review", "quotation_editor"]


def test_returning_to_an_earlier_screen_cuts_the_path_so_back_never_loops():
    assert walk("quotation_history", "quotation_editor", "preview_download", "quotation_editor") == [
        "quotation_history", "quotation_editor"]


def test_opening_a_sidebar_page_starts_a_new_path():
    assert walk("new_quotation", "quotation_editor", "quotation_history", "preview_download") == [
        "quotation_history", "preview_download"]


def test_every_sub_page_has_a_title_for_its_back_button():
    assert set(navigation.SUB_PAGES) <= set(navigation.PAGE_TITLES)
