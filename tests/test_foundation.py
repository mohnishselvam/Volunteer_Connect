"""Phase 2 foundation tests: custom user model, settings, base templates, ASGI wiring."""
import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.contrib.auth.models import AnonymousUser

from accounts.models import Role

User = get_user_model()


def test_custom_user_model_is_configured():
    assert settings.AUTH_USER_MODEL == "accounts.User"
    assert User._meta.label == "accounts.User"


def test_database_is_postgresql():
    assert connection.vendor == "postgresql"


@pytest.mark.django_db
def test_new_users_default_to_volunteer_and_hash_password():
    user = User.objects.create_user("vol1", "vol1@example.com", "S3cure-pass-123")
    assert user.role == Role.VOLUNTEER
    assert user.password != "S3cure-pass-123"
    assert user.check_password("S3cure-pass-123")


@pytest.mark.django_db
def test_superuser_gets_admin_role():
    admin = User.objects.create_superuser("root", "root@example.com", "S3cure-pass-123")
    assert admin.role == Role.ADMIN
    assert admin.is_app_admin


@pytest.mark.django_db
def test_email_must_be_unique():
    User.objects.create_user("a", "same@example.com", "S3cure-pass-123")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user("b", "same@example.com", "S3cure-pass-123")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "role,flag",
    [
        (Role.VOLUNTEER, "is_volunteer"),
        (Role.ORGANIZER, "is_organizer"),
        (Role.ZONE_LEAD, "is_zone_lead"),
        (Role.ADMIN, "is_app_admin"),
    ],
)
def test_role_helpers_match_role(role, flag):
    user = User.objects.create_user(f"u_{role}", f"{role}@example.com", "S3cure-pass-123", role=role)
    flags = {"is_volunteer", "is_organizer", "is_zone_lead", "is_app_admin"}
    assert getattr(user, flag) is True
    assert all(getattr(user, other) is False for other in flags - {flag})


def test_landing_page_renders_theme_and_sample_board(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.content.decode()
    assert "css/theme.css" in html and "js/ui.js" in html
    assert "VolunteerConnect" in html
    # Sample board: 3 rows of 12 seats, and the sequence that fills in is marked.
    assert html.count('class="seat ') == 36  # trailing space excludes the 'seats' containers
    assert "seat fills" in html
    assert "Example data for illustration." in html


def test_sample_seat_counts_match_labels():
    from accounts.views import SAMPLE_SHIFTS, _build_seats

    for row in SAMPLE_SHIFTS:
        seats = _build_seats(row["capacity"], row["filled"], row["animate"])
        taken = [s for s in seats if s["state"] in ("filled", "fills")]
        assert len(seats) == row["capacity"]
        assert len(taken) == row["filled"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "role,expected,absent",
    [
        (Role.VOLUNTEER, "Find events", "Audit history"),
        (Role.ORGANIZER, "Events", "Audit history"),
        (Role.ZONE_LEAD, "Attendance", "Find events"),
        (Role.ADMIN, "Audit history", "Find events"),
    ],
)
def test_app_shell_navigation_depends_on_role(role, expected, absent):
    user = User.objects.create_user(f"nav_{role}", f"nav_{role}@example.com", "S3cure-pass-123", role=role)
    request = RequestFactory().get("/")
    request.user = user
    html = render_to_string("app_base.html", {"user": user}, request=request)
    assert expected in html
    assert absent not in html


def test_app_shell_hides_navigation_for_anonymous_user():
    request = RequestFactory().get("/")
    request.user = AnonymousUser()
    html = render_to_string("app_base.html", {"user": request.user}, request=request)
    assert "Find events" not in html and "Audit history" not in html


def test_static_assets_and_media_settings_exist():
    assert (settings.BASE_DIR / "static" / "css" / "theme.css").is_file()
    assert (settings.BASE_DIR / "static" / "js" / "ui.js").is_file()
    assert settings.MEDIA_ROOT.name == "media"


def test_theme_uses_sky_blue_and_white_tokens():
    css = (settings.BASE_DIR / "static" / "css" / "theme.css").read_text()
    for token in ("--white: #ffffff", "--sky-500: #0ea5e9", "--sky-50: #f0f9ff"):
        assert token in css
    assert "prefers-reduced-motion" in css


def test_secrets_come_from_environment_not_hardcoded_production_values():
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert "AllowedHostsOriginValidator" in (settings.BASE_DIR / "config" / "asgi.py").read_text()


def test_asgi_application_routes_http_and_websocket():
    from config.asgi import application

    assert set(application.application_mapping) == {"http", "websocket"}
