from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import Role
from accounts.permissions import role_required
from audit.services import changes, record, snapshot
from registrations.models import Signup, SignupStatus
from registrations.services import availability, withdrawal_deadline
from shifts.models import Shift, ShiftStatus
from shifts.selectors import with_seat_counts

from .forms import EventForm
from .models import Event, EventStatus
from .permissions import can_manage_event
from .selectors import discoverable_cities, discoverable_events
from .services import PAST_TENSE, TransitionError, change_status

staff_only = role_required(Role.ORGANIZER, Role.ADMIN)
EVENT_FIELDS = ("title", "description", "location_id", "start_datetime", "end_datetime", "withdrawal_cutoff_hours")


@staff_only
def manage_list(request):
    """Every organizer sees all events (D3); edit controls only appear on events they can manage."""
    events = Event.objects.select_related("location", "organizer").annotate(shift_count=Count("shifts", distinct=True))
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    mine = request.GET.get("mine") == "1"
    if q:
        events = events.filter(Q(title__icontains=q) | Q(location__city__icontains=q) | Q(location__venue__icontains=q))
    if status in EventStatus.values:
        events = events.filter(status=status)
    if mine:
        events = events.filter(organizer=request.user)
    rows = [(e, can_manage_event(request.user, e)) for e in events]
    return render(request, "events/manage_list.html", {
        "rows": rows, "q": q, "status": status, "mine": mine, "statuses": EventStatus.choices,
    })


@staff_only
def event_create(request):
    form = EventForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            event = form.save(commit=False)
            event.organizer = request.user  # never taken from the request
            event.status = EventStatus.DRAFT
            event.save()
            record(request.user, "event.created", "Event", event.pk, new=snapshot(event, EVENT_FIELDS))
        messages.success(request, "Event saved as a draft. Add zones and shifts, then publish it.")
        return redirect("events:detail", pk=event.pk)
    return render(request, "events/event_form.html", {"form": form, "title": "Create an event", "event": None})


@staff_only
def event_detail(request, pk):
    event = get_object_or_404(Event.objects.select_related("location", "organizer"), pk=pk)
    zones = event.zones.select_related("assigned_zone_lead")
    shifts = list(with_seat_counts(event.shifts.select_related("zone")))
    return render(request, "events/event_detail.html", {
        "event": event, "zones": zones, "shifts": shifts,
        "over_capacity": [sh for sh in shifts if sh.status == ShiftStatus.OVER_CAPACITY],
        "can_manage": can_manage_event(request.user, event),
    })


@staff_only
def event_edit(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if not can_manage_event(request.user, event):
        raise PermissionDenied
    if not event.is_editable:
        messages.error(request, f"A {event.get_status_display().lower()} event can't be edited.")
        return redirect("events:detail", pk=event.pk)
    old = snapshot(event, EVENT_FIELDS)
    form = EventForm(request.POST or None, instance=event)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            event = form.save()
            old_changed, new_changed = changes(old, snapshot(event, EVENT_FIELDS))
            if new_changed:
                record(request.user, "event.updated", "Event", event.pk, old=old_changed, new=new_changed)
        messages.success(request, "Event updated.")
        return redirect("events:detail", pk=event.pk)
    return render(request, "events/event_form.html", {"form": form, "title": f"Edit {event.title}", "event": event})


@staff_only
@require_POST
def event_status(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if not can_manage_event(request.user, event):
        raise PermissionDenied
    action = request.POST.get("action", "")
    try:
        change_status(event, action, request.user)
    except TransitionError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Event {PAST_TENSE[action]}.")
    return redirect("events:detail", pk=event.pk)


# ---------- volunteer-facing pages (the city selector and All Events toggle are added in Phase 6) ----------

@login_required
def browse(request):
    # Discovery preference lives in the session only. A submitted filter form (apply=1) replaces it; it never touches registrations.
    if request.GET.get("apply"):
        request.session["discovery_all"] = request.GET.get("all") == "1"
        city = (request.GET.get("city") or "").strip()[:100]
        request.session["discovery_city"] = city
    show_all = bool(request.session.get("discovery_all"))
    city = "" if show_all else request.session.get("discovery_city", "")
    cities = discoverable_cities()
    if city and city.lower() not in [c.lower() for c in cities]:
        cities.append(city)
        cities.sort(key=str.lower)
    events = list(discoverable_events(city)) if (show_all or city) else []
    open_shifts = with_seat_counts(
        Shift.objects.filter(event__in=events, status=ShiftStatus.OPEN, end_datetime__gt=timezone.now())
    )
    summary = {}
    for shift in open_shifts:
        entry = summary.setdefault(shift.event_id, {"shifts": 0, "seats": 0})
        entry["shifts"] += 1
        entry["seats"] += shift.seats_left
    cards = [{"event": e, **summary.get(e.pk, {"shifts": 0, "seats": 0})} for e in events]
    return render(request, "events/browse.html", {
        "cards": cards, "cities": cities, "selected_city": city, "show_all": show_all,
        "needs_choice": not show_all and not city,
    })


@login_required
def public_detail(request, pk):
    event = get_object_or_404(Event.objects.select_related("location", "organizer"), pk=pk)
    mine = {}
    has_history = False
    if request.user.is_volunteer:
        own = Signup.objects.filter(volunteer=request.user, shift__event=event)
        has_history = own.exists()
        mine = {s.shift_id: s for s in own.filter(status=SignupStatus.CONFIRMED)}
    # Drafts stay private. A volunteer can still open a cancelled or finished event they registered for.
    if event.status != EventStatus.PUBLISHED and not has_history:
        raise Http404
    now = timezone.now()
    rows = []
    for shift in with_seat_counts(event.shifts.select_related("zone")):
        shift.event = event  # avoids one extra query per shift
        signup = mine.get(shift.pk)
        deadline = withdrawal_deadline(shift)
        rows.append({
            "shift": shift, "signup": signup, "deadline": deadline,
            "state": "registered" if signup else availability(shift, event, shift.registered, now),
            "can_withdraw": bool(signup) and now <= deadline,
        })
    return render(request, "events/public_detail.html", {"event": event, "rows": rows})
