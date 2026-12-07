from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import Role
from accounts.permissions import role_required
from audit.services import changes, record, snapshot
from events.models import Event
from events.permissions import can_manage_event

from registrations.models import Signup, SignupStatus
from registrations.services import RegistrationError, cancel_signups

from .forms import ShiftForm, ZoneForm
from .models import Shift, ShiftStatus, Zone
from .selectors import with_seat_counts
from .services import ShiftActionError, active_count, set_registration_open, sync_capacity_status

staff_only = role_required(Role.ORGANIZER, Role.ADMIN)
ZONE_FIELDS = ("name", "description", "assigned_zone_lead_id")
SHIFT_FIELDS = ("title", "description", "zone_id", "start_datetime", "end_datetime", "capacity", "withdrawal_cutoff_hours")


def _authorize(request, event):
    """Object-level check: only the event's organizer (or an admin) may change its zones and shifts."""
    if not can_manage_event(request.user, event):
        raise PermissionDenied


def _frozen_redirect(request, event):
    if event.is_editable:
        return None
    messages.error(request, f"The event is {event.get_status_display().lower()}, so zones and shifts can't be changed.")
    return redirect("events:detail", pk=event.pk)


# ---------- zones ----------

@staff_only
def zone_create(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    _authorize(request, event)
    if (frozen := _frozen_redirect(request, event)):
        return frozen
    form = ZoneForm(request.POST or None, event=event)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            zone = form.save()
            record(request.user, "zone.created", "Zone", zone.pk, new=snapshot(zone, ZONE_FIELDS))
        messages.success(request, f"Zone “{zone.name}” added.")
        return redirect("events:detail", pk=event.pk)
    return render(request, "shifts/form.html", {"form": form, "title": "Add a zone", "event": event, "kind": "zone"})


@staff_only
def zone_edit(request, pk):
    zone = get_object_or_404(Zone.objects.select_related("event"), pk=pk)
    event = zone.event
    _authorize(request, event)
    if (frozen := _frozen_redirect(request, event)):
        return frozen
    old = snapshot(zone, ZONE_FIELDS)
    form = ZoneForm(request.POST or None, instance=zone, event=event)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            zone = form.save()
            old_changed, new_changed = changes(old, snapshot(zone, ZONE_FIELDS))
            if new_changed:
                record(request.user, "zone.updated", "Zone", zone.pk, old=old_changed, new=new_changed)
        messages.success(request, "Zone updated.")
        return redirect("events:detail", pk=event.pk)
    return render(request, "shifts/form.html", {"form": form, "title": f"Edit zone {zone.name}", "event": event, "kind": "zone"})


# ---------- shifts ----------

@staff_only
def shift_create(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    _authorize(request, event)
    if (frozen := _frozen_redirect(request, event)):
        return frozen
    form = ShiftForm(request.POST or None, event=event)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            shift = form.save()
            record(request.user, "shift.created", "Shift", shift.pk, new=snapshot(shift, SHIFT_FIELDS))
        messages.success(request, f"Shift “{shift.title}” added.")
        return redirect("events:detail", pk=event.pk)
    return render(request, "shifts/form.html", {"form": form, "title": "Add a shift", "event": event, "kind": "shift"})


@staff_only
def shift_edit(request, pk):
    shift = get_object_or_404(Shift.objects.select_related("event"), pk=pk)
    event = shift.event
    _authorize(request, event)
    if (frozen := _frozen_redirect(request, event)):
        return frozen
    if shift.status == ShiftStatus.CANCELLED:
        messages.error(request, "This shift is cancelled, so it can't be edited.")
        return redirect("events:detail", pk=event.pk)
    if request.method == "POST":
        with transaction.atomic():
            # Lock first: nobody can register or withdraw while capacity or times are being changed.
            locked = Shift.objects.select_for_update(of=("self",)).select_related("event").get(pk=pk)
            old = snapshot(locked, SHIFT_FIELDS)
            form = ShiftForm(request.POST, instance=locked, event=locked.event)
            if form.is_valid():
                old_changed, new_changed = changes(old, snapshot(locked, SHIFT_FIELDS))
                registered = active_count(locked.pk)
                if registered and {"start_datetime", "end_datetime"} & new_changed.keys():
                    # Moving a shift could double-book volunteers who already have other shifts at the new time.
                    form.add_error(None, f"{registered} volunteer{'s are' if registered != 1 else ' is'} registered, so the "
                                         "shift's times can't be changed. Cancel those registrations first, or add a new shift.")
                else:
                    was_over = locked.status == ShiftStatus.OVER_CAPACITY
                    form.save()
                    if new_changed:
                        record(request.user, "shift.updated", "Shift", locked.pk, old=old_changed, new=new_changed)
                    taken = sync_capacity_status(locked, request.user)  # rule 6.5: keep volunteers, flag over-capacity
                    if locked.status == ShiftStatus.OVER_CAPACITY:
                        messages.warning(
                            request,
                            f"Capacity is now {locked.capacity}, but {taken} volunteers are registered. Nobody was removed, "
                            "and new sign-ups are blocked until you resolve this.",
                        )
                        return redirect("shifts:shift_resolve", pk=locked.pk)
                    messages.success(request, "Shift updated." + (" It is back within capacity and open for sign-ups." if was_over else ""))
                    return redirect("events:detail", pk=event.pk)
    else:
        form = ShiftForm(instance=shift, event=event)
    return render(request, "shifts/form.html", {"form": form, "title": f"Edit shift {shift.title}", "event": event, "kind": "shift"})


@staff_only
@require_POST
def shift_status(request, pk):
    shift = get_object_or_404(Shift.objects.select_related("event"), pk=pk)
    _authorize(request, shift.event)
    action = request.POST.get("action")
    if action not in ("open", "close"):
        messages.error(request, "Unknown action.")
    else:
        try:
            set_registration_open(shift, action == "open", request.user)
        except ShiftActionError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Registration reopened." if action == "open" else "Registration closed.")
    return redirect("events:detail", pk=shift.event_id)


@staff_only
def shift_resolve(request, pk):
    """Rule 6.5: a shift has more volunteers than seats. Only the event's organizer or an administrator can fix it,
    by raising the capacity or by cancelling chosen registrations with a reason."""
    shift = get_object_or_404(with_seat_counts(Shift.objects.select_related("event")), pk=pk)
    event = shift.event
    _authorize(request, event)
    if request.method == "POST":
        try:
            ids = [int(i) for i in request.POST.getlist("signup")]
        except ValueError:
            ids = []
        try:
            count = cancel_signups(shift.pk, ids, request.user, request.POST.get("reason", ""))
        except RegistrationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, f"Cancelled {count} registration{'s' if count != 1 else ''}. The volunteers can see your reason.")
        return redirect("shifts:shift_resolve", pk=shift.pk)
    signups = (
        Signup.objects.filter(shift=shift, status=SignupStatus.CONFIRMED).select_related("volunteer").order_by("-registered_at")
    )
    return render(request, "shifts/resolve.html", {"shift": shift, "event": event, "signups": signups})
