from django.urls import path

from . import views

app_name = "announcements"

urlpatterns = [
    path("announcements/", views.announcement_list, name="list"),
    path("organizer/events/<int:event_id>/announcements/new/", views.announcement_create, name="create"),
]
