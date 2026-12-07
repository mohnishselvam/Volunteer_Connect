from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import F, Q


class EventStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    PUBLISHED = "PUBLISHED", "Published"
    COMPLETED = "COMPLETED", "Completed"
    CANCELLED = "CANCELLED", "Cancelled"


MAX_CUTOFF_HOURS = 720  # 30 days


class Event(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    location = models.ForeignKey("locations.Location", on_delete=models.PROTECT, related_name="events")
    organizer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="organized_events")
    start_datetime = models.DateTimeField()
    end_datetime = models.DateTimeField()
    status = models.CharField(max_length=12, choices=EventStatus.choices, default=EventStatus.DRAFT)
    withdrawal_cutoff_hours = models.PositiveIntegerField(
        default=24,
        validators=[MaxValueValidator(MAX_CUTOFF_HOURS)],
        help_text="Volunteers can withdraw until this many hours before a shift starts.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start_datetime", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(end_datetime__gt=F("start_datetime")), name="event_end_after_start"),
        ]
        indexes = [
            models.Index(fields=["status", "start_datetime"], name="event_status_start_idx"),
            models.Index(fields=["location", "status"], name="event_location_status_idx"),
        ]

    def __str__(self):
        return self.title

    @property
    def is_editable(self):
        """Completed and cancelled events are frozen."""
        return self.status in (EventStatus.DRAFT, EventStatus.PUBLISHED)

    def clean(self):
        errors = {}
        if self.start_datetime and self.end_datetime and self.end_datetime <= self.start_datetime:
            errors["end_datetime"] = "The end must be after the start."
        if not errors and self.pk and self.start_datetime and self.end_datetime:
            outside = self.shifts.filter(Q(start_datetime__lt=self.start_datetime) | Q(end_datetime__gt=self.end_datetime))
            if outside.exists():
                errors["start_datetime"] = (
                    f"{outside.count()} existing shift(s) fall outside these times. Change those shifts first."
                )
        if errors:
            raise ValidationError(errors)
