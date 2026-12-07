from django.contrib import admin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Read-only: nobody can add, edit or delete audit records, not even from the Django admin."""
    list_display = ("timestamp", "actor_label", "action", "object_type", "object_id", "outcome")
    list_filter = ("action", "object_type", "outcome")
    search_fields = ("actor_label", "action", "object_id")

    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
