from django.apps import AppConfig


class OrganizationConfig(AppConfig):
    name = "apps.organization"
    label = "organization"
    verbose_name = "Organização"

    def ready(self):
        from django.conf import settings
        from django.db.models.signals import post_save

        from . import policies
        from .models import RoleAssignment

        # Papéis ou usuários alterados: o cache da requisição deixa de valer.
        post_save.connect(policies.clear_cache, sender=RoleAssignment, dispatch_uid="policy_ra")
        post_save.connect(
            policies.clear_cache, sender=settings.AUTH_USER_MODEL, dispatch_uid="policy_user"
        )
