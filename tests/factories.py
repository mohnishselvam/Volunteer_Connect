"""Small helpers for building test data."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from accounts.models import Role
from events.models import Event, EventStatus
from locations.models import Location
from shifts.models import Shift, Zone

User = get_user_model()
PASSWORD = "S3cure-pass-123"


def make_user(role=Role.VOLUNTEER, username=None, **extra):
    username = username or f"{role.lower()}{User.objects.count() + 1}"
    return User.objects.create_user(username, f"{username}@example.com", PASSWORD, role=role, first_name="Test", **extra)


def make_location(city="Salem", venue="Central Park", **extra):
    location, _ = Location.objects.get_or_create(city=city, venue=venue, defaults=extra)
    return location


def make_event(organizer=None, location=None, status=EventStatus.DRAFT, days_ahead=7, hours=8, **extra):
    start = timezone.now().replace(minute=0, second=0, microsecond=0) + timedelta(days=days_ahead)
    return Event.objects.create(
        title=extra.pop("title", "Tree Plantation"),
        organizer=organizer or make_user(Role.ORGANIZER),
        location=location or make_location(),
        start_datetime=extra.pop("start_datetime", start),
        end_datetime=extra.pop("end_datetime", start + timedelta(hours=hours)),
        status=status,
        **extra,
    )


def make_zone(event, name="Gate A", lead=None):
    return Zone.objects.create(event=event, name=name, assigned_zone_lead=lead)


def make_shift(event, offset_hours=1, length_hours=2, capacity=5, **extra):
    start = event.start_datetime + timedelta(hours=offset_hours)
    return Shift.objects.create(
        event=event, title=extra.pop("title", "Morning shift"), start_datetime=start,
        end_datetime=start + timedelta(hours=length_hours), capacity=capacity, **extra,
    )


def make_signup(volunteer, shift, status="CONFIRMED", **extra):
    """Create a signup directly (bypasses the service) for setting up scenarios."""
    from registrations.models import Signup
    return Signup.objects.create(volunteer=volunteer, shift=shift, status=status, **extra)


def published_event(organizer=None, **extra):
    return make_event(organizer, status=EventStatus.PUBLISHED, **extra)
