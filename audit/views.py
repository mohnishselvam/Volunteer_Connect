from datetime import datetime, time

from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone

from accounts.models import Role
from accounts.permissions import role_required

from .models import AuditLog


def _day(value, end=False):
    try:
        d = datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return timezone.make_aware(datetime.combine(d, time.max if end else time.min))


@role_required(Role.ADMIN)
def audit_list(request):
    """Administrators only. Filtering is done in the database; records are read-only."""
    logs = AuditLog.objects.select_related("actor")
    q = request.GET.get("q", "").strip()[:100]
    action = request.GET.get("action", "").strip()[:80]
    object_type = request.GET.get("type", "").strip()[:60]
    outcome = request.GET.get("outcome", "").strip()[:20]
    start, end = _day(request.GET.get("from")), _day(request.GET.get("to"), end=True)
    if q:
        logs = logs.filter(Q(actor_label__icontains=q) | Q(object_id=q) | Q(action__icontains=q))
    if action:
        logs = logs.filter(action__startswith=action)
    if object_type:
        logs = logs.filter(object_type=object_type)
    if outcome:
        logs = logs.filter(outcome=outcome)
    if start:
        logs = logs.filter(timestamp__gte=start)
    if end:
        logs = logs.filter(timestamp__lte=end)
    rows = Paginator(logs, 40).get_page(request.GET.get("page"))
    context = {
        "rows": rows, "q": q, "action": action, "object_type": object_type, "outcome": outcome,
        "date_from": request.GET.get("from", ""), "date_to": request.GET.get("to", ""),
        "types": AuditLog.objects.order_by().values_list("object_type", flat=True).distinct().order_by("object_type"),
        "query": request.GET.urlencode() and "&".join(p for p in request.GET.urlencode().split("&") if not p.startswith("page=")),
    }
    return render(request, "audit/list.html", context)
