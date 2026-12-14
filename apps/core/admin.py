from django.contrib import admin

from .models import ReasonTemplate


@admin.register(ReasonTemplate)
class ReasonTemplateAdmin(admin.ModelAdmin):
    list_display = ("text", "kind", "laboratory", "is_active")
    list_filter = ("kind", "is_active", "laboratory")
    search_fields = ("text",)

    def has_delete_permission(self, request, obj=None):
        return False
