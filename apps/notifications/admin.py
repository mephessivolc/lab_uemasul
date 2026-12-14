from django.contrib import admin

from .models import MessageStatus, OutboundMessage, ReminderLog
from .services import _deliver


@admin.register(OutboundMessage)
class OutboundMessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "event", "recipient_email", "subject", "status", "attempts")
    list_filter = ("status", "event")
    search_fields = ("recipient_email", "subject")
    date_hierarchy = "created_at"
    actions = ["resend"]

    @admin.action(description="Reenviar os e-mails selecionados")
    def resend(self, request, queryset):
        for message in queryset:
            _deliver(message)
        sent = queryset.filter(status=MessageStatus.SENT).count()
        self.message_user(request, f"{sent} de {queryset.count()} e-mail(s) enviado(s).")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD") or obj is None

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ReminderLog)
class ReminderLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "key")
    search_fields = ("key",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
