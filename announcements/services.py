"""Announcements (FR-07). Organizers of the event (and admins) publish; registered volunteers are notified."""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.urls import reverse

from accounts.models import Role
from audit.services import record
from events.models import Event, EventStatus
from events.permissions import can_manage_event
from notifications.models import Kind
from realtime import broadcast
from notifications.services import notify
from registrations.models import Signup, SignupStatus

from .models import Announcement


class AnnouncementError(Exception):
    pass


def recipients(event, zone=None):
    """Volunteers with a confirmed registration in the event (or only in the zone), plus the relevant zone leads."""
    signups = Signup.objects.filter(shift__event=event, status=SignupStatus.CONFIRMED)
    if zone is not None:
        signups = signups.filter(shift__zone=zone)
    ids = set(signups.values_list("volunteer_id", flat=True))
    leads = event.zones.filter(pk=zone.pk) if zone is not None else event.zones.all()
    ids |= set(leads.exclude(assigned_zone_lead=None).values_list("assigned_zone_lead_id", flat=True))
    return ids


def create_announcement(actor, event_id, title, message, zone=None):
    title, message = " ".join((title or "").split()), (message or "").strip()
    if not title or not message:
        raise AnnouncementError("Enter a title and a message.")
    if len(title) > 150 or len(message) > 2000:
        raise AnnouncementError("Keep the title under 150 and the message under 2000 characters.")
    with transaction.atomic():
        event = Event.objects.select_for_update().get(pk=event_id)
        if not can_manage_event(actor, event):
            raise PermissionDenied
        if event.status in (EventStatus.DRAFT, EventStatus.CANCELLED):
            raise AnnouncementError("Announcements can be sent for published or completed events.")
        if zone is not None and zone.event_id != event.pk:
            raise AnnouncementError("That zone belongs to a different event.")
        ann = Announcement.objects.create(event=event, zone=zone, author=actor, title=title, message=message)
        people = recipients(event, zone) - {actor.pk}
        notify(people, Kind.ANNOUNCEMENT, f"{event.title}: {title}", message[:300], reverse("announcements:list"))
        record(actor, "announcement.created", "Announcement", ann.pk,
               new={"event_id": event.pk, "zone_id": zone.pk if zone else None, "title": title, "notified": len(people)})
        broadcast.publish_staff(event.pk, zone.pk if zone else None,
                                {"type": "announcement", "announcement_id": ann.pk, "title": title, "by": actor.username})
    return ann


def visible_to(user):
    """Announcements a user may read, filtered in the database."""
    from django.db.models import Q
    qs = Announcement.objects.select_related("event", "zone", "author")
    if user.role == Role.ADMIN:
        return qs
    if user.role == Role.ORGANIZER:
        return qs.filter(event__organizer=user)
    if user.role == Role.ZONE_LEAD:
        return qs.filter(Q(zone__assigned_zone_lead=user) | Q(zone__isnull=True, event__zones__assigned_zone_lead=user)).distinct()
    mine = Signup.objects.filter(volunteer=user).exclude(status=SignupStatus.WITHDRAWN)
    return qs.filter(
        Q(event__in=mine.values("shift__event")) & (Q(zone__isnull=True) | Q(zone__in=mine.values("shift__zone")))
    ).distinct()
