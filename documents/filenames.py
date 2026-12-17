from __future__ import annotations

import re


def sanitize_filename_part(text: str) -> str:
    """Removes or replaces characters unsafe for filesystems and URLs."""
    if not text:
        return ""
    # Replace slashes and hyphens with underscores
    cleaned = re.sub(r'[/\\:*?"<>|]', "_", text)
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned)
    return cleaned.strip("._")


_UNSAFE = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", _UNSAFE.sub("-", str(text or ""))).strip(" .-")


def _file_date(value: str) -> str:
    """dd/mm/yyyy (or yyyy-mm-dd) as dd-mm-yyyy."""
    value = str(value or "").strip()
    iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value[:10])
    if iso:
        return f"{iso[3]}-{iso[2]}-{iso[1]}"
    return value.replace("/", "-").replace(".", "-")


def generate_quotation_filename(
    quotation_number: str,
    customer_name: str,
    revision_number: int = 0,
    extension: str = "docx",
    *, subject: str = "", quotation_date: str = "", customer_count: int = 1,
) -> str:
    """The company naming: Quotation (<serial>) <Subject> - <Client> (<dd-mm-yyyy>), e.g.

    Quotation (230) RO Spare - Apollo Hospital (15-12-2026).docx
    A revision adds " R<n>" so it never replaces the earlier revision's file. customer_count is accepted
    for older callers and no longer used.
    """
    serial = _clean(re.split(r"[/\\]", str(quotation_number or "").strip())[-1]) or "Draft"
    subject = re.sub(r"^\s*quotation\s+for\s+", "", str(subject or ""), flags=re.I)
    subject, client, when = _clean(subject)[:80], _clean(customer_name)[:80], _clean(_file_date(quotation_date))
    name = f"Quotation ({serial})"
    if subject:
        name += f" {subject}"
    if client:
        name += f" - {client}" if subject else f" {client}"
    if when:
        name += f" ({when})"
    if int(revision_number or 0) > 0:
        name += f" R{int(revision_number)}"
    return f"{name}.{extension.lstrip('.')}"
