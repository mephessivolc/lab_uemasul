from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "apps.core"
    label = "core"
    verbose_name = "Núcleo"

    def ready(self):
        from django.conf import settings
        from PIL import Image

        # Imagens enormes são recusadas antes de serem carregadas na memória.
        Image.MAX_IMAGE_PIXELS = settings.IMAGE_MAX_PIXELS
