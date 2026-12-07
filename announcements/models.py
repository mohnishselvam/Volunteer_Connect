from django.conf import settings
from django.db import models


class Announcement(models.Model):
    event = models.ForeignKey("events.Event", on_delete=models.PROTECT, related_name="announcements")
    zone = models.ForeignKey("shifts.Zone", null=True, blank=True, on_delete=models.PROTECT, related_name="announcements")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="announcements")
    title = models.CharField(max_length=150)
    message = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["event", "-created_at"], name="ann_event_created_idx")]

    def __str__(self):
        return self.title
