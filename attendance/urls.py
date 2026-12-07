from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    path("zone/shifts/", views.zone_shifts, name="zone_shifts"),
    path("attendance/shifts/<int:shift_id>/", views.shift_attendance, name="shift_attendance"),
    path("attendance/signups/<int:signup_id>/mark/", views.mark, name="mark"),
]
