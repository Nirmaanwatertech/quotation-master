"""Accept one-use sign-in tickets verified by the trusted Nirmaan portal."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import time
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


def authenticate_suite_ticket(ticket: str) -> User:
    if not isinstance(ticket, str) or not ticket or len(ticket) > 4096:
        raise AuthError("Invalid sign-in link. Open Quotation Master from Nirmaan again.")
    # Never follow an issuer or verification URL supplied by the browser or the ticket.
    origin = str(get_secret("SUITE_PORTAL_URL", "https://nirmaan-software-eta.vercel.app")).rstrip("/")
    parsed = urlsplit(origin)
    local = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
    if (parsed.scheme != "https" and not local) or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path:
        raise AuthError("Nirmaan sign-in is not configured correctly. Contact your administrator.")
    try:
        response = httpx.post(
            f"{origin}/api/quotation/verify",
            headers={"Authorization": f"Bearer {ticket}"},
            timeout=15,
            follow_redirects=False,
        )
        response.raise_for_status()
        identity = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise AuthError("Nirmaan sign-in could not be verified. Open Quotation Master from Nirmaan again.") from exc

    if not isinstance(identity, dict):
        raise AuthError("Invalid Nirmaan sign-in response.")
    email, ticket_id, expires_at = (identity.get(k) for k in ("email", "ticketId", "expiresAt"))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if (not isinstance(email, str) or "@" not in email or
            not isinstance(ticket_id, str) or not 1 <= len(ticket_id) <= 128 or
            type(expires_at) is not int or not 0 < expires_at - int(time.time()) <= 60):
        raise AuthError("Invalid or expired sign-in link. Open Quotation Master from Nirmaan again.")
    user = users_repo.get_by_login(email)
    # Disabled and locked local accounts remain blocked; verified directory details sync below.
    if user is not None and (user.email.lower() != email.strip().lower() or not user.is_active):
        raise AuthError("Your Quotation Master account is disabled. Contact your administrator.")
    if user is not None and user.locked_until and user.locked_until > now:
        raise AuthError("Your Quotation Master account is temporarily locked. Try again later.")
    new_account = None
    if user is None:
        # These fields come only from the portal's authenticated server response, never URL claims.
        name, role, employee_code = (identity.get(k) for k in ("name", "role", "employeeCode"))
        role_map = {"DIRECTOR": "director", "ADMIN": "admin", "EMPLOYEE": "employee"}
        if (not isinstance(name, str) or not name.strip() or len(name.strip()) > 255 or
                not isinstance(role, str) or role not in role_map or len(email) > 255):
            raise AuthError("Nirmaan account details are incomplete. Open Quotation Master from Nirmaan again.")
        if employee_code is None or employee_code == "":
            employee_code = "SUITE-" + hashlib.sha256(email.strip().lower().encode()).hexdigest()[:32]
        if not isinstance(employee_code, str) or not employee_code.strip() or len(employee_code.strip()) > 50:
            raise AuthError("Your Nirmaan employee ID is invalid. Contact your administrator.")
        new_account = dict(employee_id=employee_code.strip().upper(), email=email.strip().lower(),
                           full_name=name.strip(), role=role_map[role], is_active=True,
                           password_hash=None, must_set_password=True)
    try:
        with transaction() as conn:
            conn.execute(delete(suite_launch_tickets).where(suite_launch_tickets.c.expires_at < now))
            conn.execute(insert(suite_launch_tickets).values(
                ticket_id=ticket_id, expires_at=datetime.fromtimestamp(expires_at, timezone.utc).replace(tzinfo=None)))
            if new_account is not None:
                # A matching employee ID with a different email must never silently link accounts.
                if conn.execute(select(users.c.id).where(users.c.employee_id == new_account["employee_id"])).first():
                    raise AuthError("Your employee ID belongs to a different Quotation Master email. Contact your administrator to link the correct account.")
                result = conn.execute(insert(users).values(**new_account))
                user_id = result.inserted_primary_key[0]
            else:
                user_id = user.id
                # The central directory owns profile and role changes for Suite users.
                name, role, code = (identity.get(k) for k in ("name", "role", "employeeCode"))
                role_map = {"DIRECTOR": "director", "ADMIN": "admin", "EMPLOYEE": "employee"}
                if isinstance(name, str) and name.strip() and len(name.strip()) <= 255 and isinstance(role, str) and role in role_map:
                    fields = {"full_name": name.strip(), "role": role_map[role]}
                    if isinstance(code, str) and code.strip() and len(code.strip()) <= 50:
                        fields["employee_id"] = code.strip().upper()
                    conn.execute(update(users).where(users.c.id == user_id).values(**fields))
    except IntegrityError as exc:
        raise AuthError("This sign-in link was already used or your account was just created. Open Quotation Master from Nirmaan again.") from exc
    user = users_repo.get_by_id(user_id)
    if new_account is not None:
        audit_log.record("suite_account_created", user.id, entity="user", entity_id=user.id,
                         details={"role": user.role, "employee_id": user.employee_id})
    audit_log.record("suite_login", user.id)
    return user
