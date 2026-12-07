from django.urls import path

from . import views

app_name = "audit"

urlpatterns = [path("manage/audit/", views.audit_list, name="list")]
