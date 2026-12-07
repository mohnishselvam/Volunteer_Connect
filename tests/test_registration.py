"""Phase 5: registration rules (duplicates, capacity, overlap), withdrawal and its deadline, capacity reduction,
event cancellation, organizer cancellation, schedule and discovery pages. Every test checks database state."""
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from audit.models import AuditLog
from events.models import EventStatus
from events.services import change_status
from registrations.models import Signup, SignupStatus
from registrations.services import (
    RegistrationError, availability, cancel_signups, register_for_shift, withdraw_signup, withdrawal_deadline,
)
from shifts.models import Shift, ShiftStatus
from shifts.services import ShiftActionError, set_registration_open

from .factories import make_event, make_location, make_signup, make_user, published_event

pytestmark = pytest.mark.django_db


def shift_at(event, start_minutes=60, length_minutes=120, capacity=5, title="Shift", **extra):
    start = event.start_datetime + timedelta(minutes=start_minutes)
    return Shift.objects.create(
        event=event, title=title, start_datetime=start, end_datetime=start + timedelta(minutes=length_minutes),
        capacity=capacity, **extra,
    )


def volunteers(n, prefix="vol"):
    return [make_user(Role.VOLUNTEER, f"{prefix}{i}") for i in range(n)]


def active(shift):
    return Signup.objects.filter(shift=shift, status=SignupStatus.CONFIRMED).count()


def fmt(dt):
    return timezone.localtime(dt).strftime("%Y-%m-%dT%H:%M")


def edit_payload(shift, **overrides):
    data = {
        "title": shift.title, "description": shift.description, "zone": shift.zone_id or "",
        "start_datetime": fmt(shift.start_datetime), "end_datetime": fmt(shift.end_datetime),
        "capacity": shift.capacity,
        "withdrawal_cutoff_hours": "" if shift.withdrawal_cutoff_hours is None else shift.withdrawal_cutoff_hours,
    }
    data.update(overrides)
    return data


def messages_of(response):
    return [str(m) for m in response.context["messages"]]


def refused(volunteer, shift, **kwargs):
    with pytest.raises(RegistrationError) as exc:
        register_for_shift(volunteer, shift.pk, **kwargs)
    return exc.value.code


# =============== registration: the basics ===============

def test_registration_creates_a_confirmed_signup_with_timestamp_and_audit():
    vol, shift = make_user(), shift_at(published_event())
    signup = register_for_shift(vol, shift.pk)
    signup.refresh_from_db()
    assert (signup.volunteer, signup.shift, signup.status) == (vol, shift, SignupStatus.CONFIRMED)
    assert signup.registered_at is not None and signup.withdrawn_at is None
    entry = AuditLog.objects.get(action="signup.registered", object_id=str(signup.pk))
    assert entry.actor == vol and entry.new_values["shift_id"] == shift.pk and entry.new_values["registered"] == 1


def test_duplicate_registration_is_refused_and_leaves_one_row():
    vol, shift = make_user(), shift_at(published_event())
    register_for_shift(vol, shift.pk)
    assert refused(vol, shift) == "already_registered"
    assert Signup.objects.filter(volunteer=vol, shift=shift).count() == 1


def test_database_itself_rejects_a_second_active_signup_but_allows_history_rows():
    vol, shift = make_user(), shift_at(published_event())
    make_signup(vol, shift)
    with pytest.raises(IntegrityError), transaction.atomic():
        make_signup(vol, shift)
    # A withdrawn row does not count: the volunteer may register again.
    make_signup(vol, shift, status=SignupStatus.WITHDRAWN, withdrawn_at=timezone.now())
    assert Signup.objects.filter(volunteer=vol, shift=shift).count() == 2


def test_database_requires_a_timestamp_for_withdrawn_and_cancelled_rows():
    vol, shift = make_user(), shift_at(published_event())
    with pytest.raises(IntegrityError), transaction.atomic():
        make_signup(vol, shift, status=SignupStatus.WITHDRAWN)
    with pytest.raises(IntegrityError), transaction.atomic():
        make_signup(vol, shift, status=SignupStatus.CANCELLED)


def test_capacity_is_enforced_exactly():
    shift = shift_at(published_event(), capacity=3)
    v = volunteers(5)
    for vol in v[:3]:
        register_for_shift(vol, shift.pk)
    assert active(shift) == 3
    assert refused(v[3], shift) == "full"
    assert refused(v[4], shift) == "full"
    assert active(shift) == 3 and not Signup.objects.filter(volunteer__in=v[3:]).exists()


def test_a_withdrawal_frees_exactly_one_seat():
    shift = shift_at(published_event(), capacity=2)
    a, b, c = volunteers(3)
    sa = register_for_shift(a, shift.pk)
    register_for_shift(b, shift.pk)
    assert refused(c, shift) == "full"
    withdraw_signup(sa.pk, a)
    register_for_shift(c, shift.pk)
    assert active(shift) == 2
    assert Signup.objects.filter(volunteer=a, shift=shift, status=SignupStatus.WITHDRAWN).count() == 1


# =============== scheduling conflicts (half-open intervals) ===============

def test_adjacent_shifts_are_allowed():
    event, vol = published_event(), make_user()
    a = shift_at(event, 60, 120, title="A")    # [01:00, 03:00)
    b = shift_at(event, 180, 120, title="B")   # [03:00, 05:00)
    register_for_shift(vol, a.pk)
    register_for_shift(vol, b.pk)
    assert Signup.objects.filter(volunteer=vol, status=SignupStatus.CONFIRMED).count() == 2


@pytest.mark.parametrize(
    "start,length",
    [(179, 60), (60, 120), (90, 30), (30, 180), (120, 240)],
    ids=["one minute overlap", "identical times", "contained inside", "contains the other", "overlaps the end"],
)
def test_any_overlap_is_refused(start, length):
    event, vol = published_event(), make_user()
    first = shift_at(event, 60, 120, title="First")
    second = shift_at(event, start, length, title="Second")
    register_for_shift(vol, first.pk)
    assert refused(vol, second) == "overlap"
    assert not Signup.objects.filter(volunteer=vol, shift=second).exists()


def test_overlap_message_names_the_conflicting_shift():
    event, vol = published_event(title="Beach Cleanup"), make_user()
    register_for_shift(vol, shift_at(event, 60, 120, title="Litter pickup").pk)
    with pytest.raises(RegistrationError) as exc:
        register_for_shift(vol, shift_at(event, 100, 60, title="Sorting").pk)
    assert "Litter pickup" in exc.value.message and "Beach Cleanup" in exc.value.message


def test_overlap_applies_across_different_events_and_cities():
    vol = make_user()
    salem = published_event(location=make_location("Salem", "Central Park"), title="Tree Plantation")
    chennai = published_event(location=make_location("Chennai", "Marina Beach"), title="Beach Cleanup",
                              start_datetime=salem.start_datetime, end_datetime=salem.end_datetime)
    register_for_shift(vol, shift_at(salem, 60, 120).pk)
    assert refused(vol, shift_at(chennai, 90, 60)) == "overlap"


def test_overlap_only_blocks_the_same_volunteer():
    event = published_event()
    a, b = shift_at(event, 60, 120, title="A"), shift_at(event, 90, 60, title="B")
    v1, v2 = volunteers(2)
    register_for_shift(v1, a.pk)
    register_for_shift(v2, b.pk)  # a different person is free to take the overlapping shift
    assert active(b) == 1


def test_withdrawn_and_cancelled_signups_do_not_block_overlapping_shifts():
    event = published_event()
    first = shift_at(event, 60, 120, title="First")
    other = shift_at(event, 90, 60, title="Other")
    third = shift_at(event, 100, 30, title="Third")
    vol = make_user()
    s = register_for_shift(vol, first.pk)
    withdraw_signup(s.pk, vol)
    register_for_shift(vol, other.pk)                       # free again after withdrawing
    organizer = event.organizer
    cancel_signups(other.pk, [Signup.objects.get(volunteer=vol, shift=other).pk], organizer, "Duplicate")
    register_for_shift(vol, third.pk)                       # free again after being cancelled
    assert active(third) == 1


# =============== other refusal reasons ===============

def test_registration_is_refused_when_the_event_or_shift_is_not_open():
    vol = make_user()
    draft = shift_at(published_event(), title="d")
    draft.event.status = EventStatus.DRAFT
    draft.event.save()
    assert refused(vol, draft) == "event_unavailable"

    cancelled_event = published_event(title="c")
    cs = shift_at(cancelled_event)
    change_status(cancelled_event, "cancel", cancelled_event.organizer)
    assert refused(vol, cs) == "cancelled"

    closed = shift_at(published_event(title="x"), status=ShiftStatus.CLOSED)
    assert refused(vol, closed) == "closed"
    over = shift_at(published_event(title="y"), status=ShiftStatus.OVER_CAPACITY)
    assert refused(vol, over) == "over_capacity"
    assert not Signup.objects.exists()


def test_registration_is_refused_for_shifts_that_started_or_ended():
    vol, shift = make_user(), shift_at(published_event())
    assert refused(vol, shift, now=shift.start_datetime + timedelta(minutes=1)) == "started"
    assert refused(vol, shift, now=shift.end_datetime + timedelta(minutes=1)) == "ended"
    assert refused(vol, shift, now=shift.event.end_datetime + timedelta(hours=1)) == "ended"
    register_for_shift(vol, shift.pk, now=shift.start_datetime - timedelta(minutes=1))  # still fine just before


def test_only_active_volunteers_can_register_and_unknown_shifts_are_refused():
    shift = shift_at(published_event())
    for role in (Role.ORGANIZER, Role.ZONE_LEAD, Role.ADMIN):
        assert refused(make_user(role), shift) == "not_allowed"
    inactive = make_user()
    inactive.is_active = False
    inactive.save()
    assert refused(inactive, shift) == "not_allowed"
    with pytest.raises(RegistrationError) as exc:
        register_for_shift(make_user(), 999999)
    assert exc.value.code == "not_found"
    assert not Signup.objects.exists()


def test_closed_shift_reopened_accepts_registrations():
    organizer = make_user(Role.ORGANIZER)
    shift = shift_at(published_event(organizer))
    set_registration_open(shift, False, organizer)
    vol = make_user()
    assert refused(vol, shift) == "closed"
    set_registration_open(shift, True, organizer)
    register_for_shift(vol, shift.pk)


# =============== registration through the views ===============

def test_register_view_requires_login_and_the_volunteer_role_and_post(client):
    shift = shift_at(published_event())
    url = reverse("registrations:register", args=[shift.pk])
    assert client.post(url).status_code == 302 and "/accounts/login/" in client.post(url).url
    for role in (Role.ORGANIZER, Role.ZONE_LEAD, Role.ADMIN):
        client.force_login(make_user(role, f"r_{role}"))
        assert client.post(url).status_code == 403
    client.force_login(make_user())
    assert client.get(url).status_code == 405
    assert not Signup.objects.exists()


def test_register_view_confirms_and_redirects_back_safely(client):
    vol, shift = make_user(), shift_at(published_event(), title="Planting")
    client.force_login(vol)
    url = reverse("registrations:register", args=[shift.pk])
    response = client.post(url, {"next": "https://evil.example/"}, follow=True)
    assert response.redirect_chain[-1][0] == reverse("events:public_detail", args=[shift.event_id])
    assert any("registered for “Planting”" in m for m in messages_of(response))
    assert Signup.objects.filter(volunteer=vol, shift=shift, status=SignupStatus.CONFIRMED).count() == 1


def test_register_view_explains_refusals_in_plain_words(client):
    shift = shift_at(published_event(), capacity=1)
    v1, v2 = volunteers(2)
    register_for_shift(v1, shift.pk)
    client.force_login(v2)
    response = client.post(reverse("registrations:register", args=[shift.pk]), follow=True)
    assert "This shift is full." in messages_of(response)
    assert active(shift) == 1


# =============== withdrawal and the organizer-set deadline ===============

def test_withdrawal_keeps_the_row_releases_the_seat_and_is_audited():
    vol, shift = make_user(), shift_at(published_event(), capacity=1)
    signup = register_for_shift(vol, shift.pk)
    withdraw_signup(signup.pk, vol)
    signup.refresh_from_db()
    assert signup.status == SignupStatus.WITHDRAWN and signup.withdrawn_at is not None
    assert Signup.objects.filter(pk=signup.pk).exists() and active(shift) == 0
    entry = AuditLog.objects.get(action="signup.withdrawn", object_id=str(signup.pk))
    assert entry.old_values == {"status": "CONFIRMED"} and entry.new_values["status"] == "WITHDRAWN" and entry.actor == vol


def test_withdrawal_deadline_is_the_event_cutoff_before_the_shift_start():
    event = published_event(withdrawal_cutoff_hours=24)
    shift, vol = shift_at(event), make_user()
    signup = make_signup(vol, shift)
    deadline = shift.start_datetime - timedelta(hours=24)
    assert withdrawal_deadline(shift) == deadline
    with pytest.raises(RegistrationError) as exc:
        withdraw_signup(signup.pk, vol, now=deadline + timedelta(seconds=1))
    assert exc.value.code == "deadline_passed"
    signup.refresh_from_db(); assert signup.status == SignupStatus.CONFIRMED and active(shift) == 1
    withdraw_signup(signup.pk, vol, now=deadline)  # the deadline itself is still allowed
    signup.refresh_from_db(); assert signup.status == SignupStatus.WITHDRAWN


def test_a_shift_can_override_the_event_deadline():
    event = published_event(withdrawal_cutoff_hours=24)
    relaxed, strict = shift_at(event, 60, 60, title="Relaxed", withdrawal_cutoff_hours=6), shift_at(event, 200, 60, title="Strict")
    vol = make_user()
    s_relaxed, s_strict = make_signup(vol, relaxed), make_signup(vol, strict)
    withdraw_signup(s_relaxed.pk, vol, now=relaxed.start_datetime - timedelta(hours=10))   # 10h before: fine with a 6h rule
    with pytest.raises(RegistrationError):
        withdraw_signup(s_strict.pk, vol, now=strict.start_datetime - timedelta(hours=10))  # 10h before: too late with 24h


def test_cutoff_of_zero_means_withdraw_until_the_shift_starts():
    event = published_event(withdrawal_cutoff_hours=0)
    shift, vol = shift_at(event), make_user()
    signup = make_signup(vol, shift)
    with pytest.raises(RegistrationError):
        withdraw_signup(signup.pk, vol, now=shift.start_datetime + timedelta(seconds=1))
    withdraw_signup(signup.pk, vol, now=shift.start_datetime - timedelta(seconds=1))


def test_withdrawal_rejects_other_peoples_and_already_ended_registrations():
    shift = shift_at(published_event())
    owner, stranger = volunteers(2)
    signup = register_for_shift(owner, shift.pk)
    with pytest.raises(RegistrationError) as exc:
        withdraw_signup(signup.pk, stranger)
    assert exc.value.code == "not_found"
    withdraw_signup(signup.pk, owner)
    with pytest.raises(RegistrationError) as exc:
        withdraw_signup(signup.pk, owner)
    assert exc.value.code == "not_active"
    assert Signup.objects.filter(shift=shift).count() == 1


def test_withdraw_view_is_post_only_volunteer_only_and_cannot_touch_someone_elses_signup(client):
    shift = shift_at(published_event())
    owner, stranger = volunteers(2)
    signup = register_for_shift(owner, shift.pk)
    url = reverse("registrations:withdraw", args=[signup.pk])
    client.force_login(stranger)
    assert client.get(url).status_code == 405
    response = client.post(url, follow=True)
    assert any("couldn't find" in m for m in messages_of(response))
    signup.refresh_from_db(); assert signup.status == SignupStatus.CONFIRMED
    client.force_login(make_user(Role.ORGANIZER))
    assert client.post(url).status_code == 403
    client.force_login(owner)
    client.post(url)
    signup.refresh_from_db(); assert signup.status == SignupStatus.WITHDRAWN


def test_volunteer_can_register_again_after_withdrawing_and_history_is_kept():
    vol, shift = make_user(), shift_at(published_event())
    first = register_for_shift(vol, shift.pk)
    withdraw_signup(first.pk, vol)
    second = register_for_shift(vol, shift.pk)
    assert first.pk != second.pk
    rows = list(Signup.objects.filter(volunteer=vol, shift=shift).order_by("id").values_list("status", flat=True))
    assert rows == [SignupStatus.WITHDRAWN, SignupStatus.CONFIRMED]
    assert AuditLog.objects.filter(action="signup.registered").count() == 2


# =============== capacity reduction below existing registrations (rule 6.5) ===============

def _crowded_shift(capacity=20, registered=18):
    organizer = make_user(Role.ORGANIZER, "owner")
    shift = shift_at(published_event(organizer), capacity=capacity)
    people = volunteers(registered)
    for vol in people:
        make_signup(vol, shift)
    return organizer, shift, people


def test_reducing_capacity_below_registrations_keeps_everyone_and_blocks_new_signups(client):
    organizer, shift, people = _crowded_shift(20, 18)
    client.force_login(organizer)
    response = client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, capacity=15), follow=True)
    shift.refresh_from_db()
    assert shift.capacity == 15 and shift.status == ShiftStatus.OVER_CAPACITY
    assert active(shift) == 18                                           # nobody was removed
    assert response.redirect_chain[-1][0] == reverse("shifts:shift_resolve", args=[shift.pk])
    assert any("18 volunteers are registered" in m and "Nobody was removed" in m for m in messages_of(response))
    assert refused(make_user(Role.VOLUNTEER, "late"), shift) == "over_capacity"


def test_capacity_reduction_is_recorded_in_the_audit_history(client):
    organizer, shift, _ = _crowded_shift(20, 18)
    client.force_login(organizer)
    client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, capacity=15))
    changed = AuditLog.objects.get(action="shift.updated", object_id=str(shift.pk))
    assert changed.actor == organizer and changed.old_values == {"capacity": 20} and changed.new_values == {"capacity": 15}
    flagged = AuditLog.objects.get(action="shift.over_capacity", object_id=str(shift.pk))
    assert flagged.old_values == {"status": "OPEN"} and flagged.new_values["registered"] == 18 and flagged.new_values["capacity"] == 15


def test_warning_is_shown_on_the_event_page_and_the_registrations_page(client):
    organizer, shift, _ = _crowded_shift(20, 18)
    client.force_login(organizer)
    client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, capacity=15))
    detail = client.get(reverse("events:detail", args=[shift.event_id])).content.decode()
    assert "more volunteers than seats" in detail and reverse("shifts:shift_resolve", args=[shift.pk]) in detail
    regs = client.get(reverse("registrations:event_registrations", args=[shift.event_id])).content.decode()
    assert "over capacity by 3" in regs


def test_reducing_capacity_to_or_above_the_registered_count_does_not_flag_the_shift(client):
    organizer, shift, _ = _crowded_shift(20, 18)
    client.force_login(organizer)
    client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, capacity=18))
    shift.refresh_from_db()
    assert shift.status == ShiftStatus.OPEN and active(shift) == 18
    assert refused(make_user(Role.VOLUNTEER, "late"), shift) == "full"   # full, not over capacity
    assert not AuditLog.objects.filter(action="shift.over_capacity").exists()


def test_a_closed_shift_is_also_flagged_when_capacity_drops_below_registrations(client):
    organizer, shift, _ = _crowded_shift(20, 10)
    set_registration_open(shift, False, organizer)
    client.force_login(organizer)
    client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, capacity=5))
    shift.refresh_from_db()
    assert shift.status == ShiftStatus.OVER_CAPACITY and active(shift) == 10


def test_withdrawals_bring_an_over_capacity_shift_back_within_capacity(client):
    organizer, shift, people = _crowded_shift(20, 18)
    client.force_login(organizer)
    client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, capacity=15))
    for vol in people[:2]:
        withdraw_signup(Signup.objects.get(volunteer=vol, shift=shift).pk, vol)
    shift.refresh_from_db()
    assert shift.status == ShiftStatus.OVER_CAPACITY and active(shift) == 16       # still one too many
    withdraw_signup(Signup.objects.get(volunteer=people[2], shift=shift).pk, people[2])
    shift.refresh_from_db()
    assert shift.status == ShiftStatus.OPEN and active(shift) == 15                 # at capacity, no longer over
    assert AuditLog.objects.filter(action="shift.over_capacity_resolved", object_id=str(shift.pk)).count() == 1
    assert refused(make_user(Role.VOLUNTEER, "late"), shift) == "full"


def test_raising_capacity_resolves_the_over_capacity_state(client):
    organizer, shift, _ = _crowded_shift(20, 18)
    client.force_login(organizer)
    client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, capacity=15))
    response = client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, capacity=25), follow=True)
    shift.refresh_from_db()
    assert shift.status == ShiftStatus.OPEN and shift.capacity == 25 and active(shift) == 18
    assert any("back within capacity" in m for m in messages_of(response))
    register_for_shift(make_user(Role.VOLUNTEER, "late"), shift.pk)


def test_organizer_resolves_by_cancelling_chosen_volunteers_with_a_reason(client):
    organizer, shift, people = _crowded_shift(20, 18)
    client.force_login(organizer)
    client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, capacity=15))
    chosen = [Signup.objects.get(volunteer=v, shift=shift).pk for v in people[-3:]]
    response = client.post(reverse("shifts:shift_resolve", args=[shift.pk]), {"signup": chosen, "reason": "Shift reduced to 15 seats"}, follow=True)
    assert any("Cancelled 3 registrations" in m for m in messages_of(response))
    shift.refresh_from_db()
    assert shift.status == ShiftStatus.OPEN and active(shift) == 15
    cancelled = Signup.objects.filter(pk__in=chosen)
    assert set(cancelled.values_list("status", flat=True)) == {SignupStatus.CANCELLED}
    assert all(s.cancelled_by == organizer and s.cancel_reason == "Shift reduced to 15 seats" and s.cancelled_at for s in cancelled)
    assert Signup.objects.filter(shift=shift).count() == 18                        # history kept
    assert AuditLog.objects.filter(action="signup.cancelled").count() == 3
    assert AuditLog.objects.filter(action="shift.over_capacity_resolved", object_id=str(shift.pk)).exists()


def test_resolve_needs_a_reason_and_a_selection_and_changes_nothing_otherwise(client):
    organizer, shift, people = _crowded_shift(20, 18)
    client.force_login(organizer)
    client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, capacity=15))
    first = Signup.objects.get(volunteer=people[0], shift=shift).pk
    r1 = client.post(reverse("shifts:shift_resolve", args=[shift.pk]), {"signup": [first], "reason": "  "}, follow=True)
    r2 = client.post(reverse("shifts:shift_resolve", args=[shift.pk]), {"reason": "Because"}, follow=True)
    assert any("Enter a reason" in m for m in messages_of(r1))
    assert any("Select at least one" in m for m in messages_of(r2))
    assert active(shift) == 18 and not AuditLog.objects.filter(action="signup.cancelled").exists()


def test_only_the_events_organizer_or_an_admin_can_resolve(client):
    organizer, shift, people = _crowded_shift(20, 18)
    url = reverse("shifts:shift_resolve", args=[shift.pk])
    victim = Signup.objects.get(volunteer=people[0], shift=shift).pk
    for who in (make_user(Role.ORGANIZER, "other_org"), make_user(Role.ZONE_LEAD, "zl"), make_user(Role.VOLUNTEER, "v_x")):
        client.force_login(who)
        assert client.get(url).status_code == 403
        assert client.post(url, {"signup": [victim], "reason": "x"}).status_code == 403
    assert active(shift) == 18
    client.force_login(make_user(Role.ADMIN, "boss"))
    assert client.get(url).status_code == 200
    client.post(url, {"signup": [victim], "reason": "Admin decision"})
    assert active(shift) == 17


def test_shift_times_cannot_change_while_volunteers_are_registered_but_can_when_empty(client):
    organizer, shift, _ = _crowded_shift(20, 3)
    client.force_login(organizer)
    moved = fmt(shift.start_datetime + timedelta(minutes=30))
    response = client.post(reverse("shifts:shift_edit", args=[shift.pk]), edit_payload(shift, start_datetime=moved))
    assert response.status_code == 200 and "times can&#x27;t be changed" in response.content.decode()
    before = Shift.objects.get(pk=shift.pk)
    assert before.start_datetime == shift.start_datetime
    assert not AuditLog.objects.filter(action="shift.updated").exists()
    empty = shift_at(shift.event, 300, 60, title="Empty")
    ok = client.post(reverse("shifts:shift_edit", args=[empty.pk]),
                     edit_payload(empty, start_datetime=fmt(empty.start_datetime + timedelta(minutes=15)), end_datetime=fmt(empty.end_datetime + timedelta(minutes=15))))
    assert ok.status_code == 302


def test_an_over_capacity_shift_cannot_be_closed_or_reopened_by_hand():
    organizer, shift, _ = _crowded_shift(20, 18)
    Shift.objects.filter(pk=shift.pk).update(capacity=15, status=ShiftStatus.OVER_CAPACITY)
    shift.refresh_from_db()
    for open_flag in (True, False):
        with pytest.raises(ShiftActionError):
            set_registration_open(shift, open_flag, organizer)
    shift.refresh_from_db(); assert shift.status == ShiftStatus.OVER_CAPACITY


# =============== organizer cancels a registration ===============

def test_organizer_cancels_a_registration_even_after_the_volunteer_deadline(client):
    organizer = make_user(Role.ORGANIZER, "owner")
    event = published_event(organizer, days_ahead=0, withdrawal_cutoff_hours=24)   # starts about now
    shift, vol = shift_at(event, 60, 60, capacity=1), make_user()
    signup = make_signup(vol, shift)
    with pytest.raises(RegistrationError) as exc:
        withdraw_signup(signup.pk, vol)                                             # the volunteer is past the deadline
    assert exc.value.code == "deadline_passed"
    client.force_login(organizer)
    client.post(reverse("registrations:cancel", args=[signup.pk]), {"reason": "No longer needed"})
    signup.refresh_from_db()
    assert signup.status == SignupStatus.CANCELLED and signup.cancelled_by == organizer and signup.cancel_reason == "No longer needed"
    assert active(shift) == 0                                                      # the seat is free again
    entry = AuditLog.objects.get(action="signup.cancelled", object_id=str(signup.pk))
    assert entry.new_values["reason"] == "No longer needed"


def test_cancelling_requires_a_reason_and_the_right_person(client):
    owner, intruder = make_user(Role.ORGANIZER, "owner"), make_user(Role.ORGANIZER, "intruder")
    shift = shift_at(published_event(owner))
    signup = make_signup(make_user(), shift)
    url = reverse("registrations:cancel", args=[signup.pk])
    client.force_login(owner)
    response = client.post(url, {"reason": ""}, follow=True)
    assert any("Enter a reason" in m for m in messages_of(response))
    for who in (intruder, make_user(Role.VOLUNTEER, "v"), make_user(Role.ZONE_LEAD, "z")):
        client.force_login(who)
        assert client.post(url, {"reason": "x"}).status_code == 403
    signup.refresh_from_db(); assert signup.status == SignupStatus.CONFIRMED
    with pytest.raises(PermissionDenied):          # the service enforces it too, not only the view
        cancel_signups(shift.pk, [signup.pk], intruder, "x")


def test_registrations_page_shows_volunteers_only_to_the_organizer_and_admins(client):
    owner = make_user(Role.ORGANIZER, "owner")
    event = published_event(owner)
    shift = shift_at(event)
    vol = make_user(Role.VOLUNTEER, "private_vol")
    vol.email = "secret.person@example.com"
    vol.save()
    make_signup(vol, shift)
    url = reverse("registrations:event_registrations", args=[event.pk])
    client.force_login(owner)
    assert "secret.person@example.com" in client.get(url).content.decode()
    client.force_login(make_user(Role.ADMIN, "boss"))
    assert client.get(url).status_code == 200
    for who in (make_user(Role.ORGANIZER, "other"), make_user(Role.VOLUNTEER, "nosy"), make_user(Role.ZONE_LEAD, "zl")):
        client.force_login(who)
        assert client.get(url).status_code == 403


# =============== event cancellation (rule 6.6) ===============

def test_cancelling_an_event_keeps_registrations_as_cancelled_history_and_blocks_new_ones():
    organizer = make_user(Role.ORGANIZER)
    event = published_event(organizer, title="Tree Plantation")
    shift = shift_at(event)
    vol, newcomer = volunteers(2)
    signup = register_for_shift(vol, shift.pk)
    change_status(event, "cancel", organizer)
    signup.refresh_from_db(); shift.refresh_from_db()
    assert shift.status == ShiftStatus.CANCELLED
    assert signup.status == SignupStatus.CANCELLED and signup.cancel_reason == "Event cancelled" and signup.cancelled_by == organizer
    assert Signup.objects.filter(pk=signup.pk).exists()
    assert AuditLog.objects.get(action="event.cancel").new_values["signups_cancelled"] == 1
    assert refused(newcomer, shift) == "cancelled"


def test_a_cancelled_event_no_longer_blocks_the_volunteers_other_shifts():
    organizer = make_user(Role.ORGANIZER)
    cancelled = published_event(organizer, title="Old plan")
    vol = make_user()
    register_for_shift(vol, shift_at(cancelled, 60, 120).pk)
    change_status(cancelled, "cancel", organizer)
    other = published_event(organizer, title="New plan", start_datetime=cancelled.start_datetime, end_datetime=cancelled.end_datetime)
    register_for_shift(vol, shift_at(other, 90, 60).pk)   # overlaps the cancelled shift, which no longer counts


def test_a_volunteer_still_sees_a_cancelled_event_they_registered_for_but_strangers_do_not(client):
    organizer = make_user(Role.ORGANIZER)
    event = published_event(organizer, title="Food Drive")
    shift = shift_at(event)
    vol, stranger = volunteers(2)
    register_for_shift(vol, shift.pk)
    change_status(event, "cancel", organizer)
    url = reverse("events:public_detail", args=[event.pk])
    client.force_login(vol)
    page = client.get(url)
    assert page.status_code == 200 and "This event was cancelled" in page.content.decode()
    schedule = client.get(reverse("registrations:schedule")).content.decode()
    assert "Event cancelled" in schedule and "Cancelled" in schedule
    client.force_login(stranger)
    assert client.get(url).status_code == 404


# =============== personal schedule (FR-05) ===============

def test_schedule_lists_only_my_registrations_with_every_required_detail(client):
    event = published_event(location=make_location("Erode", "Government Hall"), title="Blood Donation Camp")
    mine, theirs = shift_at(event, 60, 120, title="Registration desk"), shift_at(event, 240, 60, title="Kitchen")
    me, other = make_user(Role.VOLUNTEER, "me"), make_user(Role.VOLUNTEER, "someone_else")
    other.first_name = "Zubair"; other.save()
    make_signup(me, mine)
    make_signup(other, theirs)
    client.force_login(me)
    response = client.get(reverse("registrations:schedule"))
    rows = response.context["upcoming"]
    assert [r["shift"].title for r in rows] == ["Registration desk"]
    html = response.content.decode()
    local = timezone.localtime(mine.start_datetime)
    for expected in ("Blood Donation Camp", "Erode", "Government Hall", "Registration desk", local.strftime("%H:%M"),
                     timezone.localtime(mine.end_datetime).strftime("%H:%M"), "Confirmed"):
        assert expected in html
    assert "Kitchen" not in html and "Zubair" not in html


def test_schedule_separates_upcoming_from_past_withdrawn_and_cancelled_and_sorts_them(client):
    vol = make_user()
    future = published_event(days_ahead=9, title="Later")
    soon = published_event(days_ahead=3, title="Sooner")
    past = published_event(days_ahead=-3, title="Finished")
    s_later, s_sooner, s_past = shift_at(future), shift_at(soon), shift_at(past)
    s_withdrawn = shift_at(soon, 300, 60, title="Dropped")
    make_signup(vol, s_later); make_signup(vol, s_sooner); make_signup(vol, s_past)
    make_signup(vol, s_withdrawn, status=SignupStatus.WITHDRAWN, withdrawn_at=timezone.now())
    client.force_login(vol)
    ctx = client.get(reverse("registrations:schedule")).context
    assert [r["event"].title for r in ctx["upcoming"]] == ["Sooner", "Later"]
    assert {r["shift"].title for r in ctx["history"]} == {"Shift", "Dropped"}
    assert [r["event"].title for r in ctx["history"] if r["signup"].status == "CONFIRMED"] == ["Finished"]
    flags = {r["shift"].pk: r["can_withdraw"] for r in ctx["upcoming"]}
    assert flags == {s_sooner.pk: True, s_later.pk: True}


def test_schedule_is_for_volunteers_only(client):
    assert client.get(reverse("registrations:schedule")).status_code == 302
    for role in (Role.ORGANIZER, Role.ZONE_LEAD, Role.ADMIN):
        client.force_login(make_user(role, f"s_{role}"))
        assert client.get(reverse("registrations:schedule")).status_code == 403


def test_volunteer_dashboard_numbers_come_from_the_database(client):
    vol = make_user()
    up, past = published_event(days_ahead=4), published_event(days_ahead=-3, title="Past")
    s1, s2 = shift_at(up, 60, 60, title="A"), shift_at(up, 200, 60, title="B")
    make_signup(vol, s1); make_signup(vol, s2)
    make_signup(vol, shift_at(past))
    make_signup(vol, shift_at(up, 300, 60, title="C"), status=SignupStatus.WITHDRAWN, withdrawn_at=timezone.now())
    client.force_login(vol)
    ctx = client.get(reverse("accounts:volunteer_dashboard")).context
    assert (ctx["upcoming_count"], ctx["past_count"]) == (2, 1)
    assert [s.shift.title for s in ctx["next_shifts"]] == ["A", "B"]


# =============== discovery pages (city filter arrives in Phase 6) ===============

def test_browse_shows_only_published_upcoming_events_with_live_seat_counts(client):
    organizer = make_user(Role.ORGANIZER)
    visible = published_event(organizer, title="Visible")
    shift_at(visible, 60, 60, capacity=4, title="One")
    full = shift_at(visible, 200, 60, capacity=1, title="Two")
    shift_at(visible, 300, 60, capacity=9, title="Closed", status=ShiftStatus.CLOSED)   # not counted
    make_signup(make_user(Role.VOLUNTEER, "a"), full)
    make_event(organizer, title="Draft one")
    make_event(organizer, status=EventStatus.CANCELLED, title="Cancelled one")
    make_event(organizer, status=EventStatus.COMPLETED, title="Completed one")
    published_event(organizer, days_ahead=-3, title="Already over")
    client.force_login(make_user(Role.VOLUNTEER, "viewer"))
    cards = client.get(reverse("events:browse"), {"apply": 1, "all": 1}).context["cards"]
    assert [c["event"].title for c in cards] == ["Visible"]
    assert (cards[0]["shifts"], cards[0]["seats"]) == (2, 4)       # 4 free on "One", 0 free on the full "Two"


def test_pages_for_volunteers_require_login(client):
    event = published_event()
    for url in (reverse("events:browse"), reverse("events:public_detail", args=[event.pk])):
        response = client.get(url)
        assert response.status_code == 302 and "/accounts/login/" in response.url


def test_event_detail_hides_drafts_and_shows_each_shifts_state(client):
    event = published_event(title="Open Day")
    open_shift = shift_at(event, 60, 60, title="Open one")
    full_shift = shift_at(event, 200, 60, capacity=1, title="Full one")
    mine = shift_at(event, 320, 60, title="Mine")
    me, other = make_user(Role.VOLUNTEER, "me"), make_user(Role.VOLUNTEER, "other")
    make_signup(other, full_shift)
    make_signup(me, mine)
    draft = make_event(title="Hidden draft")
    client.force_login(me)
    assert client.get(reverse("events:public_detail", args=[draft.pk])).status_code == 404
    response = client.get(reverse("events:public_detail", args=[event.pk]))
    states = {r["shift"].title: r["state"] for r in response.context["rows"]}
    assert states == {"Open one": "available", "Full one": "full", "Mine": "registered"}
    html = response.content.decode()
    assert reverse("registrations:register", args=[open_shift.pk]) in html
    assert reverse("registrations:register", args=[full_shift.pk]) not in html
    assert "You're registered" in html and "1 of 1 seats taken" in html


def test_staff_see_event_pages_but_no_register_button(client):
    event = published_event()
    shift = shift_at(event)
    client.force_login(make_user(Role.ORGANIZER))
    html = client.get(reverse("events:public_detail", args=[event.pk])).content.decode()
    assert "Only volunteer accounts can register" in html and reverse("registrations:register", args=[shift.pk]) not in html


def test_availability_helper_matches_the_rules_the_service_enforces():
    event = published_event()
    shift = shift_at(event, capacity=2)
    now = timezone.now()
    assert availability(shift, event, 0, now) == "available"
    assert availability(shift, event, 2, now) == "full"
    assert availability(shift, event, 0, shift.start_datetime + timedelta(minutes=1)) == "started"
    assert availability(shift, event, 0, shift.end_datetime + timedelta(minutes=1)) == "ended"
    shift.status = ShiftStatus.OVER_CAPACITY
    assert availability(shift, event, 5, now) == "closed"
    shift.status = ShiftStatus.CANCELLED
    assert availability(shift, event, 0, now) == "cancelled"
