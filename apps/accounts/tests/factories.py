import random

import factory

from apps.accounts.models import User


def generate_cpf() -> str:
    """Gera um CPF válido aleatório (apenas para testes)."""
    digits = [random.randint(0, 9) for _ in range(9)]
    while len(set(digits)) == 1:
        digits = [random.randint(0, 9) for _ in range(9)]
    for position in (9, 10):
        total = sum(d * (position + 1 - i) for i, d in enumerate(digits))
        digits.append((total * 10) % 11 % 10)
    return "".join(map(str, digits))


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    full_name = factory.Faker("name", locale="pt_BR")
    email = factory.Sequence(lambda n: f"usuario{n}@exemplo.com")
    cpf = factory.LazyFunction(generate_cpf)
    phone = "99988887777"
    password = factory.django.Password("senha-de-teste-123")
