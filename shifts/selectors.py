from django.db.models import Count, Q

from registrations.models import SignupStatus


def with_seat_counts(shifts):
    """Annotate each shift with `registered`, the number of confirmed signups (the database is the source of truth)."""
    return shifts.annotate(registered=Count("signups", filter=Q(signups__status=SignupStatus.CONFIRMED)))
