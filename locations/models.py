from django.db import models
from django.db.models.functions import Lower, Upper


class Location(models.Model):
    """A city plus a venue. City is what volunteers filter on (FR-09)."""

    city = models.CharField(max_length=100, db_index=True)
    state = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, default="India")
    venue = models.CharField(max_length=200)
    address = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["city", "venue"]
        constraints = [
            models.UniqueConstraint(Lower("city"), Lower("venue"), name="uniq_location_city_venue_ci"),
        ]
        indexes = [models.Index(Upper("city"), name="location_city_upper_idx")]

    def __str__(self):
        return f"{self.venue}, {self.city}"
