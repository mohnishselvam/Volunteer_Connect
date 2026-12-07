from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from audit.services import record

from . import throttle
from .forms import AdminUserCreateForm, AdminUserForm, LoginForm, RegistrationForm
from .models import Role
from .permissions import role_required

User = get_user_model()

# Illustrative sample for the landing page board only. Real dashboards use database queries.
SAMPLE_SHIFTS = [
    {"title": "Tree planting", "place": "Central Park, Salem", "time": "7:00–9:00", "capacity": 12, "filled": 8, "animate": 3},
    {"title": "Beach cleanup", "place": "Marina Beach, Chennai", "time": "9:00–11:00", "capacity": 12, "filled": 10, "animate": 2},
    {"title": "Food distribution", "place": "Community Centre, Coimbatore", "time": "11:00–13:00", "capacity": 12, "filled": 5, "animate": 4},
]


def _build_seats(capacity, filled, animate):
    """Seats already taken, then the ones that fill in one after another, then empty seats."""
    first_animated = filled - animate
    seats = []
    for n in range(capacity):
        if n < first_animated:
            seats.append({"state": "filled", "order": 0})
        elif n < filled:
            seats.append({"state": "fills", "order": n - first_animated})
        else:
            seats.append({"state": "", "order": 0})
    return seats


def landing(request):
    sample = [
        {**row, "seats": _build_seats(row["capacity"], row["filled"], row["animate"])}
        for row in SAMPLE_SHIFTS
    ]
    return render(request, "landing.html", {"sample_shifts": sample})


# ---------- authentication ----------

def register(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            record(user, "user.registered", "User", user.pk, new={"username": user.username, "role": user.role})
        login(request, user)
        messages.success(request, f"Welcome, {user.first_name}. Your account is ready.")
        return redirect("accounts:dashboard")
    return render(request, "accounts/register.html", {"form": form})


@login_required
def dashboard(request):
    """Send each person to the dashboard for their role."""
    return redirect(request.user.home_url_name)


# ---------- role dashboards ----------

@role_required(Role.VOLUNTEER)
def volunteer_dashboard(request):
    from django.utils import timezone

    from registrations.models import Signup, SignupStatus
    from shifts.models import ShiftStatus

    now = timezone.now()
    mine = Signup.objects.filter(volunteer=request.user, status=SignupStatus.CONFIRMED).exclude(shift__status=ShiftStatus.CANCELLED)
    upcoming = mine.filter(shift__end_datetime__gt=now)
    context = {
        "upcoming_count": upcoming.count(),
        "past_count": mine.filter(shift__end_datetime__lte=now).count(),
        "next_shifts": upcoming.select_related("shift__event__location").order_by("shift__start_datetime")[:3],
    }
    return render(request, "accounts/dashboard_volunteer.html", context)


@role_required(Role.ORGANIZER)
def organizer_dashboard(request):
    from django.db.models import Sum
    from django.utils import timezone

    from events.models import Event, EventStatus
    from shifts.models import Shift, ShiftStatus

    mine = Event.objects.filter(organizer=request.user)
    now = timezone.now()
    open_shifts = Shift.objects.filter(event__in=mine, status=ShiftStatus.OPEN, event__status=EventStatus.PUBLISHED)
    context = {
        "my_events": mine.count(),
        "drafts": mine.filter(status=EventStatus.DRAFT).count(),
        "published": mine.filter(status=EventStatus.PUBLISHED).count(),
        "upcoming": mine.filter(status=EventStatus.PUBLISHED, end_datetime__gt=now).count(),
        "open_shifts": open_shifts.count(),
        "seats": open_shifts.aggregate(total=Sum("capacity"))["total"] or 0,
        "next_events": mine.exclude(status__in=[EventStatus.CANCELLED, EventStatus.COMPLETED]).filter(end_datetime__gt=now)
        .select_related("location").order_by("start_datetime")[:5],
        "all_events": Event.objects.count(),
    }
    return render(request, "accounts/dashboard_organizer.html", context)


@role_required(Role.ZONE_LEAD)
def zone_dashboard(request):
    from django.utils import timezone

    from registrations.models import Signup, SignupStatus
    from shifts.models import Shift, ShiftStatus, Zone

    now = timezone.now()
    shifts = Shift.objects.filter(zone__assigned_zone_lead=request.user).exclude(status=ShiftStatus.CANCELLED)
    upcoming = shifts.filter(end_datetime__gt=now)
    context = {
        "zone_count": Zone.objects.filter(assigned_zone_lead=request.user).count(),
        "upcoming_count": upcoming.count(),
        "volunteer_count": Signup.objects.filter(shift__in=upcoming, status=SignupStatus.CONFIRMED).count(),
        "next_shifts": upcoming.select_related("zone", "event").order_by("start_datetime")[:4],
    }
    return render(request, "accounts/dashboard_zone.html", context)


@role_required(Role.ADMIN)
def admin_dashboard(request):
    by_role = dict(User.objects.order_by().values_list("role").annotate(n=Count("id")))
    context = {
        "total_users": User.objects.count(),
        "active_users": User.objects.filter(is_active=True).count(),
        "inactive_users": User.objects.filter(is_active=False).count(),
        "role_counts": [(label, by_role.get(value, 0)) for value, label in Role.choices],
        "recent_users": User.objects.order_by("-date_joined")[:5],
    }
    from events.models import Event, EventStatus
    from shifts.models import Shift, ShiftStatus

    context.update({
        "total_events": Event.objects.count(),
        "published_events": Event.objects.filter(status=EventStatus.PUBLISHED).count(),
        "open_shifts": Shift.objects.filter(status=ShiftStatus.OPEN, event__status=EventStatus.PUBLISHED).count(),
    })
    return render(request, "accounts/dashboard_admin.html", context)


# ---------- administrator: users and roles ----------

@role_required(Role.ADMIN)
def admin_users(request):
    users = User.objects.all()
    q = request.GET.get("q", "").strip()
    role = request.GET.get("role", "")
    if q:
        users = users.filter(
            Q(username__icontains=q) | Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
        )
    if role in Role.values:
        users = users.filter(role=role)
    page = Paginator(users, 15).get_page(request.GET.get("page"))
    return render(request, "accounts/admin_users.html", {"page": page, "q": q, "role": role, "roles": Role.choices})


@role_required(Role.ADMIN)
def admin_user_create(request):
    form = AdminUserCreateForm(request.POST or None, acting_user=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            record(request.user, "user.created", "User", user.pk, new={"username": user.username, "role": user.role, "is_active": user.is_active})
        messages.success(request, f"Created {user.username} as {user.get_role_display()}.")
        return redirect("accounts:admin_users")
    return render(request, "accounts/admin_user_form.html", {"form": form, "title": "Add a user", "editing": None})


@role_required(Role.ADMIN)
def admin_user_edit(request, pk):
    target = get_object_or_404(User, pk=pk)
    watched = ("username", "first_name", "last_name", "email", "role", "is_active")
    old = {f: getattr(target, f) for f in watched}
    form = AdminUserForm(request.POST or None, instance=target, acting_user=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            new = {f: getattr(user, f) for f in watched}
            changed = [f for f in watched if old[f] != new[f]]
            if changed:
                action = "user.role_changed" if "role" in changed else "user.updated"
                record(
                    request.user, action, "User", user.pk,
                    old={f: old[f] for f in changed}, new={f: new[f] for f in changed},
                )
        messages.success(request, f"Saved changes to {user.username}.")
        return redirect("accounts:admin_users")
    return render(request, "accounts/admin_user_form.html", {"form": form, "title": f"Edit {target.username}", "editing": target})


# ---------- sign-in with brute-force protection ----------

class ThrottledLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        username = request.POST.get("username", "")
        if throttle.is_locked(username, throttle.client_ip(request)):
            record(None, "auth.login_blocked", "User", "", new={"username": username[:150]}, outcome="failure")
            form = self.get_form()
            form.add_error(None, "Too many failed attempts. Wait 15 minutes and try again.")
            return self.render_to_response(self.get_context_data(form=form), status=429)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        throttle.reset(form.cleaned_data.get("username", ""), throttle.client_ip(self.request))
        return super().form_valid(form)

    def form_invalid(self, form):
        username = self.request.POST.get("username", "")
        throttle.register_failure(username, throttle.client_ip(self.request))
        return super().form_invalid(form)
