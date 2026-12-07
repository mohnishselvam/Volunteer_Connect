"""Phase 9: audit history, secrets in logs, endpoint authorization, brute-force lockout, CSRF, XSS, consistency checks, production settings."""
import json
import os
import re
import subprocess
import sys
from datetime import timedelta

import pytest
from django.conf import settings
from django.core.management import call_command
from django.test import Client
from django.urls import get_resolver, reverse
from django.utils import timezone

from accounts.models import Role
from audit.models import AuditLog
from audit.services import record
from registrations.models import Signup, SignupStatus
from registrations.services import RegistrationError, register_for_shift, withdraw_signup

from .factories import PASSWORD, make_event, make_signup, make_user, make_zone, published_event
from .test_registration import shift_at

pytestmark = pytest.mark.django_db


# ---------------- every URL, every role ----------------

def all_paths():
    """Every route in the project (except Django's own admin and static files), with ids filled in."""
    out = []

    def walk(patterns, prefix=""):
        for p in patterns:
            route = prefix + str(p.pattern)
            if hasattr(p, "url_patterns"):
                walk(p.url_patterns, route)
            else:
                path = re.sub(r"<(?:int:)?\w+>", "1", route)
                if not path.startswith("django-admin") and "<" not in path:
                    out.append("/" + path)
    walk(get_resolver().url_patterns)
    return sorted(set(out))


PUBLIC = {"/", "/accounts/register/", "/accounts/login/", "/accounts/logout/"}
# URL prefix -> roles that may use it. Everyone else must get 403, whatever the object id.
PREFIX_ROLES = [
    ("/manage/", {Role.ADMIN}),
    ("/organizer/", {Role.ORGANIZER, Role.ADMIN}),
    ("/zone/", {Role.ZONE_LEAD}),
    ("/volunteer/", {Role.VOLUNTEER}),
    ("/attendance/", {Role.ZONE_LEAD, Role.ADMIN}),
]


def test_the_route_scan_actually_finds_the_application_routes():
    paths = all_paths()
    assert len(paths) > 30 and "/manage/audit/" in paths and "/organizer/shifts/1/resolve/" in paths


def test_anonymous_users_cannot_reach_any_protected_page_or_action():
    client = Client()
    for path in all_paths():
        if path in PUBLIC or path.startswith("/static"):
            continue
        for method in (client.get, client.post):
            response = method(path)
            assert response.status_code != 200, f"{path} is open to anonymous users"
            assert response.status_code < 500, f"{path} crashed: {response.status_code}"
            if response.status_code == 302:
                assert response.url.startswith("/accounts/login/"), f"{path} redirects to {response.url}"


@pytest.mark.parametrize("role", [Role.VOLUNTEER, Role.ORGANIZER, Role.ZONE_LEAD, Role.ADMIN])
def test_role_restricted_urls_return_403_to_other_roles_and_nothing_crashes(role):
    client = Client()
    client.force_login(make_user(role, f"u_{role.lower()}"))
    for path in all_paths():
        if path in PUBLIC or path == "/accounts/logout/":
            continue
        for method in (client.get, client.post):
            status = method(path).status_code
            assert status < 500, f"{role} {path} crashed ({status})"
            for prefix, allowed in PREFIX_ROLES:
                if path.startswith(prefix) and role not in allowed:
                    assert status == 403, f"{role} should be refused on {path}, got {status}"


# ---------------- audit history ----------------

def test_only_admins_can_open_the_audit_history_and_filters_work(client):
    record(make_user(Role.ORGANIZER, "org"), "event.created", "Event", 5, new={"title": "A"})
    record(None, "auth.login_failed", "User", "", new={"username": "x"}, outcome="failure")
    for role in (Role.VOLUNTEER, Role.ORGANIZER, Role.ZONE_LEAD):
        client.force_login(make_user(role, f"u{role}"))
        assert client.get(reverse("audit:list")).status_code == 403
    client.force_login(make_user(Role.ADMIN, "boss"))
    page = client.get(reverse("audit:list"), {"outcome": "failure"})
    assert [r.action for r in page.context["rows"]] == ["auth.login_failed"]
    assert [r.action for r in client.get(reverse("audit:list"), {"action": "event."}).context["rows"]] == ["event.created"]
    assert [r.action for r in client.get(reverse("audit:list"), {"q": "5"}).context["rows"]] == ["event.created"]
    tomorrow = (timezone.now() + timedelta(days=2)).strftime("%Y-%m-%d")
    assert list(client.get(reverse("audit:list"), {"from": tomorrow}).context["rows"]) == []
    assert client.get(reverse("audit:list"), {"from": "not-a-date", "to": "??"}).status_code == 200


def test_audit_records_cannot_be_changed_or_deleted():
    log = record(None, "x.y", "Thing", 1)
    log.action = "tampered"
    with pytest.raises(PermissionError):
        log.save()
    with pytest.raises(PermissionError):
        log.delete()
    with pytest.raises(PermissionError):
        AuditLog.objects.all().delete()
    with pytest.raises(PermissionError):
        AuditLog.objects.all().update(action="tampered")
    assert AuditLog.objects.get(pk=log.pk).action == "x.y"


def test_django_admin_shows_audit_records_read_only(client):
    from django.contrib import admin
    model_admin = admin.site._registry[AuditLog]
    request = type("R", (), {"user": make_user(Role.ADMIN, "boss")})()
    assert not (model_admin.has_add_permission(request) or model_admin.has_change_permission(request) or model_admin.has_delete_permission(request))


def test_secrets_are_stripped_from_audit_values_at_any_depth():
    log = record(None, "t", "T", 1, new={"ok": 1, "password": "p", "nested": {"Token": "t", "fine": 2, "list": [{"password1": "x", "a": 1}]}})
    assert log.new_values == {"ok": 1, "nested": {"fine": 2, "list": [{"a": 1}]}}


def test_no_workflow_leaves_a_password_or_session_value_in_the_audit_log(client):
    secret = "Sup3r-Secret-Pw!"
    client.post(reverse("accounts:register"), {"username": "newbie", "first_name": "N", "last_name": "B", "email": "n@x.com",
                                              "password1": secret, "password2": secret})
    client.post(reverse("accounts:login"), {"username": "newbie", "password": secret})
    client.post(reverse("accounts:login"), {"username": "newbie", "password": "wrong-Password-1"})
    admin = make_user(Role.ADMIN, "boss")
    client.force_login(admin)
    client.post(reverse("accounts:admin_user_create"), {"username": "made", "first_name": "M", "last_name": "A", "email": "m@x.com",
                                                        "role": Role.VOLUNTEER, "password1": secret, "password2": secret, "is_active": "on"})
    dump = json.dumps(list(AuditLog.objects.values("actor_label", "action", "old_values", "new_values")))
    assert AuditLog.objects.exists()
    for needle in (secret, "wrong-Password-1", "pbkdf2", "md5$", client.session.session_key or "no-session"):
        assert needle not in dump


# ---------------- sign-in protection ----------------

def attempt(client, username, password):
    return client.post(reverse("accounts:login"), {"username": username, "password": password})


def test_five_wrong_passwords_lock_that_username_and_even_the_right_password_is_refused(client):
    make_user(Role.VOLUNTEER, "target")
    for _ in range(5):
        assert attempt(client, "target", "wrong-pass-1").status_code == 200
    blocked = attempt(client, "target", PASSWORD)
    assert blocked.status_code == 429 and "Too many failed attempts" in blocked.content.decode()
    assert "_auth_user_id" not in client.session
    assert AuditLog.objects.filter(action="auth.login_failed").count() == 5
    assert AuditLog.objects.filter(action="auth.login_blocked", outcome="failure").count() == 1


def test_lockout_is_per_username_and_a_successful_login_resets_the_counter(client):
    make_user(Role.VOLUNTEER, "alice"); make_user(Role.VOLUNTEER, "bob")
    for _ in range(5):
        attempt(client, "alice", "wrong-pass-1")
    assert attempt(client, "bob", PASSWORD).status_code == 302           # someone else is unaffected
    client.logout()
    for _ in range(4):
        attempt(client, "bob", "wrong-pass-1")
    assert attempt(client, "bob", PASSWORD).status_code == 302           # 4 failures, then success: counter reset
    client.logout()
    for _ in range(4):
        attempt(client, "bob", "wrong-pass-1")
    assert attempt(client, "bob", PASSWORD).status_code == 302           # would have been the 9th failure without a reset


def test_sign_in_and_sign_out_are_audited(client):
    user = make_user(Role.VOLUNTEER, "carol")
    attempt(client, "carol", PASSWORD)
    client.post(reverse("accounts:logout"))
    assert list(AuditLog.objects.filter(actor=user).order_by("pk").values_list("action", flat=True)) == ["auth.login", "auth.logout"]


# ---------------- CSRF, XSS, IDOR, mass assignment ----------------

def test_csrf_protection_is_enforced_on_state_changing_requests():
    vol = make_user(Role.VOLUNTEER, "v")
    shift = shift_at(published_event(), 60, 60)
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(vol)
    assert strict.post(reverse("registrations:register", args=[shift.pk])).status_code == 403
    assert not Signup.objects.exists()
    assert strict.post(reverse("notifications:read_all")).status_code == 403


def test_user_supplied_text_is_escaped_everywhere_it_is_shown(client):
    from announcements.services import create_announcement
    evil = "<script>alert(1)</script>"
    org = make_user(Role.ORGANIZER, "org")
    event = published_event(org, title=evil)
    shift = shift_at(event, 60, 60, title=evil)
    vol = make_user(Role.VOLUNTEER, "vol")
    register_for_shift(vol, shift.pk)
    create_announcement(org, event.pk, evil, evil)
    client.force_login(vol)
    for url in (reverse("events:browse") + "?apply=1&all=1", reverse("events:public_detail", args=[event.pk]),
                reverse("announcements:list"), reverse("notifications:inbox"), reverse("registrations:schedule")):
        html = client.get(url).content.decode()
        assert evil not in html, url
    assert "&lt;script&gt;" in client.get(reverse("announcements:list")).content.decode()


def test_a_volunteer_cannot_withdraw_or_cancel_someone_elses_registration(client):
    event = published_event()
    shift = shift_at(event, 60, 60)
    owner, intruder = make_user(Role.VOLUNTEER, "owner"), make_user(Role.VOLUNTEER, "intruder")
    signup = make_signup(owner, shift)
    with pytest.raises(RegistrationError) as exc:
        withdraw_signup(signup.pk, intruder)
    assert exc.value.code == "not_found"
    client.force_login(intruder)
    assert client.post(reverse("registrations:cancel", args=[signup.pk]), {"reason": "x"}).status_code == 403
    assert Signup.objects.get(pk=signup.pk).status == SignupStatus.CONFIRMED


def test_public_registration_cannot_choose_a_role(client):
    client.post(reverse("accounts:register"), {"username": "sneaky", "first_name": "S", "last_name": "N", "email": "s@x.com",
                                              "password1": PASSWORD, "password2": PASSWORD, "role": "ADMIN", "is_superuser": "on", "is_staff": "on"})
    from django.contrib.auth import get_user_model
    user = get_user_model().objects.get(username="sneaky")
    assert user.role == Role.VOLUNTEER and not user.is_superuser and not user.is_staff


# ---------------- consistency command ----------------

def test_consistency_check_passes_on_data_created_through_the_services(capsys):
    event = published_event()
    shift = shift_at(event, 60, 60, capacity=2)
    for i in range(2):
        register_for_shift(make_user(Role.VOLUNTEER, f"v{i}"), shift.pk)
    call_command("check_consistency")
    assert "passed" in capsys.readouterr().out


def test_consistency_check_detects_corruption_made_behind_the_applications_back(capsys):
    event = published_event()
    shift = shift_at(event, 60, 120, capacity=1)
    other = shift_at(event, 90, 120, capacity=5, title="Overlapping")
    a, b = make_user(Role.VOLUNTEER, "a"), make_user(Role.VOLUNTEER, "b")
    make_signup(a, shift); make_signup(b, shift)                   # 2 confirmed for 1 seat, status still OPEN
    make_signup(a, other)                                          # a is double-booked
    with pytest.raises(SystemExit) as exit_info:
        call_command("check_consistency")
    assert exit_info.value.code == 1
    err = capsys.readouterr().err
    assert "confirmed for 1 seats" in err and "overlaps another confirmed shift" in err


# ---------------- production settings ----------------

def run_manage(args, **env):
    full = {**os.environ, **env}
    return subprocess.run([sys.executable, "manage.py", *args], cwd=settings.BASE_DIR, env=full, capture_output=True, text=True, timeout=120)


def test_production_mode_refuses_to_start_with_a_weak_secret_key():
    result = run_manage(["check"], DJANGO_DEBUG="false", DJANGO_SECRET_KEY="short")
    assert result.returncode != 0 and "DJANGO_SECRET_KEY" in result.stderr


def test_production_mode_passes_the_deployment_check_with_no_warnings():
    key = "k" + "".join(chr(97 + (i * 7) % 26) for i in range(60))
    result = run_manage(["check", "--deploy", "--fail-level", "WARNING"], DJANGO_DEBUG="false", DJANGO_SECRET_KEY=key,
                        DJANGO_ALLOWED_HOSTS="example.com")
    assert result.returncode == 0, result.stdout + result.stderr
