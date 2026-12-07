from django.urls import path

from . import views

app_name = "registrations"

urlpatterns = [
    path("shifts/<int:shift_id>/register/", views.register, name="register"),
    path("signups/<int:signup_id>/withdraw/", views.withdraw, name="withdraw"),
    path("schedule/", views.schedule, name="schedule"),
    path("organizer/events/<int:event_id>/registrations/", views.event_registrations, name="event_registrations"),
    path("organizer/signups/<int:signup_id>/cancel/", views.cancel, name="cancel"),
]
