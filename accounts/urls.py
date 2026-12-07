from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.landing, name="landing"),
    path("accounts/register/", views.register, name="register"),
    path("accounts/login/", views.ThrottledLoginView.as_view(), name="login"),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),  # POST only
    path("dashboard/", views.dashboard, name="dashboard"),
    path("volunteer/", views.volunteer_dashboard, name="volunteer_dashboard"),
    path("organizer/", views.organizer_dashboard, name="organizer_dashboard"),
    path("zone/", views.zone_dashboard, name="zone_dashboard"),
    path("manage/", views.admin_dashboard, name="admin_dashboard"),
    path("manage/users/", views.admin_users, name="admin_users"),
    path("manage/users/new/", views.admin_user_create, name="admin_user_create"),
    path("manage/users/<int:pk>/edit/", views.admin_user_edit, name="admin_user_edit"),
]
