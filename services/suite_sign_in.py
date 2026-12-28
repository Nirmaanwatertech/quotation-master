"""Accept one-use sign-in tickets verified by the trusted Nirmaan portal."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
import time
import unicodedata
from urllib.parse import urlsplit

import httpx
from sqlalchemy import insert, delete, select, update
from sqlalchemy.exc import IntegrityError

from config.settings import get_secret
from database.connection import transaction
from database.repositories import audit_log, users as users_repo
from database.tables import suite_launch_tickets, users
from models.user import User
from services.authentication import AuthError


class SuiteTicketExpired(AuthError):
    """The portal must issue a fresh credential after the app has woken up."""


def suite_portal_url() -> str:
    # Never follow an issuer or verification URL supplied by the browser or the ticket.
    origin = str(get_secret("SUITE_PORTAL_URL", "https://nirmaan-software-eta.vercel.app")).rstrip("/")
    parsed = urlsplit(origin)
    local = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
    if (parsed.scheme != "https" and not local) or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path:
        raise AuthError("Nirmaan sign-in is not configured correctly. Contact your administrator.")
    return origin


def authenticate_suite_ticket(ticket: str) -> User:
    if not isinstance(ticket, str) or not ticket or len(ticket) > 4096:
        raise AuthError("Invalid sign-in link. Open Quotation Master from Nirmaan again.")
    origin = suite_portal_url()
    try:
        for attempt in range(3):
            try:
                response = httpx.post(
                    f"{origin}/api/quotation/verify",
                    headers={"Authorization": f"Bearer {ticket}"},
                    timeout=8,
                    follow_redirects=False,
                )
            except httpx.TransportError:
                if attempt == 2:
                    raise
            else:
                if response.status_code not in {502, 503, 504} or attempt == 2:
                    break
            time.sleep(attempt + 1)
        if response.status_code == 401:
            raise SuiteTicketExpired("Refreshing your Nirmaan sign-in after wake-up…")
        response.raise_for_status()
        identity = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise AuthError("Nirmaan sign-in could not be verified. Open Quotation Master from Nirmaan again.") from exc

    if not isinstance(identity, dict):
        raise AuthError("Invalid Nirmaan sign-in response.")
    email, ticket_id, expires_at = (identity.get(k) for k in ("email", "ticketId", "expiresAt"))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if type(expires_at) is int and 0 < expires_at <= int(time.time()):
        raise SuiteTicketExpired("Refreshing your Nirmaan sign-in after wake-up…")
    if (not isinstance(email, str) or "@" not in email or
            not isinstance(ticket_id, str) or not 1 <= len(ticket_id) <= 128 or
            type(expires_at) is not int or not 0 < expires_at - int(time.time()) <= 60):
        raise AuthError("Invalid or expired sign-in link. Open Quotation Master from Nirmaan again.")
    email = email.strip().lower()
    name, role, employee_code = (identity.get(k) for k in ("name", "role", "employeeCode"))
    if employee_code is not None and employee_code != "" and (
            not isinstance(employee_code, str) or not employee_code.strip() or len(employee_code.strip()) > 50):
        raise AuthError("Your Nirmaan employee ID is invalid. Contact your administrator.")
    # The portal's staff directory is the company roster: its employee ID wins over an older one stored here.
    portal_code = employee_code.strip().upper() if isinstance(employee_code, str) and employee_code.strip() else None
    user = users_repo.get_by_login(email)
    # Disabled and locked local accounts remain blocked; verified directory details sync below.
    if user is not None and user.email.lower() != email:
        user = None  # matched someone's employee ID, not this email
    linked_by_name = False
    if user is None and isinstance(name, str) and name.strip():
        # Same person stored here under an older email: one active account with exactly this name.
        same_name = [u for u in users_repo.list_all() if u.is_active and _norm(u.full_name) == _norm(name)]
        if len(same_name) == 1:
            user, linked_by_name = same_name[0], True
    if user is not None and not user.is_active:
        raise AuthError("Your Quotation Master account is disabled. Contact your administrator.")
    if user is not None and user.locked_until and user.locked_until > now:
        raise AuthError("Your Quotation Master account is temporarily locked. Try again later.")
    new_account = None
    if user is None:
        # These fields come only from the portal's authenticated server response, never URL claims.
        role_map = {"DIRECTOR": "director", "ADMIN": "admin", "EMPLOYEE": "employee"}
        if (not isinstance(name, str) or not name.strip() or len(name.strip()) > 255 or
                not isinstance(role, str) or role not in role_map or len(email) > 255):
            raise AuthError("Nirmaan account details are incomplete. Open Quotation Master from Nirmaan again.")
        new_account = dict(employee_id=portal_code or "SUITE-" + hashlib.sha256(email.encode()).hexdigest()[:32],
                           email=email, full_name=name.strip(), role=role_map[role], is_active=True,
                           password_hash=None, must_set_password=True)
    moved_aside = []
    try:
        with transaction() as conn:
            conn.execute(delete(suite_launch_tickets).where(suite_launch_tickets.c.expires_at < now))
            conn.execute(insert(suite_launch_tickets).values(
                ticket_id=ticket_id, expires_at=datetime.fromtimestamp(expires_at, timezone.utc).replace(tzinfo=None)))
            own_id = user.id if user is not None else None
            if portal_code and (user is None or user.employee_id != portal_code):
                # Whoever still holds this ID from an older numbering keeps their account under <ID>-OLD<n>;
                # they get their own roster ID the next time they open Quotation Master from Nirmaan.
                for holder in conn.execute(select(users.c.id).where(users.c.employee_id == portal_code, users.c.id != own_id)).all():
                    conn.execute(update(users).where(users.c.id == holder.id).values(employee_id=f"{portal_code}-OLD{holder.id}"[:50]))
                    moved_aside.append(holder.id)
            if new_account is not None:
                result = conn.execute(insert(users).values(**new_account))
                user_id = result.inserted_primary_key[0]
            else:
                user_id = user.id
                # The central directory owns profile and role changes for Suite users.
                changes = {}
                role_map = {"DIRECTOR": "director", "ADMIN": "admin", "EMPLOYEE": "employee"}
                if isinstance(name, str) and name.strip() and len(name.strip()) <= 255 and isinstance(role, str) and role in role_map:
                    changes.update(full_name=name.strip(), role=role_map[role])
                if portal_code and user.employee_id != portal_code:
                    changes["employee_id"] = portal_code
                if linked_by_name:
                    changes["email"] = email
                if changes:
                    conn.execute(update(users).where(users.c.id == user_id).values(**changes))
    except IntegrityError as exc:
        raise AuthError("This sign-in link was already used or your account was just created. Open Quotation Master from Nirmaan again.") from exc
    user = users_repo.get_by_id(user_id)
    if new_account is not None:
        audit_log.record("suite_account_created", user.id, entity="user", entity_id=user.id,
                         details={"role": user.role, "employee_id": user.employee_id})
    for holder_id in moved_aside:
        audit_log.record("suite_employee_id_released", user.id, entity="user", entity_id=holder_id,
                         details={"employee_id": user.employee_id})
    if linked_by_name:
        audit_log.record("suite_account_linked", user.id, entity="user", entity_id=user.id,
                         details={"email": user.email, "employee_id": user.employee_id})
    audit_log.record("suite_login", user.id)
    return user


def _norm(value: str) -> str:
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", value or "").lower()).replace("_", "")
