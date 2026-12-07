"""Event status rules. Views never change `event.status` directly."""
from django.db import transaction
from django.utils import timezone
from django.urls import reverse

from audit.services import record
from realtime import broadcast
from notifications.models import Kind
from notifications.services import notify
from registrations.models import Signup, SignupStatus
from shifts.models import ShiftStatus

from .models import Event, EventStatus


class TransitionError(Exception):
    """The requested status change is not allowed. The message is safe to show to the user."""


S = EventStatus
# action -> (statuses it may start from, resulting status)
TRANSITIONS = {
    "publish": ((S.DRAFT,), S.PUBLISHED),
    "unpublish": ((S.PUBLISHED,), S.DRAFT),
    "cancel": ((S.DRAFT, S.PUBLISHED), S.CANCELLED),
    "complete": ((S.PUBLISHED,), S.COMPLETED),
}
PAST_TENSE = {"publish": "published", "unpublish": "moved back to draft", "cancel": "cancelled", "complete": "marked completed"}


def change_status(event, action, actor):
    """Apply one status action atomically and write an audit entry. Returns the updated event."""
    if action not in TRANSITIONS:
        raise TransitionError("Unknown action.")
    allowed_from, target = TRANSITIONS[action]
    with transaction.atomic():
        locked = Event.objects.select_for_update().get(pk=event.pk)
        if locked.status not in allowed_from:
            raise TransitionError(
                f"A {locked.get_status_display().lower()} event can't be {PAST_TENSE[action]}."
            )
        now = timezone.now()
        if action == "publish" and locked.end_datetime <= now:
            raise TransitionError("This event has already ended, so it can't be published.")
        if action == "complete" and locked.start_datetime > now:
            raise TransitionError("An event can be marked completed once it has started.")

        old_status = locked.status
        locked.status = target
        locked.save(update_fields=["status", "updated_at"])

        extra = {}
        if action == "cancel":
            # Shifts follow the event. Registrations are kept as history (status Cancelled, reason recorded)
            # so schedules show what happened and cancelled shifts stop blocking volunteers' other shifts.
            # Notifying volunteers comes in Phase 7.
            affected = set(Signup.objects.filter(shift__event=locked, status=SignupStatus.CONFIRMED).values_list("volunteer_id", flat=True))
            affected |= set(locked.zones.exclude(assigned_zone_lead=None).values_list("assigned_zone_lead_id", flat=True))
            notify(affected - {actor.pk}, Kind.EVENT_CANCELLED, f"Event cancelled: {locked.title}",
                   f"{locked.title} on {timezone.localtime(locked.start_datetime):%d %b %Y} has been cancelled. Your registrations are kept as history.",
                   reverse("registrations:schedule"))
            extra["shifts_cancelled"] = locked.shifts.exclude(status=ShiftStatus.CANCELLED).update(status=ShiftStatus.CANCELLED)
            extra["signups_cancelled"] = Signup.objects.filter(
                shift__event=locked, status=SignupStatus.CONFIRMED
            ).update(status=SignupStatus.CANCELLED, cancelled_at=now, cancelled_by=actor, cancel_reason="Event cancelled")
        record(actor, f"event.{action}", "Event", locked.pk, old={"status": old_status}, new={"status": target, **extra})
        broadcast.publish_event_status(locked.pk, target)
        if action == "cancel":   # bulk updates skip model signals, so announce every shift's new state explicitly
            for shift_id in locked.shifts.values_list("pk", flat=True):
                broadcast.publish_shift(shift_id)
    return locked
