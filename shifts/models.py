from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import F, Q

MIN_DURATION = timedelta(minutes=15)
MAX_DURATION = timedelta(hours=12)
MAX_CAPACITY = 5000
MAX_CUTOFF_HOURS = 720


class Zone(models.Model):
    event = models.ForeignKey("events.Event", on_delete=models.PROTECT, related_name="zones")
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True)
    assigned_zone_lead = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="led_zones"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["event", "name"], name="uniq_zone_name_per_event")]

    def __str__(self):
        return f"{self.name} ({self.event})"

    def clean(self):
        lead = self.assigned_zone_lead
        if lead is not None and (lead.role != "ZONE_LEAD" or not lead.is_active):
            raise ValidationError({"assigned_zone_lead": "Choose an active user who has the Zone Lead role."})


class ShiftStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    CLOSED = "CLOSED", "Closed"
    OVER_CAPACITY = "OVER_CAPACITY", "Over capacity"
    CANCELLED = "CANCELLED", "Cancelled"


class Shift(models.Model):
    event = models.ForeignKey("events.Event", on_delete=models.PROTECT, related_name="shifts")
    zone = models.ForeignKey(Zone, null=True, blank=True, on_delete=models.PROTECT, related_name="shifts")
    title = models.CharField(max_length=150)
    description = models.CharField(max_length=300, blank=True)
    start_datetime = models.DateTimeField()
    end_datetime = models.DateTimeField()
    capacity = models.PositiveIntegerField()
    status = models.CharField(max_length=14, choices=ShiftStatus.choices, default=ShiftStatus.OPEN)
    withdrawal_cutoff_hours = models.PositiveIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(MAX_CUTOFF_HOURS)],
        help_text="Leave empty to use the event's withdrawal deadline.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start_datetime", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(end_datetime__gt=F("start_datetime")), name="shift_end_after_start"),
            models.CheckConstraint(condition=Q(capacity__gt=0), name="shift_capacity_positive"),
        ]
        indexes = [
            models.Index(fields=["event", "start_datetime"], name="shift_event_start_idx"),
            models.Index(fields=["status", "start_datetime"], name="shift_status_start_idx"),
        ]

    def __str__(self):
        return f"{self.title} – {self.event}"

    # Seat helpers. `registered` is added by shifts.selectors.with_seat_counts(); without it they report 0 taken.
    @property
    def seats_left(self):
        return max(self.capacity - getattr(self, "registered", 0), 0)

    @property
    def over_by(self):
        return max(getattr(self, "registered", 0) - self.capacity, 0)

    @property
    def cutoff_hours(self):
        """Hours before the start when volunteers can no longer withdraw."""
        if self.withdrawal_cutoff_hours is not None:
            return self.withdrawal_cutoff_hours
        return self.event.withdrawal_cutoff_hours

    def clean(self):
        errors = {}
        start, end = self.start_datetime, self.end_datetime
        if start and end:
            if end <= start:
                errors["end_datetime"] = "The end must be after the start."
            else:
                length = end - start
                if length < MIN_DURATION:
                    errors["end_datetime"] = "A shift must last at least 15 minutes."
                elif length > MAX_DURATION:
                    errors["end_datetime"] = "A shift can last at most 12 hours."
            if "end_datetime" not in errors and self.event_id:
                event = self.event
                if start < event.start_datetime or end > event.end_datetime:
                    errors["start_datetime"] = "The shift must fall within the event's start and end times."
        if self.capacity is not None and not 1 <= self.capacity <= MAX_CAPACITY:
            errors["capacity"] = f"Capacity must be between 1 and {MAX_CAPACITY}."
        if self.zone_id and self.event_id and self.zone.event_id != self.event_id:
            errors["zone"] = "This zone belongs to a different event."
        if errors:
            raise ValidationError(errors)
