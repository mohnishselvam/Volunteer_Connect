from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import Role
from accounts.permissions import role_required
from registrations.models import Signup, SignupStatus
from shifts.models import Shift, ShiftStatus

from .models import AttendanceStatus
from .permissions import can_mark_attendance
from .services import AttendanceError, mark_attendance


@role_required(Role.ZONE_LEAD)
def zone_shifts(request):
    """Shifts in the zones assigned to this Zone Lead, with live registration counts."""
    shifts = (
        Shift.objects.filter(zone__assigned_zone_lead=request.user).exclude(status=ShiftStatus.CANCELLED)
        .select_related("event__location", "zone")
        .annotate(registered=Count("signups", filter=Q(signups__status=SignupStatus.CONFIRMED)))
        .order_by("start_datetime")
    )
    now = timezone.now()
    return render(request, "attendance/zone_shifts.html", {
        "upcoming": [s for s in shifts if s.end_datetime > now], "past": [s for s in shifts if s.end_datetime <= now][::-1], "now": now,
    })


@role_required(Role.ZONE_LEAD, Role.ADMIN)
def shift_attendance(request, shift_id):
    shift = get_object_or_404(Shift.objects.select_related("event__location", "zone__assigned_zone_lead"), pk=shift_id)
    if not can_mark_attendance(request.user, shift):
        raise PermissionDenied
    rows = []
    signups = (Signup.objects.filter(shift=shift, status=SignupStatus.CONFIRMED)
               .select_related("volunteer", "attendance__marked_by").order_by("volunteer__first_name", "volunteer__username"))
    for s in signups:
        att = getattr(s, "attendance", None)
        rows.append({"signup": s, "status": att.status if att else AttendanceStatus.PENDING, "attendance": att})
    counts = {k: sum(1 for r in rows if r["status"] == k) for k in AttendanceStatus.values}
    return render(request, "attendance/shift_attendance.html", {
        "shift": shift, "rows": rows, "counts": counts, "started": shift.start_datetime <= timezone.now(),
        "statuses": AttendanceStatus.choices,
    })


@role_required(Role.ZONE_LEAD, Role.ADMIN)
@require_POST
def mark(request, signup_id):
    signup = get_object_or_404(Signup.objects.select_related("shift"), pk=signup_id)
    try:
        mark_attendance(signup_id, request.user, request.POST.get("status", ""))
        messages.success(request, "Attendance saved.")
    except AttendanceError as exc:
        messages.error(request, exc.message)
    return redirect("attendance:shift_attendance", shift_id=signup.shift_id)
