"""Phase 4: locations, events, zones and shifts. Database constraints, validation, status rules,
object-level permissions and audit entries."""
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from audit.models import AuditLog
from events.models import Event, EventStatus
from events.permissions import can_manage_event
from events.services import TransitionError, change_status
from locations.models import Location
from shifts.models import Shift, ShiftStatus, Zone

from .factories import make_event, make_location, make_shift, make_user, make_zone

pytestmark = pytest.mark.django_db


def fmt(dt):
    return timezone.localtime(dt).strftime("%Y-%m-%dT%H:%M")


def event_payload(location, start=None, **overrides):
    start = start or timezone.now() + timedelta(days=5)
    data = {
        "title": "Beach Cleanup", "description": "Bring gloves", "location": location.pk,
        "start_datetime": fmt(start), "end_datetime": fmt(start + timedelta(hours=6)), "withdrawal_cutoff_hours": 24,
    }
    data.update(overrides)
    return data


def shift_payload(event, **overrides):
    start = event.start_datetime + timedelta(hours=1)
    data = {
        "title": "Registration desk", "description": "", "zone": "",
        "start_datetime": fmt(start), "end_datetime": fmt(start + timedelta(hours=2)),
        "capacity": 10, "withdrawal_cutoff_hours": "",
    }
    data.update(overrides)
    return data


# ---------- database constraints (enforced below the application layer) ----------

def test_database_rejects_event_ending_before_it_starts():
    organizer, loc = make_user(Role.ORGANIZER), make_location()
    now = timezone.now()
    with pytest.raises(IntegrityError), transaction.atomic():
        Event.objects.create(title="x", organizer=organizer, location=loc, start_datetime=now, end_datetime=now - timedelta(hours=1))


def test_database_rejects_shift_with_zero_capacity_or_bad_times():
    event = make_event()
    start = event.start_datetime
    with pytest.raises(IntegrityError), transaction.atomic():
        Shift.objects.create(event=event, title="a", start_datetime=start, end_datetime=start + timedelta(hours=1), capacity=0)
    with pytest.raises(IntegrityError), transaction.atomic():
        Shift.objects.create(event=event, title="b", start_datetime=start, end_datetime=start, capacity=3)


def test_location_city_and_venue_unique_ignoring_case():
    make_location("Salem", "Central Park")
    with pytest.raises(IntegrityError), transaction.atomic():
        Location.objects.create(city="SALEM", venue="central park")
    assert Location.objects.count() == 1


def test_zone_names_unique_within_an_event_but_not_across_events():
    e1, e2 = make_event(), make_event(title="Other")
    make_zone(e1, "Gate A")
    make_zone(e2, "Gate A")  # fine in another event
    with pytest.raises(IntegrityError), transaction.atomic():
        make_zone(e1, "Gate A")


def test_events_with_history_cannot_be_deleted_through_their_location_or_organizer():
    event = make_event()
    make_shift(event)
    with pytest.raises(Exception):
        with transaction.atomic():
            event.location.delete()
    with pytest.raises(Exception):
        with transaction.atomic():
            event.shifts.first().event.delete()  # shifts protect the event
    assert Event.objects.filter(pk=event.pk).exists() and event.shifts.count() == 1


# ---------- model validation ----------

@pytest.mark.parametrize(
    "offset,length,capacity,field",
    [
        (1, 0.1, 5, "end_datetime"),      # shorter than 15 minutes
        (1, 13, 5, "end_datetime"),       # longer than 12 hours
        (-1, 2, 5, "start_datetime"),     # starts before the event
        (7, 2, 5, "start_datetime"),      # ends after the event (8 hour event)
        (1, 2, 0, "capacity"),
        (1, 2, 5001, "capacity"),
    ],
)
def test_shift_validation_rules(offset, length, capacity, field):
    event = make_event(hours=8)
    start = event.start_datetime + timedelta(hours=offset)
    shift = Shift(event=event, title="s", start_datetime=start, end_datetime=start + timedelta(hours=length), capacity=capacity)
    with pytest.raises(ValidationError) as exc:
        shift.full_clean()
    assert field in exc.value.message_dict


def test_shift_at_exact_limits_is_valid():
    event = make_event(hours=12)
    shift = Shift(event=event, title="s", start_datetime=event.start_datetime, end_datetime=event.end_datetime, capacity=5000)
    shift.full_clean()  # exactly 12 hours, exactly the event window, max capacity


def test_shift_cannot_use_a_zone_from_another_event():
    e1, e2 = make_event(), make_event(title="Other")
    zone = make_zone(e2)
    start = e1.start_datetime + timedelta(hours=1)
    shift = Shift(event=e1, zone=zone, title="s", start_datetime=start, end_datetime=start + timedelta(hours=1), capacity=2)
    with pytest.raises(ValidationError) as exc:
        shift.full_clean()
    assert "zone" in exc.value.message_dict


def test_zone_lead_must_hold_the_zone_lead_role():
    event = make_event()
    volunteer = make_user(Role.VOLUNTEER)
    with pytest.raises(ValidationError):
        Zone(event=event, name="Z", assigned_zone_lead=volunteer).full_clean()
    Zone(event=event, name="Z", assigned_zone_lead=make_user(Role.ZONE_LEAD)).full_clean()


def test_shrinking_an_event_around_existing_shifts_is_rejected():
    event = make_event(hours=8)
    make_shift(event, offset_hours=6, length_hours=2)  # ends at the event end
    event.end_datetime = event.start_datetime + timedelta(hours=4)
    with pytest.raises(ValidationError) as exc:
        event.full_clean()
    assert "start_datetime" in exc.value.message_dict


def test_shift_withdrawal_cutoff_falls_back_to_the_event_value():
    event = make_event(withdrawal_cutoff_hours=48)
    assert make_shift(event).cutoff_hours == 48
    assert make_shift(event, withdrawal_cutoff_hours=6, title="Late").cutoff_hours == 6
    assert make_shift(event, withdrawal_cutoff_hours=0, title="Zero").cutoff_hours == 0  # 0 is a real value, not "unset"


# ---------- event creation and permissions ----------

def test_organizer_creates_event_as_draft_owned_by_themselves(client):
    organizer = make_user(Role.ORGANIZER)
    loc = make_location()
    client.force_login(organizer)
    response = client.post(reverse("events:create"), event_payload(loc, organizer=make_user().pk, status="PUBLISHED"))
    event = Event.objects.get(title="Beach Cleanup")
    assert response.status_code == 302
    assert event.organizer == organizer          # posted organizer ignored
    assert event.status == EventStatus.DRAFT     # posted status ignored
    assert event.withdrawal_cutoff_hours == 24
    entry = AuditLog.objects.get(action="event.created", object_id=str(event.pk))
    assert entry.actor == organizer and entry.new_values["title"] == "Beach Cleanup"


def test_event_must_start_in_the_future_and_end_after_it_starts(client):
    client.force_login(make_user(Role.ORGANIZER))
    loc = make_location()
    past = client.post(reverse("events:create"), event_payload(loc, start=timezone.now() - timedelta(days=1)))
    assert past.status_code == 200 and "start_datetime" in past.context["form"].errors
    start = timezone.now() + timedelta(days=3)
    backwards = client.post(reverse("events:create"), event_payload(loc, start=start, end_datetime=fmt(start - timedelta(hours=2))))
    assert backwards.status_code == 200 and "end_datetime" in backwards.context["form"].errors
    assert Event.objects.count() == 0


def test_withdrawal_deadline_is_limited_to_30_days(client):
    client.force_login(make_user(Role.ORGANIZER))
    response = client.post(reverse("events:create"), event_payload(make_location(), withdrawal_cutoff_hours=721))
    assert response.status_code == 200 and "withdrawal_cutoff_hours" in response.context["form"].errors


def test_volunteer_and_zone_lead_cannot_create_or_see_organizer_pages(client):
    for role in (Role.VOLUNTEER, Role.ZONE_LEAD):
        client.force_login(make_user(role, username=f"u_{role}"))
        assert client.get(reverse("events:manage_list")).status_code == 403
        assert client.post(reverse("events:create"), event_payload(make_location())).status_code == 403
    assert Event.objects.count() == 0


def test_organizers_can_view_all_events_but_only_manage_their_own(client):
    mine_org, other_org = make_user(Role.ORGANIZER, "mine"), make_user(Role.ORGANIZER, "other")
    mine = make_event(mine_org, title="Mine")
    theirs = make_event(other_org, make_location("Erode", "Hall"), title="Theirs")
    client.force_login(mine_org)

    listing = client.get(reverse("events:manage_list"))
    flags = {e.title: can for e, can in listing.context["rows"]}
    assert flags == {"Mine": True, "Theirs": False}

    detail = client.get(reverse("events:detail", args=[theirs.pk]))
    assert detail.status_code == 200 and detail.context["can_manage"] is False
    assert "Publish" not in detail.content.decode() and "Add a shift" not in detail.content.decode()

    assert client.get(reverse("events:edit", args=[theirs.pk])).status_code == 403
    assert client.post(reverse("events:edit", args=[theirs.pk]), event_payload(theirs.location, title="Hijacked")).status_code == 403
    assert client.post(reverse("events:status", args=[theirs.pk]), {"action": "cancel"}).status_code == 403
    assert client.post(reverse("shifts:shift_create", args=[theirs.pk]), shift_payload(theirs)).status_code == 403
    assert client.post(reverse("shifts:zone_create", args=[theirs.pk]), {"name": "Z"}).status_code == 403
    theirs.refresh_from_db()
    assert theirs.title == "Theirs" and theirs.status == EventStatus.DRAFT and not theirs.shifts.exists() and not theirs.zones.exists()
    assert client.get(reverse("events:edit", args=[mine.pk])).status_code == 200


def test_organizer_cannot_change_another_organizers_existing_shift_or_zone(client):
    attacker, owner = make_user(Role.ORGANIZER, "attacker"), make_user(Role.ORGANIZER, "owner")
    event = make_event(owner)
    shift, zone = make_shift(event, capacity=5), make_zone(event)
    client.force_login(attacker)
    assert client.post(reverse("shifts:shift_edit", args=[shift.pk]), shift_payload(event, capacity=999)).status_code == 403
    assert client.post(reverse("shifts:shift_status", args=[shift.pk]), {"action": "close"}).status_code == 403
    assert client.post(reverse("shifts:zone_edit", args=[zone.pk]), {"name": "Renamed"}).status_code == 403
    shift.refresh_from_db(); zone.refresh_from_db()
    assert shift.capacity == 5 and shift.status == ShiftStatus.OPEN and zone.name == "Gate A"


def test_admin_can_manage_any_event():
    admin, organizer = make_user(Role.ADMIN), make_user(Role.ORGANIZER)
    event = make_event(organizer)
    assert can_manage_event(admin, event) and can_manage_event(organizer, event)
    assert not can_manage_event(make_user(Role.ORGANIZER), event)
    assert not can_manage_event(make_user(Role.ZONE_LEAD), event)
    assert not can_manage_event(make_user(Role.VOLUNTEER), event)


def test_deactivated_organizer_loses_management_rights():
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer)
    organizer.is_active = False
    assert not can_manage_event(organizer, event)


def test_edit_records_only_changed_fields_in_audit(client):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer, title="Old title", description="Bring gloves", withdrawal_cutoff_hours=24)
    client.force_login(organizer)
    payload = event_payload(event.location, start=event.start_datetime, title="New title",
                            end_datetime=fmt(event.end_datetime), withdrawal_cutoff_hours=12)
    response = client.post(reverse("events:edit", args=[event.pk]), payload)
    assert response.status_code == 302
    event.refresh_from_db()
    assert event.title == "New title" and event.withdrawal_cutoff_hours == 12
    entry = AuditLog.objects.get(action="event.updated", object_id=str(event.pk))
    assert entry.old_values == {"title": "Old title", "withdrawal_cutoff_hours": 24}
    assert entry.new_values == {"title": "New title", "withdrawal_cutoff_hours": 12}


def test_saving_without_changes_writes_no_audit_entry(client):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer, title="Same", description="d")
    client.force_login(organizer)
    payload = event_payload(event.location, start=event.start_datetime, title="Same", description="d",
                            end_datetime=fmt(event.end_datetime), withdrawal_cutoff_hours=event.withdrawal_cutoff_hours)
    client.post(reverse("events:edit", args=[event.pk]), payload)
    assert not AuditLog.objects.filter(action="event.updated").exists()


# ---------- status rules ----------

def test_publish_unpublish_and_complete_flow_with_audit():
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer, days_ahead=-1, hours=48)  # started yesterday, ends tomorrow
    change_status(event, "publish", organizer)
    event.refresh_from_db(); assert event.status == EventStatus.PUBLISHED
    change_status(event, "unpublish", organizer)
    event.refresh_from_db(); assert event.status == EventStatus.DRAFT
    change_status(event, "publish", organizer)
    change_status(event, "complete", organizer)
    event.refresh_from_db(); assert event.status == EventStatus.COMPLETED
    actions = list(AuditLog.objects.filter(object_type="Event").order_by("id").values_list("action", flat=True))
    assert actions == ["event.publish", "event.unpublish", "event.publish", "event.complete"]


@pytest.mark.parametrize(
    "start_status,action",
    [
        (EventStatus.PUBLISHED, "publish"), (EventStatus.DRAFT, "unpublish"), (EventStatus.DRAFT, "complete"),
        (EventStatus.COMPLETED, "cancel"), (EventStatus.CANCELLED, "publish"), (EventStatus.CANCELLED, "cancel"),
        (EventStatus.COMPLETED, "unpublish"),
    ],
)
def test_illegal_status_transitions_are_refused_and_change_nothing(start_status, action):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer, status=start_status, days_ahead=-1, hours=48)
    with pytest.raises(TransitionError):
        change_status(event, action, organizer)
    event.refresh_from_db()
    assert event.status == start_status
    assert not AuditLog.objects.filter(object_type="Event").exists()


def test_event_that_already_ended_cannot_be_published_and_future_event_cannot_complete():
    organizer = make_user(Role.ORGANIZER)
    ended = make_event(organizer, days_ahead=-3, hours=2)
    with pytest.raises(TransitionError):
        change_status(ended, "publish", organizer)
    upcoming = make_event(organizer, status=EventStatus.PUBLISHED, days_ahead=5, title="Later")
    with pytest.raises(TransitionError):
        change_status(upcoming, "complete", organizer)


def test_cancelling_an_event_cancels_its_shifts_and_keeps_everything():
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer, status=EventStatus.PUBLISHED)
    s1, s2 = make_shift(event), make_shift(event, offset_hours=4, title="Afternoon")
    change_status(event, "cancel", organizer)
    event.refresh_from_db()
    assert event.status == EventStatus.CANCELLED
    assert set(Shift.objects.filter(event=event).values_list("status", flat=True)) == {ShiftStatus.CANCELLED}
    assert Shift.objects.filter(pk__in=[s1.pk, s2.pk]).count() == 2  # nothing deleted
    assert AuditLog.objects.get(action="event.cancel").new_values["shifts_cancelled"] == 2


def test_status_endpoint_requires_post_and_reports_refusals(client):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer, status=EventStatus.CANCELLED)
    client.force_login(organizer)
    assert client.get(reverse("events:status", args=[event.pk])).status_code == 405
    response = client.post(reverse("events:status", args=[event.pk]), {"action": "publish"}, follow=True)
    assert "can't be published" in " ".join(str(m) for m in response.context["messages"])
    event.refresh_from_db(); assert event.status == EventStatus.CANCELLED


def test_cancelled_and_completed_events_cannot_be_edited_or_given_shifts(client):
    organizer = make_user(Role.ORGANIZER)
    cancelled = make_event(organizer, status=EventStatus.CANCELLED)
    client.force_login(organizer)
    assert client.get(reverse("events:edit", args=[cancelled.pk])).status_code == 302
    r = client.post(reverse("shifts:shift_create", args=[cancelled.pk]), shift_payload(cancelled))
    assert r.status_code == 302 and not cancelled.shifts.exists()
    r = client.post(reverse("shifts:zone_create", args=[cancelled.pk]), {"name": "Z"})
    assert r.status_code == 302 and not cancelled.zones.exists()


# ---------- shifts and zones through the views ----------

def test_organizer_creates_shift_with_zone_and_audit(client):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer)
    zone = make_zone(event)
    client.force_login(organizer)
    response = client.post(reverse("shifts:shift_create", args=[event.pk]), shift_payload(event, zone=zone.pk, capacity=12))
    assert response.status_code == 302
    shift = Shift.objects.get(title="Registration desk")
    assert shift.event == event and shift.zone == zone and shift.capacity == 12 and shift.status == ShiftStatus.OPEN
    assert AuditLog.objects.get(action="shift.created", object_id=str(shift.pk)).new_values["capacity"] == 12


@pytest.mark.parametrize(
    "overrides,field",
    [
        ({"capacity": 0}, "capacity"),
        ({"capacity": -3}, "capacity"),
        ({"capacity": 5001}, "capacity"),
        ({"capacity": "abc"}, "capacity"),
        ({"withdrawal_cutoff_hours": 900}, "withdrawal_cutoff_hours"),
    ],
)
def test_shift_form_rejects_invalid_values_on_the_server(client, overrides, field):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer)
    client.force_login(organizer)
    response = client.post(reverse("shifts:shift_create", args=[event.pk]), shift_payload(event, **overrides))
    assert response.status_code == 200 and field in response.context["form"].errors
    assert not event.shifts.exists()


def test_shift_form_rejects_times_outside_the_event_and_end_before_start(client):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer, hours=8)
    client.force_login(organizer)
    early = event.start_datetime - timedelta(hours=1)
    r1 = client.post(reverse("shifts:shift_create", args=[event.pk]),
                     shift_payload(event, start_datetime=fmt(early), end_datetime=fmt(early + timedelta(hours=2))))
    start = event.start_datetime + timedelta(hours=3)
    r2 = client.post(reverse("shifts:shift_create", args=[event.pk]),
                     shift_payload(event, start_datetime=fmt(start), end_datetime=fmt(start - timedelta(hours=1))))
    assert r1.status_code == 200 and r1.context["form"].errors
    assert r2.status_code == 200 and "end_datetime" in r2.context["form"].errors
    assert not event.shifts.exists()


def test_shift_form_only_offers_and_accepts_zones_of_the_same_event(client):
    organizer = make_user(Role.ORGANIZER)
    event, other = make_event(organizer), make_event(organizer, title="Other")
    foreign_zone = make_zone(other)
    client.force_login(organizer)
    response = client.post(reverse("shifts:shift_create", args=[event.pk]), shift_payload(event, zone=foreign_zone.pk))
    assert response.status_code == 200 and "zone" in response.context["form"].errors
    assert not event.shifts.exists()


def test_editing_a_shift_records_old_and_new_capacity(client):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer)
    shift = make_shift(event, capacity=5)
    client.force_login(organizer)
    payload = shift_payload(event, title=shift.title, start_datetime=fmt(shift.start_datetime),
                            end_datetime=fmt(shift.end_datetime), capacity=8)
    assert client.post(reverse("shifts:shift_edit", args=[shift.pk]), payload).status_code == 302
    shift.refresh_from_db(); assert shift.capacity == 8
    entry = AuditLog.objects.get(action="shift.updated", object_id=str(shift.pk))
    assert entry.old_values == {"capacity": 5} and entry.new_values == {"capacity": 8}


def test_close_and_reopen_registration_on_a_shift_with_audit(client):
    organizer = make_user(Role.ORGANIZER)
    shift = make_shift(make_event(organizer))
    client.force_login(organizer)
    client.post(reverse("shifts:shift_status", args=[shift.pk]), {"action": "close"})
    shift.refresh_from_db(); assert shift.status == ShiftStatus.CLOSED
    client.post(reverse("shifts:shift_status", args=[shift.pk]), {"action": "open"})
    shift.refresh_from_db(); assert shift.status == ShiftStatus.OPEN
    assert AuditLog.objects.filter(action="shift.status_changed", object_id=str(shift.pk)).count() == 2


def test_cancelled_or_over_capacity_shifts_cannot_be_reopened(client):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer)
    cancelled = make_shift(event, status=ShiftStatus.CANCELLED, title="C")
    over = make_shift(event, offset_hours=4, status=ShiftStatus.OVER_CAPACITY, title="O")
    client.force_login(organizer)
    client.post(reverse("shifts:shift_status", args=[cancelled.pk]), {"action": "open"})
    client.post(reverse("shifts:shift_status", args=[over.pk]), {"action": "open"})
    cancelled.refresh_from_db(); over.refresh_from_db()
    assert cancelled.status == ShiftStatus.CANCELLED and over.status == ShiftStatus.OVER_CAPACITY


def test_zone_lead_assignment_accepts_only_active_zone_leads(client):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer)
    lead = make_user(Role.ZONE_LEAD, "lead")
    volunteer = make_user(Role.VOLUNTEER, "vol")
    client.force_login(organizer)
    bad = client.post(reverse("shifts:zone_create", args=[event.pk]), {"name": "North", "description": "", "assigned_zone_lead": volunteer.pk})
    assert bad.status_code == 200 and "assigned_zone_lead" in bad.context["form"].errors
    ok = client.post(reverse("shifts:zone_create", args=[event.pk]), {"name": "North", "description": "", "assigned_zone_lead": lead.pk})
    assert ok.status_code == 302 and Zone.objects.get(name="North").assigned_zone_lead == lead


def test_duplicate_zone_name_is_rejected_ignoring_case(client):
    organizer = make_user(Role.ORGANIZER)
    event = make_event(organizer)
    make_zone(event, "Gate A")
    client.force_login(organizer)
    response = client.post(reverse("shifts:zone_create", args=[event.pk]), {"name": "gate  a", "description": ""})
    assert response.status_code == 200 and "name" in response.context["form"].errors
    assert event.zones.count() == 1


# ---------- locations ----------

def test_location_creation_trims_and_rejects_duplicates(client):
    client.force_login(make_user(Role.ORGANIZER))
    ok = client.post(reverse("locations:create"), {"city": "  Chennai ", "state": "TN", "country": "India", "venue": " Marina  Beach", "address": ""})
    assert ok.status_code == 302
    loc = Location.objects.get()
    assert loc.city == "Chennai" and loc.venue == "Marina Beach"
    dup = client.post(reverse("locations:create"), {"city": "chennai", "state": "", "country": "India", "venue": "marina beach", "address": ""})
    assert dup.status_code == 200 and "venue" in dup.context["form"].errors
    assert Location.objects.count() == 1
    assert AuditLog.objects.filter(action="location.created").count() == 1


def test_location_creation_is_forbidden_for_volunteers_and_ignores_external_redirects(client):
    client.force_login(make_user(Role.VOLUNTEER))
    assert client.post(reverse("locations:create"), {"city": "X", "country": "India", "venue": "Y"}).status_code == 403
    client.force_login(make_user(Role.ORGANIZER, "org"))
    r = client.post(reverse("locations:create"), {"city": "Erode", "country": "India", "venue": "Hall", "next": "https://evil.example/"})
    assert r.status_code == 302 and "evil.example" not in r.url


# ---------- dashboards use real data ----------

def test_organizer_dashboard_counts_only_their_own_events(client):
    organizer, other = make_user(Role.ORGANIZER, "o1"), make_user(Role.ORGANIZER, "o2")
    published = make_event(organizer, status=EventStatus.PUBLISHED, title="Pub")
    make_event(organizer, title="Draft")
    make_event(other, make_location("Erode", "Hall"), status=EventStatus.PUBLISHED, title="Theirs")
    make_shift(published, capacity=7)
    make_shift(published, offset_hours=4, capacity=3, status=ShiftStatus.CLOSED, title="Closed one")
    client.force_login(organizer)
    ctx = client.get(reverse("accounts:organizer_dashboard")).context
    assert (ctx["my_events"], ctx["drafts"], ctx["upcoming"], ctx["open_shifts"], ctx["seats"], ctx["all_events"]) == (2, 1, 1, 1, 7, 3)


def test_admin_dashboard_event_numbers_come_from_the_database(client):
    admin, organizer = make_user(Role.ADMIN), make_user(Role.ORGANIZER)
    pub = make_event(organizer, status=EventStatus.PUBLISHED)
    make_event(organizer, title="Draft")
    make_shift(pub)
    client.force_login(admin)
    ctx = client.get(reverse("accounts:admin_dashboard")).context
    assert (ctx["total_events"], ctx["published_events"], ctx["open_shifts"]) == (2, 1, 1)
