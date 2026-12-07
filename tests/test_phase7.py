"""Phase 7: attendance (FR-06), announcements and notifications (FR-07)."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from announcements.models import Announcement
from attendance.models import Attendance, AttendanceChange
from attendance.services import AttendanceError, mark_attendance
from audit.models import AuditLog
from events.services import change_status
from notifications.models import Kind, Notification
from registrations.models import Signup, SignupStatus
from registrations.services import cancel_signups, register_for_shift, withdraw_signup

from .factories import make_signup, make_user, make_zone, published_event
from .test_registration import shift_at

pytestmark = pytest.mark.django_db


@pytest.fixture
def scene():
    org = make_user(Role.ORGANIZER, "org")
    lead = make_user(Role.ZONE_LEAD, "lead")
    event = published_event(org)
    zone = make_zone(event, "Gate A", lead)
    shift = shift_at(event, 60, 120, capacity=5, zone=zone)
    vol = make_user(Role.VOLUNTEER, "vol")
    signup = make_signup(vol, shift)
    started = shift.start_datetime + timedelta(minutes=10)
    return dict(org=org, lead=lead, event=event, zone=zone, shift=shift, vol=vol, signup=signup, started=started)


# ---------------- attendance ----------------

def test_zone_lead_marks_attendance_and_it_is_recorded(scene):
    att = mark_attendance(scene["signup"].pk, scene["lead"], "PRESENT", now=scene["started"])
    assert att.status == "PRESENT" and att.marked_by == scene["lead"] and att.marked_at == scene["started"]
    log = AuditLog.objects.get(action="attendance.marked")
    assert log.actor == scene["lead"] and log.old_values == {"status": "PENDING"} and log.new_values["status"] == "PRESENT"


def test_attendance_can_be_edited_and_every_change_is_kept(scene):
    s, lead = scene["signup"], scene["lead"]
    t = scene["started"]
    mark_attendance(s.pk, lead, "ABSENT", now=t)
    mark_attendance(s.pk, lead, "PRESENT", now=t + timedelta(minutes=5))
    mark_attendance(s.pk, lead, "PRESENT", now=t + timedelta(minutes=6))       # same value: no new history
    att = Attendance.objects.get(signup=s)
    assert att.status == "PRESENT"
    assert [(c.old_status, c.new_status) for c in att.changes.all()] == [("PENDING", "ABSENT"), ("ABSENT", "PRESENT")]
    assert Attendance.objects.filter(signup=s).count() == 1


def test_admin_can_mark_any_shift_including_one_without_a_zone(scene):
    admin = make_user(Role.ADMIN, "boss")
    plain = shift_at(scene["event"], 200, 60, title="No zone")
    other = make_user(Role.VOLUNTEER, "v2")
    sg = make_signup(other, plain)
    mark_attendance(sg.pk, admin, "PRESENT", now=plain.start_datetime + timedelta(minutes=1))
    assert Attendance.objects.get(signup=sg).marked_by == admin


def test_only_the_assigned_zone_lead_or_an_admin_may_mark(scene):
    from django.core.exceptions import PermissionDenied
    other_lead = make_user(Role.ZONE_LEAD, "lead2")
    for who in (other_lead, scene["org"], scene["vol"]):
        with pytest.raises(PermissionDenied):
            mark_attendance(scene["signup"].pk, who, "PRESENT", now=scene["started"])
    plain = shift_at(scene["event"], 200, 60, title="No zone")
    sg = make_signup(make_user(Role.VOLUNTEER, "v3"), plain)
    with pytest.raises(PermissionDenied):                      # a zone lead cannot mark zone-less shifts
        mark_attendance(sg.pk, scene["lead"], "PRESENT", now=plain.start_datetime + timedelta(minutes=1))
    assert not Attendance.objects.exists()


def test_attendance_needs_a_confirmed_registration_and_a_started_shift(scene):
    with pytest.raises(AttendanceError) as early:
        mark_attendance(scene["signup"].pk, scene["lead"], "PRESENT", now=scene["shift"].start_datetime - timedelta(minutes=1))
    assert early.value.code == "not_started"
    Signup.objects.filter(pk=scene["signup"].pk).update(status=SignupStatus.WITHDRAWN, withdrawn_at=timezone.now())
    with pytest.raises(AttendanceError) as gone:
        mark_attendance(scene["signup"].pk, scene["lead"], "PRESENT", now=scene["started"])
    assert gone.value.code == "not_confirmed"
    with pytest.raises(AttendanceError):
        mark_attendance(scene["signup"].pk, scene["lead"], "LATE", now=scene["started"])
    assert not Attendance.objects.exists()


def test_attendance_pages_enforce_the_same_rules(client, scene):
    url = reverse("attendance:shift_attendance", args=[scene["shift"].pk])
    assert client.get(url).status_code == 302                                   # anonymous
    for who in (scene["vol"], scene["org"], make_user(Role.ZONE_LEAD, "lead2")):
        client.force_login(who)
        assert client.get(url).status_code == 403
        assert client.post(reverse("attendance:mark", args=[scene["signup"].pk]), {"status": "PRESENT"}).status_code == 403
    client.force_login(scene["lead"])
    assert client.get(url).status_code == 200
    assert client.get(reverse("attendance:zone_shifts")).status_code == 200
    assert not Attendance.objects.exists()


def test_zone_lead_page_lists_only_their_own_zones(client, scene):
    other_zone = make_zone(scene["event"], "Gate B", make_user(Role.ZONE_LEAD, "lead2"))
    shift_at(scene["event"], 250, 60, title="Hidden shift", zone=other_zone)
    client.force_login(scene["lead"])
    titles = [s.title for s in client.get(reverse("attendance:zone_shifts")).context["upcoming"]]
    assert titles == ["Shift"]


def test_marking_through_the_page_works_after_the_shift_starts(client, scene):
    shift = scene["shift"]
    shift.start_datetime = timezone.now() - timedelta(minutes=5)
    shift.end_datetime = timezone.now() + timedelta(hours=1)
    shift.save(update_fields=["start_datetime", "end_datetime"])
    client.force_login(scene["lead"])
    client.post(reverse("attendance:mark", args=[scene["signup"].pk]), {"status": "ABSENT"})
    assert Attendance.objects.get(signup=scene["signup"]).status == "ABSENT"
    page = client.get(reverse("attendance:shift_attendance", args=[shift.pk]))
    assert page.context["counts"] == {"PENDING": 0, "PRESENT": 0, "ABSENT": 1}


# ---------------- announcements ----------------

def test_organizer_announcement_notifies_registered_volunteers_and_zone_lead(scene):
    from announcements.services import create_announcement
    outsider = make_user(Role.VOLUNTEER, "outsider")
    ann = create_announcement(scene["org"], scene["event"].pk, "Bring water", "It will be hot.")
    got = set(Notification.objects.filter(kind=Kind.ANNOUNCEMENT).values_list("user__username", flat=True))
    assert got == {"vol", "lead"} and outsider.username not in got
    assert AuditLog.objects.get(action="announcement.created").new_values["notified"] == 2
    assert ann.author == scene["org"]


def test_zone_announcement_only_reaches_that_zone(scene):
    from announcements.services import create_announcement
    zone_b = make_zone(scene["event"], "Gate B")
    other_shift = shift_at(scene["event"], 250, 60, zone=zone_b)
    other_vol = make_user(Role.VOLUNTEER, "bvol")
    make_signup(other_vol, other_shift)
    create_announcement(scene["org"], scene["event"].pk, "Gate B only", "Meet at B", zone=zone_b)
    assert set(Notification.objects.values_list("user__username", flat=True)) == {"bvol"}


def test_announcement_permissions_and_validation(client, scene):
    from announcements.services import AnnouncementError, create_announcement
    url = reverse("announcements:create", args=[scene["event"].pk])
    for who in (scene["vol"], scene["lead"], make_user(Role.ORGANIZER, "other_org")):
        client.force_login(who)
        assert client.get(url).status_code == 403
        assert client.post(url, {"title": "x", "message": "y"}).status_code == 403
    assert not Announcement.objects.exists()
    with pytest.raises(AnnouncementError):
        create_announcement(scene["org"], scene["event"].pk, "  ", "msg")
    draft = published_event(scene["org"])
    change_status(draft, "unpublish", scene["org"])
    with pytest.raises(AnnouncementError):
        create_announcement(scene["org"], draft.pk, "Hi", "there")
    client.force_login(make_user(Role.ADMIN, "boss"))
    assert client.post(url, {"title": "From admin", "message": "ok"}).status_code == 302
    assert Announcement.objects.filter(title="From admin").exists()


def test_each_role_sees_only_relevant_announcements(client, scene):
    from announcements.services import create_announcement, visible_to
    create_announcement(scene["org"], scene["event"].pk, "For all", "m")
    other_event = published_event(make_user(Role.ORGANIZER, "org2"))
    create_announcement(other_event.organizer, other_event.pk, "Elsewhere", "m")
    names = lambda u: sorted(a.title for a in visible_to(u))
    assert names(scene["vol"]) == ["For all"]
    assert names(make_user(Role.VOLUNTEER, "stranger")) == []
    assert names(scene["lead"]) == ["For all"]
    assert names(scene["org"]) == ["For all"] and names(other_event.organizer) == ["Elsewhere"]
    assert names(make_user(Role.ADMIN, "boss")) == ["Elsewhere", "For all"]
    client.force_login(scene["vol"])
    assert "For all" in client.get(reverse("announcements:list")).content.decode()
    assert "Elsewhere" not in client.get(reverse("announcements:list")).content.decode()


# ---------------- notifications ----------------

def test_registration_withdrawal_and_cancellation_create_notifications(scene):
    v2 = make_user(Role.VOLUNTEER, "v2")
    shift = shift_at(scene["event"], 300, 60, capacity=3)
    s = register_for_shift(v2, shift.pk)
    withdraw_signup(s.pk, v2)
    s2 = register_for_shift(v2, shift.pk)
    cancel_signups(shift.pk, [s2.pk], scene["org"], "Too many people")
    kinds = list(Notification.objects.filter(user=v2).order_by("pk").values_list("kind", flat=True))
    assert kinds == [Kind.REGISTRATION, Kind.WITHDRAWAL, Kind.REGISTRATION, Kind.CANCELLED_SIGNUP]
    assert "Too many people" in Notification.objects.filter(kind=Kind.CANCELLED_SIGNUP).get().message


def test_a_refused_registration_creates_no_notification(scene):
    from registrations.services import RegistrationError
    with pytest.raises(RegistrationError):
        register_for_shift(scene["vol"], scene["shift"].pk)      # already registered
    assert Notification.objects.count() == 0


def test_event_cancellation_notifies_registered_volunteers_and_zone_leads(scene):
    change_status(scene["event"], "cancel", scene["org"])
    got = set(Notification.objects.filter(kind=Kind.EVENT_CANCELLED).values_list("user__username", flat=True))
    assert got == {"vol", "lead"}
    assert Signup.objects.get(pk=scene["signup"].pk).status == SignupStatus.CANCELLED   # history kept


def test_users_only_see_and_mark_their_own_notifications(client, scene):
    mine = Notification.objects.create(user=scene["vol"], kind=Kind.REGISTRATION, title="Mine")
    theirs = Notification.objects.create(user=scene["lead"], kind=Kind.REGISTRATION, title="Theirs")
    client.force_login(scene["vol"])
    html = client.get(reverse("notifications:inbox")).content.decode()
    assert "Mine" in html and "Theirs" not in html
    client.post(reverse("notifications:read", args=[theirs.pk]))                 # someone else's: ignored
    theirs.refresh_from_db(); assert theirs.read_at is None
    client.post(reverse("notifications:read", args=[mine.pk]))
    mine.refresh_from_db(); assert mine.read_at is not None


def test_unread_count_shows_in_the_navigation_and_mark_all_read_clears_it(client, scene):
    for i in range(3):
        Notification.objects.create(user=scene["vol"], kind=Kind.ANNOUNCEMENT, title=f"n{i}")
    client.force_login(scene["vol"])
    response = client.get(reverse("notifications:inbox"))
    assert response.context["unread_notifications"] == 3 and 'class="bell-count">3<' in response.content.decode()
    client.post(reverse("notifications:read_all"))
    assert client.get(reverse("notifications:inbox")).context["unread_notifications"] == 0


def test_notification_pages_need_login_and_reading_requires_post(client, scene):
    assert client.get(reverse("notifications:inbox")).status_code == 302
    client.force_login(scene["vol"])
    assert client.get(reverse("notifications:read_all")).status_code == 405
