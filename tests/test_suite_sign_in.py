import time
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import create_engine

from database import connection
from database.repositories import users
from database.tables import metadata
from services import suite_sign_in
from services.authentication import AuthError


@pytest.fixture
def sign_in(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'sso.db'}")
    metadata.create_all(engine)
    monkeypatch.setattr(connection, "_engine", engine)
    monkeypatch.setattr(suite_sign_in, "get_secret", lambda key, default: default)
    user_id = users.create(employee_id="EMP1", email="employee@example.test", full_name="Employee", role="employee")
    identity = {"email": "employee@example.test", "ticketId": "unique-ticket", "expiresAt": int(time.time()) + 60}
    calls = []

    def verify(url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(200, json=identity, request=httpx.Request("POST", url))

    monkeypatch.setattr(suite_sign_in.httpx, "post", verify)
    yield user_id, identity, calls
    engine.dispose()


def test_sign_in_preserves_account_role_and_consumes_ticket_once(sign_in):
    user_id, _, calls = sign_in
    user = suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert user.id == user_id
    assert user.role == "employee"
    url, kwargs = calls[0]
    assert url == "https://nirmaan-software-eta.vercel.app/api/quotation/verify"
    assert kwargs["headers"] == {"Authorization": "Bearer signed-ticket"}
    assert kwargs["follow_redirects"] is False
    with pytest.raises(AuthError, match="already used"):
        suite_sign_in.authenticate_suite_ticket("signed-ticket")


@pytest.mark.parametrize("kind", ["missing", "inactive", "locked"])
def test_unavailable_accounts_cannot_sign_in(sign_in, kind):
    user_id, identity, _ = sign_in
    if kind == "missing":
        identity["email"] = "unknown@example.test"
    elif kind == "inactive":
        users.set_active(user_id, False)
    else:
        users.record_failure(user_id, 0, datetime.utcnow() + timedelta(minutes=10))
    with pytest.raises(AuthError):
        suite_sign_in.authenticate_suite_ticket("signed-ticket")


@pytest.mark.parametrize("change", [
    {"email": None}, {"ticketId": ""}, {"expiresAt": 0},
    {"expiresAt": int(time.time()) + 3600}, {"expiresAt": "tomorrow"},
])
def test_invalid_verifier_responses_are_rejected(sign_in, change):
    _, identity, _ = sign_in
    identity.update(change)
    with pytest.raises(AuthError):
        suite_sign_in.authenticate_suite_ticket("signed-ticket")


def test_verifier_failure_does_not_sign_anyone_in(sign_in, monkeypatch):
    monkeypatch.setattr(suite_sign_in.time, "sleep", lambda _: None)
    def fail(*args, **kwargs):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(suite_sign_in.httpx, "post", fail)
    with pytest.raises(AuthError, match="could not be verified"):
        suite_sign_in.authenticate_suite_ticket("signed-ticket")


@pytest.mark.parametrize("failure", ["network", 502, 503, 504])
def test_transient_verifier_failure_recovers_without_consuming_ticket(sign_in, monkeypatch, failure):
    user_id, identity, _ = sign_in
    calls = []
    monkeypatch.setattr(suite_sign_in.time, "sleep", lambda _: None)

    def verify(url, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            if failure == "network":
                raise httpx.ConnectError("cold start")
            return httpx.Response(failure, request=httpx.Request("POST", url))
        return httpx.Response(200, json=identity, request=httpx.Request("POST", url))

    monkeypatch.setattr(suite_sign_in.httpx, "post", verify)
    assert suite_sign_in.authenticate_suite_ticket("signed-ticket").id == user_id
    assert len(calls) == 2


@pytest.mark.parametrize("status,expected", [(401, suite_sign_in.SuiteTicketExpired), (403, AuthError)])
def test_expired_ticket_can_refresh_but_denied_access_cannot(sign_in, monkeypatch, status, expected):
    calls = []

    def verify(url, **kwargs):
        calls.append(url)
        return httpx.Response(status, request=httpx.Request("POST", url))

    monkeypatch.setattr(suite_sign_in.httpx, "post", verify)
    with pytest.raises(expected) as error:
        suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert type(error.value) is expected
    assert len(calls) == 1


def test_transient_failure_attempts_are_bounded(sign_in, monkeypatch):
    calls = []
    monkeypatch.setattr(suite_sign_in.time, "sleep", lambda _: None)

    def verify(url, **kwargs):
        calls.append(url)
        return httpx.Response(503, request=httpx.Request("POST", url))

    monkeypatch.setattr(suite_sign_in.httpx, "post", verify)
    with pytest.raises(AuthError):
        suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert len(calls) == 3


def test_invalid_ticket_is_not_sent(sign_in):
    _, _, calls = sign_in
    for ticket in ("", "x" * 4097):
        with pytest.raises(AuthError):
            suite_sign_in.authenticate_suite_ticket(ticket)
    assert calls == []


def test_insecure_verifier_configuration_is_rejected(sign_in, monkeypatch):
    monkeypatch.setattr(suite_sign_in, "get_secret", lambda *args: "http://untrusted.example.test")
    with pytest.raises(AuthError, match="not configured"):
        suite_sign_in.authenticate_suite_ticket("signed-ticket")


@pytest.mark.parametrize("role,expected", [("DIRECTOR", "director"), ("ADMIN", "admin"), ("EMPLOYEE", "employee")])
def test_missing_account_is_created_from_verified_portal_details(sign_in, role, expected):
    _, identity, _ = sign_in
    identity.update(email="new@example.test", name="New Colleague", role=role, employeeCode="EMP2")
    user = suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert user.email == "new@example.test"
    assert user.full_name == "New Colleague"
    assert user.employee_id == "EMP2"
    assert user.role == expected
    assert user.password_hash is None
    assert user.is_active
    assert len(users.list_all()) == 2
    with pytest.raises(AuthError, match="already used"):
        suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert len(users.list_all()) == 2


def test_existing_profile_follows_directory_and_password_is_preserved(sign_in):
    user_id, identity, _ = sign_in
    users.set_password_hash(user_id, "existing-password-hash")
    identity.update(name="Updated Name", role="ADMIN", employeeCode="EMP9")
    user = suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert user.id == user_id
    assert user.role == "admin"
    assert user.full_name == "Updated Name"
    assert user.employee_id == "EMP9"
    assert user.password_hash == "existing-password-hash"


def test_disabled_account_is_not_reactivated_by_portal_role(sign_in):
    user_id, identity, _ = sign_in
    users.set_active(user_id, False)
    identity.update(name="Employee", role="ADMIN", employeeCode="EMP1")
    with pytest.raises(AuthError, match="disabled"):
        suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert not users.get_by_id(user_id).is_active


def test_roster_id_held_by_someone_else_is_released_without_linking_accounts(sign_in):
    user_id, identity, _ = sign_in
    identity.update(email="new@example.test", name="New Colleague", role="EMPLOYEE", employeeCode="EMP1")
    user = suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert user.id != user_id and user.employee_id == "EMP1" and user.email == "new@example.test"
    old = users.get_by_id(user_id)
    assert old.email == "employee@example.test"
    assert old.employee_id == f"EMP1-OLD{user_id}"
    # The earlier holder gets their own roster ID back on their next sign-in from Nirmaan
    identity.update(email="employee@example.test", name="Employee", employeeCode="EMP2", ticketId="second-ticket")
    assert suite_sign_in.authenticate_suite_ticket("t2").employee_id == "EMP2"


def test_admin_stored_under_an_older_email_and_id_is_linked_by_name(sign_in):
    _, identity, _ = sign_in
    admin_id = users.create(employee_id="EMP3", email="payal.old@example.test", full_name="Payal Kadam", role="admin")
    users.create(employee_id="EMP4", email="other@example.test", full_name="Ritesh Dantani", role="employee")
    identity.update(email="info@example.test", name="Payal  Kadam", role="ADMIN", employeeCode="EMP4")
    user = suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert user.id == admin_id
    assert user.role == "admin"
    assert user.email == "info@example.test"
    assert user.employee_id == "EMP4"
    assert users.get_by_login("other@example.test").employee_id.startswith("EMP4-OLD")


def test_two_accounts_with_the_same_name_are_never_linked(sign_in):
    _, identity, _ = sign_in
    first = users.create(employee_id="EMP3", email="a@example.test", full_name="Same Name", role="admin")
    users.create(employee_id="EMP4", email="b@example.test", full_name="Same Name", role="employee")
    identity.update(email="c@example.test", name="Same Name", role="EMPLOYEE", employeeCode="EMP7")
    user = suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert user.email == "c@example.test" and user.role == "employee"
    assert users.get_by_id(first).email == "a@example.test"


def test_account_without_an_employee_code_gets_a_stable_suite_identifier(sign_in):
    _, identity, _ = sign_in
    identity.update(email="new@example.test", name="New Colleague", role="EMPLOYEE", employeeCode=None)
    user = suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert user.employee_id.startswith("SUITE-")
    identity["ticketId"] = "another-ticket"
    assert suite_sign_in.authenticate_suite_ticket("another-signed-ticket").id == user.id


@pytest.mark.parametrize("fields", [{"role": "OWNER"}, {"name": ""}, {"employeeCode": "x" * 51}])
def test_invalid_new_account_details_cannot_provision_a_user(sign_in, fields):
    _, identity, _ = sign_in
    identity.update(email="new@example.test", name="New Colleague", role="EMPLOYEE", employeeCode="EMP2")
    identity.update(fields)
    with pytest.raises(AuthError):
        suite_sign_in.authenticate_suite_ticket("signed-ticket")
    assert users.get_by_login("new@example.test") is None
