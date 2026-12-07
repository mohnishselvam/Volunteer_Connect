"""Verify the registration invariants directly in the database. Exit code 1 if anything is wrong.
Usage: python manage.py check_consistency"""
from django.core.management.base import BaseCommand
from django.db.models import Count, Exists, F, OuterRef, Q

from events.models import EventStatus
from registrations.models import Signup, SignupStatus
from shifts.models import Shift, ShiftStatus


def find_problems():
    problems = []
    confirmed = Count("signups", filter=Q(signups__status=SignupStatus.CONFIRMED))
    shifts = Shift.objects.annotate(taken=confirmed)

    for s in shifts.filter(taken__gt=F("capacity")).exclude(status__in=[ShiftStatus.OVER_CAPACITY, ShiftStatus.CANCELLED]):
        problems.append(f"Shift {s.pk} has {s.taken} confirmed for {s.capacity} seats but is {s.status}.")
    for s in shifts.filter(status=ShiftStatus.OVER_CAPACITY, taken__lte=F("capacity")):
        problems.append(f"Shift {s.pk} is OVER_CAPACITY with only {s.taken} of {s.capacity} confirmed.")

    for row in (Signup.objects.filter(status=SignupStatus.CONFIRMED).values("volunteer_id", "shift_id")
                .annotate(n=Count("pk")).filter(n__gt=1)):
        problems.append(f"Volunteer {row['volunteer_id']} has {row['n']} confirmed registrations for shift {row['shift_id']}.")

    other = Signup.objects.filter(
        volunteer_id=OuterRef("volunteer_id"), status=SignupStatus.CONFIRMED,
        shift__start_datetime__lt=OuterRef("shift__end_datetime"), shift__end_datetime__gt=OuterRef("shift__start_datetime"),
    ).exclude(pk=OuterRef("pk")).exclude(shift__status=ShiftStatus.CANCELLED)
    for s in (Signup.objects.filter(status=SignupStatus.CONFIRMED).exclude(shift__status=ShiftStatus.CANCELLED)
              .filter(Exists(other))):
        problems.append(f"Registration {s.pk} (volunteer {s.volunteer_id}, shift {s.shift_id}) overlaps another confirmed shift.")

    for s in Signup.objects.filter(status=SignupStatus.CONFIRMED, shift__event__status=EventStatus.CANCELLED):
        problems.append(f"Registration {s.pk} is confirmed on a cancelled event.")
    for s in Signup.objects.filter(status=SignupStatus.CONFIRMED, shift__status=ShiftStatus.CANCELLED):
        problems.append(f"Registration {s.pk} is confirmed on a cancelled shift.")
    for s in Signup.objects.filter(status=SignupStatus.WITHDRAWN, withdrawn_at__isnull=True):
        problems.append(f"Registration {s.pk} is withdrawn without a withdrawal time.")
    for s in Signup.objects.filter(status=SignupStatus.CANCELLED, cancelled_at__isnull=True):
        problems.append(f"Registration {s.pk} is cancelled without a cancellation time.")
    return problems


class Command(BaseCommand):
    help = "Check registration, capacity and schedule invariants."

    def handle(self, *args, **options):
        problems = find_problems()
        if problems:
            for p in problems:
                self.stderr.write(p)
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS("All consistency checks passed."))
