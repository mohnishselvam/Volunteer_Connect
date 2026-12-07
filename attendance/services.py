"""Attendance (FR-06): only on a confirmed registration, only once the shift has started, editable with history."""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from audit.services import record
from realtime import broadcast
from registrations.models import Signup, SignupStatus

from .models import Attendance, AttendanceChange, AttendanceStatus
from .permissions import can_mark_attendance


class AttendanceError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def mark_attendance(signup_id, actor, status, now=None):
    now = now or timezone.now()
    if status not in AttendanceStatus.values:
        raise AttendanceError("bad_status", "Choose Present, Absent or Pending.")
    with transaction.atomic():
        try:
            signup = Signup.objects.select_for_update(of=("self",)).select_related("shift__zone", "shift__event").get(pk=signup_id)
        except Signup.DoesNotExist:
            raise AttendanceError("not_found", "We couldn't find that registration.") from None
        if not can_mark_attendance(actor, signup.shift):
            raise PermissionDenied
        if signup.status != SignupStatus.CONFIRMED:
            raise AttendanceError("not_confirmed", "Attendance can only be marked for confirmed registrations.")
        if signup.shift.start_datetime > now:
            raise AttendanceError("not_started", "Attendance can be marked once the shift has started.")
        current = Attendance.objects.select_for_update().filter(signup=signup).first()
        old = current.status if current else AttendanceStatus.PENDING
        if current is None:
            current = Attendance.objects.create(signup=signup, status=status, marked_by=actor, marked_at=now)
        elif old == status:
            return current  # nothing changed, so no history entry
        else:
            current.status, current.marked_by, current.marked_at = status, actor, now
            current.save(update_fields=["status", "marked_by", "marked_at", "updated_at"])
        AttendanceChange.objects.create(attendance=current, old_status=old, new_status=status, changed_by=actor, changed_at=now)
        record(actor, "attendance.marked", "Attendance", current.pk,
               old={"status": old}, new={"status": status, "signup_id": signup.pk, "volunteer_id": signup.volunteer_id})
        broadcast.publish_staff(signup.shift.event_id, signup.shift.zone_id,
                                {"type": "attendance", "signup_id": signup.pk, "shift_id": signup.shift_id,
                                 "status": status, "volunteer": str(signup.volunteer), "by": actor.username})
    return current
