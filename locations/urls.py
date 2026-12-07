from django.urls import path

from . import views

app_name = "locations"

urlpatterns = [
    path("organizer/locations/new/", views.location_create, name="create"),
]
