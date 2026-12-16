"""Accept one-use sign-in tickets verified by the trusted Nirmaan portal."""
from __future__ import annotations

from datetime import datetime
import time
from urllib.parse import urlsplit

import httpx
from sqlalchemy import insert, delete
from sqlalchemy.exc import IntegrityError

from config.settings import get_secret
from database.connection import transaction
from database.repositories import audit_log, users as users_repo
from database.tables import suite_launch_tickets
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
    now = datetime.utcnow()
    if (not isinstance(email, str) or "@" not in email or
            not isinstance(ticket_id, str) or not 1 <= len(ticket_id) <= 128 or
            type(expires_at) is not int or not 0 < expires_at - int(time.time()) <= 60):
        raise AuthError("Invalid or expired sign-in link. Open Quotation Master from Nirmaan again.")
    user = users_repo.get_by_login(email)
    # Preserve Quotation Master's roles, account status and access. No automatic admin creation.
    if user is None or user.email.lower() != email.strip().lower() or not user.is_active:
        raise AuthError("Your email needs an active Quotation Master account. Contact your administrator.")
    if user.locked_until and user.locked_until > now:
        raise AuthError("Your Quotation Master account is temporarily locked. Try again later.")
    try:
        with transaction() as conn:
            conn.execute(delete(suite_launch_tickets).where(suite_launch_tickets.c.expires_at < now))
            conn.execute(insert(suite_launch_tickets).values(
                ticket_id=ticket_id, expires_at=datetime.utcfromtimestamp(expires_at)))
    except IntegrityError as exc:
        raise AuthError("This sign-in link was already used. Open Quotation Master from Nirmaan again.") from exc
    audit_log.record("suite_login", user.id)
    return user
