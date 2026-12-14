from django.conf import settings


def site(request):
    """Disponibiliza o nome do sistema para todos os templates."""
    return {
        "SITE_NAME": settings.SITE_NAME,
        "GOOGLE_LOGIN_ENABLED": settings.GOOGLE_LOGIN_ENABLED,
        "GOOGLE_ALLOWED_DOMAIN": settings.GOOGLE_ALLOWED_DOMAIN,
    }
