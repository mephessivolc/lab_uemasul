from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    name = "apps.notifications"
    label = "notifications"
    verbose_name = "Notificações"

    def ready(self):
        from . import handlers

        handlers.register()
