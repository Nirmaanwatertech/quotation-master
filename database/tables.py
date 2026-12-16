"""SQLAlchemy Table definitions for Nirmaan Quotation Master.

Supports SQLite (development) and PostgreSQL (production).
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

metadata = MetaData()


def _now():
    return datetime.utcnow()


# 1. Users
users = Table(
    "users",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("employee_id", String(50), nullable=False, unique=True, index=True),
    Column("email", String(255), nullable=False, unique=True, index=True),
    Column("full_name", String(255), nullable=False),
    Column("role", String(30), nullable=False, default="employee"),
    Column("city", String(50)),
    Column("password_hash", String(255)),
    Column("is_active", Boolean, nullable=False, default=True),
    Column("must_set_password", Boolean, nullable=False, default=True),
    Column("failed_attempts", Integer, nullable=False, default=0),
    Column("locked_until", DateTime),
    Column("created_at", DateTime, nullable=False, default=_now),
    Column("updated_at", DateTime, nullable=False, default=_now, onupdate=_now),
)

# One-use Suite handoffs, shared across workers and retained until the ticket expires.
suite_launch_tickets = Table(
    "suite_launch_tickets",
    metadata,
    Column("ticket_id", String(128), primary_key=True),
    Column("expires_at", DateTime, nullable=False, index=True),
)

# 2. Customers
customers = Table(
    "customers",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("company_name", String(255), nullable=False, index=True),
    Column("contact_person", String(255)),
    Column("email", String(255)),
    Column("phone", String(50)),
    Column("address", Text),
    Column("city", String(100)),
    Column("state", String(100)),
    Column("pincode", String(20)),
    Column("gstin", String(20)),
    Column("notes", Text),
    Column("created_by", Integer, ForeignKey("users.id")),
    Column("created_at", DateTime, nullable=False, default=_now),
    Column("updated_at", DateTime, nullable=False, default=_now, onupdate=_now),
)

# 3. Projects
projects = Table(
    "projects",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("customer_id", Integer, ForeignKey("customers.id"), nullable=False, index=True),
    Column("name", String(255), nullable=False),
    Column("site_location", String(255)),
    Column("city", String(100)),
    Column("description", Text),
    Column("created_at", DateTime, nullable=False, default=_now),
)

# 4. Quotations
quotations = Table(
    "quotations",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("quotation_number", String(100), nullable=False, unique=True, index=True),
    Column("quotation_format", String(50), nullable=False),  # plant_equipment, miscellaneous, commercial
    Column("city", String(50), nullable=False),  # mumbai, ahmedabad
    Column("customer_id", Integer, ForeignKey("customers.id"), nullable=True, index=True),
    Column("project_id", Integer, ForeignKey("projects.id"), nullable=True),
    Column("subject", String(500)),
    Column("current_revision_number", Integer, nullable=False, default=0),
    Column("status", String(50), nullable=False, default="Draft"),  # Draft, Under Review, Approved, Generated, Sent, Revised, Cancelled
    Column("created_by", Integer, ForeignKey("users.id")),
    Column("updated_by", Integer, ForeignKey("users.id")),
    Column("is_archived", Boolean, nullable=False, default=False),
    Column("version", Integer, nullable=False, default=1),  # optimistic locking
    Column("created_at", DateTime, nullable=False, default=_now),
    Column("updated_at", DateTime, nullable=False, default=_now, onupdate=_now),
)

# 5. Quotation Revisions
quotation_revisions = Table(
    "quotation_revisions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("quotation_id", Integer, ForeignKey("quotations.id"), nullable=False, index=True),
    Column("revision_number", Integer, nullable=False, default=0),
    Column("snapshot_data", Text, nullable=False),  # Complete JSON snapshot
    Column("subtotal", String(50), default="0.00"),
    Column("discount", String(50), default="0.00"),
    Column("tax_amount", String(50), default="0.00"),
    Column("total_amount", String(50), default="0.00"),
    Column("currency", String(10), default="INR"),
    Column("signatory_name", String(255)),
    Column("signatory_designation", String(255)),
    Column("plant_image_path", String(500)),
    Column("notes", Text),
    Column("created_by", Integer, ForeignKey("users.id")),
    Column("created_at", DateTime, nullable=False, default=_now),
)

# 6. Quotation Items
quotation_items = Table(
    "quotation_items",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("revision_id", Integer, ForeignKey("quotation_revisions.id"), nullable=False, index=True),
    Column("item_type", String(50), nullable=False, default="pricing"),  # equipment, pricing, scope
    Column("sr_no", Integer, default=1),
    Column("item_name", String(255)),
    Column("description", Text),
    Column("make", String(100)),
    Column("model", String(100)),
    Column("quantity", String(50)),
    Column("unit", String(50)),
    Column("rate", String(50)),
    Column("discount_percent", String(50)),
    Column("tax_percent", String(50)),
    Column("amount", String(50)),
    Column("remarks", Text),
    Column("sort_order", Integer, default=0),
)

# 7. Terms Master
terms = Table(
    "terms",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("term_code", String(50), unique=True, index=True),
    Column("title", String(255), nullable=False),
    Column("category", String(50), nullable=False, default="commercial"),
    Column("text", Text, nullable=False),
    Column("is_default", Boolean, nullable=False, default=True),
    Column("sort_order", Integer, nullable=False, default=0),
    Column("is_active", Boolean, nullable=False, default=True),
)

# 8. Assets
assets = Table(
    "assets",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("asset_type", String(50), nullable=False),  # seal, signature, logo, plant_image, template
    Column("city", String(50)),  # mumbai, ahmedabad, or all
    Column("name", String(255), nullable=False),
    Column("file_path", String(500), nullable=False),
    Column("category", String(100)),
    Column("metadata_json", Text),
    Column("is_active", Boolean, nullable=False, default=True),
    Column("created_at", DateTime, nullable=False, default=_now),
)

# 9. Extraction Jobs
extraction_jobs = Table(
    "extraction_jobs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("file_name", String(255), nullable=False),
    Column("file_type", String(50), nullable=False),
    Column("storage_path", String(500), nullable=False),
    Column("status", String(50), nullable=False, default="pending"),  # pending, completed, failed
    Column("extraction_method", String(50)),  # direct_pdf, direct_docx, ocr, hybrid
    Column("confidence_score", Float, default=1.0),
    Column("extracted_data", Text),  # JSON
    Column("created_by", Integer, ForeignKey("users.id")),
    Column("created_at", DateTime, nullable=False, default=_now),
)

# 10. Reviews
reviews = Table(
    "reviews",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("quotation_id", Integer, ForeignKey("quotations.id"), nullable=False, index=True),
    Column("revision_id", Integer, ForeignKey("quotation_revisions.id"), nullable=True),
    Column("reviewer_id", Integer, ForeignKey("users.id")),
    Column("status", String(50), nullable=False),  # approved, rejected, revision_requested
    Column("comments", Text),
    Column("ai_analysis", Text),  # JSON recommendations
    Column("created_at", DateTime, nullable=False, default=_now),
)

# 11. Number Reservations
number_reservations = Table(
    "number_reservations",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("financial_year", String(20), nullable=False, index=True),
    Column("city_code", String(10), nullable=False, index=True),
    Column("prefix", String(20), nullable=False),
    Column("sequence_number", Integer, nullable=False),
    Column("quotation_number", String(100), nullable=False, unique=True, index=True),
    Column("reserved_by", Integer, ForeignKey("users.id")),
    Column("reserved_at", DateTime, nullable=False, default=_now),
)

# 12. Generated Documents
generated_documents = Table(
    "generated_documents",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("quotation_id", Integer, ForeignKey("quotations.id"), nullable=False, index=True),
    Column("revision_id", Integer, ForeignKey("quotation_revisions.id"), nullable=False, index=True),
    Column("doc_type", String(20), nullable=False),  # docx, pdf
    Column("file_name", String(255), nullable=False),
    Column("file_path", String(500), nullable=False),
    Column("file_size", Integer),
    Column("checksum", String(64)),
    Column("generated_by", Integer, ForeignKey("users.id")),
    Column("generated_at", DateTime, nullable=False, default=_now),
)

# 13. Audit Log
audit_log = Table(
    "audit_log",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id")),
    Column("action", String(100), nullable=False),
    Column("entity", String(100)),
    Column("entity_id", String(100)),
    Column("details", Text),
    Column("created_at", DateTime, nullable=False, default=_now),
)

# 14. Password Reset Tokens
password_reset_tokens = Table(
    "password_reset_tokens",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("token", String(255), nullable=False, unique=True, index=True),
    Column("expires_at", DateTime, nullable=False),
    Column("is_used", Boolean, nullable=False, default=False),
    Column("created_at", DateTime, nullable=False, default=_now),
)
