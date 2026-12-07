from django.conf import settings
from django.db import models
from django.db.models import Q


class SignupStatus(models.TextChoices):
    CONFIRMED = "CONFIRMED", "Confirmed"   # counts toward capacity and blocks overlapping shifts
    WITHDRAWN = "WITHDRAWN", "Withdrawn"   # the volunteer left before the deadline
    CANCELLED = "CANCELLED", "Cancelled"   # removed by an organizer or administrator, or the event was cancelled


class Signup(models.Model):
    """One volunteer's registration for one shift. Rows are never deleted: a withdrawal or
    cancellation only changes the status, so the history stays (rule 6.4). A volunteer who
    withdrew can register again, which creates a new row."""

    volunteer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="signups")
    shift = models.ForeignKey("shifts.Shift", on_delete=models.PROTECT, related_name="signups")
    status = models.CharField(max_length=12, choices=SignupStatus.choices, default=SignupStatus.CONFIRMED)
    registered_at = models.DateTimeField(auto_now_add=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    cancel_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-registered_at", "-id"]
        constraints = [
            # Duplicate prevention (rule 6.1) enforced by the database, not only by the service.
            models.UniqueConstraint(
                fields=["volunteer", "shift"],
                condition=Q(status="CONFIRMED"),
                name="uniq_active_signup_per_volunteer_shift",
            ),
            models.CheckConstraint(
                condition=~Q(status="WITHDRAWN") | Q(withdrawn_at__isnull=False),
                name="signup_withdrawn_has_timestamp",
            ),
            models.CheckConstraint(
                condition=~Q(status="CANCELLED") | Q(cancelled_at__isnull=False),
                name="signup_cancelled_has_timestamp",
            ),
        ]
        indexes = [
            models.Index(fields=["shift", "status"], name="signup_shift_status_idx"),
            models.Index(fields=["volunteer", "status"], name="signup_volunteer_status_idx"),
        ]

    def __str__(self):
        return f"{self.volunteer} → {self.shift} ({self.get_status_display()})"
