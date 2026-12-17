"""Show a PDF as page images. Chrome blocks PDFs embedded as data: URLs in frames
("This page has been blocked by Chrome"), so previews never embed the PDF itself."""
from __future__ import annotations

from io import BytesIO

import streamlit as st


@st.cache_data(show_spinner=False, max_entries=24)
def pdf_page_images(pdf_bytes: bytes, scale: float = 1.5) -> list[bytes]:
    import pypdfium2 as pdfium
    images = []
    with pdfium.PdfDocument(pdf_bytes) as pdf:
        for page in pdf:
            try:
                bitmap = page.render(scale=scale)
                try:
                    output = BytesIO()
                    bitmap.to_pil().save(output, format="PNG")
                    images.append(output.getvalue())
                finally:
                    bitmap.close()
            finally:
                page.close()
    return images


def show_pdf_pages(pdf_bytes: bytes) -> None:
    """Every page of the PDF, full width, in order."""
    try:
        pages = pdf_page_images(pdf_bytes)
    except Exception as exc:  # a damaged PDF must not break the editor
        st.warning(f"The PDF preview could not be shown ({exc}). Use Download PDF to open it.")
        return
    for number, image in enumerate(pages, 1):
        st.image(image, caption=f"Page {number} of {len(pages)}" if len(pages) > 1 else None, use_container_width=True)
