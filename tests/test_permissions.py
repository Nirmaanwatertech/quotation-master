import pytest
from models.user import User
from services.permissions import has_permission, require


def test_employee_permissions():
    emp = User(id=2, employee_id="E2", email="e2@x.com", full_name="E2", role="employee", is_active=True)
    assert has_permission(emp, "quotation.create") is True
    assert has_permission(emp, "quotation.view_own") is True
    assert has_permission(emp, "admin.employees") is False
    assert has_permission(emp, "admin.register") is False

    with pytest.raises(PermissionError):
        require(emp, "admin.employees")


def test_director_permissions():
    dir_user = User(id=3, employee_id="D1", email="d1@x.com", full_name="D1", role="director", is_active=True)
    assert has_permission(dir_user, "quotation.create") is True
    assert has_permission(dir_user, "quotation.view_own") is True
    assert has_permission(dir_user, "quotation.edit_own") is True
    assert has_permission(dir_user, "quotation.view_all") is True
    assert has_permission(dir_user, "quotation.edit_all") is True
    assert has_permission(dir_user, "quotation.revision") is True
    assert has_permission(dir_user, "quotation.approve") is True
    assert has_permission(dir_user, "admin.register") is True
    assert has_permission(dir_user, "admin.employees") is True


@pytest.mark.parametrize("role,allowed", [("employee", False), ("director", True), ("admin", True)])
@pytest.mark.parametrize("permission", ["admin.employees", "admin.templates", "admin.seals",
                                      "admin.signatures", "admin.images", "admin.terms",
                                      "admin.register", "admin.audit_log"])
def test_administration_access(role, allowed, permission):
    user = User(id=1, employee_id="TEST", email="test@example.com", full_name="Test", role=role)
    assert has_permission(user, permission) is allowed
    if allowed:
        require(user, permission)
    else:
        with pytest.raises(PermissionError):
            require(user, permission)


def test_admin_permissions():
    adm = User(id=1, employee_id="A1", email="a1@x.com", full_name="A1", role="admin", is_active=True)
    assert has_permission(adm, "admin.employees") is True
    assert has_permission(adm, "admin.templates") is True
    assert has_permission(adm, "admin.seals") is True
    assert has_permission(adm, "admin.images") is True
    assert has_permission(adm, "admin.register") is True
    require(adm, "admin.employees")


def test_inactive_user_denied():
    inactive = User(id=4, employee_id="I1", email="i1@x.com", full_name="I1", role="admin", is_active=False)
    assert has_permission(inactive, "quotation.create") is False
    assert has_permission(inactive, "admin.employees") is False
    with pytest.raises(PermissionError):
        require(inactive, "quotation.create")
