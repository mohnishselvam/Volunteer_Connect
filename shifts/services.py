from django.db import transaction

from audit.services import record
from registrations.models import Signup, SignupStatus

from .models import Shift, ShiftStatus


class ShiftActionError(Exception):
    """Safe-to-show message explaining why an action on a shift was refused."""


def set_registration_open(shift, open_for_registration, actor):
    """Close or reopen registration on a shift. Cancelled shifts and shifts of frozen events are left alone."""
    with transaction.atomic():
        locked = Shift.objects.select_for_update(of=("self",)).select_related("event").get(pk=shift.pk)
        if not locked.event.is_editable:
            raise ShiftActionError(f"The event is {locked.event.get_status_display().lower()}, so its shifts can't be changed.")
        if locked.status == ShiftStatus.CANCELLED:
            raise ShiftActionError("This shift is cancelled.")
        if locked.status == ShiftStatus.OVER_CAPACITY:
            raise ShiftActionError("This shift has more volunteers than seats. Resolve that first.")
        target = ShiftStatus.OPEN if open_for_registration else ShiftStatus.CLOSED
        if locked.status == target:
            return locked
        old = locked.status
        locked.status = target
        locked.save(update_fields=["status", "updated_at"])
        record(actor, "shift.status_changed", "Shift", locked.pk, old={"status": old}, new={"status": target})
    return locked


def active_count(shift_id):
    """Confirmed signups on a shift. Call with the shift row locked if the answer will be acted on."""
    return Signup.objects.filter(shift_id=shift_id, status=SignupStatus.CONFIRMED).count()


def sync_capacity_status(shift, actor):
    """Keep `status` in line with the seat count (rules 6.2 and 6.5). The shift row must be locked.

    More confirmed volunteers than seats  -> OVER_CAPACITY (nobody is removed; new sign-ups are blocked).
    Back within capacity                  -> OPEN again.
    Returns the number of confirmed signups."""
    taken = active_count(shift.pk)
    details = {"capacity": shift.capacity, "registered": taken}
    if shift.status in (ShiftStatus.OPEN, ShiftStatus.CLOSED) and taken > shift.capacity:
        old = shift.status
        shift.status = ShiftStatus.OVER_CAPACITY
        shift.save(update_fields=["status", "updated_at"])
        record(actor, "shift.over_capacity", "Shift", shift.pk, old={"status": old}, new={"status": shift.status, **details})
    elif shift.status == ShiftStatus.OVER_CAPACITY and taken <= shift.capacity:
        shift.status = ShiftStatus.OPEN
        shift.save(update_fields=["status", "updated_at"])
        record(actor, "shift.over_capacity_resolved", "Shift", shift.pk,
               old={"status": ShiftStatus.OVER_CAPACITY}, new={"status": shift.status, **details})
    return taken
