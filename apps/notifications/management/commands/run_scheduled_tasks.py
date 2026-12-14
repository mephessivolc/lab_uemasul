import time

from django.core.management.base import BaseCommand

from apps.notifications.scheduled import run_all


class Command(BaseCommand):
    help = (
        "Executa as rotinas automáticas (expirações, atrasos, lembretes e reenvio de "
        "e-mails). Use --loop para repetir continuamente (serviço 'scheduler' do Docker)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="repete indefinidamente")
        parser.add_argument(
            "--interval", type=int, default=60, help="segundos entre execuções (padrão: 60)"
        )

    def handle(self, *args, loop=False, interval=60, **options):
        while True:
            results = run_all()
            summary = ", ".join(f"{name}: {value}" for name, value in results.items())
            self.stdout.write(f"Rotinas executadas — {summary}")
            if not loop:
                break
            time.sleep(interval)
