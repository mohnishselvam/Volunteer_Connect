from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("events.urls")),
    path("", include("shifts.urls")),
    path("", include("locations.urls")),
    path("", include("registrations.urls")),
    path("", include("attendance.urls")),
    path("", include("announcements.urls")),
    path("", include("notifications.urls")),
    path("", include("audit.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
