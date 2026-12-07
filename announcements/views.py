from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from accounts.models import Role
from accounts.permissions import role_required
from events.models import Event
from events.permissions import can_manage_event

from .services import AnnouncementError, create_announcement, visible_to


@role_required(Role.VOLUNTEER, Role.ORGANIZER, Role.ZONE_LEAD, Role.ADMIN)
def announcement_list(request):
    return render(request, "announcements/list.html", {"announcements": visible_to(request.user)[:50]})


@role_required(Role.ORGANIZER, Role.ADMIN)
@require_http_methods(["GET", "POST"])
def announcement_create(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    if not can_manage_event(request.user, event):
        raise PermissionDenied
    zones = list(event.zones.all())
    data = {"title": "", "message": "", "zone": ""}
    if request.method == "POST":
        data = {k: request.POST.get(k, "") for k in data}
        zone = next((z for z in zones if str(z.pk) == data["zone"]), None)
        try:
            if data["zone"] and zone is None:
                raise AnnouncementError("Choose a zone from this event.")
            create_announcement(request.user, event.pk, data["title"], data["message"], zone)
            messages.success(request, "Announcement published. Registered volunteers were notified.")
            return redirect("announcements:list")
        except AnnouncementError as exc:
            messages.error(request, str(exc))
    return render(request, "announcements/form.html", {"event": event, "zones": zones, "data": data})
