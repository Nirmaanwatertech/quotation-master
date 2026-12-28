"""Miscellaneous Quotation Editor: Fixed Zone A + Flexible Zone B + Fixed Zone C."""
from __future__ import annotations
from services.names import company_name, description as tidy_description, person_name, tidy_state
from copy import deepcopy
from datetime import date
from io import BytesIO
import base64
import hashlib
from html import escape
from pathlib import Path
import tempfile
import uuid

import streamlit as st
import streamlit.components.v1 as components

from documents.manual_commercial import (
    MASTER,
    TERM_DEFAULTS,
    amount_display,
    suggested_number,
)
from documents.manual_miscellaneous import (
    AGREEMENT_DEFAULTS,
    AGREEMENT_ORDER,
    BLOCK_TYPES,
    COMMERCIAL_ORDER,
    generate,
    misc_amount_display,
    normalize,
    sort_agreement_terms,
    sort_commercial_terms,
    validate,
)
from services.quotations import get_quotation_bundle, save_quotation_draft
from ui.components import render_quotation_header
from ui.manual_commercial import template_images
from services.text_formatting import format_volume_units


def _select_all(prefix, count):
    selected = st.session_state[prefix + "_select_all"]
    for idx in range(count):
        st.session_state[f"{prefix}_chk_{idx}"] = selected


def _sync_select_all(prefix, count):
    st.session_state[prefix + "_select_all"] = all(
        st.session_state.get(f"{prefix}_chk_{idx}", False) for idx in range(count)
    )


def _init_term_selection(prefix, titles, existing):
    for idx, title in enumerate(titles):
        st.session_state.setdefault(f"{prefix}_chk_{idx}", title in existing)
    _sync_select_all(prefix, len(titles))


# ── Image Upload Helper ────────────────────────────────────────────────────────

def _handle_image_upload(block: dict, key: str) -> None:
    """Manages image upload, storage, preview, and caption for image blocks."""
    source=st.radio("Image source",["Upload from device","Plant image library"],horizontal=True,key=key+"_source")
    if source=="Plant image library":
        from ui.components.library_image_selector import render_library_image_selector
        render_library_image_selector(block,key)
    upload = st.file_uploader(
        "Upload / replace image (JPG, JPEG, PNG)",
        type=["jpg", "jpeg", "png"],
        key=key + "_upload",
    ) if source=="Upload from device" else None
    if upload:
        from PIL import Image
        from config.settings import STORAGE_ROOT

        content = upload.getvalue()
        if len(content) > 25 * 1024 * 1024:
            raise ValueError("Image exceeds 25 MB limit.")
        with Image.open(BytesIO(content)) as im:
            im.verify()
            if im.format not in ["JPEG", "PNG"]:
                raise ValueError("Only JPEG and PNG formats are supported.")
        ext = Path(upload.name).suffix.lower()
        sha = hashlib.sha256(content).hexdigest()
        path = STORAGE_ROOT / "asset_versions" / f"{sha}{ext}"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_bytes(content)
        block["path"] = str(path)

    if block.get("path"):
        st.image(block["path"], width=240)
        if st.button("Delete Image", key=key + "_delete"):
            block.pop("path", None)
            st.session_state.pop(key + "_upload", None)
            st.rerun()

    block["caption"] = st.text_input(
        "Image Caption (Optional)",
        value=block.get("caption", ""),
        key=key + "_caption",
    )


# ── Commercial Terms Editor ────────────────────────────────────────────────────

def _render_commercial_terms_editor(data: dict) -> None:
    """Renders selectable Commercial Terms with Select All and custom terms."""
    existing_terms = {t["title"]: t["text"] for t in data.get("terms", [])}
    known_titles = {name for name, _ in TERM_DEFAULTS}
    selected_terms: list[dict[str, str]] = []

    st.caption("Select standard Commercial Terms to include and adjust details as needed:")

    # --- Select All master checkbox ---
    all_std_titles = [name for name, _ in TERM_DEFAULTS]
    _init_term_selection("misc_term", all_std_titles, existing_terms)
    st.checkbox("Select All", key="misc_term_select_all",
                on_change=_select_all, args=("misc_term", len(all_std_titles)))

    for idx, (term_name, options) in enumerate(TERM_DEFAULTS):
        is_checked = st.checkbox(
            term_name, key=f"misc_term_chk_{idx}",
            on_change=_sync_select_all, args=("misc_term", len(all_std_titles)),
        )
        if is_checked:
            default_text = options[0] if options else ""
            if len(options) > 1:
                choices = list(options)
                if term_name in {"Payment Terms", "Delivery"}:
                    custom_opt = "Custom Payment Terms" if term_name == "Payment Terms" else "Custom Delivery"
                    choices.append(custom_opt)
                preset = st.selectbox(
                    f"{term_name} Preset",
                    choices,
                    key=f"misc_term_opt_{idx}",
                )
                preset_val = "" if preset.startswith("Custom ") else preset
            else:
                preset_val = default_text

            initial_text = existing_terms.get(term_name, preset_val)
            detail = st.text_area(
                f"{term_name} Details",
                value=initial_text,
                key=f"misc_term_txt_{idx}",
            )
            selected_terms.append({"title": term_name, "text": detail})

    # Custom Commercial Terms
    st.write("")
    st.markdown("##### Custom Commercial Terms")
    if "misc_custom_terms" not in st.session_state:
        st.session_state["misc_custom_terms"] = [
            {"id": uuid.uuid4().hex, "title": t["title"], "text": t["text"]}
            for t in data.get("terms", [])
            if t["title"] not in known_titles
        ]

    for cterm in list(st.session_state["misc_custom_terms"]):
        cid = cterm["id"]
        c_name = st.text_input("Term Name", value=cterm["title"], key=f"misc_cterm_name_{cid}")
        c_detail = st.text_area("Details", value=cterm["text"], key=f"misc_cterm_txt_{cid}")
        cterm["title"] = c_name
        cterm["text"] = c_detail
        selected_terms.append({"id": cid, "title": c_name, "text": c_detail})
        if st.button("Delete Custom Term", key=f"misc_cterm_del_{cid}"):
            st.session_state["misc_custom_terms"].remove(cterm)
            st.rerun()

    if st.button("+ Add Custom Commercial Term", key="misc_add_custom_commercial"):
        st.session_state["misc_custom_terms"].append({"id": uuid.uuid4().hex, "title": "", "text": ""})
        st.rerun()

    data["terms"] = sort_commercial_terms(selected_terms)


# ── Agreement Terms Editor ─────────────────────────────────────────────────────

def _render_agreement_terms_editor(data: dict) -> None:
    """Renders selectable standard Agreement Terms with Select All + custom terms."""
    existing_agreements = {a["title"]: a["text"] for a in data.get("agreements", [])}
    known_clauses = {item["title"] for item in AGREEMENT_DEFAULTS}
    selected_agreements: list[dict[str, str]] = []

    st.caption("Select standard Agreement Terms. Clauses default to the exact NWTS quotation standard.")

    # --- Select All master checkbox ---
    all_std_titles = [item["title"] for item in AGREEMENT_DEFAULTS]
    _init_term_selection("misc_agree", all_std_titles, existing_agreements)
    st.checkbox("Select All", key="misc_agree_select_all",
                on_change=_select_all, args=("misc_agree", len(all_std_titles)))

    for idx, item in enumerate(AGREEMENT_DEFAULTS):
        title = item["title"]
        std_clause = item["text"]

        is_checked = st.checkbox(
            title, key=f"misc_agree_chk_{idx}",
            on_change=_sync_select_all, args=("misc_agree", len(all_std_titles)),
        )
        if is_checked:
            initial_text = existing_agreements.get(title, std_clause)
            clause_text = st.text_area(
                f"{title} Clause Text",
                value=initial_text,
                height=110,
                key=f"misc_agree_txt_{idx}",
            )
            selected_agreements.append({"title": title, "text": clause_text})

    # Custom Agreement Terms
    st.write("")
    st.markdown("##### Custom Agreement Terms")
    if "misc_custom_agreements" not in st.session_state:
        st.session_state["misc_custom_agreements"] = [
            {"id": uuid.uuid4().hex, "title": a["title"], "text": a["text"]}
            for a in data.get("agreements", [])
            if a["title"] not in known_clauses
        ]

    for custom in list(st.session_state["misc_custom_agreements"]):
        cid = custom["id"]
        c_title = st.text_input("Agreement Term Heading", value=custom["title"], key=f"misc_cagr_title_{cid}")
        c_text = st.text_area("Agreement Term Details", value=custom["text"], key=f"misc_cagr_txt_{cid}")
        custom["title"] = c_title
        custom["text"] = c_text
        selected_agreements.append({"id": cid, "title": c_title, "text": c_text})
        if st.button("Delete Custom Agreement Term", key=f"misc_cagr_del_{cid}"):
            st.session_state["misc_custom_agreements"].remove(custom)
            st.rerun()

    if st.button("+ Add Custom Agreement Term", key="misc_add_custom_agreement"):
        st.session_state["misc_custom_agreements"].append({"id": uuid.uuid4().hex, "title": "", "text": ""})
        st.rerun()

    data["agreements"] = sort_agreement_terms(selected_agreements)


# ── HTML Preview Renderer ──────────────────────────────────────────────────────

# Header background colour matching DOCX "White, Background 1, Darker 25%"
_HDR_BG = "#bfbfbf"


def _render_html_preview(data: dict, header_uri: str, seal_uri: str, footer_uri: str) -> str:
    """Generates full HTML document preview faithfully representing Zone A, B, and C."""
    esc = lambda v: escape(format_volume_units(str(v))).replace("\n", "<br>")

    try:
        dt = date.fromisoformat(str(data["date"])[:10])
        fmt_date = dt.strftime("%d/%m/%Y")
    except Exception:
        fmt_date = str(data["date"])

    site_line = f"<br>Site: {esc(data['site'])}" if data.get("site") else ""
    attn_line = f"<p><b>Kind Attn'.: {esc(data['attention'])}</b></p>" if data.get("attention") else ""
    plant_subject = data.get("plant", "").strip()
    if plant_subject.lower().startswith("quotation for "):
        subject_line = esc(plant_subject)
    else:
        subject_line = f"Quotation for {esc(plant_subject)}"

    # Intro Image
    intro_img_html = ""
    if data.get("image_enabled") and data.get("image", {}).get("path"):
        img_path = data["image"]["path"]
        if Path(img_path).is_file():
            b64_img = base64.b64encode(Path(img_path).read_bytes()).decode()
            mime = "image/png" if img_path.lower().endswith(".png") else "image/jpeg"
            cap = f'<div style="text-align:center;font-size:12pt;color:#555;margin-top:4px;">{esc(data["image"].get("caption",""))}</div>' if data["image"].get("caption") else ""
            intro_img_html = f'<div style="text-align:center;margin:14px 0;"><img src="data:{mime};base64,{b64_img}" style="max-width:85%;max-height:280px;border-radius:4px;">{cap}</div>'

    # ── Zone B: Middle Blocks ──────────────────────────────────────────────────
    blocks_html = ""
    for block in data.get("blocks", []):
        btype = block.get("type")
        btext = block.get("text", "")
        if btype == "Paragraph":
            style = "font:12pt 'Times New Roman',serif;line-height:1;margin:8px 0;"
            t = esc(btext)
            if block.get("bold"):
                t = f"<b>{t}</b>"
            if block.get("italic"):
                t = f"<i>{t}</i>"
            if block.get("underline"):
                t = f"<u>{t}</u>"
            blocks_html += f'<p style="{style}">{t}</p>'
        elif btype == "Heading / Subtitle":
            blocks_html += f'<h3 style="font:bold 14pt \'Times New Roman\',serif;color:#215E99;text-decoration:underline;margin:14px 0 6px 0;text-align:left;">{esc(btext)}</h3>'
        elif btype == "Bullet Points":
            items = "".join(f"<li>{esc(line.strip())}</li>" for line in btext.splitlines() if line.strip())
            blocks_html += f'<ul style="margin:6px 0 6px 24px;padding:0;font:12pt \'Times New Roman\',serif;line-height:1;">{items}</ul>'
        elif btype == "Numbered List":
            items = "".join(f"<li>{esc(line.strip())}</li>" for line in btext.splitlines() if line.strip())
            blocks_html += f'<ol style="margin:6px 0 6px 24px;padding:0;font:12pt \'Times New Roman\',serif;line-height:1;">{items}</ol>'
        elif btype == "Table":
            headers = block.get("headers", [])
            cells = block.get("cells", [])
            th_cells = "".join(
                f'<th style="border:1px solid #000;padding:4pt 6pt;background:{_HDR_BG};text-align:center;vertical-align:middle;font:bold 12pt \'Times New Roman\',serif;height:0.77cm;">{esc(h)}</th>'
                for h in headers
            )
            tr_rows = ""
            for r in cells:
                tds = ""
                for val in r:
                    stripped = str(val).strip()
                    is_num = bool(stripped.replace(".", "", 1).lstrip("+-").isdigit())
                    align = "center" if is_num else "left"
                    tds += f'<td style="border:1px solid #000;padding:4pt 6pt;text-align:{align};vertical-align:middle;font:12pt \'Times New Roman\',serif;height:0.77cm;">{esc(val)}</td>'
                tr_rows += f"<tr>{tds}</tr>"
            blocks_html += f'<table style="border-collapse:collapse;width:100%;margin:12px 0;"><thead><tr>{th_cells}</tr></thead><tbody>{tr_rows}</tbody></table>'
        elif btype == "Image" and block.get("path") and Path(block["path"]).is_file():
            b64_bimg = base64.b64encode(Path(block["path"]).read_bytes()).decode()
            mime = "image/png" if block["path"].lower().endswith(".png") else "image/jpeg"
            bcap = f'<div style="text-align:center;font-size:12pt;color:#555;margin-top:4px;">{esc(block.get("caption",""))}</div>' if block.get("caption") else ""
            blocks_html += f'<div style="text-align:center;margin:14px 0;"><img src="data:{mime};base64,{b64_bimg}" style="max-width:85%;max-height:280px;border-radius:4px;">{bcap}</div>'
        elif btype == "Blank Space":
            lines = int(block.get("lines", 1))
            blocks_html += f'<div style="height:{lines * 14}px;"></div>'

    # ── Zone C: Pricing ────────────────────────────────────────────────────────
    pricing_html = ""
    if data.get("pricing_enabled") and data.get("rows"):
        p_rows = ""
        for i, row in enumerate(data["rows"], 1):
            try:
                numeric_val, words_val = misc_amount_display(row["amount"])
                amt_cell = f'<div style="text-align:center;"><b style="font:bold 12pt \'Times New Roman\',serif;">{esc(numeric_val)}</b><br><span style="font:12pt \'Times New Roman\',serif;">{esc(words_val)}</span></div>'
            except Exception:
                amt_cell = f'<span style="text-align:center;">{esc(row.get("amount", ""))}</span>'
            p_rows += (
                f'<tr>'
                f'<td style="border:1px solid #000;padding:4pt 6pt;text-align:center;vertical-align:middle;font:12pt \'Times New Roman\',serif;height:0.77cm;">{i}</td>'
                f'<td style="border:1px solid #000;padding:4pt 6pt;text-align:left;vertical-align:middle;font:12pt \'Times New Roman\',serif;height:0.77cm;">{esc(row["description"])}</td>'
                f'<td style="border:1px solid #000;padding:4pt 6pt;vertical-align:middle;height:0.77cm;">{amt_cell}</td>'
                f'</tr>'
            )
        pricing_html = (
            '<div style="margin-top:20px;">'
            '<div style="border-top:2px dashed #94A3B8;text-align:center;margin:28px 0 18px 0;">'
            '<span style="background:#E2E8F0;padding:3px 12px;font-size:11px;font-weight:700;color:#334155;border-radius:4px;">── FORCED PAGE BREAK ──</span>'
            '</div>'
            f'<div style="display:flex;justify-content:space-between;font:bold 12pt \'Times New Roman\',serif;margin-bottom:10px;">'
            f'<span>{esc(data["number"])}</span><span>Date: {fmt_date}</span></div>'
            f'<p style="font:bold 12pt \'Times New Roman\',serif;margin:0 0 0 0;">To,<br>{esc(data["client"])}<br>{esc(data["address"])}{site_line}</p>'
            f'{attn_line}'
            '<p style="font:12pt \'Times New Roman\',serif;margin:12px 0 8px 0;">Dear Sir,</p>'
            '<p style="font:12pt \'Times New Roman\',serif;margin:0 0 10px 0;">Please find the below pricing for your requirement:</p>'
            '<table style="border-collapse:collapse;width:100%;margin:10px 0;">'
            '<thead><tr>'
            f'<th style="border:1px solid #000;padding:4pt 6pt;background:{_HDR_BG};text-align:center;width:12%;font:bold 12pt \'Times New Roman\',serif;height:0.77cm;">Sr. No.</th>'
            f'<th style="border:1px solid #000;padding:4pt 6pt;background:{_HDR_BG};text-align:center;width:52%;font:bold 12pt \'Times New Roman\',serif;height:0.77cm;">Description</th>'
            f'<th style="border:1px solid #000;padding:4pt 6pt;background:{_HDR_BG};text-align:center;width:36%;font:bold 12pt \'Times New Roman\',serif;height:0.77cm;">Amount</th>'
            f'</tr></thead><tbody>{p_rows}</tbody></table></div>'
        )

    # ── Zone C: Commercial Terms (no page break indicator, flows naturally) ────
    commercial_html = ""
    if data.get("terms_enabled") and data.get("terms"):
        sorted_terms = sort_commercial_terms(data["terms"])
        t_rows = "".join(
            f'<tr>'
            f'<td style="border:1px solid #000;padding:4pt 6pt;font:bold 12pt \'Times New Roman\',serif;vertical-align:middle;width:32%;height:0.77cm;">{esc(t["title"])}</td>'
            f'<td style="border:1px solid #000;padding:4pt 6pt;font:12pt \'Times New Roman\',serif;vertical-align:middle;width:68%;height:0.77cm;">{esc(t["text"])}</td>'
            f'</tr>'
            for t in sorted_terms
        )
        commercial_html = (
            '<div style="margin-top:18px;">'
            '<h2 style="font:bold 14pt \'Times New Roman\',serif;color:#215e99;text-decoration:underline;margin:18px 0 8px 0;">Commercial Terms</h2>'
            '<table style="border-collapse:collapse;width:100%;margin:8px 0;">'
            '<thead><tr>'
            f'<th style="border:1px solid #000;padding:4pt 6pt;background:{_HDR_BG};text-align:center;width:32%;font:bold 12pt \'Times New Roman\',serif;height:0.77cm;">Terms</th>'
            f'<th style="border:1px solid #000;padding:4pt 6pt;background:{_HDR_BG};text-align:center;width:68%;font:bold 12pt \'Times New Roman\',serif;height:0.77cm;">Details</th>'
            f'</tr></thead><tbody>{t_rows}</tbody></table></div>'
        )

    # ── Zone C: Agreement Terms (flows naturally) ──────────────────────────────
    agreements_html = ""
    if data.get("agreement_enabled") and data.get("agreements"):
        sorted_agreements = sort_agreement_terms(data["agreements"])
        a_clauses = "".join(
            f'<div style="margin:10px 0 8px 0;">'
            f'<div style="font:bold 12pt \'Times New Roman\',serif;margin-bottom:3px;">{esc(a["title"])}</div>'
            f'<div style="font:12pt \'Times New Roman\',serif;line-height:1;">{esc(a["text"])}</div>'
            f'</div>'
            for a in sorted_agreements
        )
        agreements_html = (
            '<div style="margin-top:18px;">'
            '<h2 style="font:bold 14pt \'Times New Roman\',serif;color:#215e99;text-decoration:underline;margin:18px 0 10px 0;">Agreement Terms</h2>'
            f'{a_clauses}</div>'
        )

    if not pricing_html and (
        (data.get("terms_enabled") and data.get("terms")) or
        (data.get("agreement_enabled") and data.get("agreements"))
    ):
        pricing_html = '<div style="break-before:page;margin:28px 0;border-top:2px dashed #94A3B8;">Forced page break</div>'

    return f"""
    <style>
        body {{ font: 12pt 'Times New Roman', serif; line-height: 1.3; background: #e2e8f0; margin: 0; padding: 12px; }}
        article {{ background: white; max-width: 820px; margin: 0 auto; box-shadow: 0 4px 16px rgba(0,0,0,0.12); border-radius: 4px; overflow: hidden; }}
        .content {{ padding: 0 10%; }}
        .ref {{ display: flex; justify-content: space-between; font: bold 12pt 'Times New Roman', serif; margin: 8px 0; }}
        p {{ margin: 6px 0; font: 12pt 'Times New Roman', serif; }}
        h3.subject {{ font: bold 14pt 'Times New Roman', serif; text-align: center; color: #215e99; text-decoration: underline; margin: 16px 0; }}
    </style>
    <article>
        <img src="{header_uri}" style="width:100%; display:block; margin-bottom:16px;">
        <div class="content">
            <div class="ref">
                <span>{esc(data['number'])}</span>
                <span>Date: {fmt_date}</span>
            </div>
            <p><b>To,<br>{esc(data['client'])}<br>{esc(data['address'])}{site_line}</b></p>
            {attn_line}
            <h3 class="subject">Subject: {subject_line}</h3>
            <p style="margin:14px 0 10px 0;">Dear Sir,</p>
            <p style="line-height:1;margin-bottom:12px;">{esc(data.get('introduction',''))}</p>
            {intro_img_html}
            {('<div style="break-before:page;margin-top:24px;border-top:2px dashed #94A3B8;padding-top:12px;">Custom content starts on a new page</div>' if data.get('blocks') else '')}
            {blocks_html}
            {pricing_html}
            {commercial_html}
            {agreements_html}
            <div style="margin-top:24px;font:12pt 'Times New Roman',serif;">
                <p>For,<br><b>Nirmaan WaterTech Solutions Pvt. Ltd.</b></p>
                <img src="{seal_uri}" style="width:105px; margin:6px 0;">
                <p><b>{esc(data.get('signatory_name',''))}</b><br>{esc(data.get('signatory_email','info@nirmaanwatertech.com'))}</p>
            </div>
        </div>
        <img src="{footer_uri}" style="width:100%; display:block; margin-top:24px;">
    </article>
    """


# ── Live PDF Preview ───────────────────────────────────────────────────────────

@st.cache_data(show_spinner=False, max_entries=24)
def _live_pdf_preview(data: dict, template_path: str | None, seal_path: str | None, renderer_key: str = ''):
    """Converts the DOCX to PDF for preview without altering database state."""
    from documents.pdf_export import convert_docx_to_pdf_libreoffice

    try:
        docx_bytes = generate(data, template_path=template_path, seal_path=seal_path)
        with tempfile.TemporaryDirectory(prefix="nwts-misc-live-") as folder:
            src = Path(folder) / "quotation.docx"
            src.write_bytes(docx_bytes)
            pdf_path = convert_docx_to_pdf_libreoffice(str(src), folder)
            if pdf_path and Path(pdf_path).is_file():
                return Path(pdf_path).read_bytes(), ""
        return None, "LibreOffice conversion unavailable."
    except Exception as exc:
        return None, str(exc)


@st.cache_data(show_spinner=False, max_entries=24)
def _pdf_page_images(pdf_bytes):
    """Render the actual export as images; avoids Chrome's embedded PDF restrictions."""
    import pypdfium2 as pdfium
    images = []
    with pdfium.PdfDocument(pdf_bytes) as pdf:
        for page in pdf:
            try:
                bitmap = page.render(scale=1.5)
                try:
                    output = BytesIO()
                    bitmap.to_pil().save(output, format="PNG")
                    images.append(output.getvalue())
                finally:
                    bitmap.close()
            finally:
                page.close()
    return images


def _render_overall_ai_review(bundle, data):
    from ai.quotation_analysis import analyze_quotation_content
    import json
    digest = hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()
    st.markdown("### AI Overall Quotation Check")
    st.caption("Check spelling, grammar, punctuation and wording throughout the quotation, plus missing details, pricing and terms. Suggestions do not change your draft.")
    if st.button("Check Overall Quotation with AI", key="misc_overall_ai"):
        snapshot = deepcopy(bundle["snapshot"])
        snapshot["manual_miscellaneous"] = deepcopy(data)
        snapshot = normalize(snapshot, check=False)
        with st.spinner("Checking the complete quotation..."):
            result = analyze_quotation_content({**bundle, "snapshot": snapshot})
        st.session_state["misc_overall_review"] = (digest, result)
    saved = st.session_state.get("misc_overall_review")
    if not saved:
        return
    if saved[0] != digest:
        st.caption("The quotation has changed. Run the AI check again for updated findings.")
        return
    result = saved[1]
    if not result.get("success"):
        st.info(result.get("message", "AI review unavailable."))
        return
    st.metric("Overall Quotation Quality", f"{result['score']}/10")
    for key, title in [("language_suggestions", "Spelling, grammar and wording corrections"),
                       ("critical_warnings", "Issues to review"),
                       ("technical_suggestions", "Content and technical suggestions"),
                       ("commercial_suggestions", "Pricing and terms suggestions")]:
        st.markdown(f"**{title}**")
        findings = result.get(key, [])
        for finding in findings:
            st.write("• " + finding)
        if not findings:
            st.caption("No issues reported in this category.")


# ── Shared Preview Renderer (used by editor & read-only preview) ───────────────

def _render_preview_panel(data: dict, tpl_path: str, seal_path, label: str = "Live Quotation Preview") -> None:
    """Render the right-column preview; tries PDF, falls back to HTML."""
    st.markdown(f"### {label}")
    validation_error = None
    try:
        validate(data)
    except (ValueError, TypeError) as exc:
        validation_error = str(exc)

    dl_item = st.session_state.get("misc_download")
    if dl_item and label == "Live Quotation Preview":
        st.download_button(
            f"📥 Download {dl_item[0]}",
            dl_item[1],
            file_name=dl_item[0],
            mime=dl_item[2],
            use_container_width=True,
            type="primary",
        )

    header_uri, seal_uri, footer_uri = template_images(tpl_path, seal_path)

    if not validation_error:
        from documents.renderer_version import renderer_version
        pdf_bytes, pdf_err = _live_pdf_preview(data, tpl_path, seal_path, renderer_version())
        if pdf_bytes:
            st.download_button("Download Preview PDF", pdf_bytes,
                               file_name="quotation-preview.pdf", mime="application/pdf",
                               key="misc_preview_pdf_" + label)
            try:
                pages = _pdf_page_images(pdf_bytes)
                with st.container(height=950):
                    for i, page in enumerate(pages, 1):
                        st.image(page, caption=f"Page {i} of {len(pages)}", use_container_width=True)
                return
            except Exception:
                st.caption("Page rendering unavailable. Download the PDF or view the content preview below.")
    html_doc = _render_html_preview(data, header_uri, seal_uri, footer_uri)
    components.html(html_doc, height=960, scrolling=True)


# ── Read-Only Preview (from History) ──────────────────────────────────────────

def render_miscellaneous_preview(actor, bundle) -> None:
    """Read-only preview of a saved Miscellaneous Quotation draft."""
    q = bundle["quotation"]
    rev = bundle["revision"]
    snapshot = bundle["snapshot"]

    render_quotation_header(q, rev, snapshot.get("last_saved_at", ""))
    st.info("👁️ **Read-Only Preview** — viewing the saved draft. Click **Edit Draft** to make changes.")

    col_edit, col_docx, col_pdf, col_back = st.columns(4)
    with col_edit:
        if st.button("✏️ Edit Draft", type="primary", use_container_width=True, key="misc_prev_edit"):
            st.session_state["edit_quotation_id"] = q.id
            st.session_state["edit_revision_number"] = rev.revision_number
            st.session_state["page"] = "quotation_editor"
            st.rerun()
    with col_docx:
        if st.button("📄 Generate DOCX", use_container_width=True, key="misc_prev_docx"):
            try:
                from documents.docx_export import export_quotation_docx
                res = export_quotation_docx(actor, q.id, rev.revision_number)
                st.session_state["misc_prev_download"] = (
                    res["filename"], res["bytes"],
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
    with col_pdf:
        if st.button("📥 Generate PDF", use_container_width=True, key="misc_prev_pdf"):
            try:
                from documents.pdf_export import export_quotation_pdf
                res = export_quotation_pdf(actor, q.id, rev.revision_number)
                if res.get("success"):
                    st.session_state["misc_prev_download"] = (res["filename"], res["bytes"], "application/pdf")
                    st.rerun()
                else:
                    st.error(res.get("error", "PDF conversion failed."))
            except Exception as exc:
                st.error(str(exc))
    with col_back:
        if st.button("← History", use_container_width=True, key="misc_prev_back"):
            st.session_state["page"] = "quotation_history"
            st.rerun()

    dl = st.session_state.get("misc_prev_download")
    if dl:
        st.download_button(
            f"⬇️ Download {dl[0]}",
            dl[1], file_name=dl[0], mime=dl[2],
            use_container_width=True, type="primary",
            key="misc_prev_dl_btn",
        )

    from documents.template_resolver import resolve_city_template
    assets = snapshot.get("asset_versions") or resolve_city_template(q.city)
    tpl_path = assets.get("template_path") if assets else str(MASTER)
    seal_path = assets.get("seal_path") if assets else None

    data = deepcopy(snapshot.get("manual_miscellaneous", {}))
    if data:
        _render_preview_panel(data, tpl_path, seal_path, label="Saved Draft Preview")
        _render_overall_ai_review(bundle, data)
    else:
        st.warning("No Miscellaneous Quotation data found in this draft.")


# ── Main Editor ────────────────────────────────────────────────────────────────

def render_miscellaneous_editor(actor, bundle):
    """Main Streamlit editor for Miscellaneous Quotation."""
    q = bundle["quotation"]
    rev = bundle["revision"]
    snapshot = bundle["snapshot"]

    render_quotation_header(q, rev, snapshot.get("last_saved_at", ""))

    identity = (q.id, rev.id)
    if st.session_state.get("misc_identity") != identity:
        saved_download = st.session_state.get("misc_download") if st.session_state.get("misc_identity", (None,))[0] == q.id else None
        for key in list(st.session_state):
            if key.startswith("misc_"):
                st.session_state.pop(key, None)
        if saved_download:
            st.session_state["misc_download"] = saved_download

        customer = snapshot.get("customer", {})
        saved = snapshot.get("manual_miscellaneous")
        if saved:
            data = deepcopy(saved)
        else:
            data = {
                "number": q.quotation_number,
                "date": snapshot.get("date", date.today().isoformat()),
                "client": customer.get("company_name", ""),
                "address": customer.get("address", ""),
                "site": customer.get("site_name", customer.get("site_location", "")),
                "attention": customer.get("contact_person", ""),
                "plant": snapshot.get("subject", "").removeprefix("Quotation for ").strip(),
                "introduction": snapshot.get("introduction", ""),
                "image_enabled": False,
                "image": {},
                "blocks": [
                    {"id": uuid.uuid4().hex, "type": "Paragraph", "text": s.get("content", "")}
                    for s in snapshot.get("custom_sections", [])
                ],
                "pricing_enabled": True,
                "rows": [
                    {
                        "id": uuid.uuid4().hex,
                        "description": r.get("description", r.get("item_name", "")),
                        "amount": str(r.get("rate", "")),
                    }
                    for r in snapshot.get("pricing_items", [])
                ] or [{"id": uuid.uuid4().hex, "description": "", "amount": ""}],
                "terms_enabled": bool(snapshot.get("terms")),
                "terms": snapshot.get("terms", []),
                "agreement_enabled": bool(snapshot.get("agreement_terms")),
                "agreements": snapshot.get("agreement_terms", []),
            }

        # Ensure all blocks and rows have stable IDs
        for block in data.get("blocks", []):
            block.setdefault("id", uuid.uuid4().hex)
            # Tables: ensure stable column IDs for state management
            if block.get("type") == "Table":
                block.setdefault("headers", ["Column 1", "Column 2"])
                block.setdefault("cells", [["", ""]])
        for row in data.get("rows", []):
            row.setdefault("id", uuid.uuid4().hex)

        st.session_state["misc_data"] = data
        st.session_state["misc_identity"] = identity
        st.session_state["misc_serial"] = data["number"].rsplit("/", 1)[-1] if "/" in data["number"] else "005"
        st.session_state["misc_date"] = date.fromisoformat(str(data["date"])[:10]) if data.get("date") else date.today()
        st.session_state["misc_number"] = data["number"]
        st.session_state["misc_suggestion"] = suggested_number(st.session_state["misc_date"], st.session_state["misc_serial"])
        st.session_state["misc_client"] = data.get("client", "")
        st.session_state["misc_address"] = data.get("address", "")
        st.session_state["misc_site"] = data.get("site", "")
        st.session_state["misc_attention"] = data.get("attention", "")
        st.session_state["misc_plant"] = data.get("plant", "")
        st.session_state["misc_intro"] = data.get("introduction", "")

    data = st.session_state["misc_data"]

    # ── Quotation Type Radio ───────────────────────────────────────────────────
    st.markdown("#### Quotation Type")
    quotation_type_selected = st.radio(
        "Quotation Type",
        ["Commercial Quotation", "Miscellaneous Quotation"],
        index=1,
        horizontal=True,
        key="misc_form_quotation_type",
    )
    if quotation_type_selected == "Commercial Quotation":
        from database.repositories import quotations as q_repo
        q_repo.update_quotation(q.id, quotation_format="commercial")
        q.quotation_format = "commercial"
        st.rerun()

    form_col, preview_col = st.columns([1, 1.15], gap="large")

    with form_col:
        # ── ZONE A: Fixed Opening ──────────────────────────────────────────────
        st.markdown("### Zone A — Fixed Opening")

        serial = st.text_input("Quotation Serial Number", key="misc_serial")
        q_date = st.date_input("Quotation Date", key="misc_date", format="DD/MM/YYYY")
        suggestion = suggested_number(q_date, serial)
        if st.session_state.get("misc_suggestion") != suggestion:
            st.session_state["misc_number"] = suggestion
            st.session_state["misc_suggestion"] = suggestion

        data["number"] = st.text_input("Quotation Number", key="misc_number")
        data["date"] = q_date.isoformat()

        tidy_state(st.session_state, "misc_client", company_name)
        data["client"] = st.text_input("Client Name", key="misc_client")
        tidy_state(st.session_state, "misc_address", company_name)
        data["address"] = st.text_area("Client Address", key="misc_address")
        tidy_state(st.session_state, "misc_site", company_name)
        data["site"] = st.text_input("Site Name", key="misc_site")
        tidy_state(st.session_state, "misc_attention", person_name)
        data["attention"] = st.text_input("Attention Name", key="misc_attention")

        subject_raw = st.text_input(
            "Subject / Product / Equipment / Work Name",
            placeholder="e.g. Dosing Pump, RO Plant Modification, AMC",
            key="misc_plant",
        )
        data["plant"] = company_name(subject_raw.removeprefix("Quotation for "))
        st.caption(f"Generated Subject: **Subject: Quotation for {data['plant']}**")

        st.markdown("##### Salutation: **Dear Sir,**")
        st.caption("Manual unit notation: m2 → m², m3 → m³, cm2 → cm². For other powers, type ^ (x^2 → x²). Preview and exports format these automatically.")

        # Grammar suggestion handler
        accepted_grammar = st.session_state.pop("misc_accepted_grammar", None)
        if accepted_grammar is not None:
            st.session_state["misc_intro"] = accepted_grammar

        data["introduction"] = st.text_area(
            "Introduction Paragraph",
            height=120,
            key="misc_intro",
        )

        c_gram1, _ = st.columns([1, 1])
        with c_gram1:
            if st.button("Check Grammar & Spelling", key="misc_btn_grammar"):
                from ai.language_review import improve_quotation_language

                res = improve_quotation_language(
                    data["introduction"],
                    "Miscellaneous quotation introduction. Correct grammar and spelling only.",
                )
                if res["success"]:
                    st.session_state["misc_grammar_result"] = (data["introduction"], res["suggested"])
                else:
                    st.info(res["message"])

        grammar_res = st.session_state.get("misc_grammar_result")
        if grammar_res:
            st.markdown("**Original Text:**")
            st.text(grammar_res[0])
            st.markdown("**Corrected Text:**")
            st.info(grammar_res[1])
            c_use, c_keep = st.columns(2)
            with c_use:
                if st.button("Use Corrected Version", key="misc_btn_use_corr"):
                    st.session_state["misc_accepted_grammar"] = grammar_res[1]
                    st.session_state.pop("misc_grammar_result", None)
                    st.rerun()
            with c_keep:
                if st.button("Keep Original", key="misc_btn_keep_orig"):
                    st.session_state.pop("misc_grammar_result", None)
                    st.rerun()

        data["image_enabled"] = st.checkbox("Add Image (Page 1)", value=data.get("image_enabled", False), key="misc_chk_intro_img")
        if data["image_enabled"]:
            try:
                _handle_image_upload(data.setdefault("image", {}), "misc_intro_img")
            except ValueError as exc:
                st.error(str(exc))

        # ── ZONE B: Flexible Middle Content ───────────────────────────────────
        st.write("")
        st.markdown("### Zone B — Flexible Middle Content")
        st.caption("Custom content starts on a new page after the introduction and optional image. If no image is added, the remaining opening-page space stays blank.")

        blocks = data.setdefault("blocks", [])
        for idx, block in enumerate(blocks):
            bid = block["id"]
            btype = block.get("type", "Paragraph")
            with st.expander(f"{idx + 1}. {btype}", expanded=True):
                btn_cols = st.columns(4)
                if btn_cols[0].button("Move Up", key=f"misc_b_up_{bid}", disabled=idx == 0):
                    blocks[idx], blocks[idx - 1] = blocks[idx - 1], blocks[idx]
                    st.rerun()
                if btn_cols[1].button("Move Down", key=f"misc_b_down_{bid}", disabled=idx == len(blocks) - 1):
                    blocks[idx], blocks[idx + 1] = blocks[idx + 1], blocks[idx]
                    st.rerun()
                if btn_cols[2].button("Duplicate", key=f"misc_b_dup_{bid}"):
                    clone = deepcopy(block)
                    clone["id"] = uuid.uuid4().hex
                    blocks.insert(idx + 1, clone)
                    st.rerun()
                if btn_cols[3].button("Delete", key=f"misc_b_del_{bid}"):
                    blocks.pop(idx)
                    st.rerun()

                if btype == "Paragraph":
                    block["text"] = st.text_area("Paragraph Text", value=block.get("text", ""), key=f"misc_p_txt_{bid}")
                    c_b, c_i, c_u = st.columns(3)
                    block["bold"] = c_b.checkbox("Bold", value=block.get("bold", False), key=f"misc_p_b_{bid}")
                    block["italic"] = c_i.checkbox("Italic", value=block.get("italic", False), key=f"misc_p_i_{bid}")
                    block["underline"] = c_u.checkbox("Underline", value=block.get("underline", False), key=f"misc_p_u_{bid}")

                elif btype == "Heading / Subtitle":
                    block["text"] = st.text_input("Heading Text", value=block.get("text", ""), key=f"misc_h_txt_{bid}")

                elif btype in ["Bullet Points", "Numbered List"]:
                    lbl = "Bullet Points (one per line)" if btype == "Bullet Points" else "Numbered Items (one per line)"
                    block["text"] = st.text_area(lbl, value=block.get("text", ""), key=f"misc_l_txt_{bid}")

                elif btype == "Table":
                    # ── TABLE STATE MANAGEMENT FIX ─────────────────────────────────────────
                    # Strategy: use stable per-column-id keys in session_state so that
                    # column header edits never recreate the data_editor key.
                    # Column IDs are created once and stored in the block.
                    block.setdefault("headers", ["Column 1", "Column 2"])
                    block.setdefault("cells", [[""] * len(block["headers"])])
                    block.setdefault("col_ids", [uuid.uuid4().hex for _ in block["headers"]])

                    # Sync col_ids length with headers length
                    while len(block["col_ids"]) < len(block["headers"]):
                        block["col_ids"].append(uuid.uuid4().hex)
                    while len(block["col_ids"]) > len(block["headers"]):
                        block["col_ids"].pop()

                    # Render column name inputs using stable col-id keys
                    new_headers = []
                    for h_idx, (col_id, h_name) in enumerate(zip(block["col_ids"], block["headers"])):
                        new_val = st.text_input(
                            f"Column {h_idx + 1} Name",
                            value=h_name,
                            key=f"misc_tbl_h_{bid}_{col_id}",
                        )
                        new_headers.append(new_val)
                    block["headers"] = new_headers

                    # Ensure all rows match column count
                    for row in block["cells"]:
                        while len(row) < len(block["headers"]):
                            row.append("")
                        while len(row) > len(block["headers"]):
                            row.pop()

                    # Persist each cell under stable row/column IDs. A data_editor
                    # delta must not be reapplied to its own changing input frame.
                    block.setdefault("row_ids", [])
                    while len(block["row_ids"]) < len(block["cells"]):
                        block["row_ids"].append(uuid.uuid4().hex)
                    for ri, (rid, row) in enumerate(zip(block["row_ids"], block["cells"])):
                        cols = st.columns(len(block["headers"]))
                        for ci, cid in enumerate(block["col_ids"]):
                            row[ci] = cols[ci].text_input(
                                f"Row {ri + 1} — {block['headers'][ci]}", value=str(row[ci]),
                                key=f"misc_cell_{bid}_{rid}_{cid}",
                            )
                        if st.button("Delete Table Row", key=f"misc_tbl_delrow_{bid}_{rid}"):
                            block["cells"].pop(ri)
                            block["row_ids"].pop(ri)
                            st.rerun()
                    if st.button("+ Add Table Row", key=f"misc_tbl_addrow_{bid}"):
                        block["cells"].append([""] * len(block["headers"]))
                        block["row_ids"].append(uuid.uuid4().hex)
                        st.rerun()

                    c_add_c, c_del_c = st.columns([1, 1.5])
                    with c_add_c:
                        if st.button("Add Column", key=f"misc_tbl_addcol_{bid}"):
                            new_col_name = f"Column {len(block['headers']) + 1}"
                            block["headers"].append(new_col_name)
                            block["col_ids"].append(uuid.uuid4().hex)
                            for row in block["cells"]:
                                row.append("")
                            st.rerun()
                    with c_del_c:
                        if len(block["headers"]) > 1:
                            del_col_idx = st.selectbox(
                                "Column to Delete",
                                range(len(block["headers"])),
                                format_func=lambda i: block["headers"][i],
                                key=f"misc_tbl_delidx_{bid}",
                            )
                            if st.button("Delete Selected Column", key=f"misc_tbl_delcol_{bid}"):
                                block["headers"].pop(del_col_idx)
                                block["col_ids"].pop(del_col_idx)
                                for row in block["cells"]:
                                    if len(row) > del_col_idx:
                                        row.pop(del_col_idx)
                                    st.rerun()

                elif btype == "Image":
                    try:
                        _handle_image_upload(block, f"misc_blk_img_{bid}")
                    except ValueError as exc:
                        st.error(str(exc))

                elif btype == "Blank Space":
                    block["lines"] = int(st.number_input(
                        "Number of Blank Lines",
                        min_value=1, max_value=15,
                        value=int(block.get("lines", 1)),
                        key=f"misc_space_{bid}",
                    ))

        st.write("")
        c_new_type, c_add_btn = st.columns([2, 1])
        new_block_type = c_new_type.selectbox("Select Content Block Type", BLOCK_TYPES, key="misc_new_block_select")
        if new_block_type == "Table":
            tbl_c1, tbl_c2 = st.columns(2)
            new_tbl_cols = int(tbl_c1.number_input("Number of Columns", min_value=1, max_value=10, value=2, key="misc_new_tbl_cols"))
            new_tbl_rows = int(tbl_c2.number_input("Number of Rows", min_value=1, max_value=20, value=1, key="misc_new_tbl_rows"))
        if c_add_btn.button("+ Add Content Block", key="misc_btn_add_block", use_container_width=True):
            new_block = {"id": uuid.uuid4().hex, "type": new_block_type, "text": ""}
            if new_block_type == "Table":
                new_block.update(
                    headers=[f"Column {i + 1}" for i in range(new_tbl_cols)],
                    col_ids=[uuid.uuid4().hex for _ in range(new_tbl_cols)],
                    cells=[[""] * new_tbl_cols for _ in range(new_tbl_rows)],
                )
            blocks.append(new_block)
            st.rerun()

        # ── ZONE C: Fixed Ending Sections ─────────────────────────────────────
        st.write("")
        st.markdown("---")
        st.info(
            "🔒 **One forced page break** is automatically inserted before the pricing section. "
            "Commercial Terms and Agreement Terms continue naturally after pricing."
        )

        # Pricing
        st.markdown("### Zone C — Pricing")
        data["pricing_enabled"] = st.checkbox("Include Pricing Section", value=data.get("pricing_enabled", True), key="misc_chk_pricing")
        if data["pricing_enabled"]:
            st.caption("Repeated quotation number, date, client details and fixed salutation are placed at the top of this section.")
            st.markdown("*Fixed Text:* `Please find the below pricing for your requirement:`")

            p_rows = data.setdefault("rows", [])
            for r_idx, row in enumerate(p_rows, 1):
                rid = row["id"]
                st.markdown(f"**Row {r_idx}**")
                row["description"] = tidy_description(st.text_area("Description", value=row.get("description", ""), key=f"misc_desc_{rid}"))
                row["amount"] = st.text_input("Amount (Numeric e.g. 180000)", value=row.get("amount", ""), placeholder="180000", key=f"misc_amt_{rid}")
                if row["amount"].strip():
                    try:
                        n_disp, w_disp = misc_amount_display(row["amount"])
                        st.caption(f"Formatted: **{n_disp}** &nbsp; *{w_disp}*")
                    except ValueError as exc:
                        st.error(str(exc))
                if len(p_rows) > 1 and st.button("Delete Row", key=f"misc_delrow_{rid}"):
                    p_rows.remove(row)
                    st.rerun()

            if st.button("+ Add Pricing Row", key="misc_add_pricing_row"):
                p_rows.append({"id": uuid.uuid4().hex, "description": "", "amount": ""})
                st.rerun()

        # Commercial Terms (no page break label — flows naturally)
        st.write("")
        st.markdown("### Zone C — Commercial Terms *(continues after Pricing)*")
        data["terms_enabled"] = st.checkbox("Add Commercial Terms", value=data.get("terms_enabled", bool(data.get("terms"))), key="misc_chk_terms")
        if data["terms_enabled"]:
            _render_commercial_terms_editor(data)

        # Agreement Terms (no page break label — flows naturally)
        st.write("")
        st.markdown("### Zone C — Agreement Terms *(continues after Commercial Terms)*")
        data["agreement_enabled"] = st.checkbox("Add Agreement Terms", value=data.get("agreement_enabled", bool(data.get("agreements"))), key="misc_chk_agreement")
        if data["agreement_enabled"]:
            _render_agreement_terms_editor(data)

        st.caption("Fixed Closing: `For, Nirmaan WaterTech Solutions Pvt. Ltd.` with official seal and signature is automatically appended at the document end.")

        st.markdown("### Signatory Details")
        data["signatory_name"] = person_name(st.text_input("Signatory Name", value=data.get("signatory_name", snapshot.get("signatory", {}).get("name", "")), key="misc_signatory_name"))
        data["signatory_email"] = st.text_input("Signatory Email", value=data.get("signatory_email", snapshot.get("signatory", {}).get("email", "info@nirmaanwatertech.com")), key="misc_signatory_email")

        _render_overall_ai_review(bundle, data)

        # ── Validation & Actions ───────────────────────────────────────────────
        validation_error = None
        try:
            validate(data)
        except (ValueError, TypeError) as exc:
            validation_error = str(exc)
            st.warning(f"⚠️ {validation_error}")

        st.write("")
        act_col1, act_col2, act_col3 = st.columns(3)
        save_clicked = act_col1.button("Save Draft", key="misc_btn_save", use_container_width=True)
        docx_clicked = act_col2.button("Generate DOCX", disabled=bool(validation_error), type="primary", key="misc_btn_docx", use_container_width=True)
        pdf_clicked = act_col3.button("Generate PDF", disabled=bool(validation_error), key="misc_btn_pdf", use_container_width=True)

        def _save_draft():
            data["client"] = st.session_state.get("misc_client", data.get("client", ""))
            data["address"] = st.session_state.get("misc_address", data.get("address", ""))
            data["site"] = st.session_state.get("misc_site", data.get("site", ""))
            data["attention"] = st.session_state.get("misc_attention", data.get("attention", ""))
            data["number"] = st.session_state.get("misc_number", data.get("number", ""))
            data["introduction"] = st.session_state.get("misc_intro", data.get("introduction", ""))
            plant_val = st.session_state.get("misc_plant", data.get("plant", ""))
            data["plant"] = plant_val.removeprefix("Quotation for ").strip()

            snap_copy = deepcopy(snapshot)
            snap_copy["manual_miscellaneous"] = deepcopy(data)
            updated_snap = normalize(snap_copy, check=False)

            success = save_quotation_draft(
                actor,
                q.id,
                rev.id,
                snapshot_data=updated_snap,
                items=[],
                expected_version=q.version,
            )
            if not success:
                raise ValueError("Another user saved changes. Please reopen the quotation.")
            fresh_bundle = get_quotation_bundle(q.id, actor=actor)
            st.session_state["misc_identity"] = (fresh_bundle["quotation"].id, fresh_bundle["revision"].id)
            return fresh_bundle

        if save_clicked or docx_clicked or pdf_clicked:
            try:
                fresh_bundle = _save_draft()
                st.success("Draft saved successfully!")
                if docx_clicked:
                    from documents.docx_export import export_quotation_docx
                    res = export_quotation_docx(actor, q.id, fresh_bundle["revision"].revision_number)
                    st.session_state["misc_download"] = (res["filename"], res["bytes"], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                    st.rerun()
                elif pdf_clicked:
                    from documents.pdf_export import export_quotation_pdf
                    res = export_quotation_pdf(actor, q.id, fresh_bundle["revision"].revision_number)
                    if res.get("success"):
                        st.session_state["misc_download"] = (res["filename"], res["bytes"], "application/pdf")
                        st.rerun()
                    else:
                        st.error(res.get("error", "PDF conversion failed."))
            except Exception as exc:
                st.error(str(exc))

        if st.button("Preview Quotation", key="misc_btn_saved_preview"):
            try:
                validate(data)
                fresh_bundle = _save_draft() if data != snapshot.get("manual_miscellaneous") else bundle
            except Exception as exc:
                st.error(str(exc))
                return
            st.session_state.update(misc_preview_quotation_id=q.id,
                                    misc_preview_revision_number=fresh_bundle["revision"].revision_number,
                                    page="misc_preview")
            st.rerun()

        if st.button("Back to Quotation History", key="misc_btn_history"):
            st.session_state["page"] = "quotation_history"
            st.rerun()

    # ── RIGHT COLUMN: Live Document Preview ───────────────────────────────────
    with preview_col:
        from documents.template_resolver import resolve_city_template
        assets = snapshot.get("asset_versions") or resolve_city_template(q.city)
        tpl_path = assets.get("template_path") if assets else str(MASTER)
        seal_path = assets.get("seal_path") if assets else None
        _render_preview_panel(data, tpl_path, seal_path)
