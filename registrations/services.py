"""Registration rules (FR-04, rules 6.1 to 6.6). All checks run here, on the server, inside one transaction.

Locking order, always the same so requests cannot deadlock:
  register: volunteer row -> shift row -> insert signup
  withdraw / cancel: shift row -> signup row(s)
  event cancel: event row -> shift rows -> signup rows
The volunteer lock serialises one person's registrations, so two overlapping shifts cannot both succeed.
The shift lock serialises everyone competing for the same seats, so the last seat can only be taken once."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.formats import date_format
from django.urls import reverse

from accounts.models import Role
from audit.services import record
from notifications.models import Kind
from notifications.services import notify
from events.models import Event, EventStatus
from events.permissions import can_manage_event
from shifts.models import Shift, ShiftStatus
from shifts.services import sync_capacity_status

from .models import Signup, SignupStatus

User = get_user_model()
MAX_REASON_LENGTH = 200


class RegistrationError(Exception):
    """A rule refused the action. `message` is safe to show to the user; `code` is stable for tests."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _when(dt):
    return date_format(timezone.localtime(dt), "j M Y, H:i")


def availability(shift, event, registered, now):
    """What a volunteer should be offered for a shift. Display only: register_for_shift re-checks everything."""
    if shift.status == ShiftStatus.CANCELLED or event.status == EventStatus.CANCELLED:
        return "cancelled"
    if event.status != EventStatus.PUBLISHED:
        return "unavailable"
    if shift.end_datetime <= now:
        return "ended"
    if shift.start_datetime <= now:
        return "started"
    if shift.status in (ShiftStatus.CLOSED, ShiftStatus.OVER_CAPACITY):
        return "closed"
    if registered >= shift.capacity:
        return "full"
    return "available"


def withdrawal_deadline(shift):
    """The latest moment a volunteer may withdraw: the start minus the cutoff (shift value, else the event's)."""
    return shift.start_datetime - timedelta(hours=shift.cutoff_hours)


def register_for_shift(volunteer, shift_id, now=None):
    """Register a volunteer for a shift, or raise RegistrationError explaining which rule failed."""
    now = now or timezone.now()
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=volunteer.pk)
        if not user.is_active or user.role != Role.VOLUNTEER:
            raise RegistrationError("not_allowed", "Only volunteers can register for shifts.")
        try:
            shift = Shift.objects.select_for_update(of=("self",)).get(pk=shift_id)
        except Shift.DoesNotExist:
            raise RegistrationError("not_found", "This shift doesn't exist.") from None
        event = Event.objects.get(pk=shift.event_id)  # read after the shift lock so the status is current

        if event.status != EventStatus.PUBLISHED or shift.status == ShiftStatus.CANCELLED:
            if event.status == EventStatus.CANCELLED or shift.status == ShiftStatus.CANCELLED:
                raise RegistrationError("cancelled", "This event or shift has been cancelled.")
            raise RegistrationError("event_unavailable", "This event isn't open for registration.")
        if event.end_datetime <= now or shift.end_datetime <= now:
            raise RegistrationError("ended", "This shift has already finished.")
        if Signup.objects.filter(volunteer=user, shift=shift, status=SignupStatus.CONFIRMED).exists():
            raise RegistrationError("already_registered", "You're already registered for this shift.")
        if shift.status == ShiftStatus.OVER_CAPACITY:
            raise RegistrationError(
                "over_capacity",
                "This shift has more volunteers than seats, so it isn't taking new sign-ups until the organizer resolves it.",
            )
        if shift.status == ShiftStatus.CLOSED:
            raise RegistrationError("closed", "Registration for this shift is closed.")
        if shift.start_datetime <= now:
            raise RegistrationError("started", "This shift has already started.")
        taken = Signup.objects.filter(shift=shift, status=SignupStatus.CONFIRMED).count()
        if taken >= shift.capacity:
            raise RegistrationError("full", "This shift is full.")

        # Half-open intervals [start, end): adjacent shifts are fine, one minute of overlap is not.
        clash = (
            Signup.objects.filter(volunteer=user, status=SignupStatus.CONFIRMED)
            .exclude(shift__status=ShiftStatus.CANCELLED)
            .filter(shift__start_datetime__lt=shift.end_datetime, shift__end_datetime__gt=shift.start_datetime)
            .select_related("shift__event")
            .first()
        )
        if clash:
            other = clash.shift
            raise RegistrationError(
                "overlap",
                f"This shift overlaps “{other.title}” ({other.event.title}), {_when(other.start_datetime)} "
                f"to {date_format(timezone.localtime(other.end_datetime), 'H:i')}, which you're already registered for.",
            )

        try:
            with transaction.atomic():
                signup = Signup.objects.create(volunteer=user, shift=shift, status=SignupStatus.CONFIRMED)
        except IntegrityError:  # backstop: the partial unique index caught a duplicate we somehow missed
            raise RegistrationError("already_registered", "You're already registered for this shift.") from None
        record(user, "signup.registered", "Signup", signup.pk,
               new={"volunteer_id": user.pk, "shift_id": shift.pk, "status": signup.status, "registered": taken + 1})
        notify([user], Kind.REGISTRATION, f"You're registered: {shift.title}",
               f"{shift.event.title}, {_when(shift.start_datetime)} to {date_format(timezone.localtime(shift.end_datetime), 'H:i')}.",
               reverse("registrations:schedule"))
    return signup


def withdraw_signup(signup_id, volunteer, now=None):
    """A volunteer withdraws their own registration. Allowed until the withdrawal deadline."""
    now = now or timezone.now()
    with transaction.atomic():
        try:
            shift_id = Signup.objects.values_list("shift_id", flat=True).get(pk=signup_id, volunteer=volunteer)
        except Signup.DoesNotExist:
            raise RegistrationError("not_found", "We couldn't find that registration.") from None
        shift = Shift.objects.select_for_update(of=("self",)).select_related("event").get(pk=shift_id)
        signup = Signup.objects.select_for_update().get(pk=signup_id)
        if signup.status != SignupStatus.CONFIRMED:
            raise RegistrationError("not_active", f"This registration is already {signup.get_status_display().lower()}.")
        deadline = withdrawal_deadline(shift)
        if now > deadline:
            raise RegistrationError(
                "deadline_passed",
                f"The withdrawal deadline for this shift was {_when(deadline)}. Contact the organizer if you can't attend.",
            )
        signup.status = SignupStatus.WITHDRAWN
        signup.withdrawn_at = now
        signup.save(update_fields=["status", "withdrawn_at"])
        taken = sync_capacity_status(shift, volunteer)
        record(volunteer, "signup.withdrawn", "Signup", signup.pk,
               old={"status": SignupStatus.CONFIRMED}, new={"status": signup.status, "registered": taken})
        notify([volunteer], Kind.WITHDRAWAL, f"You withdrew from {shift.title}", f"{shift.event.title}, {_when(shift.start_datetime)}.",
               reverse("registrations:schedule"))
    return signup


def cancel_signups(shift_id, signup_ids, actor, reason, now=None):
    """An organizer (of that event) or administrator removes volunteers from a shift, with a reason the
    volunteers can see. Allowed at any time. Returns the number of signups cancelled."""
    now = now or timezone.now()
    reason = " ".join((reason or "").split())
    if not reason:
        raise RegistrationError("reason_required", "Enter a reason. The volunteer will be able to see it.")
    if len(reason) > MAX_REASON_LENGTH:
        raise RegistrationError("reason_too_long", f"Keep the reason under {MAX_REASON_LENGTH} characters.")
    with transaction.atomic():
        try:
            shift = Shift.objects.select_for_update(of=("self",)).select_related("event").get(pk=shift_id)
        except Shift.DoesNotExist:
            raise RegistrationError("not_found", "This shift doesn't exist.") from None
        if not can_manage_event(actor, shift.event):
            raise PermissionDenied
        signups = list(
            Signup.objects.select_for_update()
            .filter(shift=shift, pk__in=list(signup_ids), status=SignupStatus.CONFIRMED)
            .order_by("pk")
        )
        if not signups:
            raise RegistrationError("nothing_selected", "Select at least one registered volunteer.")
        for signup in signups:
            signup.status = SignupStatus.CANCELLED
            signup.cancelled_at = now
            signup.cancelled_by = actor
            signup.cancel_reason = reason
            signup.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancel_reason"])
            record(actor, "signup.cancelled", "Signup", signup.pk,
                   old={"status": SignupStatus.CONFIRMED}, new={"status": signup.status, "reason": reason})
        notify([sg.volunteer_id for sg in signups], Kind.CANCELLED_SIGNUP, f"Your registration was cancelled: {shift.title}",
               f"{shift.event.title}, {_when(shift.start_datetime)}. Reason: {reason}", reverse("registrations:schedule"))
        sync_capacity_status(shift, actor)
    return len(signups)
