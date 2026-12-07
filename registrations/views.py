from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.models import Role
from accounts.permissions import role_required
from events.models import Event
from events.permissions import can_manage_event
from shifts.models import Shift
from shifts.selectors import with_seat_counts

from .models import Signup, SignupStatus
from .services import RegistrationError, cancel_signups, register_for_shift, withdraw_signup, withdrawal_deadline

volunteer_only = role_required(Role.VOLUNTEER)
staff_only = role_required(Role.ORGANIZER, Role.ADMIN)


def _safe_next(request, default):
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return nxt
    return default


# ---------- volunteers ----------

@volunteer_only
@require_POST
def register(request, shift_id):
    shift = Shift.objects.filter(pk=shift_id).values("event_id").first()
    fallback = reverse("events:public_detail", args=[shift["event_id"]]) if shift else reverse("events:browse")
    try:
        signup = register_for_shift(request.user, shift_id)
    except RegistrationError as exc:
        messages.error(request, exc.message)
    else:
        messages.success(request, f"You're registered for “{signup.shift.title}”. It's now in your schedule.")
    return redirect(_safe_next(request, fallback))


@volunteer_only
@require_POST
def withdraw(request, signup_id):
    try:
        withdraw_signup(signup_id, request.user)
    except RegistrationError as exc:
        messages.error(request, exc.message)
    else:
        messages.success(request, "You've withdrawn from that shift. Your seat is available to others again.")
    return redirect(_safe_next(request, reverse("registrations:schedule")))


@volunteer_only
def schedule(request):
    """The volunteer's own registrations only. Moving the city filter never touches this list (rule 6.7)."""
    now = timezone.now()
    signups = (
        Signup.objects.filter(volunteer=request.user)
        .select_related("shift__event__location", "shift__zone")
        .order_by("shift__start_datetime", "id")
    )
    upcoming, history = [], []
    for signup in signups:
        shift = signup.shift
        deadline = withdrawal_deadline(shift)
        row = {
            "signup": signup, "shift": shift, "event": shift.event, "deadline": deadline,
            "can_withdraw": signup.status == SignupStatus.CONFIRMED and now <= deadline,
        }
        is_upcoming = signup.status == SignupStatus.CONFIRMED and shift.end_datetime > now
        (upcoming if is_upcoming else history).append(row)
    history.reverse()  # most recent first
    return render(request, "registrations/schedule.html", {"upcoming": upcoming, "history": history})


# ---------- organizers and administrators ----------

@staff_only
def event_registrations(request, event_id):
    event = get_object_or_404(Event.objects.select_related("location"), pk=event_id)
    if not can_manage_event(request.user, event):
        raise PermissionDenied  # volunteers' details are only for the event's organizer and administrators
    shifts = list(
        with_seat_counts(event.shifts.select_related("zone")).prefetch_related(
            Prefetch("signups", queryset=Signup.objects.select_related("volunteer").order_by("registered_at"), to_attr="all_signups")
        )
    )
    for shift in shifts:
        shift.active_signups = [s for s in shift.all_signups if s.status == SignupStatus.CONFIRMED]
        shift.past_signups = [s for s in shift.all_signups if s.status != SignupStatus.CONFIRMED]
    return render(request, "registrations/event_registrations.html", {"event": event, "shifts": shifts})


@staff_only
@require_POST
def cancel(request, signup_id):
    signup = get_object_or_404(Signup.objects.select_related("shift__event"), pk=signup_id)
    event = signup.shift.event
    if not can_manage_event(request.user, event):
        raise PermissionDenied
    try:
        cancel_signups(signup.shift_id, [signup.pk], request.user, request.POST.get("reason", ""))
    except RegistrationError as exc:
        messages.error(request, exc.message)
    else:
        messages.success(request, "Registration cancelled. The volunteer can see your reason.")
    return redirect("registrations:event_registrations", event_id=event.pk)
