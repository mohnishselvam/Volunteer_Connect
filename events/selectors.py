from django.utils import timezone

from .models import Event, EventStatus


def discoverable_events(city=None):
    """Events a volunteer may discover: published and not yet finished (FR-02).
    With a city, only events whose location is in that city (case-insensitive); filtering happens in the database (FR-09)."""
    qs = Event.objects.filter(status=EventStatus.PUBLISHED, end_datetime__gt=timezone.now()).select_related("location")
    if city:
        qs = qs.filter(location__city__iexact=city)
    return qs.order_by("start_datetime", "pk")


def discoverable_cities():
    """Cities that currently have at least one discoverable event, for the selector."""
    return list(discoverable_events().order_by().values_list("location__city", flat=True).distinct().order_by("location__city"))
