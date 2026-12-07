from django.conf import settings
from django.db import models


class AttendanceStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    PRESENT = "PRESENT", "Present"
    ABSENT = "ABSENT", "Absent"


class Attendance(models.Model):
    """Current attendance for one registration. A registration with no row is Pending."""
    signup = models.OneToOneField("registrations.Signup", on_delete=models.PROTECT, related_name="attendance")
    status = models.CharField(max_length=8, choices=AttendanceStatus.choices, default=AttendanceStatus.PENDING)
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    marked_at = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)


class AttendanceChange(models.Model):
    """One row for every mark or edit, so the history survives later corrections."""
    attendance = models.ForeignKey(Attendance, on_delete=models.PROTECT, related_name="changes")
    old_status = models.CharField(max_length=8, choices=AttendanceStatus.choices)
    new_status = models.CharField(max_length=8, choices=AttendanceStatus.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    changed_at = models.DateTimeField()

    class Meta:
        ordering = ["changed_at", "pk"]
