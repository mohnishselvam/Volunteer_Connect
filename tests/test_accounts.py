"""Phase 3: registration, login/logout, role-based access, admin user and role management."""
import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from accounts.models import Role
from audit.models import AuditLog

User = get_user_model()
PASSWORD = "S3cure-pass-123"

pytestmark = pytest.mark.django_db


def make_user(role=Role.VOLUNTEER, username=None, **extra):
    username = username or f"{role.lower()}1"
    return User.objects.create_user(username, f"{username}@example.com", PASSWORD, role=role, first_name="Test", **extra)


def signup_data(**overrides):
    data = {
        "first_name": "Asha", "last_name": "K", "username": "asha", "email": "asha@example.com",
        "password1": PASSWORD, "password2": PASSWORD,
    }
    data.update(overrides)
    return data


# ---------- registration ----------

def test_registration_creates_volunteer_with_hashed_password_and_logs_in(client):
    response = client.post(reverse("accounts:register"), signup_data())
    user = User.objects.get(username="asha")
    assert user.role == Role.VOLUNTEER
    assert user.password != PASSWORD and user.check_password(PASSWORD)
    assert response.status_code == 302 and response.url == reverse("accounts:dashboard")
    assert client.session["_auth_user_id"] == str(user.pk)
    assert AuditLog.objects.filter(action="user.registered", object_id=str(user.pk)).exists()


@pytest.mark.parametrize("role", [Role.ADMIN, Role.ORGANIZER, Role.ZONE_LEAD])
def test_registration_cannot_choose_a_privileged_role(client, role):
    client.post(reverse("accounts:register"), signup_data(role=role, is_superuser="on", is_staff="on"))
    user = User.objects.get(username="asha")
    assert user.role == Role.VOLUNTEER
    assert not user.is_superuser and not user.is_staff


def test_registration_rejects_password_mismatch_and_creates_nothing(client):
    response = client.post(reverse("accounts:register"), signup_data(password2="different-pass-999"))
    assert response.status_code == 200
    assert not User.objects.filter(username="asha").exists()
    assert "password2" in response.context["form"].errors


def test_registration_rejects_weak_password(client):
    response = client.post(reverse("accounts:register"), signup_data(password1="12345678", password2="12345678"))
    assert not User.objects.filter(username="asha").exists()
    assert response.context["form"].errors


def test_registration_rejects_duplicate_email_ignoring_case(client):
    make_user(username="existing")
    response = client.post(reverse("accounts:register"), signup_data(email="EXISTING@example.com"))
    assert not User.objects.filter(username="asha").exists()
    assert "email" in response.context["form"].errors


def test_registration_stores_email_lowercased(client):
    client.post(reverse("accounts:register"), signup_data(email="Asha@Example.COM"))
    assert User.objects.get(username="asha").email == "asha@example.com"


# ---------- login / logout ----------

@pytest.mark.parametrize(
    "role,target",
    [
        (Role.VOLUNTEER, "accounts:volunteer_dashboard"),
        (Role.ORGANIZER, "accounts:organizer_dashboard"),
        (Role.ZONE_LEAD, "accounts:zone_dashboard"),
        (Role.ADMIN, "accounts:admin_dashboard"),
    ],
)
def test_login_lands_on_the_dashboard_for_the_users_role(client, role, target):
    user = make_user(role)
    response = client.post(reverse("accounts:login"), {"username": user.username, "password": PASSWORD}, follow=True)
    assert response.redirect_chain[-1][0] == reverse(target)
    assert response.status_code == 200


def test_login_with_wrong_password_fails_with_message_and_no_session(client):
    user = make_user()
    response = client.post(reverse("accounts:login"), {"username": user.username, "password": "wrong-password"})
    assert response.status_code == 200
    assert "_auth_user_id" not in client.session
    assert response.context["form"].non_field_errors()


def test_deactivated_user_cannot_log_in(client):
    user = make_user()
    user.is_active = False
    user.save()
    client.post(reverse("accounts:login"), {"username": user.username, "password": PASSWORD})
    assert "_auth_user_id" not in client.session


def test_deactivating_a_user_ends_their_existing_session(client):
    user = make_user()
    client.force_login(user)
    assert client.get(reverse("accounts:volunteer_dashboard")).status_code == 200
    User.objects.filter(pk=user.pk).update(is_active=False)
    response = client.get(reverse("accounts:volunteer_dashboard"))
    assert response.status_code == 302 and response.url.startswith(reverse("accounts:login"))


def test_login_ignores_external_next_url(client):
    user = make_user()
    response = client.post(
        reverse("accounts:login") + "?next=https://evil.example/steal",
        {"username": user.username, "password": PASSWORD, "next": "https://evil.example/steal"},
    )
    assert response.status_code == 302
    assert "evil.example" not in response.url


def test_logout_requires_post_and_ends_the_session(client):
    user = make_user()
    client.force_login(user)
    assert client.get(reverse("accounts:logout")).status_code == 405
    assert "_auth_user_id" in client.session
    response = client.post(reverse("accounts:logout"))
    assert response.status_code == 302
    assert "_auth_user_id" not in client.session
    assert client.get(reverse("accounts:volunteer_dashboard")).status_code == 302


# ---------- protected pages and role-based access ----------

PROTECTED = [
    "accounts:dashboard", "accounts:volunteer_dashboard", "accounts:organizer_dashboard", "accounts:zone_dashboard",
    "accounts:admin_dashboard", "accounts:admin_users", "accounts:admin_user_create",
]


@pytest.mark.parametrize("name", PROTECTED)
def test_anonymous_users_are_redirected_to_login_with_next(client, name):
    url = reverse(name)
    response = client.get(url)
    assert response.status_code == 302
    assert response.url == f"{reverse('accounts:login')}?next={url}"


ACCESS = {
    # url name -> the only role allowed
    "accounts:volunteer_dashboard": Role.VOLUNTEER,
    "accounts:organizer_dashboard": Role.ORGANIZER,
    "accounts:zone_dashboard": Role.ZONE_LEAD,
    "accounts:admin_dashboard": Role.ADMIN,
    "accounts:admin_users": Role.ADMIN,
    "accounts:admin_user_create": Role.ADMIN,
}


@pytest.mark.parametrize("name,allowed", list(ACCESS.items()))
@pytest.mark.parametrize("role", list(Role.values))
def test_every_role_page_is_open_only_to_its_role(client, name, allowed, role):
    client.force_login(make_user(role))
    response = client.get(reverse(name))
    assert response.status_code == (200 if role == allowed else 403)


def test_volunteer_typing_an_admin_url_is_blocked_with_403_page(client):
    client.force_login(make_user(Role.VOLUNTEER))
    response = client.get("/manage/users/")
    assert response.status_code == 403
    assert "don't have access" in response.content.decode()


def test_organizer_cannot_edit_users_or_assign_roles(client):
    organizer = make_user(Role.ORGANIZER)
    volunteer = make_user(Role.VOLUNTEER)
    client.force_login(organizer)
    url = reverse("accounts:admin_user_edit", args=[volunteer.pk])
    response = client.post(url, {
        "username": volunteer.username, "first_name": "Test", "last_name": "", "email": volunteer.email,
        "role": Role.ADMIN, "is_active": "on",
    })
    assert response.status_code == 403
    volunteer.refresh_from_db()
    assert volunteer.role == Role.VOLUNTEER


def test_volunteer_cannot_escalate_own_role_via_admin_endpoint(client):
    volunteer = make_user(Role.VOLUNTEER)
    client.force_login(volunteer)
    url = reverse("accounts:admin_user_edit", args=[volunteer.pk])
    response = client.post(url, {
        "username": volunteer.username, "first_name": "Test", "last_name": "", "email": volunteer.email,
        "role": Role.ADMIN, "is_active": "on",
    })
    assert response.status_code == 403
    volunteer.refresh_from_db()
    assert volunteer.role == Role.VOLUNTEER


def test_dashboard_redirect_sends_each_role_home(client):
    for role in Role.values:
        client.force_login(make_user(role, username=f"home_{role}"))
        assert client.get(reverse("accounts:dashboard")).url == reverse(User.objects.get(username=f"home_{role}").home_url_name)


# ---------- administrator: users and roles ----------

def edit_payload(user, **overrides):
    data = {
        "username": user.username, "first_name": user.first_name, "last_name": user.last_name,
        "email": user.email, "role": user.role, "is_active": "on" if user.is_active else "",
    }
    data.update(overrides)
    return data


def test_admin_changes_a_role_and_the_change_is_audited(client):
    admin = make_user(Role.ADMIN)
    target = make_user(Role.VOLUNTEER, username="target")
    client.force_login(admin)
    response = client.post(reverse("accounts:admin_user_edit", args=[target.pk]), edit_payload(target, role=Role.ORGANIZER))
    assert response.status_code == 302
    target.refresh_from_db()
    assert target.role == Role.ORGANIZER
    entry = AuditLog.objects.get(action="user.role_changed", object_id=str(target.pk))
    assert entry.actor == admin and entry.actor_label == admin.username
    assert entry.old_values == {"role": Role.VOLUNTEER} and entry.new_values == {"role": Role.ORGANIZER}


def test_admin_cannot_demote_or_deactivate_themselves(client):
    admin = make_user(Role.ADMIN)
    client.force_login(admin)
    url = reverse("accounts:admin_user_edit", args=[admin.pk])
    r1 = client.post(url, edit_payload(admin, role=Role.VOLUNTEER))
    r2 = client.post(url, edit_payload(admin, is_active=""))
    assert r1.status_code == 200 and "role" in r1.context["form"].errors
    assert r2.status_code == 200 and "is_active" in r2.context["form"].errors
    admin.refresh_from_db()
    assert admin.role == Role.ADMIN and admin.is_active
    assert not AuditLog.objects.filter(action__startswith="user.role").exists()


def test_admin_deactivates_another_user_who_then_cannot_log_in(client):
    admin = make_user(Role.ADMIN)
    target = make_user(Role.VOLUNTEER, username="target")
    client.force_login(admin)
    client.post(reverse("accounts:admin_user_edit", args=[target.pk]), edit_payload(target, is_active=""))
    target.refresh_from_db()
    assert target.is_active is False
    client.logout()
    client.post(reverse("accounts:login"), {"username": "target", "password": PASSWORD})
    assert "_auth_user_id" not in client.session


def test_admin_rejects_an_invalid_role_value(client):
    admin = make_user(Role.ADMIN)
    target = make_user(Role.VOLUNTEER, username="target")
    client.force_login(admin)
    response = client.post(reverse("accounts:admin_user_edit", args=[target.pk]), edit_payload(target, role="SUPERUSER"))
    assert response.status_code == 200
    target.refresh_from_db()
    assert target.role == Role.VOLUNTEER


def test_admin_creates_a_user_with_a_role_and_hashed_password(client):
    admin = make_user(Role.ADMIN)
    client.force_login(admin)
    response = client.post(reverse("accounts:admin_user_create"), {
        "username": "lead1", "first_name": "Lena", "last_name": "L", "email": "lead1@example.com",
        "role": Role.ZONE_LEAD, "password1": PASSWORD, "password2": PASSWORD, "is_active": "on",
    })
    assert response.status_code == 302
    lead = User.objects.get(username="lead1")
    assert lead.role == Role.ZONE_LEAD and lead.check_password(PASSWORD) and lead.password != PASSWORD
    entry = AuditLog.objects.get(action="user.created", object_id=str(lead.pk))
    assert "password" not in str(entry.new_values).lower()


def test_audit_log_never_stores_password_fields():
    from audit.services import record

    entry = record(None, "test", "User", 1, new={"username": "x", "password": "secret", "password1": "secret"})
    assert entry.new_values == {"username": "x"}


def test_admin_user_search_and_role_filter_use_the_database(client):
    admin = make_user(Role.ADMIN)
    make_user(Role.VOLUNTEER, username="alice")
    make_user(Role.ORGANIZER, username="bob")
    client.force_login(admin)
    by_name = client.get(reverse("accounts:admin_users"), {"q": "ali"})
    assert [u.username for u in by_name.context["page"]] == ["alice"]
    by_role = client.get(reverse("accounts:admin_users"), {"role": Role.ORGANIZER})
    assert [u.username for u in by_role.context["page"]] == ["bob"]


def test_admin_dashboard_numbers_come_from_the_database(client):
    admin = make_user(Role.ADMIN)
    make_user(Role.VOLUNTEER, username="v1")
    make_user(Role.VOLUNTEER, username="v2")
    inactive = make_user(Role.ORGANIZER, username="o1")
    User.objects.filter(pk=inactive.pk).update(is_active=False)
    client.force_login(admin)
    ctx = client.get(reverse("accounts:admin_dashboard")).context
    assert ctx["total_users"] == 4 and ctx["active_users"] == 3 and ctx["inactive_users"] == 1
    assert dict(ctx["role_counts"]) == {"Volunteer": 2, "Organizer": 1, "Zone Lead": 0, "Administrator": 1}


def test_csrf_is_enforced_on_role_changes():
    from django.test import Client

    admin = make_user(Role.ADMIN)
    target = make_user(Role.VOLUNTEER, username="target")
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(admin)
    response = strict.post(reverse("accounts:admin_user_edit", args=[target.pk]), edit_payload(target, role=Role.ADMIN))
    assert response.status_code == 403
    target.refresh_from_db()
    assert target.role == Role.VOLUNTEER
