from django.urls import path

from . import views

app_name = "shifts"

urlpatterns = [
    path("organizer/events/<int:event_id>/zones/new/", views.zone_create, name="zone_create"),
    path("organizer/zones/<int:pk>/edit/", views.zone_edit, name="zone_edit"),
    path("organizer/events/<int:event_id>/shifts/new/", views.shift_create, name="shift_create"),
    path("organizer/shifts/<int:pk>/edit/", views.shift_edit, name="shift_edit"),
    path("organizer/shifts/<int:pk>/status/", views.shift_status, name="shift_status"),
    path("organizer/shifts/<int:pk>/resolve/", views.shift_resolve, name="shift_resolve"),
]
