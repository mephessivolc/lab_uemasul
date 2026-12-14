"""Regras de negócio de cadastro de usuários (seção 4)."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from . import policies
from .models import Profile, User
from .validators import only_digits


def check_availability(*, cpf, email, ignore=None):
    """Garante que CPF e e-mail não pertencem a outro cadastro."""
    others = User.objects.exclude(pk=ignore.pk) if ignore else User.objects.all()
    errors = {}
    if others.filter(cpf=cpf).exists():
        errors["cpf"] = (
            "Já existe um cadastro com este CPF. Se esqueceu a senha, use “Esqueci minha senha”."
        )
    if others.filter(email__iexact=email).exists():
        errors["email"] = "Já existe um cadastro com este e-mail."
    if errors:
        raise ValidationError(errors)


def _save_user(user, profile_data):
    user.full_clean(exclude=["password"], validate_unique=False)
    user.save()
    Profile.objects.update_or_create(user=user, defaults=profile_data)
    return user


def _prepare(data):
    return {
        "full_name": data["full_name"].strip(),
        "cpf": only_digits(data["cpf"]),
        "email": User.objects.normalize_email(data["email"]).lower(),
        "phone": only_digits(data["phone"]),
        "nickname": (data.get("nickname") or "").strip(),
    }, {
        "academic_number": data.get("academic_number", "").strip(),
        "workplace": data.get("workplace", "").strip(),
    }


def _inactive_with_cpf(cpf):
    return User.objects.select_for_update().filter(cpf=cpf, is_active=False).first()


@transaction.atomic
def register_self(*, password=None, **data):
    """Autocadastro (seção 4.3): o cadastro nasce pendente de confirmação.

    Se o CPF pertence a um cadastro inativo, esse cadastro é reativado com os
    novos dados, preservando o histórico (seção 4.6). Por segurança, a
    reativação volta a exigir confirmação pela equipe.

    Sem senha (primeiro acesso pelo Google), o cadastro fica sem senha
    utilizável; a pessoa pode definir uma depois por "Esqueci minha senha".
    """
    fields, profile_data = _prepare(data)
    user = _inactive_with_cpf(fields["cpf"])
    check_availability(cpf=fields["cpf"], email=fields["email"], ignore=user)
    if user is None:
        user = User(**fields)
    else:
        for name, value in fields.items():
            setattr(user, name, value)
        user.is_active = True
    user.is_confirmed = False
    user.confirmed_at = None
    user.confirmed_by = None
    user.terms_accepted_at = timezone.now()
    if password:
        user.set_password(password)
    else:
        user.set_unusable_password()
    return _save_user(user, profile_data)


@transaction.atomic
def register_by_staff(actor, **data):
    """Cadastro feito pela equipe: nasce confirmado, sem senha definida.

    O usuário recebe por e-mail um link para definir a senha (enviado pela
    view, que conhece o endereço do site).
    """
    if not policies.can_register_user(actor):
        raise PermissionDenied("Você não tem permissão para cadastrar usuários.")
    fields, profile_data = _prepare(data)
    user = _inactive_with_cpf(fields["cpf"])
    check_availability(cpf=fields["cpf"], email=fields["email"], ignore=user)
    if user is None:
        user = User(**fields)
    else:
        for name, value in fields.items():
            setattr(user, name, value)
        user.is_active = True
    user.is_confirmed = True
    user.confirmed_at = timezone.now()
    user.confirmed_by = actor
    user.set_unusable_password()
    return _save_user(user, profile_data)


@transaction.atomic
def update_own_profile(user, **data):
    """O usuário atualiza o próprio cadastro. O CPF não é alterável aqui:
    é a identificação do cadastro, e só o ADM pode corrigi-lo (painel)."""
    fields, profile_data = _prepare({**data, "cpf": user.cpf})
    check_availability(cpf=fields["cpf"], email=fields["email"], ignore=user)
    for name, value in fields.items():
        setattr(user, name, value)
    return _save_user(user, profile_data)


@transaction.atomic
def confirm_registration(actor, user):
    """Confirma um autocadastro, registrando quem confirmou (seção 4.3)."""
    if not policies.can_confirm_registration(actor):
        raise PermissionDenied("Você não tem permissão para confirmar cadastros.")
    user = User.objects.select_for_update().get(pk=user.pk)
    if not user.is_active:
        raise ValidationError("Não é possível confirmar um cadastro inativo.")
    if user.is_confirmed:
        return user
    user.is_confirmed = True
    user.confirmed_at = timezone.now()
    user.confirmed_by = actor
    user.save(update_fields=["is_confirmed", "confirmed_at", "confirmed_by"])
    return user
