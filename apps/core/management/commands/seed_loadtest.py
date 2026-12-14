"""Dados para teste de carga e de estresse (homologação local).

Cria um centro, cursos, laboratórios, equipamentos com estoque e contas de
teste com pedidos em andamento, para que as telas tenham volume realista.
Pode ser executado mais de uma vez: reaproveita o que já existe.

NUNCA execute no servidor de produção: cria contas com senha conhecida.
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.inventory.models import Equipment, EquipmentCategory, MovementKind, UnitOfMeasure
from apps.inventory.services import record_movement
from apps.loans import services as loan_services
from apps.loans.models import UsageType
from apps.organization.models import Center, Course, Laboratory, Role, RoleAssignment

PASSWORD = "Carga-teste-2026!"
NAMES = [
    "Multímetro digital", "Fonte de alimentação", "Osciloscópio", "Gerador de funções",
    "Kit de óptica", "Balança de precisão", "Béquer 250 mL", "Protoboard", "Cabo banana",
    "Paquímetro", "Termômetro digital", "Lupa estereoscópica",
]
SEED_CPF_BASE = 900_000_000  # CPFs de teste gerados a partir desta base


def _cpf(number: int) -> str:
    digits = [int(d) for d in f"{number:09d}"]
    for position in (9, 10):
        total = sum(d * (position + 1 - i) for i, d in enumerate(digits))
        digits.append((total * 10) % 11 % 10)
    return "".join(map(str, digits))


class Command(BaseCommand):
    help = "Cria dados e contas de teste para o teste de carga (somente homologação local)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--confirmar",
            action="store_true",
            help="confirma que NÃO é o servidor de produção",
        )
        parser.add_argument("--usuarios", type=int, default=30)
        parser.add_argument("--equipamentos", type=int, default=200)
        parser.add_argument(
            "--quiet", action="store_true", help="imprime só a variável LOADTEST_USERS"
        )

    def handle(self, *args, confirmar, usuarios, equipamentos, quiet, **options):
        if not confirmar:
            raise CommandError(
                "Este comando cria contas com senha conhecida. Use --confirmar apenas na "
                "homologação local, nunca no servidor de produção."
            )
        with transaction.atomic():
            admin, labs = self._structure()
            self._equipment(admin, labs, equipamentos)
            accounts = self._users(usuarios, labs)
        value = ",".join(f"{email}:{PASSWORD}" for email in accounts)
        if quiet:
            self.stdout.write(value)
            return
        summary = f"{len(accounts)} contas e {equipamentos} equipamentos prontos."
        self.stdout.write(self.style.SUCCESS(summary))
        self.stdout.write(f"LOADTEST_USERS={value}")

    def _structure(self):
        User = get_user_model()
        admin, _ = User.objects.get_or_create(
            email="carga-admin@exemplo.com",
            defaults={
                "full_name": "Administração do Teste de Carga",
                "cpf": _cpf(SEED_CPF_BASE),
                "phone": "99999999999",
                "is_confirmed": True,
                "is_superuser": True,
                "is_staff": True,
            },
        )
        center, _ = Center.objects.get_or_create(
            name="Centro de Teste de Carga", defaults={"acronym": "CTC"}
        )
        labs = []
        for course_name in ("Física", "Química", "Biologia", "Matemática"):
            course, _ = Course.objects.get_or_create(center=center, name=course_name)
            lab, _ = Laboratory.objects.get_or_create(
                course=course, name=f"Laboratório de {course_name}"
            )
            labs.append(lab)
        return admin, labs

    def _equipment(self, admin, labs, total):
        durable = EquipmentCategory.objects.get(behavior="DURABLE")
        unit = UnitOfMeasure.objects.get(symbol="un")
        existing = Equipment.objects.filter(code__startswith="CARGA-").count()
        for index in range(existing, total):
            lab = labs[index % len(labs)]
            equipment = Equipment.objects.create(
                laboratory=lab,
                code=f"CARGA-{index:04d}",
                name=f"{NAMES[index % len(NAMES)]} {index}",
                category=durable,
                unit=unit,
                location=f"Armário {index % 10 + 1}",
            )
            record_movement(admin, equipment, MovementKind.ENTRY, Decimal(50), note="Carga")

    def _users(self, total, labs):
        User = get_user_model()
        accounts = []
        equipment = list(Equipment.objects.filter(code__startswith="CARGA-")[:40])
        for index in range(1, total + 1):
            email = f"carga{index:03d}@exemplo.com"
            user, created = User.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": f"Usuário de Carga {index:03d}",
                    "cpf": _cpf(SEED_CPF_BASE + index),
                    "phone": "99999999999",
                    "is_confirmed": True,
                },
            )
            if created:
                user.set_password(PASSWORD)
                user.save(update_fields=["password"])
                # Uma parte das contas atua como bolsista, para exercitar as telas da equipe.
                if index % 10 == 0:
                    RoleAssignment.objects.get_or_create(
                        user=user, role=Role.LAB_ASSISTANT, laboratory=labs[index % len(labs)]
                    )
                if equipment:
                    loan_services.create_request(
                        user,
                        items=[(equipment[index % len(equipment)], Decimal(1))],
                        usage_type=UsageType.CLASSROOM,
                        purpose="Pedido gerado para o teste de carga",
                        due_date=timezone.localdate() + timedelta(days=7),
                    )
            accounts.append(email)
        return accounts
