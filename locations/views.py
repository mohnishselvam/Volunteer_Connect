from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.models import Role
from accounts.permissions import role_required
from audit.services import record, snapshot

from .forms import LocationForm


@role_required(Role.ORGANIZER, Role.ADMIN)
def location_create(request):
    nxt = request.GET.get("next") or request.POST.get("next") or ""
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        nxt = ""
    form = LocationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            location = form.save()
            record(request.user, "location.created", "Location", location.pk,
                   new=snapshot(location, ("city", "state", "country", "venue", "address")))
        messages.success(request, f"Added {location}.")
        return redirect(nxt or "events:manage_list")
    return render(request, "locations/form.html", {"form": form, "next": nxt})
