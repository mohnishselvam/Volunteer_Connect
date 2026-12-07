from django.conf import settings
from django.db import models


class Kind(models.TextChoices):
    REGISTRATION = "REGISTRATION", "Registration confirmed"
    WITHDRAWAL = "WITHDRAWAL", "Registration withdrawn"
    CANCELLED_SIGNUP = "CANCELLED_SIGNUP", "Registration cancelled"
    EVENT_CANCELLED = "EVENT_CANCELLED", "Event cancelled"
    ANNOUNCEMENT = "ANNOUNCEMENT", "Announcement"


class Notification(models.Model):
    """A persistent message for one user. The database is the source of truth; live delivery (Phase 8) only mirrors it."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    title = models.CharField(max_length=200)
    message = models.CharField(max_length=1000, blank=True)
    link = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["user", "read_at"], name="notif_user_read_idx"),
                   models.Index(fields=["user", "-created_at"], name="notif_user_created_idx")]

    def __str__(self):
        return f"{self.user_id}: {self.title}"
