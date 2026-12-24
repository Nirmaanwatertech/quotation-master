from __future__ import annotations

import copy
import json
from datetime import datetime
from typing import Any, Optional

from database.repositories import (
    audit_log,
    customers as customers_repo,
    quotations as quotations_repo,
    revisions as revisions_repo,
)
from models.customer import Customer
from models.quotation import Quotation
from models.revision import QuotationRevision
from models.user import User
from services.asset_versions import freeze_assets
from services.permissions import require, require_quotation
from services.calculations import calculate_quotation_totals
from services.numbering import generate_new_quotation_number


def create_new_quotation(
    actor: User,
    *,
    quotation_format: str,
    city: str,
    customer_id: Optional[int] = None,
    subject: Optional[str] = None,
    initial_snapshot: Optional[dict] = None,
    serial: Optional[int] = None,
) -> tuple[Quotation, QuotationRevision]:
    """Creates a new quotation with Revision 0."""
    require(actor, "quotation.create")
    if city not in {"mumbai", "ahmedabad"} or quotation_format not in {"plant_equipment", "miscellaneous", "commercial"}:
        raise ValueError("Choose a supported city and quotation format.")
    from datetime import date
    entered_date = (initial_snapshot or {}).get("date")
    quotation_number = generate_new_quotation_number(city, dt=date.fromisoformat(entered_date) if entered_date else None, user_id=actor.id, serial=serial)

    qid = quotations_repo.create(
        quotation_number=quotation_number,
        quotation_format=quotation_format,
        city=city,
        customer_id=customer_id,
        subject=subject,
        current_revision_number=0,
        status="Draft",
        created_by=actor.id,
    )

    snapshot = initial_snapshot or {}
    snapshot["quotation_number"] = quotation_number
    snapshot.setdefault("quotation_format", quotation_format)
    snapshot.setdefault("city", city)
    snapshot.setdefault("revision_number", 0)
    snapshot.setdefault("subject", subject or "")

    # Customer snapshot for historical reproducibility
    if customer_id:
        cust = customers_repo.get_by_id(customer_id)
        if cust:
            snapshot["customer"] = {
                "id": cust.id,
                "company_name": cust.company_name,
                "contact_person": cust.contact_person,
                "email": cust.email,
                "phone": cust.phone,
                "address": cust.address,
                "city": cust.city,
                "state": cust.state,
                "pincode": cust.pincode,
                "gstin": cust.gstin,
            }

    freeze_assets(city, snapshot)
    source = snapshot.get("source_reference")
    if source:
        from pathlib import Path
        from storage.local import default_storage
        from storage.paths import sanitize_filename
        customer = sanitize_filename(snapshot.get("customer", {}).get("company_name", "Client"))
        project = sanitize_filename(snapshot.get("customer", {}).get("site_location") or snapshot.get("subject") or "Project")
        fy = quotation_number.split("/")[1].replace("_", "-")
        if Path(source).is_file():
            snapshot["source_reference"] = default_storage.save(
                f"customers/{customer}/20{fy}/{project}/Quotation Inward/{Path(source).name}", Path(source).read_bytes())
    if quotation_format == "plant_equipment":
        from services.plant_review import initialize, sync
        initialize(snapshot)
        sync(snapshot, actor.id, 0)
    rev_id = revisions_repo.create(
        quotation_id=qid,
        revision_number=0,
        snapshot_data=snapshot,
        created_by=actor.id,
    )

    audit_log.record(
        "quotation_created",
        actor.id,
        entity="quotation",
        entity_id=qid,
        details={"quotation_number": quotation_number, "format": quotation_format, "city": city},
    )

    quotation = quotations_repo.get_by_id(qid)
    revision = revisions_repo.get_by_id(rev_id)
    return quotation, revision


def save_quotation_draft(
    actor: User,
    quotation_id: int,
    revision_id: int,
    *,
    snapshot_data: dict,
    items: list[dict],
    expected_version: Optional[int] = None,
    status: Optional[str] = None,
) -> bool:
    """Saves quotation changes to database. Never relies purely on in-memory state."""
    quotation = quotations_repo.get_by_id(quotation_id)
    if not quotation:
        raise ValueError("Quotation not found.")

    require_quotation(actor, quotation, edit=True)
    supplied_revision = revisions_repo.get_by_id(revision_id)
    if not supplied_revision or supplied_revision.quotation_id != quotation_id:
        raise ValueError("Revision does not belong to quotation.")

    if quotation.quotation_format == "commercial":
        from services.commercial import normalize_commercial
        snapshot_data = normalize_commercial(snapshot_data, validate=True)
        items = snapshot_data["pricing_items"]
    if quotation.quotation_format == "miscellaneous" and snapshot_data.get("manual_miscellaneous"):
        from documents.manual_miscellaneous import normalize
        snapshot_data = normalize(snapshot_data, check=False)
        items = []
    if quotation.quotation_format == "plant_equipment":
        from services.plant_review import sync
        snapshot_data = copy.deepcopy(snapshot_data)
        snapshot_data["equipment"] = [copy.deepcopy(it) for it in items if it.get("item_type") == "equipment"]
        snapshot_data["pricing_items"] = [copy.deepcopy(it) for it in items if it.get("item_type") == "pricing"]
        sync(snapshot_data, actor.id, quotation.current_revision_number + 1, supplied_revision.get_snapshot())
    # Calculate financial totals
    pricing_items = [it for it in items if it.get("item_type") == "pricing" or "rate" in it]
    ov_disc = snapshot_data.get("pricing", {}).get("overall_discount", 0)
    add_chg = snapshot_data.get("pricing", {}).get("additional_charges", 0)
    totals = calculate_quotation_totals(pricing_items, ov_disc, add_chg)

    if quotation.quotation_format == "commercial":
        from services.commercial import quoted_amount
        from services.calculations import format_inr, amount_in_words_inr
        amount = quoted_amount(snapshot_data["quoted_amount"])
        totals.update(grand_total=amount, round_off=0, grand_total_in_words=amount_in_words_inr(amount), formatted_grand_total=format_inr(amount))
    snapshot_data["calculations"] = {
        "subtotal": str(totals["subtotal"]),
        "line_discounts": str(totals["line_discounts"]),
        "overall_discount": str(totals["overall_discount"]),
        "taxable_amount": str(totals["taxable_amount"]),
        "tax_amount": str(totals["tax_amount"]),
        "additional_charges": str(totals["additional_charges"]),
        "round_off": str(totals["round_off"]),
        "grand_total": str(totals["grand_total"]),
        "grand_total_in_words": totals["grand_total_in_words"],
        "formatted_grand_total": totals["formatted_grand_total"],
    }
    snapshot_data["last_saved_at"] = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")

    from sqlalchemy import insert, update
    from database.connection import transaction
    from database.tables import quotations, quotation_revisions, quotation_items
    snapshot_data.setdefault("quotation_format", quotation.quotation_format)
    freeze_assets(quotation.city, snapshot_data)
    # Compare-and-swap header and append snapshot in one transaction.
    with transaction() as conn:
        if quotation.quotation_format in ("commercial", "miscellaneous") and conn.engine.name == "sqlite":
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        result = conn.execute(update(quotations).where(
            quotations.c.id == quotation_id,
            quotations.c.version == (expected_version if expected_version is not None else quotation.version),
        ).values(version=quotations.c.version + 1,
                 current_revision_number=quotation.current_revision_number + 1,
                 subject=snapshot_data.get("subject", quotation.subject),
                 updated_by=actor.id, status=status or "Draft"))
        if result.rowcount != 1:
            return False
        if (quotation.quotation_format == 'commercial' and snapshot_data.get('manual_commercial')) or (quotation.quotation_format == 'miscellaneous' and snapshot_data.get('manual_miscellaneous')):
            manual_key = 'manual_commercial' if quotation.quotation_format == 'commercial' else 'manual_miscellaneous'
            import re
            from sqlalchemy import select
            from database.repositories.number_reservations import reserve_in_transaction
            from services.numbering import get_city_code
            requested = snapshot_data[manual_key]['number'].strip()
            if len(requested) > 100:
                raise ValueError('Quotation Number must be at most 100 characters.')
            duplicate = conn.execute(select(quotations.c.id).where(
                quotations.c.quotation_number == requested, quotations.c.id != quotation_id)).first()
            if duplicate:
                raise ValueError('This quotation number is already assigned to another quotation.')
            standard = re.fullmatch(r'NWTS/(\d{2}_\d{2})/(\d+)', requested)
            if requested != quotation.quotation_number and standard:
                reserve_in_transaction(conn, financial_year=standard[1], city_code=get_city_code(quotation.city),
                                       serial=int(standard[2]), user_id=actor.id)
            conn.execute(update(quotations).where(quotations.c.id==quotation_id).values(quotation_number=requested))
            snapshot_data['quotation_number'] = requested
            snapshot_data[manual_key]['number'] = requested
        elif quotation.quotation_format == "commercial":
            from datetime import date
            from services.numbering import get_financial_year, get_city_code
            from database.repositories.number_reservations import reserve_in_transaction
            fy = get_financial_year(date.fromisoformat(snapshot_data["date"]))
            fy = fy[2:4]+"_"+fy[-2:]
            serial = int(snapshot_data.get("quotation_serial") or quotation.quotation_number.rsplit("/",1)[-1])
            requested = f"NWTS/{fy}/{serial:03d}"
            if requested != quotation.quotation_number:
                requested = reserve_in_transaction(conn, financial_year=fy, city_code=get_city_code(quotation.city), serial=serial, user_id=actor.id)
                conn.execute(update(quotations).where(quotations.c.id==quotation_id).values(quotation_number=requested))
            snapshot_data["quotation_number"] = requested
            snapshot_data["quotation_serial"] = serial
        else:
            snapshot_data.setdefault("quotation_number", quotation.quotation_number)
        snapshot_data["revision_number"] = quotation.current_revision_number + 1
        new_id = conn.execute(insert(quotation_revisions).values(
            quotation_id=quotation_id, revision_number=snapshot_data["revision_number"],
            snapshot_data=json.dumps(snapshot_data), created_by=actor.id,
            subtotal=str(totals["subtotal"]), tax_amount=str(totals["tax_amount"]),
            total_amount=str(totals["grand_total"]))).inserted_primary_key[0]
        columns = set(quotation_items.c.keys()) - {"id", "revision_id", "sort_order"}
        for i, item in enumerate(items):
            values = {k: str(v) if k in {"quantity", "rate", "amount", "discount_percent", "tax_percent"} else v
                      for k, v in item.items() if k in columns}
            conn.execute(insert(quotation_items).values(**values, revision_id=new_id, sort_order=i))
    audit_log.record("draft_saved", actor.id, entity="quotation", entity_id=quotation_id,
                     details={"revision_id": new_id})
    return True


def create_new_revision(
    actor: User, quotation_id: int
) -> tuple[Quotation, QuotationRevision]:
    """Creates a new revision based on the latest saved revision."""
    quotation = quotations_repo.get_by_id(quotation_id)
    if not quotation:
        raise ValueError("Quotation not found.")

    require_quotation(actor, quotation, edit=True)
    latest_rev = revisions_repo.get_latest_for_quotation(quotation_id)
    if not latest_rev:
        raise ValueError("No existing revision found.")

    snapshot = latest_rev.get_snapshot()
    snapshot["parent_revision"] = latest_rev.revision_number
    previous = [item.to_dict() for item in revisions_repo.get_items(latest_rev.id)]
    if quotation.quotation_format == "plant_equipment" and snapshot.get("plant_review"):
        previous = copy.deepcopy(snapshot.get("equipment", [])) + copy.deepcopy(snapshot.get("pricing_items", []))
    if not save_quotation_draft(actor, quotation_id, latest_rev.id,
                                snapshot_data=snapshot, items=previous,
                                expected_version=quotation.version):
        raise ValueError("Quotation changed concurrently. Reopen before revising.")
    return quotations_repo.get_by_id(quotation_id), revisions_repo.get_latest_for_quotation(quotation_id)


def duplicate_quotation(
    actor: User, quotation_id: int, new_city: Optional[str] = None
) -> tuple[Quotation, QuotationRevision]:
    """Duplicates an existing quotation into a new quotation with a new number and Draft status."""
    source_q = quotations_repo.get_by_id(quotation_id)
    if not source_q:
        raise ValueError("Source quotation not found.")

    require(actor, "quotation.create")
    require_quotation(actor, source_q)
    source_rev = revisions_repo.get_latest_for_quotation(quotation_id)
    if not source_rev:
        raise ValueError("Source revision not found.")

    target_city = new_city.lower() if new_city else source_q.city
    from datetime import date
    source_date = source_rev.get_snapshot().get("date")
    new_number = generate_new_quotation_number(target_city, dt=date.fromisoformat(source_date) if source_date else None, user_id=actor.id)

    new_qid = quotations_repo.create(
        quotation_number=new_number,
        quotation_format=source_q.quotation_format,
        city=target_city,
        customer_id=source_q.customer_id,
        project_id=source_q.project_id,
        subject=source_q.subject,
        current_revision_number=0,
        status="Draft",
        created_by=actor.id,
    )

    dup_snapshot = copy.deepcopy(source_rev.get_snapshot())
    dup_snapshot["quotation_number"] = new_number
    if dup_snapshot.get("manual_miscellaneous"):
        dup_snapshot["manual_miscellaneous"]["number"] = new_number
    if dup_snapshot.get("manual_commercial"):
        dup_snapshot["manual_commercial"]["number"] = new_number
    dup_snapshot["revision_number"] = 0
    dup_snapshot["quotation_serial"] = int(new_number.rsplit("/", 1)[-1])
    dup_snapshot["city"] = target_city
    dup_snapshot["duplicated_from"] = source_q.quotation_number

    freeze_assets(target_city, dup_snapshot)
    new_rev_id = revisions_repo.create(
        quotation_id=new_qid,
        revision_number=0,
        snapshot_data=dup_snapshot,
        subtotal=source_rev.subtotal,
        discount=source_rev.discount,
        tax_amount=source_rev.tax_amount,
        total_amount=source_rev.total_amount,
        currency=source_rev.currency,
        signatory_name=source_rev.signatory_name,
        signatory_designation=source_rev.signatory_designation,
        plant_image_path=source_rev.plant_image_path,
        created_by=actor.id,
    )

    source_items = revisions_repo.get_items(source_rev.id)
    revisions_repo.save_items(new_rev_id, [it.to_dict() for it in source_items])

    audit_log.record(
        "quotation_duplicated",
        actor.id,
        entity="quotation",
        entity_id=new_qid,
        details={"source_quotation": source_q.quotation_number, "new_quotation": new_number},
    )

    return quotations_repo.get_by_id(new_qid), revisions_repo.get_by_id(new_rev_id)


def get_quotation_bundle(quotation_id: int, revision_number: Optional[int] = None, *, actor: User) -> dict:
    """Retrieves quotation, requested revision, items, and customer info in a single call."""
    q = quotations_repo.get_by_id(quotation_id)
    if not q:
        raise ValueError(f"Quotation {quotation_id} not found.")

    require_quotation(actor, q)
    if revision_number is not None:
        rev = revisions_repo.get_by_quotation_and_revision_number(quotation_id, revision_number)
    else:
        rev = revisions_repo.get_by_quotation_and_revision_number(quotation_id, q.current_revision_number)

    if not rev:
        rev = revisions_repo.get_latest_for_quotation(quotation_id)

    items = revisions_repo.get_items(rev.id) if rev else []
    cust = customers_repo.get_by_id(q.customer_id) if q.customer_id else None

    return {
        "quotation": q,
        "revision": rev,
        "items": items,
        "customer": cust,
        "snapshot": rev.get_snapshot() if rev else {},
    }


def delete_quotation(actor: User, quotation_id: int, *, expected_version: int) -> None:
    """Remove a quotation and its database children atomically, and free its number for reuse."""
    from sqlalchemy import insert, select, update
    from database.connection import transaction
    from database.tables import (
        audit_log as audit_table, generated_documents, number_reservations, quotation_items,
        quotation_revisions, quotations, reviews,
    )

    quotation = quotations_repo.get_by_id(quotation_id)
    if quotation is None:
        raise ValueError("Quotation no longer exists. Refresh Quotation History.")
    require_quotation(actor, quotation, edit=True)
    with transaction() as conn:
        # Take a write lock and reject a stale confirmation before touching children.
        locked = conn.execute(update(quotations).where(
            quotations.c.id == quotation_id,
            quotations.c.version == expected_version,
        ).values(version=expected_version + 1))
        if not locked.rowcount:
            raise ValueError("Quotation changed. Refresh Quotation History before deleting.")
        revision_ids = select(quotation_revisions.c.id).where(quotation_revisions.c.quotation_id == quotation_id)
        # Every number this quotation held: its current one and any it had before being renumbered
        held = {quotation.quotation_number}
        for (snapshot,) in conn.execute(select(quotation_revisions.c.snapshot_data).where(
                quotation_revisions.c.quotation_id == quotation_id)):
            try:
                number = json.loads(snapshot or "{}").get("quotation_number")
            except (TypeError, ValueError):
                number = None
            if isinstance(number, str) and number.strip():
                held.add(number.strip())
        conn.execute(generated_documents.delete().where(generated_documents.c.quotation_id == quotation_id))
        conn.execute(reviews.delete().where(reviews.c.quotation_id == quotation_id))
        conn.execute(quotation_items.delete().where(quotation_items.c.revision_id.in_(revision_ids)))
        conn.execute(quotation_revisions.delete().where(quotation_revisions.c.quotation_id == quotation_id))
        conn.execute(quotations.delete().where(quotations.c.id == quotation_id))
        # Free those numbers so a new quotation can use them again, unless another quotation has one
        in_use = select(quotations.c.quotation_number).where(quotations.c.quotation_number.in_(held))
        conn.execute(number_reservations.delete().where(
            number_reservations.c.quotation_number.in_(held),
            number_reservations.c.quotation_number.not_in(in_use)))
        conn.execute(insert(audit_table).values(
            user_id=actor.id, action="quotation.delete", entity="quotation", entity_id=str(quotation_id),
            details=json.dumps({"quotation_number": quotation.quotation_number}),
        ))
