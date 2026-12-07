from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


class Role(models.TextChoices):
    VOLUNTEER = "VOLUNTEER", "Volunteer"
    ORGANIZER = "ORGANIZER", "Organizer"
    ZONE_LEAD = "ZONE_LEAD", "Zone Lead"
    ADMIN = "ADMIN", "Administrator"


ROLE_HOME = {
    Role.VOLUNTEER: "accounts:volunteer_dashboard",
    Role.ORGANIZER: "accounts:organizer_dashboard",
    Role.ZONE_LEAD: "accounts:zone_dashboard",
    Role.ADMIN: "accounts:admin_dashboard",
}


class VCUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # Superusers are always administrators in the application's role system.
        extra_fields.setdefault("role", Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """Custom user model (created before the first migration, FR-01)."""

    email = models.EmailField("email address", unique=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.VOLUNTEER, db_index=True)

    objects = VCUserManager()
    REQUIRED_FIELDS = ["email"]

    class Meta:
        ordering = ["username"]

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def home_url_name(self):
        return ROLE_HOME[self.role]

    # Role helpers used by permission checks.
    @property
    def is_volunteer(self):
        return self.role == Role.VOLUNTEER

    @property
    def is_organizer(self):
        return self.role == Role.ORGANIZER

    @property
    def is_zone_lead(self):
        return self.role == Role.ZONE_LEAD

    @property
    def is_app_admin(self):
        return self.role == Role.ADMIN
