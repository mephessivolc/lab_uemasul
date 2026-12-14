from django.db import connection
from django.http import JsonResponse
from django.views.generic import TemplateView


class HomeView(TemplateView):
    template_name = "core/home.html"


def health_check(request):
    """Verificação de saúde para a hospedagem/orquestrador (ex.: Docker).

    Retorna 200 quando a aplicação responde e o banco está acessível.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        database = "ok"
        status = 200
    except Exception:  # noqa: BLE001 - qualquer falha de banco torna o serviço indisponível
        database = "indisponível"
        status = 503
    return JsonResponse(
        {"status": "ok" if status == 200 else "erro", "database": database}, status=status
    )
