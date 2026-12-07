"""Phase 10: demo data, responsive table markup, end-to-end mentor scenario through the web layer."""
import re
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from accounts.models import Role, User
from registrations.management.commands.check_consistency import find_problems
from registrations.models import Signup, SignupStatus
from registrations.services import RegistrationError, register_for_shift
from shifts.models import Shift, ShiftStatus

pytestmark = pytest.mark.django_db


def test_seed_demo_builds_consistent_data_and_refuses_to_run_twice():
    call_command("seed_demo")
    assert User.objects.filter(role=Role.VOLUNTEER).count() == 20 and User.objects.filter(role=Role.ZONE_LEAD).count() == 2
    assert find_problems() == []
    desk = Shift.objects.get(title="Registration desk")
    assert desk.capacity == 20 and Signup.objects.filter(shift=desk, status=SignupStatus.CONFIRMED).count() == 18
    with pytest.raises(CommandError):
        call_command("seed_demo")


def test_every_table_has_the_phone_layout_hooks():
    """Each table is marked table-stack and every cell carries a data-label, so phones show stacked cards."""
    for path in Path(settings.BASE_DIR, "templates").rglob("*.html"):
        html = path.read_text()
        for table in re.findall(r"<table.*?</table>", html, re.S):
            assert "table-stack" in table.split(">", 1)[0], path
            body_cells = re.findall(r"<td[^>]*>", table)
            assert body_cells and all("data-label=" in c for c in body_cells if "colspan" not in c), path
    assert "table-stack" in (Path(settings.BASE_DIR) / "static" / "css" / "theme.css").read_text()


def test_mentor_capacity_scenario_through_the_web_pages(client):
    """CP-5: 18 registered, capacity cut from 20 to 15 by the organizer; nobody removed, new sign-ups blocked,
    warning shown, authorized resolution, everything audited."""
    from audit.models import AuditLog
    call_command("seed_demo")
    desk = Shift.objects.get(title="Registration desk")
    organizer = desk.event.organizer
    client.force_login(organizer)
    form = client.get(reverse("shifts:shift_edit", args=[desk.pk])).context["form"]
    data = {name: (form.initial.get(name) if name in form.initial else "") for name in form.fields}
    data = {k: v for k, v in data.items() if v not in (None, "")}
    for key in ("start_datetime", "end_datetime"):
        from django.utils import timezone
        data[key] = timezone.localtime(getattr(desk, key)).strftime("%Y-%m-%dT%H:%M")
    data["capacity"] = 15
    response = client.post(reverse("shifts:shift_edit", args=[desk.pk]), data, follow=True)
    desk.refresh_from_db()
    assert response.redirect_chain[-1][0] == reverse("shifts:shift_resolve", args=[desk.pk])
    assert desk.status == ShiftStatus.OVER_CAPACITY and Signup.objects.filter(shift=desk, status=SignupStatus.CONFIRMED).count() == 18
    newcomer = User.objects.get(username="volunteer1")
    with pytest.raises(RegistrationError) as exc:
        register_for_shift(newcomer, desk.pk)
    assert exc.value.code == "over_capacity"
    chosen = list(Signup.objects.filter(shift=desk, status=SignupStatus.CONFIRMED).values_list("pk", flat=True)[:3])
    client.post(reverse("shifts:shift_resolve", args=[desk.pk]), {"signup": chosen, "reason": "Capacity reduced"})
    desk.refresh_from_db()
    assert desk.status == ShiftStatus.OPEN and Signup.objects.filter(shift=desk, status=SignupStatus.CONFIRMED).count() == 15
    assert AuditLog.objects.filter(action="shift.over_capacity").exists() and AuditLog.objects.filter(action="shift.over_capacity_resolved").exists()
    assert find_problems() == []
