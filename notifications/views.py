from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .models import Notification
from .services import mark_read


@login_required
def inbox(request):
    current = Paginator(Notification.objects.filter(user=request.user), 20).get_page(request.GET.get("page"))
    return render(request, "notifications/inbox.html", {"notes": current})


@login_required
@require_POST
def read(request, pk=None):
    """Mark one notification (or all, when no id is given) as read. Only the owner's rows are touched."""
    mark_read(request.user, pk)
    return redirect("notifications:inbox")
