from django.urls import path

from . import views

app_name = "events"

urlpatterns = [
    path("events/", views.browse, name="browse"),
    path("events/<int:pk>/", views.public_detail, name="public_detail"),
    path("organizer/events/", views.manage_list, name="manage_list"),
    path("organizer/events/new/", views.event_create, name="create"),
    path("organizer/events/<int:pk>/", views.event_detail, name="detail"),
    path("organizer/events/<int:pk>/edit/", views.event_edit, name="edit"),
    path("organizer/events/<int:pk>/status/", views.event_status, name="status"),
]
