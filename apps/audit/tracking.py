"""Captura automática de criações e alterações dos modelos de negócio.

Movimentações de estoque e transições de pedidos não entram aqui: elas já são
históricos imutáveis por natureza.
"""

import datetime
from decimal import Decimal

from django.apps import apps
from django.db.models.fields.files import FieldFile
from django.db.models.signals import post_save, pre_save

from .context import current_actor
from .models import AuditAction, AuditLog

TRACKED = {
    "accounts.User": {"password", "last_login"},
    "accounts.Profile": set(),
    "accounts.LoginPolicy": set(),
    "organization.Center": set(),
    "organization.Course": set(),
    "organization.Laboratory": set(),
    "organization.RoleAssignment": set(),
    "inventory.UnitOfMeasure": set(),
    "inventory.EquipmentCategory": set(),
    "inventory.Equipment": {"last_verified_at", "search_text"},
    "inventory.EquipmentChangeRequest": set(),
    "inventory.TransferRequest": set(),
    "loans.LabLoan": set(),
    "loans.UserBlock": set(),
    "core.ReasonTemplate": set(),
}
ALWAYS_IGNORED = {"created_at", "updated_at"}


def _value(value):
    if isinstance(value, Decimal):
        return str(value.normalize())
    if isinstance(value, datetime.datetime | datetime.date):
        return value.isoformat()
    if isinstance(value, FieldFile):
        return value.name or ""
    return value


def _snapshot(instance, ignored):
    data = {}
    for field in instance._meta.concrete_fields:
        if field.name in ignored or field.name in ALWAYS_IGNORED:
            continue
        data[field.name] = _value(getattr(instance, field.attname))
    return data


def _scope(instance):
    """Laboratório, curso e centro a que o registro pertence (quando houver)."""
    from apps.organization.models import Center, Course, Laboratory

    if isinstance(instance, Center):
        return None, None, instance
    if isinstance(instance, Course):
        return None, instance, instance.center
    if isinstance(instance, Laboratory):
        return instance, instance.course, instance.course.center

    lab = getattr(instance, "laboratory", None)
    if lab is None and hasattr(instance, "source_equipment"):
        lab = instance.source_equipment.laboratory
    if lab is not None:
        return lab, lab.course, lab.course.center
    course = getattr(instance, "course", None)
    if course is not None:
        return None, course, course.center
    center = getattr(instance, "center", None)
    return None, None, center


def _pre_save(sender, instance, raw=False, **kwargs):
    if raw or not instance.pk:
        instance._audit_before = None
        return
    old = sender._default_manager.filter(pk=instance.pk).first()
    instance._audit_before = _snapshot(old, TRACKED[sender._meta.label]) if old else None


def _post_save(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    after = _snapshot(instance, TRACKED[sender._meta.label])
    before = getattr(instance, "_audit_before", None)
    if created or before is None:
        action, changes = AuditAction.CREATE, {k: [None, v] for k, v in after.items()}
    else:
        action = AuditAction.UPDATE
        changes = {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}
        if not changes:
            return
    laboratory, course, center = _scope(instance)
    AuditLog.objects.create(
        actor=current_actor(),
        action=action,
        content_type_id=_content_type_id(sender),
        object_id=str(instance.pk),
        object_repr=str(instance)[:255],
        changes=changes,
        laboratory=laboratory,
        course=course,
        center=center,
    )


def _content_type_id(model):
    from django.contrib.contenttypes.models import ContentType

    return ContentType.objects.get_for_model(model).pk


def connect():
    for label in TRACKED:
        model = apps.get_model(label)
        pre_save.connect(_pre_save, sender=model, dispatch_uid=f"audit_pre_{label}")
        post_save.connect(_post_save, sender=model, dispatch_uid=f"audit_post_{label}")
